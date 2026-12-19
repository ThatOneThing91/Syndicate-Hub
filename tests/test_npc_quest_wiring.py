"""Exercise shipped NPC adapter wiring across the frontend/backend scope boundary.

The fixture supplies Roblox services, never a GetRoot stub or replacement root dependency.
Run with luau and luau-compile; append --decoded source.lua for a release candidate.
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

# The backend is a loadstring payload. Its locals must not be supplied to the frontend.
frontend = source[source.index('-- SYNDICATE HUB / STORAGE HUNTERS UI'):]
helper_match = re.search(r'local function questRoot\(\)\n.*?\nend', frontend, re.S)
helper = helper_match.group() if helper_match else ''
a = frontend.index('local function createNpcQuestVisitAdapter(deps)')
b = frontend.index(' return {CanTravel=canTravel,Prompt=prompt,Cancel=cancel,Busy=function() return busy end}\nend', a)
adapter = frontend[a:b] + ' return {CanTravel=canTravel,Prompt=prompt,Cancel=cancel,Busy=function() return busy end}\nend'
a = frontend.index(' local function otherIdle()')
b = frontend.index(' adapter=createNpcQuestVisitAdapter({', a)
idle = frontend[a:b]
a = b
b = frontend.index(' MimeQuests.All=createNpcQuestController({', a)
binding = frontend[a:b]

harness = r'''
local cases=0
local function check(name,fn) fn();cases+=1;print('PASS '..name) end
local vectorMeta={}
local function vec(x) return setmetatable({x=x,Magnitude=math.abs(x)},vectorMeta) end
vectorMeta.__add=function(a,b) return vec(a.x+b.x) end
vectorMeta.__sub=function(a,b) return vec(a.x-b.x) end
vectorMeta.__mul=function(a,b) return vec(a.x*b) end
local function cf(x) return {Position=vec(x),LookVector=vec(1)} end
local Vector3={zero=vec(0)}
local CFrame={lookAt=function(position) return cf(position.x) end}
''' + adapter + r'''
local function fixture()
 local clock,sequence=0,0
 local queue={}
 local f={nativeCalls=0,cancelCalls=0,releases=0,idle=true,reports={},pending=true}
 local function schedule(at,thread)
  sequence+=1;table.insert(queue,{at=at,sequence=sequence,thread=thread})
 end
 local task={}
 function task.spawn(fn) schedule(clock,coroutine.create(fn)) end
 function task.delay(seconds,fn) schedule(clock+seconds,coroutine.create(fn)) end
 function task.wait(seconds) return coroutine.yield(seconds) end
 function f.run(seconds)
  local untilTime=clock+seconds
  local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.sequence<b.sequence end)
   local event=queue[1]
   if not event or event.at>untilTime then break end
   table.remove(queue,1);clock=event.at
   local ok,waitFor=coroutine.resume(event.thread);assert(ok,waitFor)
   if coroutine.status(event.thread)~='dead' then schedule(clock+(waitFor or 0),event.thread) end
   steps+=1;assert(steps<10000,'scheduler spin')
  end
  clock=untilTime
 end
 local function makeRoot(x)
  return setmetatable({frame=cf(x),Parent=true,moves={},IsA=function(self,kind)
   return kind=='BasePart' and not self.invalid
  end}, {
   __index=function(root,key)
    if key=='CFrame' then return root.frame end
    if key=='Position' then return root.frame.Position end
   end,
   __newindex=function(root,key,value)
    if key=='CFrame' then root.frame=value;table.insert(root.moves,value.Position.x)
    else rawset(root,key,value) end
   end,
  })
 end
 local function character(root)
  return {FindFirstChild=function(_,name) if name=='HumanoidRootPart' then return root end end}
 end
 f.makeRoot=makeRoot;f.character=character;f.root=makeRoot(0)
 local player={Character=character(f.root)};f.player=player
 local gui={Parent=true};f.gui=gui
 local npc={Name='Sam',Parent=true,IsA=function(_,kind) return kind=='Model' end}
 local target={Parent=true,Position=vec(10),CFrame=cf(10)}
 function npc:FindFirstChild(name) if name=='HumanoidRootPart' then return target end end
 local directory={Find=function(name) assert(name=='Sam');return npc end}
 local dialogue={
  Run=function(actual,isCurrent)
   assert(actual==npc and f.held,'native dialogue must hold the movement lease')
   f.nativeCalls+=1;f.isCurrent=isCurrent
   if f.onInteract then
    local result=f.onInteract(isCurrent,task.wait)
    if result~=false and f.autoConfirm~=false then f.pending=false end
    return result
   end
   if f.autoConfirm~=false then f.pending=false end
   return true
  end,
  Cancel=function() f.cancelCalls+=1 end,
  WaitClear=function(actual,isCurrent) assert(actual==npc);return isCurrent() end,
  ReadyForNext=function() return false end,
 }
 -- Popup/UI adapters are service boundaries here; the complete UI cycle has
 -- its own production-wired suite. Keep the character binding unmodified.
 local function getNpcCloser(name)
  assert(name=='Sam')
  return {Wait=function(isCurrent)
   if f.onPopupWait then return f.onPopupWait(isCurrent,task.wait) end
   return isCurrent()
  end}
 end
 local travelPreparation={Prepare=function(actual,isCurrent)
  assert(actual==npc and f.held,'preparation requires the visit lease')
  f.prepareCalls=(f.prepareCalls or 0)+1
  if f.onPrepare then return f.onPrepare(isCurrent,task.wait) end
  return isCurrent()
 end}
 local Backend={
  TryAcquireQuestTravel=function(owner,allowSeated)
   f.allowSeated=allowSeated
   if f.blocked then return false end
   assert(f.held==nil or f.held==owner);f.held=owner;return true
  end,
  ReleaseQuestTravel=function(owner)
   f.releases+=1
   if f.held==owner then f.held=nil end
  end,
 }
 local MimeQuests={Busy=function() return f.mimeBusy==true end}
 local QuestTravelBlockers={test=function() return not f.idle end}
 local function npcReport(message) table.insert(f.reports,message) end
 local adapter
''' + helper + '\n' + idle + '\n' + binding + r'''
 f.adapter=adapter
 f.start=function(shouldSend)
  f.pending=true
  task.spawn(function() f.ok,f.result=pcall(adapter.Prompt,'Sam',shouldSend or function() return f.pending end) end)
 end
 function f.confirm() f.pending=false end
 return f
end
check('actual production binding reaches native Talk and restores the character without backend locals',function()
 local f=fixture()
 assert(f.adapter.CanTravel())
 f.start();f.run(1)
 assert(f.ok,'production quest binding failed: '..tostring(f.result))
 assert(f.result and f.nativeCalls==1 and #f.root.moves==2)
 assert(f.root.moves[1]==13.5 and f.root.Position.x==0 and f.held==nil)
end)
check('missing character and missing root fail cleanly before native Talk',function()
 for _,missing in ipairs({'character','root'}) do
  local f=fixture()
  if missing=='character' then f.player.Character=nil else f.player.Character=f.character(nil) end
  f.start();f.run(1)
  assert(f.ok and f.result==false and f.nativeCalls==0 and f.held==nil)
  assert(#f.root.moves==0)
 end
end)
check('late character replication is resolved by the existing production binding',function()
 local f=fixture();f.player.Character=nil
 f.start();f.run(1);assert(f.ok and f.result==false)
 f.root=f.makeRoot(70);f.player.Character=f.character(f.root)
 f.start();f.run(1)
 assert(f.ok and f.nativeCalls==1 and f.root.Position.x==70 and #f.root.moves==2)
end)
check('detached and non-part root instances are not movement targets',function()
 for _,invalid in ipairs({'detached','class'}) do
  local f=fixture()
  if invalid=='detached' then f.root.Parent=nil else f.root.invalid=true end
  f.start();f.run(1)
  assert(f.ok and f.result==false and f.nativeCalls==0 and #f.root.moves==0 and f.held==nil)
 end
end)
check('production character lookup rejects a respawn during settling',function()
 local f=fixture();f.start();f.run(.1)
 local old=f.root
 f.root=f.makeRoot(900);f.player.Character=f.character(f.root)
 f.run(1)
 assert(f.ok and f.result==false and f.nativeCalls==0 and f.held==nil)
 assert(#old.moves==1 and #f.root.moves==0 and f.root.Position.x==900)
end)
check('native interaction retains the production lease until completion then restores home',function()
 local f=fixture()
 f.onInteract=function(isCurrent,wait)
  wait(2);assert(isCurrent());return true
 end
 f.start();f.run(.3)
 assert(f.nativeCalls==1 and f.held and f.root.Position.x==13.5 and f.adapter.Busy())
 f.run(3)
 assert(f.ok and f.result and f.root.Position.x==0 and f.held==nil and not f.adapter.Busy())
end)
check('production cancellation invalidates dialogue and restores before a late completion',function()
 local f=fixture()
 f.onInteract=function(isCurrent,wait) wait(2);return isCurrent() end
 f.start();f.run(.3);f.adapter.Cancel()
 assert(f.cancelCalls==1 and f.root.Position.x==0 and f.held==nil and not f.isCurrent())
 f.run(3)
 assert(f.ok and not f.result and #f.root.moves==2)
end)
check('late dialogue response never moves a replacement character',function()
 local f=fixture()
 f.onInteract=function(isCurrent,wait) wait(2);return isCurrent() end
 f.start();f.run(.3)
 local old=f.root
 f.root=f.makeRoot(900);f.player.Character=f.character(f.root)
 f.run(3)
 assert(f.ok and not f.result and f.root.Position.x==900 and #f.root.moves==0)
 assert(#old.moves==1 and f.held==nil)
end)
check('actual movement bindings defer for Mime and competing work',function()
 local f=fixture();f.mimeBusy=true
 assert(not f.adapter.CanTravel());f.start();f.run(1)
 assert(f.nativeCalls==0 and #f.root.moves==0)
 f.mimeBusy=false;f.idle=false
 assert(not f.adapter.CanTravel());f.start();f.run(1)
 assert(f.nativeCalls==0 and #f.root.moves==0)
 f.idle=true;f.start();f.run(1);assert(f.ok and f.nativeCalls==1)
end)
check('production visit prepares a mount before its first movement',function()
 local f=fixture()
 f.onPrepare=function(isCurrent,wait)
  assert(#f.root.moves==0 and isCurrent());wait(1)
  assert(#f.root.moves==0 and isCurrent());return true
 end
 f.start();f.run(.5)
 assert(f.held and f.nativeCalls==0 and #f.root.moves==0 and f.prepareCalls==1)
 f.run(2)
 assert(f.ok and f.result and f.nativeCalls==1 and #f.root.moves==2 and f.allowSeated==true)
end)
check('production cancellation during mount preparation never teleports',function()
 local f=fixture()
 f.onPrepare=function(isCurrent,wait) wait(1);return isCurrent() end
 f.start();f.run(.2);f.adapter.Cancel();f.run(2)
 assert(f.nativeCalls==0 and #f.root.moves==0 and f.held==nil and not f.adapter.Busy())
end)
check('production interaction watchdog allows delayed twenty-second quest choices',function()
 local f=fixture()
 f.onInteract=function(isCurrent,wait)
  wait(20);assert(isCurrent(),'watchdog returned before delayed choice');return true
 end
 f.start();f.run(13)
 assert(f.held and f.nativeCalls==1 and #f.root.moves==1 and f.adapter.Busy())
 f.run(10)
 assert(f.ok and f.result and #f.root.moves==2 and f.root.Position.x==0 and f.held==nil)
end)
check('production native interaction remains at the NPC beyond the old watchdog',function()
 local f=fixture()
 f.onInteract=function(isCurrent,wait)
  wait(45);assert(isCurrent(),'watchdog returned before long native completion');return true
 end
 f.start();f.run(40)
 assert(f.held and f.nativeCalls==1 and #f.root.moves==1 and f.adapter.Busy())
 f.run(10)
 assert(f.ok and #f.root.moves==2 and f.root.Position.x==0 and not f.held and not f.adapter.Busy())
end)
check('returning from native Talk is not acceptance confirmation',function()
 local f=fixture();f.autoConfirm=false
 f.start();f.run(40)
 assert(f.nativeCalls==1 and #f.root.moves==1 and f.held and f.adapter.Busy(),'Talk result returned before confirmed quest action')
 f.confirm();f.run(1)
 assert(f.ok and #f.root.moves==2 and f.root.Position.x==0 and not f.held and not f.adapter.Busy())
end)
check('production popup wait retains the visit through delayed native close',function()
 local f=fixture()
 f.onPopupWait=function(isCurrent,wait)
  wait(18);assert(isCurrent(),'reward gate watchdog returned early');return true
 end
 f.start();f.run(14)
 assert(f.nativeCalls==0 and #f.root.moves==1 and f.held and f.adapter.Busy())
 f.run(10)
 assert(f.ok and f.nativeCalls==1 and #f.root.moves==2 and not f.held and not f.adapter.Busy())
end)
check('cancellation releases an indefinitely unconfirmed native result exactly once',function()
 local f=fixture();f.autoConfirm=false
 f.start();f.run(40)
 assert(f.nativeCalls==1 and #f.root.moves==1 and f.held)
 f.adapter.Cancel();f.run(2)
 assert(f.nativeCalls==1 and #f.root.moves==2 and f.root.Position.x==0 and not f.held and not f.adapter.Busy())
end)
print('PASS production NPC quest wiring cases: '..cases)
'''
with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'npc_quest_wiring.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)
