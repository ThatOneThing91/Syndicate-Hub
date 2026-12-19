"""Exercise real NPC discovery and physical visit adapters with deterministic Roblox mocks.

Run: python tests/test_npc_quest_adapters.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/candidate.lua (or the isolated adapters).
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
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i, b in enumerate(raw)).decode()


def extract(start, ending):
    offset = source.index(start)
    return source[offset:source.index(ending, offset) + len(ending)]


directory = extract('local function createNpcQuestDirectory(areas,onMark)',
                    ' return {Find=find,Seed=seed,Destroy=destroy}\nend')
adapter = extract('local function createNpcQuestVisitAdapter(deps)',
                  ' return {CanTravel=canTravel,Prompt=prompt,Cancel=cancel,Busy=function() return busy end}\nend')

harness = r'''
local cases=0
local function check(name,fn)
 fn();cases+=1;print('PASS '..name)
end
local function signal()
 local listeners={}
 local self={}
 function self:Connect(fn)
  local connection={Connected=true,fn=fn}
  function connection:Disconnect() self.Connected=false end
  table.insert(listeners,connection)
  return connection
 end
 function self:Fire(...)
  local snapshot=table.clone(listeners)
  for _,connection in ipairs(snapshot) do if connection.Connected then connection.fn(...) end end
 end
 function self:Count()
  local count=0
  for _,connection in ipairs(listeners) do if connection.Connected then count+=1 end end
  return count
 end
 return self
end
local function node(class,name,parent,props)
 local self={children={},signals={},class=class}
 local state=props or {}
 state.Name=name;state.Parent=parent
 if state.Visible==nil then state.Visible=true end
 if state.Enabled==nil then state.Enabled=true end
 if state.Text==nil then state.Text='' end
 self.DescendantAdded=signal();self.DescendantRemoving=signal()
 setmetatable(self,{
  __index=function(_,key) return state[key] end,
  __newindex=function(_,key,value)
   state[key]=value
   if self.signals[key] then self.signals[key]:Fire() end
  end,
 })
 function self:IsA(kind)
  return kind==class or kind=='GuiObject' and (class=='Frame' or class=='TextLabel' or class=='ImageLabel')
   or kind=='BasePart' and class=='Part'
 end
 function self:IsDescendantOf(ancestor)
  local current=self.Parent
  while current do if current==ancestor then return true end;current=current.Parent end
  return false
 end
 function self:GetDescendants()
  local result={}
  local function walk(root)
   for _,child in ipairs(root.children) do table.insert(result,child);walk(child) end
  end
  walk(self);return result
 end
 function self:GetPropertyChangedSignal(property)
  if not self.signals[property] then self.signals[property]=signal() end
  return self.signals[property]
 end
 function self:Remove()
  local removed={self}
  for _,child in ipairs(self:GetDescendants()) do table.insert(removed,child) end
  local ancestor=self.Parent
  while ancestor do
   for _,child in ipairs(removed) do ancestor.DescendantRemoving:Fire(child) end
   ancestor=ancestor.Parent
  end
  if self.Parent then table.remove(self.Parent.children,table.find(self.Parent.children,self)) end
  self.Parent=nil
 end
 if parent then
  table.insert(parent.children,self)
  local ancestor=parent
  while ancestor do ancestor.DescendantAdded:Fire(self);ancestor=ancestor.Parent end
 end
 return self
end
''' + directory + r'''
local function directoryFixture(build)
 local areas=node('Folder','Areas')
 local beach=node('Folder','Lucky Beach',areas)
 local folder=node('Folder','NPC',beach)
 local npc=node('Model','Beach Captain',folder)
 local bill=node('BillboardGui','Quest',npc)
 local frame=node('Frame','Frame',bill)
 if build then build(npc,bill,frame) end
 local marks={}
 local dir=createNpcQuestDirectory(areas,function(name,value) table.insert(marks,{name,value}) end)
 return {areas=areas,folder=folder,npc=npc,bill=bill,frame=frame,marks=marks,dir=dir}
end
check('directory seeds loaded visible exclamation and finds NPC case-insensitively',function()
 local f=directoryFixture(function(_,_,frame) node('TextLabel','Status',frame,{Text=' <b>!</b> '}) end)
 assert(#f.marks==1 and f.marks[1][1]=='Beach Captain' and f.marks[1][2]==true)
 assert(f.dir.Find('beach captain')==f.npc)
end)
check('directory excludes ordinary Talk prompts and other visible labels',function()
 local f=directoryFixture(function(npc,_,frame)
  node('ProximityPrompt','NPCQuestPrompt',npc,{ActionText='Talk'})
  node('TextLabel','QuestTitle',frame,{Text='Active quest'})
 end)
 assert(#f.marks==0 and f.dir.Find('Beach Captain')==f.npc)
end)
check('hidden ancestor prevents initial marker and visibility only sends true',function()
 local label
 local f=directoryFixture(function(_,bill,frame)
  bill.Enabled=false;label=node('ImageLabel','ExclamationMark',frame)
 end)
 assert(#f.marks==0)
 f.bill.Enabled=true;assert(#f.marks==1)
 f.bill.Enabled=false;f.frame.Visible=false;label.Visible=false
 assert(#f.marks==1,'world marker hiding must not confirm acceptance')
 f.bill.Enabled=true;f.frame.Visible=true;assert(#f.marks==1)
 label.Visible=true;assert(#f.marks==2)
end)
check('ordinary replicated descendants do not resend an unchanged marker',function()
 local f=directoryFixture(function(_,_,frame) node('ImageLabel','ExclamationMark',frame) end)
 for i=1,20 do node('Part','Unrelated'..i,f.npc) end
 assert(#f.marks==1)
 f.dir.Seed();assert(#f.marks==2)
end)
check('directory discovers future NPCs and late markers',function()
 local f=directoryFixture()
 local npc=node('Model','Old Miner',f.folder)
 local billboard=node('BillboardGui','ExclamationMark',npc,{Enabled=false})
 assert(f.dir.Find('old miner')==npc and #f.marks==0)
 billboard.Enabled=true
 assert(#f.marks==1 and f.marks[1][1]=='Old Miner')
end)
check('initial blank text becomes a marker without recursive or duplicate listeners',function()
 local label
 local f=directoryFixture(function(_,_,frame) label=node('TextLabel','Status',frame) end)
 local textSignal=label:GetPropertyChangedSignal('Text')
 assert(#f.marks==0 and textSignal:Count()==1)
 label.Text='!';assert(#f.marks==1)
 local listenerCount=textSignal:Count()
 for _=1,20 do
  label.Text='';label.Text='!'
 end
 assert(#f.marks==21 and textSignal:Count()==listenerCount,'dynamic recognition leaked or duplicated listeners')
 label:Remove()
 assert(textSignal:Count()==0)
 label.Text='';label.Text='!';assert(#f.marks==21)
 f.dir.Destroy()
end)
check('blank-label discovery watcher is cleaned before marker recognition',function()
 local label
 local f=directoryFixture(function(_,_,frame) label=node('TextLabel','Status',frame) end)
 f.dir.Destroy()
 assert(label:GetPropertyChangedSignal('Text'):Count()==0)
 label.Text='!';assert(#f.marks==0)
end)
check('directory rejects ambiguous same-name NPCs until removed',function()
 local f=directoryFixture()
 local duplicate=node('Model','Beach Captain',f.folder)
 assert(f.dir.Find('Beach Captain')==nil)
 duplicate:Remove()
 assert(f.dir.Find('Beach Captain')==f.npc)
end)
check('marker removal disconnects property watchers and NPC removal invalidates lookup',function()
 local label
 local f=directoryFixture(function(_,_,frame) label=node('ImageLabel','ExclamationMark',frame) end)
 assert(label:GetPropertyChangedSignal('Visible'):Count()==1)
 label:Remove()
 assert(label:GetPropertyChangedSignal('Visible'):Count()==0)
 label.Visible=false;label.Visible=true;assert(#f.marks==1)
 f.npc:Remove();assert(f.dir.Find('Beach Captain')==nil)
 f.dir.Seed();assert(#f.marks==1)
end)
check('directory Destroy disconnects added and property listeners',function()
 local label
 local f=directoryFixture(function(_,_,frame) label=node('ImageLabel','ExclamationMark',frame) end)
 f.dir.Destroy()
 assert(f.areas.DescendantAdded:Count()==0 and f.areas.DescendantRemoving:Count()==0)
 assert(label:GetPropertyChangedSignal('Visible'):Count()==0)
 label.Visible=false;label.Visible=true
 local npc=node('Model','New NPC',f.folder);node('BillboardGui','ExclamationMark',npc)
 assert(#f.marks==1 and f.dir.Find('Beach Captain')==nil)
end)
check('missing Areas yields an inert directory',function()
 local count=0
 local dir=createNpcQuestDirectory(nil,function() count+=1 end)
 assert(dir.Find('Mime')==nil);dir.Seed();dir.Destroy();assert(count==0)
end)

local vectorMeta={}
local function vec(x) return setmetatable({x=x,Magnitude=math.abs(x)},vectorMeta) end
vectorMeta.__add=function(a,b) return vec(a.x+b.x) end
vectorMeta.__sub=function(a,b) return vec(a.x-b.x) end
vectorMeta.__mul=function(a,b) return vec(a.x*b) end
local function cf(x) return {Position=vec(x),LookVector=vec(1)} end
local Vector3={zero=vec(0)}
local CFrame={lookAt=function(position) return cf(position.x) end}
''' + adapter + r'''
local function visitFixture()
 local clock,sequence=0,0
 local queue={}
 local f={live=true,idle=true,calls=0,reports={},invokeWait=0,held=nil,reserved=nil,acquires=0,releases=0}
 local function schedule(at,thread)
  sequence+=1;table.insert(queue,{at=at,sequence=sequence,thread=thread})
 end
 local function spawn(fn) schedule(clock,coroutine.create(fn)) end
 local function delay(seconds,fn) schedule(clock+seconds,coroutine.create(fn)) end
 local function wait(seconds) return coroutine.yield(seconds) end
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
   steps+=1;assert(steps<10000,'scheduler failed to yield')
  end
  clock=untilTime
 end
 local function makeRoot(x)
  return setmetatable({frame=cf(x),Parent=true,moves={}}, {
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
 f.makeRoot=makeRoot;f.root=makeRoot(0);f.character={}
 f.target={Position=vec(10),CFrame=cf(10),Parent=true}
 f.npc={Parent=true,IsA=function(_,kind) return kind=='Model' end,
  FindFirstChild=function(_,name) if name=='HumanoidRootPart' then return f.target end end}
 f.remote={IsA=function(_,kind) return kind=='RemoteFunction' end}
 function f.remote:InvokeServer(actual)
  assert(actual==f.npc);assert(f.held,'request sent without movement lease')
  f.calls+=1
  if f.invokeWait>0 then wait(f.invokeWait) end
  if f.throw then error('fixture remote failed') end
  return f.response
 end
 f.adapter=createNpcQuestVisitAdapter({
  alive=function() return f.live end,
  otherIdle=function() return f.idle end,
  root=function() return f.root end,
  character=function() return f.character end,
  find=function(name) assert(name=='Beach Captain');return f.npc end,
  remote=function() return f.remote end,
  wait=wait,delay=delay,
  report=function(text) table.insert(f.reports,text) end,
  acquire=function(owner)
   f.acquires+=1
   if f.blocked then f.reserved=owner;return false end
   assert(f.held==nil or f.held==owner);f.held=owner;f.reserved=nil;return true
  end,
  release=function(owner)
   f.releases+=1
   if f.held==owner then f.held=nil end
   if f.reserved==owner then f.reserved=nil end
  end,
 })
 f.start=function(shouldSend)
  spawn(function() f.ok,f.result=pcall(f.adapter.Prompt,'Beach Captain',shouldSend or function() return true end) end)
 end
 return f
end
check('normal NPC visit acquires lease, invokes actual NPC and restores home',function()
 local f=visitFixture();f.response={ok=true}
 assert(f.adapter.CanTravel() and f.held)
 f.start();f.run(1)
 assert(f.ok and f.result.ok and f.calls==1 and f.root.Position.x==0)
 assert(#f.root.moves==2 and f.root.moves[1]==13.5 and f.held==nil and not f.adapter.Busy())
end)
check('nearby NPC visit does not unnecessarily move the player',function()
 local f=visitFixture();f.root=f.makeRoot(8)
 f.start();f.run(1)
 assert(f.ok and f.calls==1 and #f.root.moves==0 and f.root.Position.x==8 and f.held==nil)
end)
check('blocked movement reservation clears on cancellation or another active task',function()
 local f=visitFixture();f.blocked=true
 assert(not f.adapter.CanTravel() and f.reserved)
 f.adapter.Cancel();assert(f.reserved==nil)
 assert(not f.adapter.CanTravel() and f.reserved)
 f.idle=false;assert(not f.adapter.CanTravel() and f.reserved==nil)
 f.start();f.run(1);assert(f.calls==0 and #f.root.moves==0)
end)
check('missing NPC and invalid remote release movement lease without a request',function()
 for _,kind in ipairs({'npc','remote'}) do
  local f=visitFixture();f[kind]=nil
  assert(f.adapter.CanTravel())
  f.start();f.run(1)
  assert(not f.ok and f.calls==0 and f.held==nil and not f.adapter.Busy())
 end
end)
check('OFF during settling prevents request and restores position',function()
 local f=visitFixture();local enabled=true
 f.start(function() return enabled end);f.run(.1);enabled=false;f.adapter.Cancel();f.run(1)
 assert(f.ok and f.result==false and f.calls==0 and f.root.Position.x==0 and f.held==nil)
end)
check('other work starting during settling prevents the request',function()
 local f=visitFixture()
 f.start();f.run(.1);f.idle=false;f.run(1)
 assert(f.ok and f.result==false and f.calls==0 and f.root.Position.x==0 and f.held==nil)
end)
check('character, NPC or streamed target removal during settling prevents request',function()
 for _,kind in ipairs({'character','npc','target'}) do
  local f=visitFixture()
  f.start();f.run(.1)
  if kind=='character' then f.root.Parent=nil elseif kind=='npc' then f.npc.Parent=nil else f.target.Parent=nil end
  f.run(1)
  assert(f.ok and f.result==false and f.calls==0 and f.held==nil)
 end
end)
check('remote exception restores home and releases physical lock',function()
 local f=visitFixture();f.throw=true
 f.start();f.run(1)
 assert(not f.ok and f.calls==1 and f.root.Position.x==0 and f.held==nil and not f.adapter.Busy())
 f.throw=false;f.start();f.run(1);assert(f.ok and f.calls==2)
end)
check('OFF and ON during a pending RPC cannot overlap visits',function()
 local f=visitFixture();f.invokeWait=5
 f.start();f.run(.3);assert(f.calls==1 and f.adapter.Busy())
 f.adapter.Cancel();assert(f.root.Position.x==0 and f.held==nil)
 assert(not f.adapter.CanTravel())
 assert(f.adapter.Prompt('Beach Captain',function() return true end)==false)
 f.run(6)
 assert(f.ok and f.calls==1 and #f.root.moves==2 and not f.adapter.Busy())
end)
check('stalled RPC timeout returns home but preserves physical request lock',function()
 local f=visitFixture();f.invokeWait=20
 f.start();f.run(13)
 assert(f.calls==1 and f.root.Position.x==0 and f.held==nil and f.adapter.Busy())
 assert(#f.reports==1 and not f.adapter.CanTravel())
 assert(f.adapter.Prompt('Beach Captain',function() return true end)==false)
 f.run(10)
 assert(f.ok and f.calls==1 and #f.root.moves==2 and not f.adapter.Busy())
end)
check('late response does not restore the old position over a respawn',function()
 local f=visitFixture();f.invokeWait=5
 f.start();f.run(.3)
 local old=f.root;f.root=f.makeRoot(900);f.character={}
 f.adapter.Cancel();f.run(6)
 assert(f.root.Position.x==900 and #f.root.moves==0 and #old.moves==1 and f.held==nil)
end)
check('hub closure prevents a settled request and safely cancels reservation',function()
 local f=visitFixture()
 assert(f.adapter.CanTravel())
 f.start();f.run(.1);f.live=false;f.adapter.Cancel();f.run(1)
 assert(f.ok and f.result==false and f.calls==0 and f.root.Position.x==0 and f.held==nil)
end)
print('PASS NPC quest adapter cases: '..cases)
'''

with tempfile.TemporaryDirectory() as temporary:
    script = Path(temporary) / 'npc_quest_adapters.luau'
    script.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(script)], check=True)
    subprocess.run([sys.argv[1], str(script)], check=True)
