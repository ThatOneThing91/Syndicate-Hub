"""Exercise the actual bounded native dismount preparation before NPC travel.

Run: python tests/test_npc_mount.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/source.lua (or isolated preparation helper).
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if len(sys.argv) == 5:
    assert sys.argv[3] == '--decoded'
    source = Path(sys.argv[4]).read_text()
else:
    assert len(sys.argv) == 3
    wrapper = (ROOT / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i,b in enumerate(raw)).decode()

start=source.index('local function createNpcQuestTravelPreparation(deps)')
ending='\n return {Prepare=prepare}\nend'
helper=source[start:source.index(ending,start)+len(ending)]
harness=r'''
local getconnections
local firesignal
local task={}
'''+helper+r'''
local cases=0
local function check(name,fn) fn();cases+=1;print('PASS '..name) end
local function fixture()
 local f={now=0,sequence=0,queue={},live=true,current=true,clicks=0,writes={},messages={}}
 local function enqueue(at,thread)
  f.sequence+=1;table.insert(f.queue,{at=at,sequence=f.sequence,thread=thread})
 end
 local function spawn(fn) enqueue(f.now,coroutine.create(fn)) end
 local function delay(seconds,fn) enqueue(f.now+seconds,coroutine.create(fn)) end
 local function wait(seconds) return coroutine.yield(seconds) end
 function f:run(seconds)
  local endTime=self.now+seconds;local steps=0
  while true do
   table.sort(self.queue,function(a,b) return a.at<b.at or a.at==b.at and a.sequence<b.sequence end)
   local event=self.queue[1]
   if not event or event.at>endTime then break end
   table.remove(self.queue,1);self.now=event.at
   local ok,seconds=coroutine.resume(event.thread);assert(ok,seconds)
   if coroutine.status(event.thread)~='dead' then enqueue(self.now+(seconds or 0),event.thread) end
   steps+=1;assert(steps<5000,'dismount wait did not settle')
  end
  self.now=endTime
 end
 local methods={}
 local function node(name,class,parent,text)
  local n=setmetatable({Name=name,ClassName=class,Parent=parent,children={},Visible=true,Enabled=true,Active=true,Text=text or '',
   MouseButton1Click={handlers={}},Activated={handlers={}}},{__index=methods})
  if parent and parent.children then table.insert(parent.children,n) end
  return n
 end
 function methods:IsA(class)
  return self.ClassName==class or class=='GuiButton' and (self.ClassName=='TextButton' or self.ClassName=='ImageButton')
   or class=='GuiObject' and self.ClassName~='PlayerGui' and self.ClassName~='ScreenGui'
 end
 function methods:GetDescendants()
  local result={}
  for _,child in ipairs(self.children) do
   if child.Parent==self then
    result[#result+1]=child
    for _,descendant in ipairs(child:GetDescendants()) do result[#result+1]=descendant end
   end
  end
  return result
 end
 function methods:IsDescendantOf(other)
  local parent=self.Parent;while parent do if parent==other then return true end;parent=parent.Parent end
  return false
 end
 f.gui=node('PlayerGui','PlayerGui',{})
 f.game=node('GameUI','ScreenGui',f.gui)
 f.hub=node('SyndicateHub','ScreenGui',f.gui)
 f.node=node
 local values={Health=100,Sit=false}
 f.h=setmetatable({}, {__index=values,__newindex=function(_,key,value)
  values[key]=value;f.writes[key]=(f.writes[key] or 0)+1
  if f.onWrite then f.onWrite(key,value) end
 end})
 f.character={FindFirstChildOfClass=function(_,class) return class=='Humanoid' and f.h end}
 f.root={Parent=f.character}
 f.originalCharacter=f.character
 f.originalRoot=f.root
 getconnections=function(signal) return signal.handlers end
 firesignal=nil
 f.preparation=createNpcQuestTravelPreparation({
  playerGui=f.gui,hubGui=f.hub,root=function() return f.root end,character=function() return f.character end,
  alive=function() return f.live end,now=function() return f.now end,wait=wait,spawn=spawn,
 })
 function f:addButton(parent,label,class)
  return node('MountControl',class or 'TextButton',parent or self.game,label or 'DISMOUNT')
 end
 function f:handler(button,fn,event)
  local c={Enabled=true}
  function c:Fire() f.clicks+=1;if fn then fn() end end
  table.insert(button[event or 'MouseButton1Click'].handlers,c)
  return c
 end
 function f:start()
  spawn(function() self.result=table.pack(self.preparation.Prepare({},function() return self.current end)) end)
 end
 f.delay=delay;f.wait=wait
 return f
end
check('unmounted visits proceed without firing or changing character state',function()
 local f=fixture();f:start();f:run(.1)
 assert(f.result and f.result[1] and f.clicks==0 and next(f.writes)==nil)
end)
check('custom mount UI without SeatPart uses native Dismount exactly once',function()
 local f=fixture();local button=f:addButton()
 f:handler(button,function() f.delay(.6,function() button.Visible=false end) end)
 f:start();f:run(.5);assert(not f.result and f.clicks==1)
 f:run(.5);assert(f.result[1] and f.clicks==1 and next(f.writes)==nil)
end)
check('both UI and seat must clear before moving',function()
 local f=fixture();local button=f:addButton();f.h.SeatPart={};f.h.Sit=true
 f:handler(button,function()
  button.Visible=false;f.delay(.8,function() f.h.SeatPart=nil;f.h.Sit=false end)
 end)
 f:start();f:run(.7);assert(not f.result)
 f:run(.5);assert(f.result[1] and f.clicks==1)
end)
check('ordinary seat gets one unseat request and confirmation wait',function()
 local f=fixture();f.h.SeatPart={};f.h.Sit=true;f.writes={}
 f.onWrite=function(key,value) if key=='Sit' and not value then f.delay(.3,function() f.h.SeatPart=nil end) end end
 f:start();f:run(.2);assert(not f.result)
 f:run(.5);assert(f.result[1] and f.writes.Sit==1 and f.writes.Jump==1 and f.clicks==0)
end)
check('no native handler cannot pretend a Dismount action succeeded',function()
 local f=fixture();f:addButton();f:start();f:run(.1)
 assert(f.result and not f.result[1] and f.clicks==0 and next(f.writes)==nil)
end)
check('a frozen native Dismount never permits mounted teleport',function()
 local f=fixture();local button=f:addButton();f:handler(button)
 f:start();f:run(4);assert(f.result and not f.result[1] and f.clicks==1)
end)
check('native callbacks may yield without defeating the preparation deadline',function()
 local f=fixture();local button=f:addButton();f:handler(button,function() f.wait(20);button.Visible=false end)
 f:start();f:run(4);assert(f.result and not f.result[1] and f.clicks==1)
end)
check('never fire both native click and Activated callbacks',function()
 local f=fixture();local button=f:addButton()
 f:handler(button,function() button.Visible=false end)
 f:handler(button,function() error('duplicate Activated fired') end,'Activated')
 f:start();f:run(.5);assert(f.result[1] and f.clicks==1)
end)
check('Activated-only native handler is supported',function()
 local f=fixture();local button=f:addButton()
 f:handler(button,function() button.Visible=false end,'Activated')
 f:start();f:run(.5);assert(f.result[1] and f.clicks==1)
end)
check('firesignal-only executors dispatch exactly one click and await dismount',function()
 for _,mode in ipairs({'unavailable','empty'}) do
  local f=fixture();local button=f:addButton();local signals=0
  f:handler(button,function() f.delay(.3,function() button.Visible=false end) end)
  if mode=='unavailable' then getconnections=nil else getconnections=function() return {} end end
  firesignal=function(signal)
   signals+=1;assert(signal==button.MouseButton1Click)
   for _,handler in ipairs(signal.handlers) do handler:Fire() end
  end
  f:start();f:run(.2);assert(not f.result and signals==1)
  f:run(.5);assert(f.result[1] and signals==1 and f.clicks==1,mode)
 end
end)
check('unhandled firesignal fallback times out without mounted movement',function()
 local f=fixture();f:addButton();local signals=0;getconnections=nil
 firesignal=function() signals+=1 end
 f:start();f:run(4)
 assert(f.result and not f.result[1] and signals==1 and f.clicks==0)
end)
check('hidden and hub Dismount text cannot trigger game actions',function()
 local f=fixture();local hidden=f:addButton();hidden.Visible=false
 f:handler(hidden,function() error('hidden action') end)
 local hub=f:addButton(f.hub);f:handler(hub,function() error('hub action') end)
 f:start();f:run(.1);assert(f.result[1] and f.clicks==0)
end)
check('image-button label supports the exact rendered Dismount choice',function()
 local f=fixture();local button=f:addButton(nil,'','ImageButton');f.node('Label','TextLabel',button,'Dismount')
 f:handler(button,function() button.Visible=false end)
 f:start();f:run(.5);assert(f.result[1] and f.clicks==1)
end)
check('ambiguous visible Dismount buttons wait without clicking',function()
 local f=fixture();local a,b=f:addButton(),f:addButton()
 f:handler(a);f:handler(b);f:start();f:run(.1)
 assert(not f.result[1] and f.clicks==0 and next(f.writes)==nil)
end)
check('OFF destruction and respawn cancel bounded preparation',function()
 for _,mode in ipairs({'off','destroy','character','root'}) do
  local f=fixture();local button=f:addButton();f:handler(button)
  f:start();f:run(.2)
  if mode=='off' then f.current=false elseif mode=='destroy' then f.live=false
  elseif mode=='character' then f.character={} else f.root={Parent=true} end
  f:run(.2);assert(f.result and not f.result[1] and f.clicks==1,mode)
 end
end)
check('cancellation before dispatch does not fire the native handler',function()
 local f=fixture();local button=f:addButton();f:handler(button)
 f.current=false;f:start();f:run(.1)
 assert(not f.result[1] and f.clicks==0)
end)
print('PASS NPC mount preparation cases: '..cases)
'''
with tempfile.TemporaryDirectory() as temp:
    path=Path(temp)/'npc_mount.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2],'--null',str(path)],check=True)
    subprocess.run([sys.argv[1],str(path)],check=True)
