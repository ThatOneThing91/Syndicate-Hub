"""Exercise the actual won-auction pickup core with scoped world objects.

python tests/test_auto_pickup.py /path/to/luau [protected-build]
python tests/test_auto_pickup.py /path/to/luau --decoded /path/to/source.lua
python tests/test_auto_pickup.py /path/to/luau --core /path/to/auto_pickup_core.lua
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau = sys.argv[1]
if len(sys.argv) > 2 and sys.argv[2] in ('--decoded', '--core'):
    source = Path(sys.argv[3]).read_text()
else:
    build = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / 'StorageHunters'
    wrapper = build.read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte-key[i % len(key)]-(i+1) % 251) % 256 for i, byte in enumerate(raw)).decode()
begin = source.index('-- Auto pickup won items:')
end = source.index('-- End auto pickup won items.', begin)
core = source[begin:end]

harness = r'''
local vectorMeta={}
local function vector(x,y,z) return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},vectorMeta) end
function vectorMeta.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vectorMeta.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vectorMeta.__index(a,key) if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end end
local Vector3={new=vector}
local CFrame={new=function(at) return {Position=at} end}
local function typeof(value) return type(value)=='table' and value.ClassName and 'Instance' or type(value) end
local function signal()
 local result={listeners={}}
 function result:Connect(callback) table.insert(self.listeners,callback);return {Disconnect=function() end} end
 function result:Fire(...) for _,callback in ipairs(self.listeners) do callback(...) end end
 return result
end
local GUID1='11111111-1111-1111-1111-111111111111'
local GUID2='22222222-2222-2222-2222-222222222222'

local function fixture(options)
 options=options or {}
 local now,jobs=0,{}
 local task={}
 local os={clock=function() return now end}
 local function schedule(fn,at,...)
  local args=table.pack(...)
  local job={at=at,thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)}
  table.insert(jobs,job);return job
 end
 function task.spawn(fn,...) return schedule(fn,now,...) end
 function task.delay(seconds,fn,...) return schedule(fn,now+seconds,...) end
 function task.wait(seconds) return coroutine.yield(seconds or .01) end
 local function advance(seconds)
  local stop=now+seconds;local steps=0
  while true do
   table.sort(jobs,function(a,b) return a.at<b.at end)
   local job=jobs[1];if not job or job.at>stop then break end
   table.remove(jobs,1);now=job.at
   local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
   if coroutine.status(job.thread)~='dead' then job.at=now+math.max(.001,delay or .01);table.insert(jobs,job) end
   steps+=1;assert(steps<100000,'pickup scheduler did not settle')
  end
  now=stop
 end
 local methods={}
 local moves={}
 local moveHook
 local nodeMeta={__index=function(self,key)
  if key=='Position' then return self._cf and self._cf.Position or vector() end
  if key=='CFrame' then return self._cf end
  return methods[key]
 end,__newindex=function(self,key,value)
  if key=='CFrame' then
   rawset(self,'_cf',value)
   if self.trackMoves then table.insert(moves,value.Position);if moveHook then moveHook(value.Position) end end
  else rawset(self,key,value) end
 end}
 local function node(name,class,parent,attributes)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={},attributes=attributes or {}},nodeMeta)
  if parent then table.insert(parent.children,result) end
  return result
 end
 function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
 function methods:GetChildren()
  local result={};for _,child in ipairs(self.children) do if child.Parent==self then table.insert(result,child) end end;return result
 end
 function methods:GetDescendants()
  local result={};for _,child in ipairs(self:GetChildren()) do
   table.insert(result,child);for _,descendant in ipairs(child:GetDescendants()) do table.insert(result,descendant) end
  end;return result
 end
 function methods:FindFirstChild(name,recursive)
  for _,child in ipairs(self:GetChildren()) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self:GetChildren()) do local found=child:FindFirstChild(name,true);if found then return found end end end
 end
 function methods:FindFirstChildWhichIsA(class,recursive)
  for _,child in ipairs(self:GetChildren()) do if child:IsA(class) then return child end end
  if recursive then for _,child in ipairs(self:GetChildren()) do local found=child:FindFirstChildWhichIsA(class,true);if found then return found end end end
 end
 function methods:GetAttribute(name) return self.attributes[name] end
 function methods:GetAttributes() return table.clone(self.attributes) end
 function methods:IsDescendantOf(parent) local at=self.Parent;while at do if at==parent then return true end;at=at.Parent end;return false end
 local workspace=node('Workspace','Workspace')
 local garage=node('Won Garage','Model',workspace)
 local floor=node('Floorspace','Folder',garage)
 local entry
 if options.entryAt then entry=node('Entry','Part',garage);entry.CFrame=CFrame.new(vector(options.entryAt,0,0)) end
 local otherGarage=node('Other Garage','Model',workspace)
 local otherFloor=node('Floorspace','Folder',otherGarage)
 local carryables=node('_Carryables','Folder',workspace)
 local root=node('HumanoidRootPart','Part',workspace);root.CFrame=CFrame.new(vector());root.trackMoves=true
 local rootAvailable=true
 local LocalPlayer={Name='TestPlayer',UserId=123}
 local State={Farming=options.farming~=false,AutoPickupWonItems=options.enabled~=false}
 local RunIds={Farming=1}
 local HubDestroyed=false
 local ThisHubInstance={IndexAuctionSerial=1}
 local actions,repairs,notices,warnings={},{},{},{}
 local fireHook,repairHook
 local pickup=node('AuctionPickupItem','RemoteEvent');pickup.OnClientEvent=signal()
 local AuctionEvents={FindFirstChild=function(_,name) if name=='AuctionPickupItem' then return pickup end end}
 local ReplicatedStorage=node('ReplicatedStorage','ReplicatedStorage')
 local events=node('Events','Folder',ReplicatedStorage)
 local shop=node('WrenchShop','Folder',events)
 local repair=node('RepairWonItem','RemoteFunction',shop)
 function repair:InvokeServer(guid)
  table.insert(repairs,{guid=guid,at=now})
  if repairHook then return repairHook(guid) end
  return true
 end
 local function GetRoot() if rootAvailable then return root end end
 local function GetGarageDestination(target) assert(target==garage);return entry end
 local function TrackConnection(connection) return connection end
 local function Notify(title,message) table.insert(notices,{title=title,message=message}) end
 local function warn(...) table.insert(warnings,table.pack(...)) end
 local function fireproximityprompt(prompt)
  table.insert(actions,{prompt=prompt,action=prompt.ActionText,at=now})
  if fireHook then fireHook(prompt) end
 end
 local function item(name,parent,action,attributes,at)
  local model=node(name,'Model',parent or floor,attributes)
  local base=node('Base','Part',model);base.CFrame=CFrame.new(vector(at or 0,0,0))
  model.PrimaryPart=base
  local prompt
  if action then
   prompt=node(action..'Prompt','ProximityPrompt',base)
   prompt.ActionText=action;prompt.Enabled=true;prompt.MaxActivationDistance=10;prompt.HoldDuration=0
  end
  return model,prompt
 end
'''+core+r'''
 return {hub=ThisHubInstance,state=State,runIds=RunIds,garage=garage,floor=floor,otherGarage=otherGarage,
  otherFloor=otherFloor,carryables=carryables,root=root,actions=actions,repairs=repairs,moves=moves,
  notices=notices,warnings=warnings,node=node,item=item,advance=advance,task=task,
  capture=function() ThisHubInstance.CapturePickupGarage(garage,ThisHubInstance.IndexAuctionSerial) end,
  begin=function(g) ThisHubInstance.BeginWonPickup(g or garage,ThisHubInstance.IndexAuctionSerial) end,
  win=function()
   ThisHubInstance.AuctionCompletion={garage=garage,serial=ThisHubInstance.IndexAuctionSerial}
   ThisHubInstance.BeginWonPickup(garage,ThisHubInstance.IndexAuctionSerial)
  end,
  ack=function(...) pickup.OnClientEvent:Fire(...) end,
  fire=function(fn) fireHook=fn end,repair=function(fn) repairHook=fn end,
  onMove=function(fn) moveHook=fn end,
  rootAvailable=function(value) rootAvailable=value end,
  destroy=function() HubDestroyed=true end,
 }
end
local count=0
local function test(name,fn) fn();count+=1;print('PASS '..name) end

test('disabled mode and unconfirmed win never move, interact or block farming',function()
 local off=fixture({enabled=false});off.item(GUID1,nil,'Collect');off.capture();off.win();off.advance(2)
 assert(#off.actions==0 and #off.moves==0 and not off.hub.PickupBusy() and not off.hub.PickupOwnsItems())
 local before=fixture();before.item(GUID1,nil,'Collect');before.capture();before.begin();before.advance(1)
 assert(#before.actions==0 and #before.moves==0 and not before.hub.PickupBusy())
 assert(before.hub.PickupOwnsItems(),'captured active garage did not reserve its items from competing collectors')
 before.hub.AuctionCompletion={garage=before.otherGarage,serial=1};before.begin();before.advance(.3)
 assert(#before.actions==0 and not before.hub.PickupBusy(),'another garage win admitted pickup')
end)

test('collection stays in captured garage and ignores other owners or unrelated carryables',function()
 local f=fixture()
 local mine,prompt=f.item(GUID1,nil,'Collect',{OwnerUserId=123})
 f.item(GUID2,f.otherFloor,'Collect',{OwnerUserId=123})
 f.item('other-owner',f.carryables,'Collect',{OwnerUserId=456},0)
 f.item('unrelated-owned',f.carryables,'Collect',{OwnerUserId=123},50)
 f.capture();f.fire(function(p) assert(p==prompt,'collected outside captured won item');mine.Parent=nil end)
 f.win();assert(f.hub.PickupBusy());f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy(),'own item did not finish scoped pickup')
end)

test('open box replacement is rescanned and collected before finishing',function()
 local f=fixture()
 local box,open=f.item('Box',nil,'Open',nil,5)
 local collected
 f.capture()
 f.fire(function(prompt)
  if prompt==open then
   box.Parent=nil
   f.task.delay(.2,function()
    local actual,collect=f.item(GUID1,f.carryables,'Collect',{OwnerUserId=123},5)
    collected=actual
   end)
  else assert(collected and prompt:IsDescendantOf(collected));collected.Parent=nil end
 end)
 f.win();f.advance(.5);assert(f.hub.PickupBusy(),'box opening prematurely completed pickup')
 f.advance(2)
 assert(#f.actions==2 and f.actions[1].action=='Open' and f.actions[2].action=='Collect')
 assert(not f.hub.PickupBusy())
end)

test('changing prompt on the same model is read again after opening',function()
 local f=fixture();local model,prompt=f.item(GUID1,nil,'Open')
 f.capture();f.fire(function(p)
  if p.ActionText=='Open' then p.ActionText='Collect'
  else model.Parent=nil end
 end)
 f.win();f.advance(3)
 assert(#f.actions==2 and f.actions[1].action=='Open' and f.actions[2].action=='Collect' and not f.hub.PickupBusy())
end)

test('repair uses verified UUID and then rereads collect prompt',function()
 local f=fixture();local model,prompt=f.item('Catalog101',nil,'Repair',{ItemId='101',ItemGUID=GUID1,Broken=true})
 f.capture();f.repair(function(guid)
  assert(guid==GUID1,'catalog ID sent as repair GUID')
  model.attributes.Broken=false;prompt.ActionText='Collect';return true
 end)
 f.fire(function(p) assert(p==prompt);model.Parent=nil end)
 f.win();f.advance(4)
 assert(#f.repairs==1 and f.repairs[1].guid==GUID1 and #f.actions==1 and f.actions[1].action=='Collect')
 assert(not f.hub.PickupBusy())
end)

test('catalog IDs and conflicting UUIDs never reach the repair remote',function()
 for _,attrs in ipairs({{ItemId='101',Broken=true},{GUID=GUID1,UUID=GUID2,Broken=true}}) do
  local f=fixture();f.item('Catalog101',nil,'Collect',attrs);f.capture();f.win();f.advance(2)
  assert(#f.repairs==0 and #f.actions==0 and f.hub.PickupBusy(),'unverified identity repaired or collected')
 end
end)

test('owner changes and cancelled movement yield prevent stale interactions',function()
 for _,mode in ipairs({'owner','off','run','serial','destroy','root'}) do
  local f=fixture();local model=f.item(GUID1,nil,'Collect',{OwnerUserId=123})
  f.capture();f.win()
  f.task.delay(.05,function()
   if mode=='owner' then model.attributes.OwnerUserId=456
   elseif mode=='off' then f.state.AutoPickupWonItems=false;f.hub.CancelWonPickup()
   elseif mode=='run' then f.runIds.Farming=2
   elseif mode=='serial' then f.hub.IndexAuctionSerial=2
   elseif mode=='root' then f.rootAvailable(false)
   else f.destroy() end
  end)
  f.advance(.5);assert(#f.actions==0 and #f.repairs==0,mode..' allowed stale item action after yield')
 end
end)

test('yielding repair cancellation retains one worker and prevents later collection',function()
 local f=fixture();local model,prompt=f.item(GUID1,nil,'Repair',{Broken=true})
 local release=false
 f.repair(function()
  while not release do f.task.wait(.05) end
  model.attributes.Broken=false;prompt.ActionText='Collect';prompt.Name='CollectPrompt'
  return true
 end)
 f.capture();f.win();f.advance(.25);assert(#f.repairs==1)
 f.state.AutoPickupWonItems=false;f.hub.CancelWonPickup();f.advance(.2)
 assert(not f.hub.PickupBusy() and #f.actions==0)
 release=true;f.advance(.3);assert(#f.actions==0 and #f.repairs==1)
end)

test('empty replication and unacknowledged collection keep farming blocked',function()
 local f=fixture();f.capture();f.win();f.advance(1)
 assert(f.hub.PickupBusy() and #f.actions==0,'empty first scan treated as completed pickup')
 local model=f.item(GUID1,nil,'Collect')
 f.advance(.5);assert(#f.actions>0 and f.hub.PickupBusy(),'fired prompt alone treated as collected')
 model.Parent=nil;f.advance(1.2);assert(not f.hub.PickupBusy())
end)

test('delayed unbound acknowledgement for an earlier item cannot finish current collection',function()
 local f=fixture()
 local first,firstPrompt=f.item(GUID1,nil,'Collect',nil,0)
 local second,secondPrompt=f.item(GUID2,nil,'Collect',nil,8)
 f.capture();f.fire(function(prompt) if prompt==firstPrompt then first.Parent=nil else assert(prompt==secondPrompt) end end)
 f.win();f.advance(.7)
 assert(#f.actions>=2 and f.hub.PickupBusy())
 f.ack(1);f.advance(1.3)
 assert(second.Parent and secondPrompt.Enabled and f.hub.PickupBusy(),'late acknowledgement marked a different live item collected')
 second.Parent=nil;f.advance(1.2)
 assert(not f.hub.PickupBusy())
end)

test('disabled action prompt remains pending; removal must settle before finishing',function()
 local f=fixture();local model,prompt=f.item(GUID1,nil,'Collect')
 f.capture();f.fire(function() prompt.Enabled=false end);f.win();f.advance(3)
 assert(#f.actions==1 and model.Parent and f.hub.PickupBusy(),'disabled prompt incorrectly proved collection complete')
 prompt.Parent=nil;f.advance(.7)
 assert(f.hub.PickupBusy(),'missing prompt finished before its settle interval')
 f.advance(2)
 assert(not f.hub.PickupBusy(),'settled collected model never released farming')
end)

test('favorite/sell/auction prompts never fire and disabled collect waits',function()
 local f=fixture();local model,prompt=f.item(GUID1,nil,'Collect');prompt.Enabled=false
 local base=model:FindFirstChild('Base')
 for _,name in ipairs({'Favorite','Sell','Start Auction','Leave Auction'}) do
  local ignored=f.node(name..'Prompt','ProximityPrompt',base);ignored.ActionText=name;ignored.Enabled=true
 end
 f.capture();f.win();f.advance(.8);assert(#f.actions==0 and f.hub.PickupBusy())
 prompt.Enabled=true;f.fire(function(p) assert(p==prompt);model.Parent=nil end);f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy())
end)

test('current Sell action cannot inherit a stale CollectPrompt name',function()
 local f=fixture();local model,prompt=f.item(GUID1,nil,'Sell');prompt.Name='CollectPrompt'
 f.capture();f.win();f.advance(2)
 assert(#f.actions==0 and #f.repairs==0 and model.Parent and f.hub.PickupBusy(),'stale prompt name caused a sell interaction')
end)

test('model-parented prompts use the item PrimaryPart for approach',function()
 local f=fixture();local model,prompt=f.item(GUID1,nil,'Collect',nil,30)
 prompt.Parent=model;table.insert(model.children,prompt)
 f.capture();f.fire(function(p) assert(p==prompt);model.Parent=nil end);f.win();f.advance(2)
 assert(#f.moves>0 and #f.actions==1 and not f.hub.PickupBusy(),'direct Model prompt was never approached and collected')
end)

test('confirmed won item is approached before its prompt exists or enables',function()
 for _,mode in ipairs({'missing','disabled'}) do
  local f=fixture();local model,prompt=f.item(GUID1,nil,mode=='disabled' and 'Collect' or nil,nil,30)
  if prompt then prompt.Enabled=false end
  local revealed=false
  f.onMove(function(at)
   if (at-model.PrimaryPart.Position).Magnitude<5 and not revealed then
    revealed=true
    if not prompt then
     prompt=f.node('CollectPrompt','ProximityPrompt',model.PrimaryPart)
     prompt.ActionText='Collect';prompt.MaxActivationDistance=10;prompt.HoldDuration=0
    end
    prompt.Enabled=true
   end
  end)
  f.capture();f.advance(.3);assert(#f.moves==0 and #f.actions==0,'approached before winning')
  f.fire(function(p) assert(p==prompt);model.Parent=nil end);f.win();f.advance(2)
  assert(revealed and #f.moves>0 and #f.actions==1 and not f.hub.PickupBusy(),mode..' prompt blocked approach')
 end
end)

test('won items nested in a Floorspace Folder remain in collection scope',function()
 local f=fixture();local folder=f.node('WonItems','Folder',f.floor)
 local model,prompt=f.item(GUID1,folder,'Collect',nil,20)
 f.capture();f.fire(function(p) assert(p==prompt);model.Parent=nil end);f.win();f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy(),'nested Floorspace item was missed')
end)

test('exact UUID carryable replacement needs no Owner but rejects conflicting Owner',function()
 for _,foreign in ipairs({false,true}) do
  local f=fixture();local preview=f.item(GUID1,nil,nil,nil,20)
  f.capture();preview.Parent=nil
  local clone,prompt=f.item(GUID1,f.carryables,'Collect',foreign and {OwnerUserId=456} or nil,50)
  f.fire(function(p) assert(not foreign and p==prompt);clone.Parent=nil end);f.win();f.advance(2)
  if foreign then
   assert(#f.moves==0 and #f.actions==0 and f.hub.PickupBusy(),'conflicting Owner allowed exact UUID collection')
  else
   assert(#f.actions==1 and not f.hub.PickupBusy(),'ownerless exact UUID replacement was missed')
  end
 end
end)

test('pickup toggle works for a confirmed manual win with Farming disabled',function()
 local f=fixture({farming=false});local model,prompt=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.advance(.3);assert(#f.moves==0 and #f.actions==0)
 f.fire(function(p) assert(p==prompt);model.Parent=nil end);f.win();f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy(),'pickup incorrectly required the farming toggle')
end)

test('enabling after a confirmed manual win starts collection from its saved garage',function()
 local f=fixture({enabled=false,farming=false});local model,prompt=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.win();f.advance(.3)
 assert(#f.moves==0 and #f.actions==0 and not f.hub.PickupBusy())
 f.fire(function(p) assert(p==prompt);model.Parent=nil end)
 f.state.AutoPickupWonItems=true;f.begin();f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy(),'saved confirmed win was not collected after enabling')
end)

test('empty won garage is approached so its item contents can replicate',function()
 local f=fixture({entryAt=30});local model,prompt
 f.onMove(function(at)
  if not model and (at-vector(30,0,0)).Magnitude<5 then model,prompt=f.item(GUID1,nil,'Collect',nil,30) end
 end)
 f.capture();f.advance(.3);assert(#f.moves==0 and not model,'approached empty garage before winning')
 f.fire(function(p) assert(p==prompt);model.Parent=nil end);f.win();f.advance(2.5)
 assert(model and #f.actions==1 and not f.hub.PickupBusy(),'empty garage was never approached to load its contents')
end)

test('compound item pieces disappear together without leaving a phantom pending item',function()
 local f=fixture();local compound=f.node(GUID1,'Model',f.floor)
 local first,firstPrompt=f.item('PieceA',compound,'Collect',nil,20)
 local second,secondPrompt=f.item('PieceB',compound,'Collect',nil,21)
 f.capture();f.fire(function(p)
  assert(p==firstPrompt or p==secondPrompt);compound.Parent=nil
 end);f.win();f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy(),'compound child remained pending after the whole item was collected')
end)

test('new manual auction replaces obsolete pending pickup after serial or run changes',function()
 for _,change in ipairs({'serial','run'}) do
  local f=fixture({farming=false});local old=f.item(GUID1,nil,'Collect',nil,20)
  f.capture();f.win();f.advance(.3)
  assert(#f.actions==1 and f.hub.PickupBusy(),'old manual pickup did not start')
  local fresh,prompt=f.item(GUID2,f.otherFloor,'Collect',nil,50)
  if change=='serial' then f.hub.IndexAuctionSerial=2 else f.runIds.Farming=2 end
  local serial=f.hub.IndexAuctionSerial
  f.hub.CapturePickupGarage(f.otherGarage,serial)
  f.hub.AuctionCompletion={garage=f.otherGarage,serial=serial}
  f.fire(function(p) assert(p==prompt,'obsolete worker collected from previous garage');fresh.Parent=nil end)
  f.hub.BeginWonPickup(f.otherGarage,serial);f.advance(2)
  assert(old.Parent and #f.actions==2 and not f.hub.PickupBusy(),change..' change left the next manual garage blocked')
 end
end)

test('finished pickup cannot restart after toggling off and back on',function()
 local f=fixture({farming=false});local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.fire(function() model.Parent=nil end);f.win();f.advance(2)
 assert(not f.hub.PickupBusy() and #f.actions==1)
 local completed=f.hub.FinishedWonPickup
 assert(completed and completed.garage==f.garage and completed.serial==1)
 local moves=#f.moves
 f.state.AutoPickupWonItems=false;f.hub.CancelWonPickup()
 f.state.AutoPickupWonItems=true;f.begin();f.advance(2)
 assert(not f.hub.PickupBusy() and #f.actions==1 and #f.moves==moves,'finished auction restarted an empty pickup job')
end)

test('cancelled pickup remains retryable for the same confirmed auction',function()
 local f=fixture({farming=false});local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.win();f.advance(.05)
 f.state.AutoPickupWonItems=false;f.hub.CancelWonPickup();f.advance(.3)
 assert(#f.actions==0 and not f.hub.FinishedWonPickup and not f.hub.PickupBusy())
 f.fire(function() model.Parent=nil end)
 f.state.AutoPickupWonItems=true;f.begin();f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy(),'cancelled job was incorrectly marked finished')
end)

test('starting Farming rebinds the manual pickup worker during a yielding repair',function()
 local f=fixture({farming=false});local model,prompt=f.item(GUID1,nil,'Repair',{Broken=true},20)
 local release=false
 f.repair(function()
  while not release do f.task.wait(.05) end
  model.attributes.Broken=false;prompt.ActionText='Collect';return true
 end)
 f.capture();f.win();f.advance(.25)
 assert(#f.repairs==1 and #f.actions==0 and f.hub.PickupBusy())
 local stage={garage=f.garage,serial=1,runId=1};f.hub.PickupPauseStage=stage
 local observation={garage=f.garage,serial=1,runId=1};f.hub.PendingPickupWinObservation=observation
 f.state.Farming=true;f.runIds.Farming=2
 assert(f.hub.RebindWonPickup() and stage.runId==2 and observation.runId==2 and f.hub.PickupBusy())
 f.begin();f.advance(.3)
 assert(#f.repairs==1 and #f.actions==0,'rebind overlapped the pending repair')
 f.fire(function(p) assert(p==prompt);model.Parent=nil end)
 release=true;f.advance(3.5)
 assert(#f.repairs==1 and #f.actions==1 and not f.hub.PickupBusy(),'manual pickup was lost or restarted during Farming handoff')
end)

print('PASS '..count..' actual won-item pickup scenarios')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'auto_pickup.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
