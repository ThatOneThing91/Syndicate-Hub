"""Exercise the complete fishing backend with yielding inventory/bait RPCs.

python tests/test_fishing_lifecycle.py LUAU [PROTECTED_BUILD]
python tests/test_fishing_lifecycle.py LUAU --decoded SOURCE
The fixture models client events, not Roblox server physics.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau = sys.argv[1]
if len(sys.argv) > 2 and sys.argv[2] == '--decoded':
    source = Path(sys.argv[3]).read_text()
else:
    build = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / 'StorageHunters'
    wrapper = build.read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte-key[index % len(key)]-(index+1) % 251) % 256 for index,byte in enumerate(raw)).decode()
begin = source.index('local FishEvents = ')
tail = source.index('    ThisHubInstance.StopFishing = function()', begin)
end = source.index('\nend', tail)
automation = source[begin:end]
offer_begin = source.index('local function clickNative(button,attempt)')
offer_click = source[offer_begin:source.index('local lastGuiSeen=0', offer_begin)]

harness = r'''
local function signal()
 local listeners={}
 return {Connect=function(_,callback)
  local connection={Connected=true}
  function connection:Disconnect() self.Connected=false end
  table.insert(listeners,{connection=connection,callback=callback});return connection
 end,Fire=function(_,...)
  for _,entry in ipairs(table.clone(listeners)) do
   if entry.connection.Connected then entry.callback(...) end
  end
 end}
end
local vectorMeta={}
local function vector(x,y,z) return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},vectorMeta) end
function vectorMeta.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vectorMeta.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vectorMeta.__mul(a,b) return vector(a.X*b,a.Y*b,a.Z*b) end
function vectorMeta.__index(a,key)
 if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end
end
local Vector3={new=vector,zero=vector()}
local Vector2={new=vector}
local function cf(x,y,z)
 return {Position=type(x)=='table' and x or vector(x,y,z),LookVector=vector(0,0,-1),RightVector=vector(1,0,0)}
end
local CFrame={new=cf}
local RaycastParams={new=function() return {} end}
local Enum={Material={Water='Water'},RaycastFilterType={Exclude='Exclude'}}
local function snapshot(selected,worm,minnow,shrimp,squid)
 return {Selected=selected,Stock={Worm=worm or 0,Minnow=minnow or 0,Shrimp=shrimp or 0,Squid=squid or 0},
  Locked={},Shop={Worm={Left=999},Minnow={Left=999},Shrimp={Left=999},Squid={Left=999}}}
end
local function make()
 local now=100
 local jobs={}
 local task={}
 local os={clock=function() return now end}
 function task.spawn(fn,...)
  local args={...};table.insert(jobs,{thread=coroutine.create(function() fn(table.unpack(args)) end),wake=now})
 end
 task.defer=task.spawn
 function task.delay(seconds,fn,...) local args={...};table.insert(jobs,{thread=coroutine.create(function() fn(table.unpack(args)) end),wake=now+seconds}) end
 function task.wait(seconds) return coroutine.yield(seconds or .016) end
 local function pump(seconds)
  now+=seconds or .02
  local ready=jobs;jobs={}
  for _,job in ipairs(ready) do
   if job.wake<=now then
    local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
    if coroutine.status(job.thread)~='dead' then job.wake=now+(delay or .016);table.insert(jobs,job) end
   else table.insert(jobs,job) end
  end
 end
 local function runFor(seconds)
  local deadline=now+seconds
  while now<deadline do pump(math.min(.02,deadline-now)) end
 end
 local function untilDone(predicate,seconds)
  local deadline=now+(seconds or 5)
  while now<deadline do if predicate() then return end;pump() end
  assert(predicate(),'Fishing lifecycle fixture timed out')
 end
 local methods={}
 local function node(name,class,parent,attributes)
  local n=setmetatable({Name=name,ClassName=class,Parent=parent,children={},attributes=attributes or {},Visible=true,Enabled=true,
   AbsoluteSize=vector(100,20),AbsolutePosition=vector(),CFrame=cf()}, {__index=methods})
  if parent then table.insert(parent.children,n) end
  return n
 end
 function methods:IsA(class)
  return self.ClassName==class or class=='BasePart' and self.ClassName=='Part'
   or class=='GuiObject' and (self.ClassName=='Frame' or self.ClassName=='ImageLabel')
 end
 function methods:GetAttribute(name) return self.attributes[name] end
 function methods:SetAttribute(name,value) self.attributes[name]=value end
 function methods:GetChildren()
  local children={};for _,child in ipairs(self.children) do if child.Parent==self then table.insert(children,child) end end;return children
 end
 function methods:GetDescendants()
  local list={};for _,child in ipairs(self:GetChildren()) do table.insert(list,child);for _,descendant in ipairs(child:GetDescendants()) do table.insert(list,descendant) end end;return list
 end
 function methods:FindFirstChild(name,recursive)
  for _,child in ipairs(self:GetChildren()) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self:GetChildren()) do local found=child:FindFirstChild(name,true);if found then return found end end end
 end
 function methods:FindFirstChildOfClass(class)
  for _,child in ipairs(self:GetChildren()) do if child:IsA(class) then return child end end
 end
 function methods:WaitForChild(name) return assert(self:FindFirstChild(name),'Missing fixture child '..name) end
 local LocalPlayer=node('Logan','Player')
 LocalPlayer.CharacterAdded=signal()
 local character=node('Character','Model')
 local root=node('HumanoidRootPart','Part',character)
 root.Position=vector();LocalPlayer.Character=character
 local rod=node('Fishing Rod','Tool',character,{ItemId=1,Guid='rod-guid',Condition=100,Category='FishingRod'})
 local playerGui=node('PlayerGui','PlayerGui',LocalPlayer)
 local reelGui=node('FishingReelGui','ScreenGui',playerGui)
 local reel=node('ReelMinigame','Frame',reelGui);reel.Visible=false
 local bar=node('CatchBar','Frame',reel);bar.AbsoluteSize=vector(1000,20)
 local fish=node('Fish','ImageLabel',bar);fish.AbsoluteSize=vector(20,20);fish.AbsolutePosition=vector(790,0)
 local zone=node('Zone','Frame',bar);zone.AbsoluteSize=vector(160,20);zone.AbsolutePosition=vector(120,0)
 local water=node('Water','Part')
 local workspace={CurrentCamera={ViewportSize=vector(1920,1080),CFrame=cf()},Raycast=function() return {Instance=water,Material=Enum.Material.Water,Position=vector(0,0,-45)} end}
 local calls={cast={},cancel={},select={},inventory=0,equip={},input={},state=0,baitInFlight=0,baitPeak=0,
  selectInFlight=0,stateInFlight=0,selectPeak=0,statePeak=0,offerDirect=0}
 local inventoryHold,selectHold,stateHold=false,false,false
 local castHook,inventoryHook
 local baitState=snapshot('Worm',1,8,3,3)
 local selectReply=true
 local autoConfirm=true
 local ReplicatedStorage=node('ReplicatedStorage','ReplicatedStorage')
 local events=node('Events','Folder',ReplicatedStorage)
 local misc=node('Misc','Folder',events)
 local inventory=node('Inventory','Folder',events)
 local bait=node('FishingBait','Folder',events)
 local function event(parent,name)
  local remote=node(name,'RemoteEvent',parent);remote.OnClientEvent=signal();return remote
 end
 local cast=event(misc,'FishingCast')
 function cast:FireServer(...) table.insert(calls.cast,{at=now});if castHook then castHook(...) end end
 local cancel=event(misc,'FishingCancel')
 function cancel:FireServer() table.insert(calls.cancel,{at=now}) end
 local stateEvent=event(misc,'FishingState')
 local getInventory=node('GetPlayerInventory','RemoteFunction',inventory)
 function getInventory:InvokeServer()
  calls.inventory+=1
  if inventoryHook then inventoryHook() end
  while inventoryHold do task.wait(.02) end
  return {Inventory={['rod-guid']={Guid='rod-guid',ItemId=1,Name='Fishing Rod',Category='FishingRod',Condition=100}}}
 end
 local equip=event(inventory,'EquipItem')
 function equip:FireServer(guid) table.insert(calls.equip,guid) end
 local changed=event(bait,'Changed')
 local function baitEnter(mode)
  calls.baitInFlight+=1;calls.baitPeak=math.max(calls.baitPeak,calls.baitInFlight)
  local field=mode..'InFlight';calls[field]+=1
  calls[mode..'Peak']=math.max(calls[mode..'Peak'],calls[field])
  assert(calls[field]==1,'Overlapping physical bait '..mode..' RPCs')
 end
 local select=node('Select','RemoteFunction',bait)
 function select:InvokeServer(name)
  baitEnter('select');table.insert(calls.select,{name=name,at=now})
  while selectHold do task.wait(.02) end
  if autoConfirm and selectReply~=false then
   baitState=table.clone(baitState);baitState.Selected=name;changed.OnClientEvent:Fire(baitState)
  end
  calls.baitInFlight-=1;calls.selectInFlight-=1
  return selectReply
 end
 local getState=node('GetState','RemoteFunction',bait)
 function getState:InvokeServer()
  baitEnter('state');calls.state+=1;local result=baitState
  while stateHold do task.wait(.02) end
  calls.baitInFlight-=1;calls.stateInFlight-=1;return result
 end
 local physicalHeld=false
 local function mouse(down,external)
  physicalHeld=down
  table.insert(calls.input,{down=down,at=now,reel=reel.Visible,external=external})
 end
 local offerButton={Parent=playerGui,AbsolutePosition=vector(100,100),AbsoluteSize=vector(100,40),
  MouseButton1Click={},Activated={}}
 local function firesignal() calls.offerDirect+=1 end
 local game={GetService=function(_,name)
  if name=='VirtualInputManager' then return {SendMouseButtonEvent=function(_,x,y,button,down) mouse(down) end} end
  if name=='VirtualUser' then return {Button1Down=function() mouse(true) end,Button1Up=function() mouse(false) end} end
  error('Unexpected fixture service '..name)
 end}
 local warnings={}
 local function warn(...) table.insert(warnings,{...}) end
 local HubDestroyed=false
 local State={AutoFishing=false}
 local RunIds={Fishing=0}
 local ThisHubInstance={}
 local MainPage={}
 local toggleCallback
 local function CreateToggle(_,name,key,callback)
  assert(name=='Auto Fishing' and key=='AutoFishing');toggleCallback=callback
 end
 local function TrackConnection(connection) return connection end
'''+automation+'\n'+offer_click+r'''
 local function setEnabled(value)
  if State.AutoFishing==value then return end
  State.AutoFishing=value;toggleCallback(value)
 end
 return {
  enable=setEnabled,pump=pump,runFor=runFor,untilDone=untilDone,calls=calls,warnings=warnings,now=function() return now end,
  event=function(name,data) stateEvent.OnClientEvent:Fire(name,data) end,
  bait=function(data) baitState=data;changed.OnClientEvent:Fire(data) end,
  reel=function(value) reel.Visible=value end,
  controls=function(value) bar.Visible=value end,
  translatePanel=function(dx,dy)
   local delta=vector(dx,dy)
   bar.AbsolutePosition+=delta;fish.AbsolutePosition+=delta;zone.AbsolutePosition+=delta
  end,
  reelEnabled=function(value) reelGui.Enabled=value end,
  positions=function(fishX,zoneX) fish.AbsolutePosition=vector(fishX*1000-10,0);zone.AbsolutePosition=vector(zoneX*1000-80,0) end,
  externalClick=function() mouse(true,true);mouse(false,true) end,
  physicalHeld=function() return physicalHeld end,
  offerClick=function(attempt) return clickNative(offerButton,attempt) end,
  inventoryHold=function(value) inventoryHold=value end,selectHold=function(value) selectHold=value end,stateHold=function(value) stateHold=value end,
  selectReply=function(value) selectReply=value end,autoConfirm=function(value) autoConfirm=value end,
  onCast=function(fn) castHook=fn end,onInventory=function(fn) inventoryHook=fn end,
  removeGetState=function() getState.Parent=nil end,
  inspect=function() return FishPhase,FishSessionLocked,FishCastId end,
  baitData=function() return FishBait.snapshot end,
  respawn=function()
   local replacement=node('Replacement','Model');LocalPlayer.Character=replacement;LocalPlayer.CharacterAdded:Fire(replacement)
  end,
  close=function() HubDestroyed=true;State.AutoFishing=false;ThisHubInstance.StopFishing() end,
 }
end
local tests,failures=0,{}
local function test(name,fn)
 local ok,err=pcall(fn)
 if ok then tests+=1;print('PASS '..name)
 else failures[#failures+1]=name..': '..tostring(err);print('FAIL '..name..': '..tostring(err)) end
end
local function beginReel(e)
 e.bait(snapshot('Worm',1,8,3,3));e.enable(true)
 e.untilDone(function() return #e.calls.cast==1 end)
 e.event('cast',{castId='cast-A'});e.reel(true);e.event('reel',{castId='cast-A'});e.runFor(.1)
end
local function assertNoInterruption(e,casts)
 assert(#e.calls.cast==casts,'unexpected cast interrupted the current fish')
 assert(#e.calls.cancel==0,'unexpected cancel interrupted the current fish')
 assert(#e.calls.equip==0,'rod was re-equipped during the current fish')
end
local function assertTracksBothDirections(e)
 for _,target in ipairs({{fish=.1,zone=.8,down=false},{fish=.8,zone=.2,down=true}}) do
  local before=#e.calls.input
  e.positions(target.fish,target.zone);e.runFor(.12)
  assert(#e.calls.input>before,'live reel stopped responding to the moving gold target')
  assert(e.calls.input[#e.calls.input].down==target.down,'live reel moved away from the gold target')
 end
end

local function assertTracksMovingTargets(e)
 for _,down in ipairs({false,true}) do
  for frame=1,6 do
   if down then e.positions(.8+frame*.001,.2+frame*.002)
   else e.positions(.1-frame*.001,.8-frame*.002) end
   e.runFor(.02)
  end
  assert(e.physicalHeld()==down,'moving gold target was not followed within 120 ms')
 end
end

test('bait depletion switches immediately during a live reel without casting or cancelling',function()
 local e=make();beginReel(e)
 local depleted=e.now();e.bait(snapshot('Worm',0,8,3,3))
 e.runFor(.2)
 assert(#e.calls.select==1 and e.calls.select[1].name=='Minnow','depleted bait waited for the next cast')
 assert(e.calls.select[1].at-depleted<=.15,'bait switch was delayed during reel')
 assertNoInterruption(e,1)
 e.runFor(1);assert(#e.calls.select==1,'confirmed bait selection repeated')
end)
test('depleted bait switches while waiting for a bite and while the catch finishes',function()
 for _,phase in ipairs({'waiting','finishing'}) do
  local e=make();e.bait(snapshot('Worm',1,8));e.enable(true);e.untilDone(function() return #e.calls.cast==1 end)
  e.event('cast',{castId='cast-A'})
  if phase=='finishing' then e.reel(true);e.event('reel',{castId='cast-A'});e.event('done',{castId='cast-A'}) end
  e.bait(snapshot('Worm',0,8));e.runFor(.2)
  assert(#e.calls.select==1 and e.calls.select[1].name=='Minnow',phase..' blocked bait maintenance')
  assertNoInterruption(e,1)
 end
end)
test('Changed starts bait switching even while rod inventory RPC is blocked',function()
 local e=make();e.inventoryHold(true);e.bait(snapshot('Worm',1,8));e.enable(true)
 e.untilDone(function() return e.calls.inventory==1 end)
 e.event('cast',{castId='cast-A'});e.reel(true);e.event('reel',{castId='cast-A'})
 e.bait(snapshot('Worm',0,8));e.runFor(.2)
 assert(#e.calls.select==1 and e.calls.select[1].name=='Minnow','blocked rod read starved bait Changed')
 e.inventoryHold(false);e.runFor(.3);assertNoInterruption(e,0)
end)
test('Changed can replace bait during a blocked old GetState without accepting its stale reply',function()
 local e=make();e.stateHold(true);e.enable(true)
 e.untilDone(function() return e.calls.stateInFlight==1 end)
 e.event('cast',{castId='manual-session'});e.reel(true);e.event('reel',{castId='manual-session'})
 e.bait(snapshot('Worm',0,0,0,3));e.runFor(.2)
 assert(#e.calls.select==1 and e.calls.select[1].name=='Squid','slow GetState blocked urgent replacement')
 assert(e.calls.stateInFlight==1 and e.calls.baitPeak==2 and e.calls.selectPeak==1,'read and Select concurrency was not bounded')
 assert(e.baitData().selected=='Squid');assertNoInterruption(e,0)
 e.stateHold(false);e.runFor(.4)
 assert(e.baitData().selected=='Squid' and e.baitData().stock.Worm==0,'late old state overwrote the replacement')
 assert(#e.calls.select==1 and e.calls.selectPeak==1 and e.calls.statePeak==1);assertNoInterruption(e,0)
end)
test('live reel tracks the gold target before a blocked inventory read returns',function()
 for _,withEvent in ipairs({true,false}) do
  local e=make();e.inventoryHold(true);e.bait(snapshot('Worm',1,8));e.enable(true)
  e.untilDone(function() return e.calls.inventory==1 end)
  e.reel(true)
  if withEvent then e.event('reel',{castId='manual-session'}) end
  e.runFor(.12)
  assert(#e.calls.input>0 and e.calls.input[#e.calls.input].down,'blocked inventory read prevented reel tracking')
  assertTracksBothDirections(e)
  assertNoInterruption(e,0)
  e.inventoryHold(false);e.runFor(.3);assertNoInterruption(e,0)
 end
end)
test('server reel or cast arriving during inventory read prevents the queued cast',function()
 for _,state in ipairs({'cast','reel'}) do
  local e=make();e.inventoryHold(true);e.bait(snapshot('Worm',1,8));e.enable(true)
  e.untilDone(function() return e.calls.inventory==1 end)
  e.event(state,{castId='manual-session'})
  if state=='reel' then e.reel(true) end
  e.inventoryHold(false);e.runFor(.3)
  assertNoInterruption(e,0)
 end
end)
test('a done event during inventory read cannot be overwritten by the queued cast',function()
 local e=make();e.inventoryHold(true);e.bait(snapshot('Worm',1,8));e.enable(true)
 e.untilDone(function() return e.calls.inventory==1 end)
 e.event('cast',{castId='manual-session'});e.event('reel',{castId='manual-session'})
 e.event('done',{castId='manual-session'});e.inventoryHold(false);e.runFor(.3)
 assertNoInterruption(e,0)
end)
test('GUI appearance during a yielding rod read blocks casting before any state packet',function()
 local e=make();e.inventoryHold(true);e.bait(snapshot('Worm',1,8));e.enable(true)
 e.untilDone(function() return e.calls.inventory==1 end)
 e.reel(true);e.inventoryHold(false);e.pump();e.reel(false);e.runFor(.3)
 assertNoInterruption(e,0)
 assert(e.inspect()~='equipping','brief GUI appearance stranded the cast worker in equipping')
end)
test('an early done packet keeps following live controls until the actual catch UI closes',function()
 local e=make();beginReel(e);e.runFor(1.4)
 e.event('done',{castId='cast-A',reason='caught'})
 local doneAt=e.now()
 for _=1,46 do
  -- Relative target/zone motion continues on every 20 ms sample after done.
  assertTracksMovingTargets(e)
  e.event('done',{castId='cast-A',reason='caught'})
  assertNoInterruption(e,1)
 end
 assert(e.now()-doneAt>10,'fixture did not keep the controls active long after done')
 -- A closing catch can leave the outer frame on screen after its controls disappear.
 e.controls(false)
 local before=#e.calls.input;e.runFor(.3)
 for index=before+1,#e.calls.input do assert(not e.calls.input[index].down,'hidden controls received reel input') end
 assert(not e.physicalHeld(),'completed controls retained held input')
 e.runFor(2);assertNoInterruption(e,1)
 -- Brief GUI transitions must not let a new cast interrupt the same visible catch.
 e.controls(true);assertTracksMovingTargets(e)
 e.reel(false);e.runFor(.2);e.reel(true);e.runFor(.2);assertNoInterruption(e,1)
 assertTracksMovingTargets(e)
 e.controls(false);e.reel(false)
 e.untilDone(function() return #e.calls.cast==2 end,5)
 e.runFor(.4);assertNoInterruption(e,2)
end)
test('done with frozen result controls never presses again even while the whole panel moves',function()
 for _,translated in ipairs({false,true}) do
  local e=make();beginReel(e)
  e.event('done',{castId='cast-A',reason='caught'})
  local before=#e.calls.input
  for _=1,150 do
   if translated then e.translatePanel(1.5,.5) end
   e.runFor(.02)
  end
  for index=before+1,#e.calls.input do
   assert(not e.calls.input[index].down,'frozen result UI or closing panel animation triggered a new press')
  end
  assert(not e.physicalHeld(),'frozen result UI retained reel hold')
  assertNoInterruption(e,1)
  local blockedAt=#e.calls.input
  assert(not e.offerClick(3),'valid frozen controls failed to conservatively block shop fallback')
  assert(#e.calls.input==blockedAt,'blocked shop fallback used global mouse input')
  e.controls(false);e.reel(false)
  e.untilDone(function() return #e.calls.cast==2 end,5)
  assertNoInterruption(e,2)
 end
end)
test('off and close stop immediately even after done left the live controls active',function()
 for _,stop in ipairs({'off','close'}) do
  local e=make();beginReel(e);e.event('done',{castId='cast-A'})
  assertTracksMovingTargets(e)
  local before=#e.calls.input
  if stop=='off' then e.enable(false) else e.close() end
  assert(not e.physicalHeld(),stop..' did not release the still-visible catch immediately')
  e.runFor(1)
  for index=before+1,#e.calls.input do assert(not e.calls.input[index].down,stop..' resumed the confirmed-but-visible catch') end
  assertNoInterruption(e,1)
 end
end)
test('a disabled reel ScreenGui never receives tracking mouse input',function()
 local e=make();e.reel(true);e.reelEnabled(false);e.bait(snapshot('Worm',1,8));e.enable(true);e.runFor(.5)
 for _,input in ipairs(e.calls.input) do assert(not input.down,'hidden reel caused a global mouse press') end
 assert(#e.calls.cancel==0)
end)
test('a stale done packet cannot end the current cast and trigger a new one',function()
 local e=make();beginReel(e);e.event('done',{castId='older-cast'});e.reel(false);e.runFor(3)
 assertNoInterruption(e,1)
 e.event('done',{castId='cast-A'});e.untilDone(function() return #e.calls.cast==2 end,5)
end)
test('delayed duplicate reel packets cannot resurrect a finished cast',function()
 local e=make();beginReel(e);e.event('done',{castId='cast-A'});e.reel(false)
 e.untilDone(function() return #e.calls.cast==2 end,5)
 e.event('reel',{castId='cast-A'});e.event('done',{castId='cast-A'});e.runFor(3)
 assertNoInterruption(e,2)
 e.event('cast',{castId='cast-B'});e.event('done',{castId='cast-B'})
 e.untilDone(function() return #e.calls.cast==3 end,5)
end)
test('a mismatched cast packet cannot overwrite the identity of the current fish',function()
 local e=make();e.bait(snapshot('Worm',1,8));e.enable(true);e.untilDone(function() return #e.calls.cast==1 end)
 e.event('cast',{castId='cast-A'});e.event('cast',{castId='older-cast'});e.event('done',{castId='cast-A'})
 e.untilDone(function() return #e.calls.cast==2 end,5)
 assert(#e.calls.cancel==0)
end)
test('a reel packet supplies the current identity when its cast packet was missed',function()
 local e=make();e.bait(snapshot('Worm',1,8));e.enable(true);e.untilDone(function() return #e.calls.cast==1 end)
 e.event('reel',{castId='cast-A'});e.event('done',{castId='older-cast'});e.runFor(3)
 assertNoInterruption(e,1)
 e.event('done',{castId='cast-A'});e.untilDone(function() return #e.calls.cast==2 end,5)
end)
test('empty owned bait with stocked shop never interrupts or selects unavailable bait',function()
 local e=make();beginReel(e);e.bait(snapshot('Worm'));e.runFor(.5)
 assert(#e.calls.select==0,'shop stock was mistaken for owned bait');assertNoInterruption(e,1)
 local state=snapshot('Worm');state.Stock['Neon Worm']=2;e.bait(state);e.runFor(.2)
 assert(#e.calls.select==1 and e.calls.select[1].name=='Neon Worm');assertNoInterruption(e,1)
end)
test('off and on while Select is yielding retains one RPC and no reel interruption',function()
 local e=make();beginReel(e);e.selectHold(true);e.bait(snapshot('Worm',0,8));e.runFor(.2)
 assert(#e.calls.select==1 and e.calls.baitInFlight==1)
 e.enable(false);e.enable(true);e.runFor(.3)
 assert(#e.calls.select==1 and e.calls.selectPeak==1);assertNoInterruption(e,1)
 e.selectHold(false);e.runFor(.4)
 assert(e.calls.selectPeak==1 and #e.calls.select==1);assertNoInterruption(e,1)
end)
test('re-enable adopts a new manual fish observed after the old fish finished while off',function()
 local e=make();beginReel(e);e.enable(false)
 local before=#e.calls.input
 e.event('done',{castId='cast-A'});e.reel(false)
 e.event('cast',{castId='cast-B'});e.event('reel',{castId='cast-B'});e.reel(true);e.runFor(.1)
 for index=before+1,#e.calls.input do assert(not e.calls.input[index].down,'disabled automation controlled the manual catch') end
 e.enable(true);e.runFor(.2)
 local phase,locked,id=e.inspect()
 assert(phase=='reeling' and locked and id=='cast-B','completed old session blocked the new manual fish')
 local tracked=false
 for index=before+1,#e.calls.input do if e.calls.input[index].down then tracked=true end end
 assert(tracked,'re-enabled automation did not track the current manual fish');assertNoInterruption(e,1)
 e.event('done',{castId='cast-B'});e.reel(false)
 e.untilDone(function() return #e.calls.cast==2 end,5)
 assert(#e.calls.cancel==0)
end)
test('a yielding bait Select never pauses an active gold-target chase',function()
 local e=make();beginReel(e);e.selectHold(true)
 local before=#e.calls.input
 assert(e.calls.input[before].down,'fixture must begin chasing a target to the right')
 e.bait(snapshot('Worm',0,8));e.runFor(.2)
 assert(e.calls.selectInFlight==1,'bait selection was not pending')
 for index=before+1,#e.calls.input do
  assert(e.calls.input[index].down,'bait switching released a live chase before the target moved')
 end
 assertTracksBothDirections(e)
 assert(e.calls.selectInFlight==1,'test must exercise tracking before Select returns')
 assertNoInterruption(e,1)
 e.runFor(2);assertTracksBothDirections(e)
 assert(e.calls.selectInFlight==1 and e.calls.selectPeak==1,'hung Select spawned duplicate requests')
 e.selectHold(false);e.runFor(.2);assertNoInterruption(e,1)
end)
test('a long catch keeps tracking and repeats successful and failed catch cycles until stopped',function()
 local e=make();beginReel(e)
 local started=e.now()
 for _=1,26 do
  assertTracksBothDirections(e);e.runFor(4.76)
  assertNoInterruption(e,1)
 end
 assert(e.now()-started>120,'fixture did not exceed the old emergency catch timeout')
 assertTracksBothDirections(e)
 local currentId='cast-A'
 for index,reason in ipairs({'caught','failed','caught'}) do
  local before=#e.calls.input
  e.event('done',{castId=currentId,reason=reason});e.controls(false);e.reel(false)
  e.runFor(.2)
  for input=before+1,#e.calls.input do
   assert(not e.calls.input[input].down,'completed fish restarted input before the next cast')
  end
  e.reel(false)
  e.untilDone(function() return #e.calls.cast==index+1 end,5)
  currentId='cycle-'..index
  e.event('cast',{castId=currentId});e.controls(true);e.reel(true);e.event('reel',{castId=currentId});e.runFor(.12)
  assertTracksBothDirections(e);assertNoInterruption(e,index+1)
 end
 for _,stop in ipairs({'off','close'}) do
  assert(e.calls.input[#e.calls.input].down,'fixture must hold reel input before stopping')
  local before=#e.calls.input
  if stop=='off' then e.enable(false) else e.close() end
  e.runFor(3)
  assert(#e.calls.input==before+1 and not e.calls.input[#e.calls.input].down,stop..' did not release and stop reel input')
  assertNoInterruption(e,4)
  if stop=='off' then e.enable(true);e.runFor(.12);assertTracksBothDirections(e) end
 end
end)
test('cancelling a blocked rod read cannot cast after it returns',function()
 local e=make();e.inventoryHold(true);e.bait(snapshot('Worm',1,8));e.enable(true)
 e.untilDone(function() return e.calls.inventory==1 end)
 e.enable(false);e.inventoryHold(false);e.runFor(.5)
 assertNoInterruption(e,0)
end)
test('bait-only Select confirmation cannot unlock an active cast',function()
 local e=make();beginReel(e);e.autoConfirm(false);e.selectReply({ok=true,Selected='Minnow'})
 e.bait(snapshot('Worm',0,8));e.runFor(.5)
 assert(#e.calls.select==1);assertNoInterruption(e,1)
 e.bait(snapshot('Minnow',0,8));e.runFor(.5);assertNoInterruption(e,1)
end)
test('an external mouse click cannot leave the live reel drifting away without recovery',function()
 local e=make();e.positions(.85,.55);beginReel(e);e.runFor(.22)
 assert(e.physicalHeld(),'fixture must begin with an actual held button')
 e.externalClick();assert(not e.physicalHeld(),'external click must release the shared button')
 local before=#e.calls.input
 local z=.55
 local lostAt=e.now()
 while not e.physicalHeld() and e.now()-lostAt<.55 do
  z-=.30*.02;e.positions(.85,z);e.runFor(.02)
 end
 assert(e.physicalHeld() and z>.35,'tracker waited until the left wall instead of restoring the lost hold')
 local releasedAt,presses=nil,0
 for index=before+1,#e.calls.input do
  local input=e.calls.input[index]
  if not input.external then
   if input.down then
    assert(releasedAt and input.at-releasedAt>=.035-1e-8,'restored hold lacked a real release interval')
    presses+=1
   else releasedAt=input.at end
  end
 end
 assert(presses==1,'lost hold recovery did not issue exactly one replacement press')
 for _=1,15 do z+=.2*.02;e.positions(.85,z);e.runFor(.02) end
 assert(e.physicalHeld(),'recovered reel immediately dropped its input again')
 assertNoInterruption(e,1)
end)
test('repeated external mouse releases cannot turn recovery into rapid input spam',function()
 local e=make();e.positions(.95,.75);beginReel(e);e.runFor(.22)
 local before=#e.calls.input
 local z=.75
 for _=1,125 do
  e.externalClick();z-=.08*.02;e.positions(.95,z);e.runFor(.02)
 end
 local lastRelease,releases,presses=nil,0,0
 for index=before+1,#e.calls.input do
  local input=e.calls.input[index]
  if not input.external then
   if input.down then
    assert(lastRelease and input.at-lastRelease>=.035-1e-8,'recovery bypassed release debounce')
    presses+=1
   else
    if lastRelease then assert(input.at-lastRelease>=.85-1e-8,'repeated interference caused rapid recovery pulses') end
    lastRelease=input.at;releases+=1
   end
  end
 end
 assert(releases>=2 and releases<=3 and presses>=2 and presses<=releases,'recovery stopped retrying or spammed inputs')
 assertNoInterruption(e,1)
end)
test('off close and completed catch controls cancel recovery before its replacement press',function()
 for _,stop in ipairs({'off','close','done'}) do
  local e=make();e.positions(.85,.55);beginReel(e);e.runFor(.22);e.externalClick()
  local before=#e.calls.input
  local z=.55
  local released=false
  for _=1,30 do
   z-=.30*.02;e.positions(.85,z);e.runFor(.02)
   for index=before+1,#e.calls.input do
    local input=e.calls.input[index]
    if not input.external and not input.down then released=true end
   end
   if released then break end
  end
  assert(released and not e.physicalHeld(),'fixture did not stop between recovery release and replacement press')
  if stop=='off' then e.enable(false)
  elseif stop=='close' then e.close()
  else e.controls(false);e.event('done',{castId='cast-A',reason='caught'}) end
  before=#e.calls.input;e.runFor(1)
  for index=before+1,#e.calls.input do assert(not e.calls.input[index].down,stop..' allowed a stale recovery press') end
  assert(not e.physicalHeld(),stop..' left a recovery hold active')
  assertNoInterruption(e,1)
 end
end)
test('shop offers keep direct handlers working but defer global clicks until fishing releases input',function()
 for _,finished in ipairs({'done','off','hidden'}) do
  local e=make();beginReel(e)
  local before=#e.calls.input
  assert(e.physicalHeld(),'fixture must hold fishing input before processing an offer')
  assert(e.offerClick(1) and e.offerClick(2),'direct offer handlers were blocked by fishing')
  assert(e.calls.offerDirect==2 and #e.calls.input==before,'direct offer handling used global mouse input')
  for _=1,3 do
   assert(not e.offerClick(3),'global offer click interrupted the active fishing hold')
  end
  assert(#e.calls.input==before and e.physicalHeld(),'deferred offer click released fishing input')
  if finished=='done' then
   e.event('done',{castId='cast-A',reason='caught'});e.runFor(.3)
   before=#e.calls.input
   assert(not e.offerClick(3),'early done allowed a global shop click through valid fishing controls')
   assert(#e.calls.input==before,'shop fallback used global input on a confirmed-but-visible catch')
   assert(e.offerClick(1),'early done incorrectly blocked the direct offer handler')
   e.controls(false)
  elseif finished=='off' then e.enable(false)
  else e.reelEnabled(false) end
  before=#e.calls.input
  assert(e.offerClick(3),'offer fallback remained blocked after '..finished)
  assert(#e.calls.input==before+2 and e.calls.input[before+1].down and not e.calls.input[before+2].down,
   'resumed offer fallback did not preserve its normal click')
  assertNoInterruption(e,1)
 end
end)
assert(#failures==0,table.concat(failures,'\n'))
print('PASS '..tests..' complete fishing lifecycle scenarios; real fishing block, no Roblox physics claim')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'fishing_lifecycle.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
