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
full_notice = ''
if '-- The game can reject an item before numeric capacity is exactly reached.' in source:
    at = source.index('-- The game can reject an item before numeric capacity is exactly reached.')
    full_notice = source[at:source.index('local function StartFarmingVehicleFullMonitor(', at)]
lost_found_helpers = ''
if 'local function TeleportToSelectedLostFound(' in source:
    lost_found_helpers = '\n'.join((
        source[source.index('local AreaAuctions = {'):source.index('-- Area membership is explicit.')],
        source[source.index('ThisHubInstance.GetAuctionDropName = function'):source.index('local function GetGarageByNameForArea(')],
        source[source.index('local function TeleportToSelectedLostFound('):source.index('local function FireAuctionPause(')],
    ))

harness = r'''
local vectorMeta={}
local function vector(x,y,z) return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},vectorMeta) end
function vectorMeta.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vectorMeta.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vectorMeta.__index(a,key) if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end end
local Vector3={new=vector}
local frameMeta={}
function frameMeta.__add(frame,offset) return setmetatable({Position=frame.Position+offset},frameMeta) end
local CFrame={new=function(at) return setmetatable({Position=at},frameMeta) end}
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
 local LocalPlayer={Name='TestPlayer',UserId=123,attributes={}}
 function LocalPlayer:GetAttribute(key) return self.attributes[key] end
 function LocalPlayer:GetAttributes() return table.clone(self.attributes) end
 local State={Farming=options.farming~=false,AutoPickupWonItems=options.enabled~=false,
  LostFoundUnloader=options.lostFound==true,SelectedArea=options.area or 'Industrial'}
 local RunIds={Farming=1}
 local HubDestroyed=false
 local ThisHubInstance={IndexAuctionSerial=1}
 local actions,repairs,notices,warnings,visits={},{},{},{},{}
 local fireHook,repairHook
 local pickup=node('AuctionPickupItem','RemoteEvent');pickup.OnClientEvent=signal()
 local AuctionEvents={FindFirstChild=function(_,name) if name=='AuctionPickupItem' then return pickup end end}
 local ReplicatedStorage=node('ReplicatedStorage','ReplicatedStorage')
 local events=node('Events','Folder',ReplicatedStorage)
 local shop=node('WrenchShop','Folder',events)
 local repair=node('RepairWonItem','RemoteFunction',shop)
 local inventory=node('Inventory','Folder',events)
 local readInventory=node('GetPlayerInventory','RemoteFunction',inventory)
 local inventoryChanged=node('InventoryStateChanged','RemoteEvent',inventory);inventoryChanged.OnClientEvent=signal()
 local ui=node('UI','Folder',events)
 local notifyEvent=node('Notify','RemoteEvent',ui);notifyEvent.OnClientEvent=signal()
 local vehicles=node('Vehicles','Folder',events)
 local readVehicle=node('GetVehicleItems','RemoteFunction',vehicles)
 local vehicle=node('Vehicle','Model',workspace,{VehicleGUID='vehicle-guid'})
 if options.vehicle then LocalPlayer.attributes.EquippedVehicle='vehicle-guid' end
 local inventoryData,vehicleData=options.inventory or {},options.vehicleInventory or {}
 local inventoryHook,vehicleHook
 local capacityCalls,capacityPauses=0,0
 function readInventory:InvokeServer()
  capacityCalls+=1
  if inventoryHook then return inventoryHook() end
  return inventoryData
 end
 function readVehicle:InvokeServer(guid)
  assert(guid=='vehicle-guid');capacityCalls+=1
  if vehicleHook then return vehicleHook() end
  return vehicleData
 end
 ThisHubInstance.GetWonPickupVehicle=function() return options.vehicle and vehicle or nil end
 local function PauseFarmingForFullVehicle()
  capacityPauses+=1;State.Farming=false
 end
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
 ThisHubInstance.GetPickupAuctionArea=function() return State.SelectedArea end
 ThisHubInstance.VisitPickupLostFound=function(garage,area,activeFn)
  local visit={garage=garage,area=area,at=now};table.insert(visits,visit)
  task.wait(.6)
  if not activeFn() then visit.cancelled=true;return false end
  root.CFrame=CFrame.new(vector(200,0,0));visit.moved=true;visit.finishedAt=now
  return true
 end
'''+core+full_notice+r'''
 if options.realLostFound then
'''+lost_found_helpers+r'''
  -- The transport/claim worker is exercised in test_lostfound_visit.py.
  -- This fixture models its destination-scoped completion for pickup ownership.
  ThisHubInstance.RequestLostFoundPass=function()
   local destination=ThisHubInstance.LostFoundDestination
   task.spawn(function()
    task.wait(options.claimDelay or 0)
    if ThisHubInstance.LostFoundDestination==destination then destination.claimPassFinished=true end
   end)
  end
 end
 return {hub=ThisHubInstance,state=State,runIds=RunIds,garage=garage,floor=floor,otherGarage=otherGarage,
  world=workspace,otherFloor=otherFloor,carryables=carryables,root=root,actions=actions,repairs=repairs,moves=moves,
  notices=notices,warnings=warnings,visits=visits,node=node,item=item,advance=advance,task=task,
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
  notify=function(...) notifyEvent.OnClientEvent:Fire(...) end,
  inventory=function(value) inventoryData=value end,
  vehicleInventory=function(value) vehicleData=value end,
  inventoryChanged=function() inventoryChanged.OnClientEvent:Fire() end,
  inventoryRead=function(fn) inventoryHook=fn end,
  vehicleRead=function(fn) vehicleHook=fn end,
  capacityCalls=function() return capacityCalls end,
  capacityPauses=function() return capacityPauses end,
  player=LocalPlayer,vehicle=vehicle,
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
 for _,mode in ipairs({'owner','off','serial','destroy','root'}) do
  local f=fixture();local model=f.item(GUID1,nil,'Collect',{OwnerUserId=123})
  f.capture();f.win()
  f.task.delay(.05,function()
   if mode=='owner' then model.attributes.OwnerUserId=456
   elseif mode=='off' then f.state.AutoPickupWonItems=false;f.hub.CancelWonPickup()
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

test('obsolete yielding repair cannot hold the next auction pickup lock',function()
 local f=fixture();local old,oldPrompt=f.item(GUID1,nil,'Repair',{Broken=true},20)
 local release=false
 f.repair(function(guid)
  assert(guid==GUID1)
  while not release do f.task.wait(.05) end
  old.attributes.Broken=false;oldPrompt.ActionText='Collect';return true
 end)
 f.capture();f.win();f.advance(.25)
 assert(#f.repairs==1 and f.hub.PickupBusy())
 f.hub.IndexAuctionSerial=2
 assert(not f.hub.PickupBusy() and not f.hub.PickupOwnsItems(),
  'obsolete suspended request still reserved movement or items')
 local fresh,prompt=f.item(GUID2,f.otherFloor,'Collect',nil,50)
 f.hub.CapturePickupGarage(f.otherGarage,2)
 f.hub.AuctionCompletion={garage=f.otherGarage,serial=2}
 f.fire(function(p) assert(p==prompt,'obsolete repair worker collected its old item');fresh.Parent=nil end)
 f.hub.BeginWonPickup(f.otherGarage,2);f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy() and old.Parent,
  'new auction waited for an obsolete repair response')
 local moves=#f.moves
 release=true;f.advance(1)
 assert(#f.moves==moves and #f.actions==1 and #f.repairs==1,
  'obsolete repair completion moved or collected after its auction changed')
end)

test('restarting pickup while a repair yields cannot send a second repair for the same item',function()
 local f=fixture();local model,prompt=f.item(GUID1,nil,'Repair',{Broken=true},20)
 local release=false
 f.repair(function()
  while not release do f.task.wait(.05) end
  model.attributes.Broken=false;prompt.ActionText='Collect';return true
 end)
 f.capture();f.win();f.advance(.25);assert(#f.repairs==1)
 f.state.AutoPickupWonItems=false;f.hub.CancelWonPickup()
 f.state.AutoPickupWonItems=true;f.begin();f.advance(2.5)
 assert(#f.repairs==1 and #f.actions==0 and f.hub.PickupBusy(),
  'same item received overlapping repair requests after pickup restart')
 f.fire(function(p) assert(p==prompt);model.Parent=nil end)
 release=true;f.advance(4)
 assert(#f.repairs==1 and #f.actions==1 and not f.hub.PickupBusy(),
  'current pickup did not recover when its original repair completed')
end)

test('manual collection before the first scripted attempt releases a vanished item after grace',function()
 local f=fixture();local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();model.Parent=nil;f.win();f.advance(2.8)
 assert(f.hub.PickupBusy() and #f.actions==0,'vanished item skipped the replacement grace')
 f.advance(1.5)
 assert(not f.hub.PickupBusy() and #f.actions==0 and #f.moves==0,
  'manually collected item left an impossible pickup job')
end)

test('a replacement arriving during vanished-item grace remains pending until actually collected',function()
 local f=fixture();local preview=f.item(GUID1,nil,nil,nil,20)
 f.capture();preview.Parent=nil;f.win();f.advance(2.6)
 assert(f.hub.PickupBusy() and #f.actions==0)
 local model,prompt=f.item(GUID1,f.carryables,'Collect',nil,45)
 f.advance(2)
 assert(#f.actions>0 and f.hub.PickupBusy() and model.Parent,
  'replacement was lost when the old preview disappearance timer elapsed')
 f.fire(function(p) assert(p==prompt);model.Parent=nil end);f.advance(2)
 assert(not f.hub.PickupBusy(),'replacement collection did not release the job')
end)

test('empty garage uses the actual AuctionZone after the entry marker disappears',function()
 local f=fixture({farming=false})
 local zone=f.node('AuctionZone','Part',f.garage);zone.CFrame=CFrame.new(vector(45,0,0))
 f.capture();f.win();f.advance(7.9)
 assert(#f.moves>0 and f.root.Position.X==45 and f.hub.PickupBusy(),'live zone did not provide the observation destination')
 f.advance(1)
 assert(not f.hub.PickupBusy() and f.hub.FinishedWonPickup,'empty real-zone garage kept pickup locked')
end)

test('released pending capture clears only matching pause state and cannot rearm without a win',function()
 local f=fixture();f.item(GUID1,nil,'Collect');f.capture()
 f.hub.PickupHandoff={garage=f.garage,serial=1,outcome='expired'}
 f.hub.PickupPauseStage={garage=f.garage,serial=1}
 f.hub.PickupPauseObservation={garage=f.garage,serial=1}
 local other={garage=f.otherGarage,serial=2};f.hub.PauseLostFoundVisit=other
 f.hub.CancelPendingWonPickup(f.garage,1)
 assert(not f.hub.PickupOwnsItems() and not f.hub.PickupPauseStage and not f.hub.PickupPauseObservation)
 assert(f.hub.PauseLostFoundVisit==other,'cleanup erased unrelated pause state')
 f.capture();assert(not f.hub.PickupOwnsItems(),'released auction recaptured item ownership')
 f.win();assert(f.hub.PickupBusy() and f.hub.PickupOwnsItems(),'late verified win could not reclaim its items')
 f.hub.CancelPendingWonPickup(f.garage,1)
 assert(f.hub.PickupBusy() and f.hub.PickupOwnsItems(),'pending cleanup cancelled a confirmed pickup job')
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

test('disabled or missing action prompt stays pending until the item model is removed',function()
 local f=fixture();local model,prompt=f.item(GUID1,nil,'Collect')
 f.capture();f.fire(function() prompt.Enabled=false end);f.win();f.advance(3)
 assert(#f.actions==1 and model.Parent and f.hub.PickupBusy(),'disabled prompt incorrectly proved collection complete')
 prompt.Parent=nil;f.advance(.7)
 assert(f.hub.PickupBusy(),'missing prompt incorrectly proved collection')
 f.advance(2)
 assert(f.hub.PickupBusy(),'missing prompt timeout incorrectly completed a live item')
 model.Parent=nil;f.advance(1.2)
 assert(not f.hub.PickupBusy(),'removed collected model never released farming')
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

test('a continuously observed empty won garage eventually releases farming without toggle cycling',function()
 local f=fixture({entryAt=30})
 f.capture();f.win();f.advance(7)
 assert(f.hub.PickupBusy() and #f.actions==0 and #f.moves>0,
  'empty garage finished before its replication observation period')
 f.advance(2)
 assert(not f.hub.PickupBusy() and not f.hub.PickupOwnsItems() and f.hub.FinishedWonPickup,
  'empty but observed won garage kept farming blocked indefinitely')
 local moves=#f.moves
 f.begin();f.advance(2)
 assert(#f.moves==moves and not f.hub.PickupBusy(),
  'finished empty garage was restarted by the same completion signal')
end)

test('empty-garage observation restarts after missing root floor distance or unload hold',function()
 for _,blocked in ipairs({'root','floor','distance','unload'}) do
  local f=fixture({entryAt=30});f.capture();f.win();f.advance(6)
  assert(f.hub.PickupBusy())
  if blocked=='root' then f.rootAvailable(false)
  elseif blocked=='floor' then f.floor.Parent=nil
  elseif blocked=='distance' then
   rawset(f.root,'_cf',CFrame.new(vector(500,0,0)))
   f.onMove(function() rawset(f.root,'_cf',CFrame.new(vector(500,0,0))) end)
  else f.hub.UnloadBusy=true end
  f.advance(12)
  assert(f.hub.PickupBusy() and not f.hub.FinishedWonPickup,
   blocked..' period incorrectly counted toward empty-garage completion')
  if blocked=='root' then f.rootAvailable(true)
  elseif blocked=='floor' then f.floor.Parent=f.garage
  elseif blocked=='distance' then f.onMove(nil)
  else f.hub.UnloadBusy=false end
  f.advance(6)
  assert(f.hub.PickupBusy(),blocked..' did not reset the continuous observation period')
  f.advance(4)
  assert(not f.hub.PickupBusy(),blocked..' recovery never released the observed empty garage')
 end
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

test('new manual auction replaces obsolete pending pickup after a serial change',function()
 for _,change in ipairs({'serial'}) do
  local f=fixture({farming=false});local old=f.item(GUID1,nil,'Collect',nil,20)
  f.capture();f.win();f.advance(.3)
  assert(#f.actions==1 and f.hub.PickupBusy(),'old manual pickup did not start')
  local fresh,prompt=f.item(GUID2,f.otherFloor,'Collect',nil,50)
  f.hub.IndexAuctionSerial=2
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
 assert(f.hub.RebindWonPickup() and f.hub.PickupBusy())
 f.begin();f.advance(.3)
 assert(#f.repairs==1 and #f.actions==0,'rebind overlapped the pending repair')
 f.fire(function(p) assert(p==prompt);model.Parent=nil end)
 release=true;f.advance(3.5)
 assert(#f.repairs==1 and #f.actions==1 and not f.hub.PickupBusy(),'manual pickup was lost or restarted during Farming handoff')
end)

test('Lost Found visit starts after every item is collected and holds farming through arrival',function()
 local f=fixture({lostFound=true,area='Industrial'})
 local first,firstPrompt=f.item(GUID1,nil,'Collect',nil,20)
 local second,secondPrompt=f.item(GUID2,nil,'Collect',nil,30)
 local allowSecond=false
 f.capture();f.state.SelectedArea='Downtown'
 f.fire(function(p)
  if p==firstPrompt then first.Parent=nil
  else assert(p==secondPrompt);if allowSecond then second.Parent=nil end end
 end)
 f.win();f.advance(2)
 assert(first.Parent==nil and second.Parent and #f.visits==0 and f.hub.PickupBusy(),'visited Lost Found before the last item was collected')
 allowSecond=true
 for _=1,100 do if #f.visits>0 then break end;f.advance(.05) end
 assert(#f.visits==1 and second.Parent==nil and f.hub.PickupBusy(),'did not hold pickup ownership through the post-collection visit')
 assert(f.visits[1].garage==f.garage and f.visits[1].area=='Industrial','visit used newly selected area rather than the captured auction area')
 f.advance(.3);assert(f.hub.PickupBusy() and not f.visits[1].moved,'farmer released before the visit finished')
 f.advance(.5);assert(f.visits[1].moved and not f.hub.PickupBusy(),'post-collection visit did not release farmer after arrival')
 local moves=#f.moves
 f.state.AutoPickupWonItems=false;f.hub.CancelWonPickup()
 f.state.AutoPickupWonItems=true;f.begin();f.advance(1)
 assert(#f.visits==1 and #f.moves==moves and not f.hub.PickupBusy(),'finished auction revisited Lost Found after toggle cycle')
end)

test('Lost Found disabled adds no visit after collection',function()
 local f=fixture();local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.fire(function() model.Parent=nil end);f.win();f.advance(3)
 assert(#f.actions==1 and #f.visits==0 and not f.hub.PickupBusy(),'disabled Lost Found caused an extra trip')
end)

test('cancelling a yielding Lost Found visit prevents residual teleport and restart',function()
 local f=fixture({lostFound=true});local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.fire(function() model.Parent=nil end);f.win()
 for _=1,100 do if #f.visits>0 then break end;f.advance(.05) end
 assert(#f.visits==1 and f.hub.PickupBusy())
 local moves=#f.moves
 f.state.AutoPickupWonItems=false;f.hub.CancelWonPickup();f.advance(.8)
 assert(f.visits[1].cancelled and not f.visits[1].moved and #f.moves==moves and not f.hub.PickupBusy(),'cancelled visit teleported later')
 f.state.AutoPickupWonItems=true;f.begin();f.advance(1)
 assert(#f.visits==1 and #f.moves==moves and not f.hub.PickupBusy(),'collected auction restarted after cancelled Lost Found visit')
end)

'''
if lost_found_helpers:
    harness += r'''
local function areaContainer(f,area)
 if area=='Cargo Ship' or area=='Cargo Train' then
  local name=area=='Cargo Ship' and 'CargoShip' or 'CargoTrainStop'
  return f.world:FindFirstChild(name) or f.node(name,'Model',f.world)
 end
 local areas=f.world:FindFirstChild('Areas') or f.node('Areas','Folder',f.world)
 return areas:FindFirstChild(area) or f.node(area,'Folder',areas)
end
local function lostBox(f,area,x,shape)
 local parent=areaContainer(f,area)
 if area=='Military Base' then parent=f.node('Interior','Folder',parent) end
 local box=f.node('Lost and Found Box',shape=='part' and 'Part' or 'Model',parent)
 local part=box
 if shape~='part' then part=f.node('Destination','Part',box) end
 part.CFrame=CFrame.new(vector(x,0,0))
 if shape=='primary' then box.PrimaryPart=part end
 if shape=='prompt' then f.node('LostFoundPrompt','ProximityPrompt',part) end
 return box,part
end

test('real Lost Found teleport maps normal, military, ship and nearest train boxes in manual mode',function()
 for _,case in ipairs({{'Farmyard','prompt'},{'Military Base','part'},{'Cargo Ship','primary'},{'Cargo Train','part'}}) do
  local area,shape=case[1],case[2]
  local f=fixture({realLostFound=true,lostFound=true,farming=false,area='Back Alley'})
  lostBox(f,area,20,shape)
  if area=='Cargo Train' then lostBox(f,area,80,'primary') end
  local result
  f.task.spawn(function() result=f.hub.VisitPickupLostFound(f.garage,area,function() return true end) end)
  f.advance(.3)
  assert(#f.moves==1 and f.root.Position.X==20 and f.root.Position.Y==3,area..' used the wrong box destination')
  assert(result==nil,'actual visit returned before arrival settle')
  f.advance(.4);assert(result==true and #f.moves==1)
 end
end)

test('real area resolver captures garage ancestry and resolves detached auction names',function()
 for _,area in ipairs({'Farmyard','Military Base','Cargo Ship','Cargo Train'}) do
  local f=fixture({realLostFound=true,area='Back Alley'})
  local parent=areaContainer(f,area);f.garage.Parent=parent;table.insert(parent.children,f.garage)
  assert(f.hub.GetPickupAuctionArea(f.garage)==area,area..' ancestry was not resolved')
 end
 local f=fixture({realLostFound=true,area='Back Alley'})
 for _,case in ipairs({{'Barn Garage','Farmyard'},{'Camo Drop 3','Military Base'}}) do
  f.garage.Name=case[1];assert(f.hub.GetPickupAuctionArea(f.garage)==case[2],'auction-name fallback selected the wrong area')
 end
end)

test('retired Thanksgiving names retain the existing unknown-area fallback',function()
 local f=fixture({realLostFound=true,area='Back Alley'})
 for _,name in ipairs({"Gobbler's Drop",'Gobbler Drop 2','Thanksgiving Garage 4'}) do
  f.garage.Name=name
  assert(f.hub.GetPickupAuctionArea(f.garage)=='Back Alley','retired name resolved to a removed farming area')
 end
 f.garage.Parent=areaContainer(f,'Thanksgiving')
 assert(f.hub.GetPickupAuctionArea(f.garage)=='Back Alley','retired ancestry resolved to a removed farming area')
 f.state.SelectedArea='Farmyard'
 assert(f.hub.GetPickupAuctionArea(f.garage)=='Farmyard','unknown-area fallback stopped following the selection')
end)

test('real post-collection helper keeps manual pickup busy and uses captured auction area',function()
 local f=fixture({realLostFound=true,lostFound=true,farming=false,area='Farmyard'})
 local parent=areaContainer(f,'Farmyard');f.garage.Parent=parent;table.insert(parent.children,f.garage)
 lostBox(f,'Farmyard',90,'prompt');lostBox(f,'Back Alley',200,'part')
 local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.state.SelectedArea='Back Alley'
 f.fire(function() model.Parent=nil end);f.win()
 for _=1,100 do if f.root.Position.X==90 then break end;f.advance(.05) end
 assert(model.Parent==nil and f.root.Position.X==90 and f.hub.PickupBusy(),'actual helper did not retain the pickup lock at the captured-area box')
 f.advance(.3);assert(f.hub.PickupBusy())
 f.advance(.4);assert(not f.hub.PickupBusy() and f.root.Position.X==90)
end)

test('pickup keeps farming blocked at Lost Found until its delayed claim pass finishes',function()
 local f=fixture({realLostFound=true,lostFound=true,claimDelay=1.5,farming=true,area='Farmyard'})
 local parent=areaContainer(f,'Farmyard');f.garage.Parent=parent;table.insert(parent.children,f.garage)
 lostBox(f,'Farmyard',90,'prompt')
 local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.fire(function() model.Parent=nil end);f.win()
 for _=1,100 do if f.root.Position.X==90 then break end;f.advance(.05) end
 assert(model.Parent==nil and f.root.Position.X==90 and f.hub.PickupBusy())
 f.advance(.8)
 assert(f.hub.PickupBusy() and not f.hub.PickupOwnsItems(),'arrival released the farmer before claims completed')
 f.advance(.8)
 assert(not f.hub.PickupBusy(),'finished claim pass did not release the farmer')
end)

test('real Lost Found retries replication but cancels before a delayed box can cause teleport',function()
 local ready=fixture({realLostFound=true,lostFound=true,farming=false})
 local result
 ready.task.spawn(function() result=ready.hub.VisitPickupLostFound(ready.garage,'Farmyard',function() return true end) end)
 ready.advance(.2);assert(#ready.moves==0 and result==nil)
 lostBox(ready,'Farmyard',60,'part');ready.advance(.2)
 assert(#ready.moves==1 and ready.root.Position.X==60 and result==nil)
 ready.advance(.6);assert(result==true)
 for _,mode in ipairs({'cancel','off','destroy'}) do
  local f=fixture({realLostFound=true,lostFound=true,farming=false});local active=true;local stopped
  f.task.spawn(function() stopped=f.hub.VisitPickupLostFound(f.garage,'Farmyard',function() return active end) end)
  f.advance(.2)
  if mode=='cancel' then active=false elseif mode=='off' then f.state.LostFoundUnloader=false else f.destroy() end
  lostBox(f,'Farmyard',60,'part');f.advance(2.5)
  assert(stopped==false and #f.moves==0,mode..' permitted a residual Lost Found teleport')
 end
end)

test('real Lost Found unavailable box times out and disabled unloader never moves',function()
 local f=fixture({realLostFound=true,lostFound=true,farming=false});local result
 f.task.spawn(function() result=f.hub.VisitPickupLostFound(f.garage,'Farmyard',function() return true end) end)
 f.advance(2.3);assert(result==false and #f.moves==0 and #f.notices==1,'missing box failed to release the helper')
 local off=fixture({realLostFound=true,farming=false});lostBox(off,'Farmyard',60,'part')
 assert(off.hub.VisitPickupLostFound(off.garage,'Farmyard',function() return true end)==false and #off.moves==0)
end)

test('full player inventory suspends pickup without losing items and resumes after a verified quick sell',function()
 for _,hide in ipairs({'disabled','missing'}) do
  local f=fixture({farming=false,inventory={[GUID2]={ItemId=2},['33333333-3333-3333-3333-333333333333']={ItemId=3}}})
  local model,prompt=f.item(GUID1,nil,'Collect',nil,20)
  local parent=prompt.Parent
  f.fire(function()
   f.notify({message='Your inventory is full!'})
   if hide=='disabled' then prompt.Enabled=false else prompt.Parent=nil end
  end)
  f.capture();f.win();f.advance(3)
  local moves=#f.moves
  assert(#f.actions==1 and f.hub.PickupBusy() and not f.hub.FinishedWonPickup,
   hide..' prompt after full rejection erased the pending item')
  assert(f.state.AutoPickupWonItems and f.capacityPauses()==0,'player inventory was misrouted as a full vehicle')
  f.advance(2);assert(#f.actions==1 and #f.moves==moves,'full inventory spammed prompts or movement')
  f.inventory({[GUID2]={ItemId=2}});f.inventoryChanged()
  prompt.Parent=parent;prompt.Enabled=true
  f.fire(function(p) assert(p==prompt);model.Parent=nil end)
  f.advance(3)
  assert(#f.actions==2 and not f.hub.PickupBusy() and f.hub.FinishedWonPickup,
   'pickup did not resume automatically after inventory count decreased')
 end
end)

test('below-max rejection never retries unchanged capacity and failed snapshots cannot unlock it',function()
 local f=fixture({inventory={Items={{GUID=GUID2},{ItemId=3}},Capacity=10}})
 local model,prompt=f.item(GUID1,nil,'Collect',nil,20)
 f.fire(function() f.notify('Inventory is too heavy') end)
 f.capture();f.win();f.advance(2)
 assert(#f.actions==1 and f.state.Farming,'full backpack incorrectly stopped unrelated farming state')
 for _,failure in ipairs({{ok=false},{success=false},{Success=false}}) do
  f.inventory(failure);f.inventoryChanged();f.advance(1.2)
  assert(#f.actions==1 and f.hub.PickupBusy(),'failed capacity response unlocked collection')
 end
 f.inventory({Items={{GUID=GUID2},{ItemId=3}},Capacity=10});f.inventoryChanged();f.advance(1.2)
 assert(#f.actions==1,'same below-max snapshot retried the rejected item')
 f.inventory({{GUID=GUID2}});f.inventoryChanged()
 f.fire(function(p) assert(p==prompt);model.Parent=nil end);f.advance(3)
 assert(#f.actions==2 and not f.hub.PickupBusy(),'plain-array count reduction did not resume pickup')
end)

test('full vehicle is distinct from backpack space and only explicit vehicle rejection suspends collection',function()
 local open=fixture({vehicle=true,farming=false,inventory={}})
 open.vehicle.attributes.CargoWeight=100;open.vehicle.attributes.CargoWeightLimit=100
 local model=open.item(GUID1,nil,'Collect',nil,20)
 open.fire(function() model.Parent=nil end);open.capture();open.win();open.advance(2)
 assert(#open.actions==1 and not open.hub.PickupBusy(),'full truck prevented pickup into an available backpack')
 local f=fixture({vehicle=true,inventory={},vehicleInventory={Items={{GUID=GUID2}},Capacity=10}})
 f.vehicle.attributes.CargoWeight=90;f.vehicle.attributes.CargoWeightLimit=100
 local item,prompt=f.item(GUID1,nil,'Collect',nil,20)
 f.fire(function() f.notify('Vehicle inventory is full') end)
 f.capture();f.win();f.advance(2)
 assert(#f.actions==1 and f.capacityPauses()==1 and not f.state.Farming and f.hub.PickupBusy())
 f.inventory({});f.inventoryChanged();f.advance(1.2)
 assert(#f.actions==1,'backpack snapshot cleared a vehicle rejection')
 f.vehicle.attributes.CargoWeight=0;f.vehicleInventory({});f.inventoryChanged()
 f.fire(function(p) assert(p==prompt);item.Parent=nil end);f.advance(3)
 assert(#f.actions==2 and not f.hub.PickupBusy() and not f.state.Farming,
  'vehicle unloading did not resume only pickup automatically')
end)

test('manual unload retains movement ownership through pad arrival and seat release',function()
 local f=fixture({vehicle=true,farming=false})
 local model=f.item(GUID1,nil,'Collect',nil,20)
 f.hub.UnloadBusy=true;f.capture();f.win();f.advance(1)
 assert(#f.moves==0 and #f.actions==0 and f.hub.PickupBusy(),'pickup moved during the unload trip')
 local seat=f.node('Seat','VehicleSeat',f.vehicle)
 local humanoid={SeatPart=seat,Sit=true}
 f.vehicle.attributes.CargoWeight=20
 f.hub.PickupUnloadHold={vehicle=f.vehicle,seat=seat,humanoid=humanoid,root=f.root}
 f.hub.UnloadBusy=false;f.advance(1)
 assert(#f.moves==0 and humanoid.Sit,'pad arrival released pickup before unloading')
 f.vehicle.attributes.CargoWeight=nil;f.advance(1)
 assert(#f.moves==0 and f.hub.IsWonPickupMovementHeld(),'unknown cargo weight released pickup')
 f.vehicle.attributes.CargoWeight=0;f.advance(.3)
 assert(not humanoid.Sit and #f.moves==0,'empty cargo moved the seated player before seat release')
 humanoid.SeatPart=nil;f.fire(function() model.Parent=nil end);f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy() and not f.hub.PickupUnloadHold)
end)

test('farming generation changes do not cancel an independent collect or yielding repair',function()
 local f=fixture({farming=false});local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.win();f.task.delay(.05,function() f.runIds.Farming+=1;f.state.Farming=false end)
 f.fire(function() model.Parent=nil end);f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy(),'farming generation interrupted collect')
end)

test('successful inventory notifications never create a false capacity hold',function()
 local f=fixture();local model=f.item(GUID1,nil,'Collect',nil,20)
 f.capture();f.notify('Item successfully added to inventory')
 f.fire(function() model.Parent=nil end);f.win();f.advance(2)
 assert(#f.actions==1 and not f.hub.PickupBusy() and f.state.Farming and f.capacityPauses()==0,
  'successfully was mistaken for full by pickup or farming')
end)

test('a fresh full flag updates the rejection baseline and later explicit space resumes unchanged counts',function()
 local f=fixture({inventory={Items={{GUID=GUID2}},Capacity=10}})
 local model=f.item(GUID1,nil,'Collect',nil,20)
 f.fire(function() f.notify('Inventory full') end)
 f.capture();f.win();f.advance(.5)
 assert(#f.actions==1 and f.hub.PickupBusy())
 f.player.attributes.InventoryFull=true;f.inventoryChanged();f.advance(1.2)
 assert(#f.actions==1,'fresh full flag retried collection')
 f.player.attributes.InventoryFull=false;f.inventoryChanged()
 f.fire(function() model.Parent=nil end);f.advance(3)
 assert(#f.actions==2 and not f.hub.PickupBusy(),'confirmed full-to-space transition kept the old non-full baseline')
end)

test('capacity query yields revalidate item presence and ownership before movement',function()
 for _,change in ipairs({'removed','owner'}) do
  local f=fixture();local model=f.item(GUID1,nil,'Collect',{OwnerUserId=123},20)
  f.inventoryRead(function() f.task.wait(.2);return {} end)
  f.capture();f.win()
  f.task.delay(.05,function()
   if change=='removed' then model.Parent=nil else model.attributes.OwnerUserId=456 end
  end)
  f.advance(1)
  assert(#f.moves==0 and #f.actions==0 and #f.repairs==0,
   change..' item was approached or interacted with after a yielding capacity query')
 end
end)

test('pre-attempt snapshot detects inventory freed before the first blocked poll',function()
 local f=fixture({inventory={{GUID=GUID2},{ItemId=3}}})
 local model=f.item(GUID1,nil,'Collect',nil,20)
 f.fire(function()
  if #f.actions==1 then
   f.notify('Inventory full');f.inventory({{GUID=GUID2}});f.inventoryChanged()
  else model.Parent=nil end
 end)
 f.capture();f.win();f.advance(3)
 assert(#f.actions==2 and not f.hub.PickupBusy() and f.state.AutoPickupWonItems,
  'fast inventory reduction was missed before the first full-state poll')
end)

test('initial capacity errors can hydrate a valid full baseline and recover later',function()
 local f=fixture({inventory={ok=false}});local model=f.item(GUID1,nil,'Collect',nil,20)
 f.fire(function() f.notify('Inventory full') end)
 f.capture();f.win();f.advance(2)
 assert(#f.actions==1 and f.hub.PickupBusy())
 f.inventory({{GUID=GUID2},{ItemId=3}});f.inventoryChanged();f.advance(1.2)
 assert(#f.actions==1,'newly valid full baseline was mistaken for newly freed space')
 f.inventory({{GUID=GUID2}});f.inventoryChanged();f.fire(function() model.Parent=nil end);f.advance(3)
 assert(#f.actions==2 and not f.hub.PickupBusy(),'error-first baseline prevented later verified recovery')
end)
'''
harness += "\nprint('PASS '..count..' actual won-item pickup scenarios')\n"
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'auto_pickup.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
