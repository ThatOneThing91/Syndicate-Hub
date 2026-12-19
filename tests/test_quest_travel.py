"""Exercise exclusive NPC quest travel and farming handoff with real backend functions.

Run: python tests/test_quest_travel.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/candidate.lua.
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
def block(start,end):
 i=source.index(start);return source[i:source.index(end,i)]
lease=block('-- Quest trips reserve the next idle farming boundary','-- End quest travel reservation.')
farm=block('local function StartFarming(runId)','local function GetMyVehicle()')
guards=block('local function TeleportToGarage(garage)','local MoneyNames =')
guards+=block('ThisHubInstance.EnsureBidPosition = function(forBid)','local function TeleportToBidEntrySquare()')
pickup_start=source.index('-- Auto pickup won items: retain the opened garage through collection.')
active_start=source.index('    local function active(value)',pickup_start)
active=source[active_start:source.index('    local function inWorld',active_start)]
cancel_start=source.index('    local function cancel()',pickup_start)
cancel=source[cancel_start:source.index('    ThisHubInstance.CancelWonPickup = cancel',cancel_start)]
pickup=block('    ThisHubInstance.PickupBusy = function()', '    ThisHubInstance.CapturePickupGarage = function(')
movement=block('    ThisHubInstance.IsWonPickupMovementHeld = function()', '    local function sampleCapacity(')
lf_start=source.index('-- Natural auction completion owns a Lost & Found visit')
lf_active_start=source.index('    local function active(value)',lf_start)
lf_active=source[lf_active_start:source.index('    local function destinationMatches(',lf_active_start)]
lf_busy=block('    ThisHubInstance.PostAuctionLostFoundBusy = function()', '    ThisHubInstance.CanClaimLostFound = function()')
pause=block('    local function handoffReleased(garage, serial)', '    ThisHubInstance.ConsumePauseForRebid = function(')
arm=block('ThisHubInstance.ArmPickupHandoff = function(', 'ThisHubInstance.ReleasePickupHandoff = function(')
transition=block('ThisHubInstance.PickupTransitionBlocked = function()', 'ThisHubInstance.CompleteFarmingAuction = function(')
instant_unload=block('local function InstantUnloadVehicle(', '-- End guarded instant unload.')
nested='''
 local function GetAuctionContainer() return nil end
 do
  local context,job
 '''+active+cancel+pickup+'''
 end
 '''+movement+'''
 do
  local function movementHeld() return ThisHubInstance.QuestTravelBusy() end
 '''+lf_active+lf_busy+'''
 end
 do
 '''+pause+'''
 end
 '''+arm+transition
harness=r'''
local tests=0
local function check(name,fn) fn();tests+=1;print('PASS '..name) end
local function fixture(withNested)
 local ThisHubInstance={}
 local State={}
 local RunIds={}
 local HubDestroyed=false
 local PendingGarageEntry,FarmingBidGarage
 local open=false
 local h={Health=100}
 local root={Parent=true}
 local LocalPlayer={Character={FindFirstChildOfClass=function() return h end}}
 local function GetRoot() return root end
 local function AuctionIsOpen() return open end
 '''+lease+r'''
 if withNested then
 '''+nested+r'''
 end
 local f={api=ThisHubInstance,h=h,root=root,state=State,run=RunIds}
 function f.open(v) open=v end
 function f.destroy() HubDestroyed=true end
 function f.pending(v) PendingGarageEntry=v end
 function f.bid(v) FarmingBidGarage=v end
 return f
end
check('idle acquisition is exclusive and exact owner releases',function()
 local f=fixture();local a,b={},{}
 assert(f.api.TryAcquireQuestTravel(a))
 assert(f.api.QuestTravelBusy() and f.api.QuestTravelPending())
 assert(f.api.TryAcquireQuestTravel(a))
 assert(not f.api.TryAcquireQuestTravel(b))
 assert(not f.api.ReleaseQuestTravel(b) and f.api.QuestTravelBusy())
 assert(f.api.ReleaseQuestTravel(a) and not f.api.QuestTravelBusy() and not f.api.QuestTravelPending())
 assert(f.api.TryAcquireQuestTravel(b))
end)
check('nil and nonidentity owners cannot create reservations',function()
 local f=fixture()
 assert(not f.api.TryAcquireQuestTravel(nil) and not f.api.TryAcquireQuestTravel(true))
 assert(not f.api.QuestTravelPending())
 assert(not f.api.ReleaseQuestTravel(nil))
end)
check('active auction creates only a pending reservation',function()
 local f=fixture();local a={};f.open(true)
 assert(not f.api.TryAcquireQuestTravel(a) and not f.api.QuestTravelBusy() and f.api.QuestTravelPending())
 f.open(false);assert(f.api.TryAcquireQuestTravel(a))
end)
check('start leave and unload states deny physical travel',function()
 for _,field in ipairs({'ActiveAuctionAreaOpen','FarmEntryTarget','IndexLeaveRequest','UnloadBusy','OreDepositBusy','ElfTravelBusy'}) do
  local f=fixture();local a={};f.api[field]=true
  assert(not f.api.TryAcquireQuestTravel(a),field)
  f.api[field]=nil;assert(f.api.TryAcquireQuestTravel(a),field)
 end
 for _,field in ipairs({'pending','bid'}) do
  local f=fixture();local a={};f[field](true)
  assert(not f.api.TryAcquireQuestTravel(a),field)
  f[field](nil);assert(f.api.TryAcquireQuestTravel(a),field)
 end
end)
check('pickup handoff LF pause and unload holds deny travel and errors fail closed',function()
 for _,name in ipairs({'PickupBusy','PickupOwnsItems','PostAuctionLostFoundBusy','PickupTransitionBlocked','HasPauseDestination','IsWonPickupMovementHeld'}) do
  for _,mode in ipairs({'held','error'}) do
   local f=fixture();local a={}
   f.api[name]=function() if mode=='error' then error('unknown state') end;return true end
   assert(not f.api.TryAcquireQuestTravel(a),name..mode)
   f.api[name]=function() return false end
   assert(f.api.TryAcquireQuestTravel(a),name..mode)
  end
 end
end)
check('seated dead and missing characters deny ordinary travel',function()
 for _,field in ipairs({'seat','sit','dead','root'}) do
  local f=fixture()
  if field=='seat' then f.h.SeatPart={} elseif field=='sit' then f.h.Sit=true elseif field=='dead' then f.h.Health=0 else f.root.Parent=nil end
  assert(not f.api.TryAcquireQuestTravel({}),field)
 end
end)
check('only explicit NPC preparation may reserve an idle mounted character',function()
 for _,field in ipairs({'seat','sit'}) do
  local f=fixture();local owner={}
  if field=='seat' then f.h.SeatPart={} else f.h.Sit=true end
  assert(not f.api.TryAcquireQuestTravel(owner))
  assert(not f.api.TryAcquireQuestTravel(owner,'true'))
  assert(f.api.TryAcquireQuestTravel(owner,true))
  assert(f.api.QuestTravelBusy())
  assert(f.h.SeatPart~=nil or f.h.Sit,'reservation itself must not dismount')
  assert(f.api.ReleaseQuestTravel(owner))
 end
end)
check('mounted preparation still defers auction pickup and unload activity',function()
 for _,blocker in ipairs({'auction','PickupBusy','PickupTransitionBlocked','IsWonPickupMovementHeld','UnloadBusy','UnloadReadState'}) do
  local f=fixture();local owner={};local seat={};f.h.SeatPart=seat;f.h.Sit=true
  if blocker=='auction' then f.open(true)
  elseif blocker=='UnloadBusy' then f.api.UnloadBusy=true
  elseif blocker=='UnloadReadState' then f.api.UnloadReadState={busy=true}
  else f.api[blocker]=function() return true end end
  assert(not f.api.TryAcquireQuestTravel(owner,true),blocker)
  assert(not f.api.QuestTravelBusy() and f.h.SeatPart==seat and f.h.Sit,blocker..' dismounted before idle')
 end
end)
check('an in-flight instant unload must finish before mounted preparation reserves',function()
 local f=fixture();local owner={};f.h.SeatPart={};f.api.UnloadReadState={busy=true}
 assert(not f.api.TryAcquireQuestTravel(owner,true))
 f.api.UnloadReadState.busy=false
 assert(f.api.TryAcquireQuestTravel(owner,true))
end)
check('cancel pending owner frees next requester',function()
 local f=fixture();local a,b={},{};f.open(true)
 assert(not f.api.TryAcquireQuestTravel(a));assert(not f.api.TryAcquireQuestTravel(b))
 assert(f.api.ReleaseQuestTravel(a));f.open(false)
 assert(f.api.TryAcquireQuestTravel(b))
end)
check('continuously moving features defer quests without starving farming',function()
 for _,key in ipairs({'AutoBasketball','AutoFishing','AutoTrickOrTreat','GraveDigger','AutoHarvest','AutoWaterPlants','AutoPlantSeeds','HayCollector','TreeKnocker','PoliceAuction','AutoMarketRolling','AutoMarketRollingFive','ZombieCollector'}) do
  local f=fixture();local a={};f.open(true);assert(not f.api.TryAcquireQuestTravel(a) and f.api.QuestTravelPending())
  f.state[key]=true;local ok,reason=f.api.TryAcquireQuestTravel(a)
  assert(not ok and reason==key and not f.api.QuestTravelPending(),key)
  f.state[key]=false;f.open(false);assert(f.api.TryAcquireQuestTravel(a),key)
 end
end)
check('feature map identifies pending toggle conflicts independently of state',function()
 local f=fixture()
 assert(f.api.QuestTravelBlockedFeature('AutoBasketball')==true)
 assert(f.api.QuestTravelBlockedFeature('AutoHarvest')==true)
 assert(f.api.QuestTravelBlockedFeature('Farming')==false)
 assert(f.api.QuestTravelBlockedFeature('AutoRepair')==false)
 assert(f.api.QuestTravelBlockedFeature()==nil)
 f.state.HayCollector=true;assert(f.api.QuestTravelBlockedFeature()=='HayCollector')
end)
check('market request and delayed return remain movement blockers',function()
 for _,key in ipairs({'MarketRollingBusy','MarketRollingHome'}) do
  local f=fixture();local a={};f.run[key]=true
  assert(not f.api.TryAcquireQuestTravel(a));f.run[key]=nil;assert(f.api.TryAcquireQuestTravel(a))
 end
end)
check('hub destruction releases reservations',function()
 local f=fixture();local a={};assert(f.api.TryAcquireQuestTravel(a));f.destroy()
 assert(not f.api.QuestTravelBusy() and not f.api.QuestTravelPending() and not f.api.TryAcquireQuestTravel(a))
end)
check('own lease does not self-deadlock against pickup movement guard',function()
 local f=fixture();local a={}
 f.api.IsWonPickupMovementHeld=function() return f.api.QuestTravelBusy() end
 assert(f.api.TryAcquireQuestTravel(a));assert(f.api.TryAcquireQuestTravel(a))
end)
check('real nested pickup LF and pause blockers permit same-owner idle reentry',function()
 for _,mode in ipairs({'idle','finished','lostfounddone'}) do
  local f=fixture(true);local a={};local garage={Parent=true}
  f.api.IndexAuctionSerial=5;f.state.AutoPickupWonItems=mode~='lostfounddone';f.state.LostFoundUnloader=true
  if mode~='idle' then
   f.api.ClosedAuctionContext={garage=garage,serial=5}
   f.api.AuctionCompletion={garage=garage,serial=5,lostFoundVisited=true}
   if mode=='finished' then f.api.FinishedWonPickup={garage=garage,serial=5} end
  end
  assert(f.api.TryAcquireQuestTravel(a),mode..' initial')
  assert(f.api.IsWonPickupMovementHeld(),mode..' physical protection')
  assert(not f.api.PickupTransitionBlocked(),mode..' handoff idle')
  assert(not f.api.HasPauseDestination(),mode..' pause idle')
  assert(f.api.TryAcquireQuestTravel(a),mode..' same-owner reentry')
  assert(f.api.ReleaseQuestTravel(a) and not f.api.IsWonPickupMovementHeld(),mode..' release')
 end
end)
check('late active auction or post-auction visit denies reentry until owner releases',function()
 local f=fixture(true);local a={};f.api.IndexAuctionSerial=5;f.state.LostFoundUnloader=true
 assert(f.api.TryAcquireQuestTravel(a));f.open(true)
 assert(not f.api.TryAcquireQuestTravel(a));assert(f.api.QuestTravelBusy())
 assert(f.api.ReleaseQuestTravel(a));assert(not f.api.QuestTravelBusy() and not f.api.QuestTravelPending())
 f.open(false);assert(f.api.TryAcquireQuestTravel(a))
 local garage={Parent=true}
 f.api.AuctionCompletion={garage=garage,serial=5}
 f.api.PostAuctionLostFoundVisit={garage=garage,serial=5,runId=f.run.LostFound,selectedArea=f.state.SelectedArea}
 assert(not f.api.TryAcquireQuestTravel(a));assert(f.api.ReleaseQuestTravel(a))
end)
check('garage prompt and bid guards perform no movement while held',function()
 local ThisHubInstance={QuestTravelBusy=function() return true end}
 local function GetRoot() error('root read while held') end
 '''+guards+r'''
 assert(not TeleportToGarage({}))
 assert(not FireGaragePrompt({}))
 assert(not ThisHubInstance.EnsureBidPosition())
end)
local function farmFixture(pending,target)
 local ThisHubInstance={FarmEntryTarget=target,AuctionSnapshots={},QuestTravelPending=function() return pending end,
  HasCompletedAuction=function() end,PickupTransitionBlocked=function() return false end,
  IsFarmRotationAuction=function() return false end}
 local HubDestroyed=false
 local State={Farming=true,SelectedArea='Area',SelectedAuction='Selected'}
 local RunIds={Farming=1}
 local PendingGarageEntry,FarmingBidGarage,FarmingBidRunId,FarmingCurrentGarage,FarmingWaitingGarage
 local calls=0
 local selected=0
 local function AuctionIsOpen() return false end
 local function FarmGarage() calls+=1;return 'finished' end
 ThisHubInstance.FindFarmableAuction=function() selected+=1;return 'Selected',{Parent=true} end
 local task={}
 function task.spawn(fn) local c=coroutine.create(fn);local ok,e=coroutine.resume(c);assert(ok,e);return c end
 function task.wait() coroutine.yield() end
 '''+farm+r'''
 local f={}
 function f.run()
  if not ThisHubInstance.FarmingThread then StartFarming(1)
  else local ok,e=coroutine.resume(ThisHubInstance.FarmingThread);assert(ok,e) end
 end
 function f.count() return calls,selected end
 function f.cancel() pending=false end
 function f.enabled() return State.Farming end
 return f
end
check('pending quest pauses next garage without toggling farming off',function()
 local f=farmFixture(true);f.run();f.run();f.run()
 local calls,selected=f.count();assert(calls==0 and selected==0 and f.enabled())
 f.cancel();f.run();calls,selected=f.count();assert(calls==1 and selected==1 and f.enabled())
end)
check('committed garage completes before quest takes boundary',function()
 local f=farmFixture(true,{area='Area',selection='Selected',name='Selected',garage={Parent=true}})
 f.run();assert(f.count()==1);f.run();f.run();assert(f.count()==1)
end)
check('invalid stale entry does not bypass pending quest',function()
 local f=farmFixture(true,{area='Old',selection='Selected',name='Selected',garage={Parent=true}})
 f.run();local calls,selected=f.count();assert(calls==0 and selected==0)
end)
check('normal farming remains unchanged without reservation',function()
 local f=farmFixture(false);f.run();f.run();assert(f.count()==2 and f.enabled())
end)
do
 local held,holdDuringRead=false,false
 local reads,transfers=0,0
 local ThisHubInstance={UnloadReadState={},QuestTravelBusy=function() return held end}
 local State={InstantUnload=true}
 local RunIds={Unload=1}
 local HubDestroyed=false
 local os={clock=function() return 0 end}
 local vehicle={Parent=true,GetAttribute=function(_,name)
  if name=='VehicleGUID' then return 'own-vehicle' elseif name=='CargoWeight' then return 10 end
 end}
 local seat={IsA=function(_,kind) return kind=='VehicleSeat' end,IsDescendantOf=function(_,v) return v==vehicle end}
 local humanoid={SeatPart=seat}
 local LocalPlayer={Character={FindFirstChildOfClass=function() return humanoid end},GetAttribute=function(_,name)
  if name=='InventoryCount' then return 0 elseif name=='InventoryCap' then return 10 end
 end}
 local read={InvokeServer=function()
  reads+=1
  if holdDuringRead then held=true end
  return {item={}}
 end}
 local transfer={FireServer=function() transfers+=1 end}
 local vehicles={FindFirstChild=function(_,name)
  return name=='GetVehicleItems' and read or name=='TransferVehicleItemsToInventory' and transfer
 end}
 local events={FindFirstChild=function(_,name) return name=='Vehicles' and vehicles end}
 local ReplicatedStorage={FindFirstChild=function(_,name) return name=='Events' and events end}
 local function GetMyVehicle() return vehicle end
 '''+instant_unload+r'''
 check('reserved NPC travel prevents instant unload reads and transfers',function()
  held=true;InstantUnloadVehicle(vehicle,1)
  assert(reads==0 and transfers==0 and not ThisHubInstance.UnloadReadState.busy)
  assert(State.InstantUnload,'quest preparation must not switch off user automation')
 end)
 check('ordinary instant unload resumes after the NPC lease releases',function()
  held=false;InstantUnloadVehicle(vehicle,1)
  assert(reads==1 and transfers==1 and not ThisHubInstance.UnloadReadState.busy)
 end)
 check('a lease acquired during a yielding inventory read prevents transfer',function()
  ThisHubInstance.UnloadReadState={};holdDuringRead=true;held=false
  InstantUnloadVehicle(vehicle,1)
  assert(reads==2 and transfers==1 and not ThisHubInstance.UnloadReadState.busy)
 end)
end
print('PASS quest travel groups: '..tests)
'''
with tempfile.TemporaryDirectory() as tmp:
 p=Path(tmp)/'quest_travel.luau';p.write_text(harness)
 subprocess.run([sys.argv[2],'--null',str(p)],check=True)
 subprocess.run([sys.argv[1],str(p)],check=True)
