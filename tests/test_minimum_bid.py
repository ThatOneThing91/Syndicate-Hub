"""Exercise the actual minimum-price gate, bidding workers and farming lifecycle.

python tests/test_minimum_bid.py /path/to/luau [optional decoded source]

Only Roblox objects, transport and time are mocked. Production functions are
extracted from the protected build so these tests also verify packaged changes.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) > 2:
    source = Path(sys.argv[2]).read_text()
else:
    wrapper = (Path(__file__).resolve().parents[1] / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte-key[i % len(key)]-(i+1) % 251) % 256 for i, byte in enumerate(raw)).decode()


def block(start, end):
    first = source.index(start)
    return source[first:source.index(end, first + len(start))]


core = block('-- Minimum starting bid:',
             'ThisHubInstance.IndexBidAllowed = function()')
auction_ui = block('ThisHubInstance.AuctionGuiVisible = function(', 'local function GetAuctionContainer()') + block('local function AuctionIsOpen()', 'local AuctionEvents = ReplicatedStorage')
events = block('do\n    local update = AuctionEvents:FindFirstChild("UpdateCurrentWinningBid")',
               'ThisHubInstance.EnsureBidPosition = function(')
completion = block('-- Confirm each auction once,',
                   'do\n    local update = AuctionEvents:FindFirstChild("UpdateCurrentWinningBid")')
sold_pickup = block('ThisHubInstance.AuctioneerSoldSerial = 0', 'local function WaitForAuctionFinished(')
notify_at = source.index('local notifyRemote =', source.index('ThisHubInstance.FormatAuctionOption ='))
notify_start = source.rfind('\ndo\n', 0, notify_at)
won_notification = source[notify_start:source.index('ThisHubInstance.IndexSkipUntil = setmetatable', notify_at)]
gate = block('ThisHubInstance.IndexBidAllowed = function()', 'local AutoBidLoopRunning')
rotation = block('ThisHubInstance.IsFarmRotationAuction = function(', 'ThisHubInstance.IndexBidAllowed = function()') if 'ThisHubInstance.IsFarmRotationAuction = function(' in source else ''
bid = block('local AutoBidLoopRunning', 'ThisHubInstance.SetAutoBid = function')
auto_control = block('ThisHubInstance.SetAutoBid = function(value)',
                     'ThisHubInstance.ToggleAutoBid = function()')
pause = block('ThisHubInstance.IsAuctionPauseSupported = function()', '\nStartPauseAuctionWatcher()')
next_garage = block('local function GetNextGarageAfter(currentGarage)', 'local function TeleportToSelectedLostFound(')
leave = block('ThisHubInstance.IndexSkipUntil = setmetatable', 'local function FarmGarage(')
wait = block('local function WaitForAuctionFinished(', 'local NetWorthRejectedGarages =')
route = block('ThisHubInstance.FindFarmableAuction = function', 'ThisHubInstance.FormatAuctionOption =')
farm = block('local function StartFarming(', '\nlocal function GetMyVehicle(')
actual_farm_garage = block('local function FarmGarage(', '\nlocal function StartFarming(').replace(
    'local function FarmGarage(', 'ActualFarmGarage = function(', 1)
pickup_toggle = block('CreateToggle(FarmingPage, "Auto Pickup Won Items", "AutoPickupWonItems",',
                      '\n\nCreateToggle(')
rotation_toggle = block('CreateToggle(FarmingPage, "Rotate to Selected Auction", "RotateUnavailableAuctions",', '\n\nCreateToggle(') if 'CreateToggle(FarmingPage, "Rotate to Selected Auction", "RotateUnavailableAuctions",' in source else ''
rotation_frontend = block("toggle(farming,'Pause Auction'", "section(farming,'UNLOADING')") if "toggle(farming,'Rotate to Selected Auction'" in source else ''
farming_start = source.index('\n\nCreateToggle(', source.index('CreateToggle(FarmingPage, "Auto Pickup Won Items",'))
farming_toggle = source[farming_start:source.index('local function SetupTestsRuleBuilder()', farming_start)]
stop_workers = block('ThisHubInstance.StopFarmingWorkers = function', '-- The game can reject an item')
toggle_api = block('local function CreateToggle(parent, text, stateKey, callback)', 'local AutoBidStatusLabel')
rotation_start = source.index('CreateToggle(FarmingPage, "Rotate to Selected Auction"')
pause_registration = source[source.rindex('\nCreateToggle(', 0, rotation_start):rotation_start]
toggle_controls = block('local toggleSetters={}', 'local function action(p,name,desc,caption,callback)')
frontend_binding = block('local function backendState(key,default)', "section(farming,'AUCTION ROUTING')")
frontend_switches = block("toggle(farming,'Auto Bid'", "toggle(farming,'Rotate to Selected Auction'")

harness = r'''
local function typeof(value) return type(value)=='table' and value.ClassName and 'Instance' or type(value) end
local function signal()
 local value={handlers={}}
 function value:Connect(fn) table.insert(self.handlers,fn);return {Disconnect=function() end} end
 function value:Fire(...) for _,fn in ipairs(self.handlers) do fn(...) end end
 return value
end
local function object(class,name,attributes,children)
 local value={ClassName=class,Name=name or class,attributes=attributes or {},children=children or {},Parent=true,Visible=true,Active=true}
 function value:IsA(kind) return kind==self.ClassName or kind=='GuiButton' and self.ClassName=='TextButton'
  or kind=='GuiObject' and (self.ClassName=='Frame' or self.ClassName=='TextButton' or self.ClassName=='TextLabel') end
 function value:GetAttribute(key) return self.attributes[key] end
 function value:GetChildren() return self.children end
 function value:GetDescendants()
  local result={}
  local function visit(node) for _,child in ipairs(node.children) do table.insert(result,child);visit(child) end end
  visit(self);return result
 end
 function value:FindFirstChild(name,recursive)
  for _,child in ipairs(self.children) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self.children) do
   local found=child:FindFirstChild(name,true);if found then return found end
  end end
 end
 return value
end

local function fixture(options)
 options=options or {}
 local now=0
 local jobs={}
 local task={}
 local os={clock=function() return now end}
 local function spawn(fn,...)
  local args=table.pack(...)
  local job={at=now,thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)}
  table.insert(jobs,job);return job
 end
 task.spawn=spawn;task.defer=spawn
 function task.cancel(thread) for i=#jobs,1,-1 do if jobs[i]==thread or jobs[i].thread==thread then table.remove(jobs,i) end end end
 function task.wait(seconds) return coroutine.yield(seconds or .01) end
 function task.delay(seconds,fn,...) local job=spawn(fn,...);job.at=now+seconds;return job end
 local function advance(seconds,done)
  local target=now+seconds
  local steps=0
  while true do
   table.sort(jobs,function(a,b) return a.at<b.at end)
   local job=jobs[1]
   if not job or job.at>target or done and done() then break end
   table.remove(jobs,1);now=job.at
   local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
   if coroutine.status(job.thread)~='dead' then job.at=now+math.max(.001,delay or .01);table.insert(jobs,job) end
   steps+=1;assert(steps<100000,'scheduler did not settle')
  end
  if not done or not done() then now=target end
 end
 local function run(fn,timeout)
  local result
  spawn(function() result=table.pack(fn()) end)
  advance(timeout or 10,function() return result~=nil end)
  assert(result,'worker did not finish before timeout')
  return table.unpack(result,1,result.n)
 end
 local State={MinimumBidEnabled=options.enabled~=false,MinimumStartingBid=options.minimum or 100,
  Farming=options.farming~=false,AutoBid=true,PauseAuction=options.pauseEnabled~=false,AutoCompleteIndex=options.index==true,
  AutoPickupWonItems=options.pickupEnabled==true,LostFoundUnloader=options.lostFoundEnabled==true,
  RotateUnavailableAuctions=options.rotating==true,
  SelectedArea=options.area or 'Area A',SelectedAuction=options.garageName or 'Preferred'}
 local RunIds={Farming=1,LostFound=1}
 local HubDestroyed=false
 local garage=object('Model',options.garageName or 'Preferred',options.attributes or {})
 if options.opening~=nil then garage.attributes.StartingBid=options.opening end
 if options.perfect then garage.attributes.PerfectBidEnabled=true end
 local outline=object('Highlight','SpotOutline');outline.Enabled=options.outline==true
 garage.children={object('Folder','Floorspace',nil,{object('Model','Item',nil,{outline})})}
 local container=object('Frame','Auction')
 local bidButton=object('TextButton','BidButton')
 container.children={bidButton};bidButton.Parent=container
 local perfectZone=object('Frame','PerfectBidZone')
 perfectZone.Parent=container;perfectZone.Visible=options.perfect==true
 perfectZone.AbsolutePosition={X=100,Y=100};perfectZone.AbsoluteSize={X=14.4,Y=20}
 table.insert(container.children,perfectZone)
 local uiOpen=true
 local buttonReady=true
 local ThisHubInstance={ActiveAuctionAreaOpen=true,ActiveAuctionAreaGarage=garage,IndexAuctionSerial=1,
  AuctionSnapshots={},FarmFallbackMissingSince={},FarmEntryRetryAfter={},FarmCompletedInstances={},
  PickupStartSerial=0,AuctioneerSoldSerial=0}
 -- Quest travel is idle in these auction/filter scenarios.
 function ThisHubInstance.QuestTravelPending() return false end
 local AuctionWonSerial=0
 local PendingGarageEntry={Garage=garage}
 local FarmingCompletedGarage
 local FarmingCurrentGarage=garage
 local FarmingBidGarage=garage
 local FarmingWaitingGarage=garage
 local FarmingBidRunId=1
 local FarmingVehicleMonitorSerial=0
 local FarmingPausedForFullVehicle=false
 local NetWorthRejectedGarages={}
 local FarmingPreferredAuction
 local ToggleObjects={}
 local function IsVehicleFull() return false end
 local function StartFarmingVehicleFullMonitor() end
 local PauseWatcherStarted=false
 local counts={bids=0,pauses=0,resumes=0,leaves=0,entries=0,position=0,teleports=0,pickupCancels=0,pendingPickupCancels=0}
 local bidRecords,pauseRecords={},{}
 local perfectProof
 local notifications={}
 local enterRecords={}
 local pickupPending
 local lostFoundPending
 local lostFoundVisits={}
 local lostFoundVisited={}
 local pausedUI=options.pausedUI==true
 local pickupBegins={}
 local pickupCaptures={}
 function ThisHubInstance.CapturePickupGarage(g,serial) table.insert(pickupCaptures,{garage=g,serial=serial}) end
 function ThisHubInstance.BeginWonPickup(g,serial)
  if State.AutoPickupWonItems then
   pickupPending={garage=g,serial=serial};table.insert(pickupBegins,pickupPending)
  end
 end
 function ThisHubInstance.BeginPostAuctionLostFound(g,serial)
  local completed=ThisHubInstance.AuctionCompletion
  if not State.LostFoundUnloader or State.AutoPickupWonItems or not completed
   or completed.garage~=g or completed.serial~=serial or serial~=ThisHubInstance.IndexAuctionSerial then return false end
  if lostFoundVisited[completed] then return lostFoundPending~=nil end
  lostFoundVisited[completed]=true
  lostFoundPending={garage=g,serial=serial,runId=RunIds.LostFound}
  table.insert(lostFoundVisits,lostFoundPending)
  return true
 end
 function ThisHubInstance.PostAuctionLostFoundBusy()
  if lostFoundPending and (HubDestroyed or not State.LostFoundUnloader or State.AutoPickupWonItems
   or lostFoundPending.serial~=ThisHubInstance.IndexAuctionSerial or lostFoundPending.runId~=RunIds.LostFound) then lostFoundPending=nil end
  return lostFoundPending~=nil
 end
 function ThisHubInstance.GetPickupAuctionArea(g)
  return g.Name:match('^Admin Storage Unit %d+$') and 'Admin Event' or State.SelectedArea
 end
 function ThisHubInstance.PickupBusy() return pickupPending~=nil end
 function ThisHubInstance.PickupOwnsItems() return pickupPending~=nil end
 function ThisHubInstance.CancelWonPickup() pickupPending=nil;ThisHubInstance.PickupPauseStage=nil;counts.pickupCancels+=1 end
 function ThisHubInstance.CancelPendingWonPickup(g,serial)
  assert(not pickupPending,'unresolved-result recovery tried to cancel confirmed pickup')
  assert(g==garage and serial==ThisHubInstance.IndexAuctionSerial,'recovery cancelled another auction')
  counts.pendingPickupCancels+=1
  ThisHubInstance.PickupPauseStage=nil
  return true
 end
 function ThisHubInstance.RebindWonPickup() return pickupPending~=nil or #pickupCaptures>0 end
 local function GetAuctionContainer() container.Visible=uiOpen;bidButton.Visible=buttonReady;return container end
'''+auction_ui+r'''
 local function GetGaragePrompt(g) return g.prompt end
 local function Notify(title,message) table.insert(notifications,{title=title,message=message}) end
 local function UpdateAutoBidStatus() end
 local function TeleportToBidEntrySquare() end
 local function TeleportToSelectedLostFound() end
 local function GetRoot() return options.root end
 local function WasNetWorthRejected() return false end
 local BidEvent={FireServer=function(_,...)
  local args=table.pack(...)
  local kind,g,proof=args[1],args[2],args[3]
  assert(kind==nil or kind=='PerfectBid','unexpected auction bid protocol')
  counts.bids+=1;table.insert(bidRecords,{kind=kind,garage=g,proof=proof,at=now,argumentCount=args.n,thread=coroutine.running()})
  if options.deactivateAfterBid then bidButton.Active=false end
  if options.onBid then options.onBid(counts.bids,ThisHubInstance.ActiveAuctionAreaGarage) end
 end}
 local RequestAuctionPause={FireServer=function(_,shouldPause)
  assert(type(shouldPause)=='boolean')
  if not shouldPause then
   counts.resumes+=1
   if not options.ignoreResume then
    pausedUI=false
    if options.disableWhilePaused then bidButton.Active=true end
   end
   return
  end
  table.insert(pauseRecords,{at=now,bid=counts.bids,thread=coroutine.running()})
  if options.onPause then options.onPause() end
  counts.pauses+=1
  if not options.ignorePause then
   pausedUI=true
   if options.disableWhilePaused then bidButton.Active=false end
   if not options.holdPause then
    local attempt=counts.pauses
    task.delay(.12,function() if counts.pauses==attempt then pausedUI=false end end)
   end
  end
 end}
 function ThisHubInstance.EnsureBidPosition(forBid)
  counts.position+=1
  -- The geometry suite exercises the real return to the auction zone.
  local stage=ThisHubInstance.NextAuctionPauseStage
  if forBid and stage and stage.rebidRequested then
   ThisHubInstance.ConsumePauseForRebid(stage)
   ThisHubInstance.NextAuctionPauseStage=nil
  end
  if options.onPosition then options.onPosition(State,ThisHubInstance) end
 end
 function ThisHubInstance.SetToggle(key,value) State[key]=value end
 function ThisHubInstance.SetAutoBid(value) State.AutoBid=value end
 function ThisHubInstance.IsFarmGarageAvailable(g) return not ThisHubInstance.FarmCompletedInstances[g] end
 function ThisHubInstance.IsOwnAuctionDrop() return true end
 local function CanAffordGarage() return true end
 local function TeleportToGarage(g)
  counts.teleports+=1
  if options.onTeleport then return options.onTeleport(g,State,ThisHubInstance) end
  return options.teleport==true
 end
 function ThisHubInstance.ScanFarmAuctions(area)
  assert(area==State.SelectedArea,'farmer escaped selected area')
  return {entries=options.entries or {}}
 end
 local leaveRemote={IsA=function(_,kind) return kind=='RemoteFunction' end}
 local updateEvent={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=signal()}
 local toggleEvent={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=signal()}
 local soldEvent={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=signal()}
 local pickupEvent={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=signal()}
 local wonEvent={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=signal()}
 local LocalPlayer=object('Player','TestPlayer',{PerfectBidUnlocked=options.perfect==true})
 LocalPlayer.UserId=123
 local otherPlayer=object('Player','OtherPlayer');otherPlayer.UserId=456
 local Players={FindFirstChild=function(_,name)
  if name==LocalPlayer.Name then return LocalPlayer elseif name==otherPlayer.Name then return otherPlayer end
 end,GetPlayerByUserId=function(_,id)
  if id==LocalPlayer.UserId then return LocalPlayer elseif id==otherPlayer.UserId then return otherPlayer end
 end}
 local function TrackConnection(connection) return connection end
 function leaveRemote:InvokeServer()
  counts.leaves+=1
  local reply=options.replies and options.replies[counts.leaves] or {result=true,close=true}
  if reply.delay then task.wait(reply.delay) end
  if reply.disable then State.MinimumBidEnabled=false end
  if reply.close then uiOpen=false end
  if reply.serverClose then toggleEvent.OnClientEvent:Fire(false) end
  if reply.run then reply.run(State,ThisHubInstance) end
  return reply.result
 end
 local AuctionEvents={FindFirstChild=function(_,name)
  if name=='LeaveAuction' and not options.noRemote then return leaveRemote end
  if name=='UpdateCurrentWinningBid' and not options.noBidUpdate then return updateEvent end
  if name=='ToggleAuctionArea' then return toggleEvent end
  if name=='AuctionPickupStart' and not options.noPickup then return pickupEvent end
 end}
 local UIEvents={FindFirstChild=function(_,name)
  if name=='NPCChat' and not options.noChat then return soldEvent end
  if name=='Notify' then return wonEvent end
 end}
 local perfectClient={press=function() return perfectProof end}
 local perfectModule=object('ModuleScript','PerfectBidClient')
 local utils=object('Folder','Utils',nil,{perfectModule});perfectModule.Parent=utils
 local modules=object('Folder','Modules',nil,{utils});utils.Parent=modules
 local ReplicatedStorage={FindFirstChild=function(_,name)
  if name=='Modules' then return modules end
  if name=='Events' then return {FindFirstChild=function(_,child)
   if child=='Auction' then return AuctionEvents end
   if child=='UI' then return UIEvents end
  end} end
 end}
 local function require(module)
  assert(module==perfectModule,'unexpected module dependency')
  return perfectClient
 end
 local workspace={GetServerTimeNow=function() return 100+now end}
 local frameStep={Wait=function() return task.wait(1/60) end}
 local RunService={Heartbeat=frameStep,RenderStepped=frameStep,PreRender=frameStep}
 local game={GetService=function(_,name)
  if name=='ReplicatedStorage' then return ReplicatedStorage end
  if name=='RunService' then return RunService end
  error('unexpected game service '..tostring(name))
 end}
 local ActualFarmGarage
 local function FarmGarage(name,area,runId,g)
  assert(not AuctionIsOpen() and not ThisHubInstance.ActiveAuctionAreaOpen,'entered another garage before leaving')
  counts.entries+=1;table.insert(enterRecords,{name=name,area=area,garage=g})
  if options.actualFarm then return ActualFarmGarage(name,area,runId,g) end
  State.Farming=false
  return 'finished'
 end
 local FarmingPage={}
 local pickupToggle,farmingToggle,rotationToggle
 local function CreateToggle(page,label,key,callback)
  assert(page==FarmingPage)
  if key=='AutoPickupWonItems' then pickupToggle=callback
  elseif key=='Farming' then farmingToggle=callback
  elseif key=='RotateUnavailableAuctions' then rotationToggle=callback
  else error('unexpected lifecycle toggle '..key) end
 end
'''+core+completion+events+rotation+gate+bid+auto_control+next_garage+pause+sold_pickup+won_notification+leave+wait+route+actual_farm_garage+farm+stop_workers+pickup_toggle+farming_toggle+rotation_toggle+r'''
 -- Pause visibility is an independent UI observation; exercise the real
 -- transition gate without recreating the pause-label GUI in this harness.
 ThisHubInstance.IsPickupAuctionPaused=function() return pausedUI,true end
 ThisHubInstance.ObserveAuctionWinUI=function() end
 -- Connect the real visible switch, headless state API and backend callbacks.
 -- Only simulated UI primitives and click signals stand in for Roblox.
 local controls={}
 if options.menu then
  State.AutoBid=false;State.PauseAuction=false
  local HubEnvironment={__SyndicateTestGuiHeadless=true}
  ThisHubInstance.ToggleCallbacks={};ThisHubInstance.State=State
  local function New() return {} end
  local UDim2={new=function() return {} end,fromOffset=function() return {} end}
  local Color3={fromRGB=function() return {} end}
  local Backend=ThisHubInstance
  local gui={Parent=true,Enabled=true}
  local root={Visible=true}
  local farming=FarmingPage
  local rowSpecs,toggleDraws={},{}
  local function row(_,name,description)
   local r={name=name};rowSpecs[r]={description={Text=description}}
   controls[name]=rowSpecs[r]
   return r
  end
  local function button()return {Activated=signal()} end
  local function frame()return {} end
  local function connect(event,callback)event:Connect(callback)end
  local function notify(message)error(message)end
'''+toggle_api+pause_registration+toggle_controls+frontend_binding+frontend_switches+r'''
 end
 if options.opening~=nil then
  updateEvent.OnClientEvent:Fire(options.opening,'Starting',nil,options.opening+10,garage)
 end
 return {state=State,hub=ThisHubInstance,garage=garage,outline=outline,container=container,button=bidButton,controls=controls,
  player=LocalPlayer,otherPlayer=otherPlayer,perfectZone=perfectZone,bidRecords=bidRecords,pauseRecords=pauseRecords,
  setPerfectProof=function(value) perfectProof=value end,
  counts=counts,notifications=notifications,records=enterRecords,advance=advance,run=run,task=task,
  bid=StartAutoBidLoop,pause=StartPauseAuctionWatcher,farm=function() StartFarming(1) end,
  actualEntry=function(g,name) return ActualFarmGarage(name or State.SelectedAuction,State.SelectedArea,1,g) end,
  check=function() return ThisHubInstance.CheckAuctionFilters(garage,1) end,
  checkMinimum=function() return ThisHubInstance.CheckMinimumBidAuction(garage,1) end,
  checkIndex=function() return ThisHubInstance.CheckIndexAuction(garage,1) end,
  wait=function() return WaitForAuctionFinished(1,0,0,0) end,
  waitCurrent=function() return WaitForAuctionFinished(1,ThisHubInstance.PickupStartSerial,ThisHubInstance.AuctioneerSoldSerial,AuctionWonSerial) end,
  completed=function() return FarmingCompletedGarage end,
  close=function(server) uiOpen=false;if server then toggleEvent.OnClientEvent:Fire(false) end end,
  open=function() uiOpen=true end,
  pausedUI=function(value) pausedUI=value end,
  update=function(...) updateEvent.OnClientEvent:Fire(...) end,
  toggle=function(...) toggleEvent.OnClientEvent:Fire(...) end,
  sold=function() soldEvent.OnClientEvent:Fire(object('Model','Auctioneer'),'Sold to TestPlayer','Chat') end,
  chat=function(...) soldEvent.OnClientEvent:Fire(...) end,
  pickup=function(...) pickupEvent.OnClientEvent:Fire(...) end,
  won=function() wonEvent.OnClientEvent:Fire('Auction won!') end,
  banner=function() return ThisHubInstance.ObserveAuctionCompletion('banner',ThisHubInstance.ActiveAuctionAreaGarage) end,
  rawOpen=function() return uiOpen end,
  effectiveOpen=AuctionIsOpen,effectiveBid=GetBidButton,
  runIds=RunIds,
  ready=function(value) buttonReady=value end,
  pickupBegins=pickupBegins,pickupCaptures=pickupCaptures,lostFoundVisits=lostFoundVisits,
  finishLostFound=function() lostFoundPending=nil end,
  togglePickup=function(enabled) State.AutoPickupWonItems=enabled;pickupToggle(enabled) end,
  finishPickup=function() ThisHubInstance.FinishedWonPickup=pickupPending;pickupPending=nil end,
  pendingPickup=function() return pickupPending end,
  toggleFarming=function(enabled) State.Farming=enabled;farmingToggle(enabled) end,
  toggleRotation=function(enabled) State.RotateUnavailableAuctions=enabled;rotationToggle(enabled) end,
  stopFarmingWorkers=function(preserve) ThisHubInstance.StopFarmingWorkers(preserve) end,
  farmTargets=function() return FarmingCurrentGarage,FarmingBidGarage,FarmingWaitingGarage end,
  stop=function() HubDestroyed=true end,
  now=function() return now end}
end

-- Keep sending and acknowledgement independent. Only scenarios that require
-- an accepted bid get a delayed winning-bid update from this helper.
local function acceptedFixture(options,firstAccepted)
 local f=fixture(options)
 f.toggle(true,f.garage)
 options.onBid=function(number,garage)
  if number<(firstAccepted or 1) then return end
  local amount=200+number*10
  f.task.delay(.03,f.update,amount,'Bidding',f.player,amount+10,garage)
 end
 return f
end

-- Capture the order at the remotes. Equal scheduler timestamps alone could
-- hide a task.defer or another worker dispatching the pause after the fact.
local function paired(f,i)
 local bid,pause=f.bidRecords[i],f.pauseRecords[i]
 assert(bid and pause and pause.bid==i and pause.at==bid.at and pause.thread==bid.thread,
  'bid '..i..' did not send its pause in the same call, in order')
end

if fixture({opening=100}).hub.TryAuctionBid then
 for _,first in ipairs({'Pause Auction','Auto Bid'}) do
  for _,ignored in ipairs({false,true}) do
   local f=fixture({menu=true,opening=100,ignorePause=ignored,holdPause=true,farming=false})
   f.toggle(true,f.garage)
   local pause=f.controls['Pause Auction']
   local original=pause.description.Text
   assert(not f.state.AutoBid and not f.state.PauseAuction)
   f.controls[first].control.Activated:Fire()
   f.advance(.05)
   if first=='Auto Bid' then
    assert(f.counts.bids==1 and f.counts.pauses==0)
    f.button.Active=false;f.update(110,'Bidding',f.player,120,f.garage);f.advance(1)
    assert(f.counts.pauses==0)
    pause.control.Activated:Fire()
   else
    assert(f.counts.bids==0)
    f.controls['Auto Bid'].control.Activated:Fire();f.advance(0)
    paired(f,1)
    f.advance(.04)
    f.button.Active=false;f.update(110,'Bidding',f.player,120,f.garage)
   end
   f.advance(.4)
   assert(f.state.AutoBid and f.state.PauseAuction and f.counts.bids==1 and f.counts.pauses==1,
    'visible controls did not send one bid and one pause in order '..first)
   assert(pause.description.Text:find(ignored and 'Pause sent' or 'Pause confirmed',1,true),pause.description.Text)
   f.advance(3.5)
   assert(f.counts.pauses==(ignored and 3 or 1) and f.counts.bids==1)
   if ignored then assert(pause.description.Text:find('did not confirm',1,true),pause.description.Text) end
   pause.control.Activated:Fire();f.advance(.4)
   assert(not f.state.PauseAuction and f.state.AutoBid and pause.description.Text==original)
   f.stop()
  end
 end
 print('PASS menu clicks in both orders drive the real pause callback, bounded retries and live status')
 do
  local f=fixture({menu=true,opening=100,ignorePause=true,perfect=true,noBidUpdate=true,enabled=false})
  f.toggle(true,f.garage)
  f.controls['Pause Auction'].control.Activated:Fire()
  f.controls['Auto Bid'].control.Activated:Fire()
  f.advance(0)
  paired(f,1)
  assert(f.bidRecords[1].argumentCount==0 and f.counts.bids==1 and f.counts.pauses==1)
  f.advance(.49)
  assert(#f.pauseRecords==1 and not f.hub.HasPauseDestination())
  f.advance(.06)
  assert(#f.pauseRecords==2 and f.pauseRecords[2].at>=.5 and f.pauseRecords[2].at<=.55)
  f.advance(.94)
  assert(#f.pauseRecords==2)
  f.advance(.11)
  assert(#f.pauseRecords==3 and f.pauseRecords[3].at>=1.5 and f.pauseRecords[3].at<=1.6)
  f.advance(5)
  assert(f.counts.pauses==3 and f.counts.bids==1 and not f.hub.HasPauseDestination()
   and f.counts.entries==0 and f.counts.teleports==0 and not f.hub.AuctionCompletion)
  f.stop()
 end
 print('PASS real menu starts an instant bid and pause with no bidder event, then retries only the pause twice')

 do
  local f=fixture({menu=true,opening=100,ignorePause=true,farming=false})
  f.toggle(true,f.garage)
  f.controls['Auto Bid'].control.Activated:Fire();f.advance(.04)
  f.button.Active=false
  f.controls['Pause Auction'].control.Activated:Fire();f.advance(.85)
  assert(f.counts.bids==1 and f.counts.pauses==0,'late enable treated a prior unconfirmed bid as new')
  f.update(110,'Bidding',f.player,120,f.garage);f.advance(.05)
  assert(f.counts.bids==1 and f.counts.pauses==1,'late enable stranded the existing leading bid')
  f.controls['Pause Auction'].control.Activated:Fire();f.advance(2)
  assert(f.counts.pauses==1,'pending retries survived disabling Pause in the menu')
  f.stop()
 end
 print('PASS late menu enable waits for proof of the existing bid and disabling Pause cancels retries')

 for _,worker in ipairs({'bid','pause'}) do
  local f=acceptedFixture({opening=100,perfect=true,farming=false,pauseEnabled=false})
  -- Load the game client before the first eligible hit. The simulated scheduler
  -- does not execute task.spawn(require) until we explicitly advance it.
  f.hub.TryAuctionBid(f.button,false);f.advance(.04)
  assert(f.counts.bids==0 and f.counts.position==0)
  local proof=table.freeze({start=99,stamp=100+f.now()})
  f.setPerfectProof(proof);f.state.PauseAuction=true
  f[worker]();f.advance(0)
  paired(f,1)
  local sent=f.bidRecords[1]
  assert(sent.argumentCount==3 and sent.kind=='PerfectBid' and sent.garage==f.garage and sent.proof==proof,
   worker..' changed the ready perfect proof or used the wrong garage/protocol')
  f.advance(.5)
  assert(f.counts.bids==1 and f.counts.pauses==1)
  f.stop()
 end
 print('PASS both workers forward an already-ready perfect hit and pause in the same call')

 for _,first in ipairs({'bid','pause'}) do
  for _,inactive in ipairs({false,true}) do
   local f=acceptedFixture({opening=100,perfect=true,deactivateAfterBid=inactive})
   f[first]();f[first=='bid' and 'pause' or 'bid']();f.advance(0)
   paired(f,1)
   assert(f.bidRecords[1].argumentCount==0 and f.bidRecords[1].at==0 and f.button.Active==not inactive,
    'waited for perfect timing or missed a disabled button')
   f.advance(.1);f.setPerfectProof(table.freeze({start=99,stamp=100+f.now()}));f.advance(.7)
   assert(f.counts.bids==1 and f.counts.pauses==1,'workers raced on a later hit: '..first)
   f.stop()
  end
 end
 print('PASS both worker orders pause once even when BID disables or a perfect hit arrives later')

 for _,approved in ipairs({false,true}) do
  local f=acceptedFixture({opening=99,perfect=true,index=true,pauseEnabled=false})
  if approved then
   f.hub.IndexApprovedGarage=f.garage
   f.hub.IndexApprovedSerial=f.hub.IndexAuctionSerial
   f.hub.IndexApprovedRunId=f.runIds.Farming
  end
  f.hub.TryAuctionBid(f.button,false);f.advance(.03)
  f.setPerfectProof(table.freeze({start=99,stamp=100+f.now()}))
  f.state.PauseAuction=true;f.bid();f.pause();f.advance(.15)
  if approved then paired(f,1);assert(f.bidRecords[1].kind=='PerfectBid') end
  assert(f.counts.bids==(approved and 1 or 0),'perfect readiness bypassed minimum/index OR eligibility')
  assert(f.counts.pauses==(approved and 1 or 0),'rejected perfect bid paused the auction')
  f.stop()
 end
 print('PASS perfect bids preserve the real minimum-price and current-index approval gate')

 for _,disabled in ipairs({'locked','garage'}) do
  local f=fixture({opening=100,perfect=true})
  if disabled=='locked' then f.player.attributes.PerfectBidUnlocked=false
  else f.garage.attributes.PerfectBidEnabled=false;f.perfectZone.Visible=false end
  f.bid();f.advance(.1)
  assert(f.counts.bids==1 and f.bidRecords[1].kind==nil and f.bidRecords[1].proof==nil,
   disabled..' ordinary auction no longer bids normally')
  f.stop()
 end
 print('PASS locked and disabled perfect bidding retain the ordinary remote protocol')

 local function zoneMode(f,mode)
  local zone=f.perfectZone
  for i=#f.container.children,1,-1 do
   if f.container.children[i]==zone then table.remove(f.container.children,i) end
  end
  zone.Parent=f.container
  zone.Visible=mode~='hidden'
  zone.AbsoluteSize={X=mode=='zeroWidth' and 0 or 14.4,Y=mode=='zeroHeight' and 0 or 20}
  if mode=='missing' then zone.Parent=nil else table.insert(f.container.children,zone) end
 end
 local function ordinary(record,reason)
  assert(record and record.argumentCount==0 and record.kind==nil and record.garage==nil and record.proof==nil,
   reason..' did not use the zero-argument ordinary bid protocol')
 end

 -- BID can activate several frames before the zone is mounted and laid out.
 -- A premature ordinary bid disables BID, so this must be the very first send.
 for _,first in ipairs({'ordinary','admin'}) do
  local f=acceptedFixture({opening=100,perfect=true,deactivateAfterBid=true,pauseEnabled=first=='admin',
   area=first=='admin' and 'Admin Event' or 'Area A'})
  zoneMode(f,'missing')
  f.bid();f.pause()
  f.advance(.14);zoneMode(f,'hidden');f.advance(.08);zoneMode(f,'zeroWidth');f.advance(.12)
  assert(f.counts.bids==0 and f.counts.pauses==0 and f.counts.position==0,
   'regular bid beat the first perfect window during farming: '..first)
  zoneMode(f,'visible');f.advance(.35)
  assert(f.counts.bids==0,'a visible zone did not get time to reach the target')
  local proof=table.freeze({start=100.33,stamp=100+f.now()})
  f.setPerfectProof(proof);f.advance(.18)
  local sent=f.bidRecords[1]
  assert(f.counts.bids==1 and sent.kind=='PerfectBid' and sent.garage==f.garage and sent.proof==proof)
  assert(f.counts.pauses==0)
  f.stop()
 end
 print('PASS delayed perfect zone wins the first farming bid with Pause OFF and in Admin Event')

 for _,enabled in ipairs({true,false}) do
  local f=acceptedFixture({perfect=true,opening=100,deactivateAfterBid=true,pauseEnabled=false})
  zoneMode(f,'missing')
  local controller=object('ScreenGui','UIControllerGui',nil,{f.container,f.perfectZone})
  controller.Enabled=true;f.container.Parent=controller;f.perfectZone.Parent=controller
  local template=object('Frame','PerfectBidZone')
  template.Parent=f.container;template.Visible=false;template.AbsoluteSize={X=0,Y=0}
  table.insert(f.container.children,template)
  if not enabled then f.garage.attributes.PerfectBidEnabled=nil end
  f.pause();f.bid();f.advance(.89)
  assert(f.counts.bids==0 and f.counts.pauses==0,'sibling mount masked by hidden template')
  local proof=table.freeze({start=100.05,stamp=100+f.now()})
  f.setPerfectProof(proof);f.advance(.18)
  assert(f.counts.bids==1 and f.bidRecords[1].proof==proof and f.counts.pauses==0,
   'live sibling zone did not take priority')
  f.stop()
 end
 print('PASS button grandparent mount works outside the bidding panel even with a hidden template')

 for _,mode in ipairs({'missing','hidden','zeroWidth','zeroHeight'}) do
  local f=acceptedFixture({opening=100,perfect=true,deactivateAfterBid=true,pauseEnabled=false})
  zoneMode(f,mode);f.bid();f.pause()
  f.advance(.11)
  local proof=table.freeze({start=100.01,stamp=100+f.now()})
  f.setPerfectProof(proof);f.advance(.17)
  assert(f.counts.bids==1 and f.bidRecords[1].proof==proof and f.bidRecords[1].garage==f.garage
   and f.counts.pauses==0,'missed current client hit during '..mode..' layout')
  f.stop()
 end
 print('PASS confirmed garage accepts a fresh client hit during layout without waiting for dimensions')

 do
  local f=acceptedFixture({opening=100,perfect=true,deactivateAfterBid=true,pauseEnabled=false})
  zoneMode(f,'missing');f.bid();f.pause();f.advance(.28)
  zoneMode(f,'visible')
  local proof=table.freeze({start=100.08,stamp=100+f.now()})
  f.setPerfectProof(proof);f.advance(.03);f.setPerfectProof(nil);f.advance(.12)
  assert(f.counts.bids==1 and f.bidRecords[1].proof==proof and f.counts.pauses==0,
   'first rendered hit after a late mount was discarded')
  f.stop()
 end
 print('PASS first frame of a late mounted zone counts even for a one-frame hit')

 do
  local f=acceptedFixture({opening=100,perfect=true,deactivateAfterBid=true,pauseEnabled=false})
  f.bid();f.pause();f.advance(1.65)
  assert(f.counts.bids==0,'visible bar fell back before the hit window')
  f.advance(.27)
  assert(f.counts.bids==1 and f.counts.pauses==0,'stalled visible client never recovered')
  ordinary(f.bidRecords[1],'stalled client')
  f.stop()
 end
 print('PASS visible bar with no hits has a bounded wait and one shared ordinary bid')

 do
  local f=acceptedFixture({opening=100,perfect=true,deactivateAfterBid=true,pauseEnabled=false})
  zoneMode(f,'missing')
  f.pause();f.bid();f.advance(.43)
  f.update(110,'Bidding',f.otherPlayer,120,f.garage)
  f.setPerfectProof(table.freeze({start=100.05,stamp=100.42}));f.advance(.15)
  assert(f.counts.bids==0,'opponent update reused the previous timer or sample')
  local proof=table.freeze({start=100.50,stamp=100+f.now()})
  f.setPerfectProof(proof);f.advance(.13)
  assert(f.counts.bids==1 and f.bidRecords[1].proof==proof and f.counts.pauses==0)
  f.stop()
 end
 print('PASS rival resets a pending ordinary fallback and invalidates earlier samples')

 do
  local f=fixture({perfect=true,enabled=false,pauseEnabled=false})
  f.toggle(true,f.garage);f.bid();f.advance(.06)
  f.setPerfectProof({start=100.02,stamp=100+f.now()});f.advance(.35)
  assert(f.counts.bids==1 and f.bidRecords[1].kind=='PerfectBid')
  local other=object('Model','Other garage',{PerfectBidEnabled=true})
  f.toggle(false,f.garage);zoneMode(f,'missing');f.toggle(true,other)
  f.setPerfectProof({start=100.02,stamp=100+f.now()+.01});f.advance(.29)
  assert(f.counts.bids==1,'old window leaked across garage transition')
  local proof={start=100.45,stamp=100+f.now()}
  f.setPerfectProof(proof);f.advance(.05)
  assert(f.counts.bids==2 and f.bidRecords[2].garage==other and f.bidRecords[2].proof==proof)
  f.stop()
 end
 print('PASS sequential farming ignores a recent previous-garage hit and reacquires the new one')

 for _,mode in ipairs({'hidden','missing','zeroWidth','zeroHeight'}) do
  for _,first in ipairs({'bid','pause'}) do
   local f=acceptedFixture({opening=100,perfect=true,deactivateAfterBid=true})
   zoneMode(f,mode)
   f.setPerfectProof(table.freeze({start=99,stamp=100}))
   f[first]();f[first=='bid' and 'pause' or 'bid']();f.advance(.69)
   assert(f.player.attributes.PerfectBidUnlocked and f.garage.attributes.PerfectBidEnabled,
    'unusable-zone fixture must retain both perfect-bid flags')
   assert(f.counts.bids==1 and f.counts.pauses==1 and not f.button.Active,
    mode..' zone stalled or duplicated the ordinary bid/pause receipt: '..first)
   ordinary(f.bidRecords[1],mode..' zone')
   paired(f,1);assert(f.bidRecords[1].at==0,'classic pause waited for the missing zone')
   assert(f.hub.GetPendingAuctionBid()==nil,'completed ordinary pause kept a reusable receipt')
   f.stop()
  end
 end
 print('PASS hidden, missing and zero-sized perfect zones use one ordinary bid and one pause in both worker orders')

 for _,mode in ipairs({'hidden','missing','zeroWidth','zeroHeight'}) do
  local f=fixture({opening=100,perfect=true,pauseEnabled=false})
  zoneMode(f,mode);f.bid();f.advance(.55)
  assert(f.counts.bids==1,mode..' zone did not begin ordinary bidding')
  ordinary(f.bidRecords[1],mode..' initial fallback')
  assert(f.bidRecords[1].at>=.5 and f.bidRecords[1].at<.55,'wrong missing-zone grace with Pause off')
  zoneMode(f,'visible');f.advance(.3)
  assert(f.counts.bids==1,'returning '..mode..' zone sent an ordinary bid while waiting for perfect timing')
  local proof=table.freeze({start=99,stamp=100+f.now()})
  f.setPerfectProof(proof);f.advance(.05)
  local sent=f.bidRecords[2]
  assert(f.counts.bids==2 and sent.argumentCount==3 and sent.kind=='PerfectBid'
   and sent.garage==f.garage and sent.proof==proof,
   'returning '..mode..' zone did not resume the exact perfect-bid request')
  zoneMode(f,mode);f.advance(.55)
  assert(f.counts.bids==3,'disappearing '..mode..' zone did not resume ordinary bidding')
  ordinary(f.bidRecords[3],mode..' repeated fallback')
  f.stop()
 end
 print('PASS each unusable-zone state switches to perfect timing on return and back to ordinary bidding without retoggling')

 for _,guard in ipairs({'minimum','index','pickup','indexOverride'}) do
  local index=guard=='index' or guard=='indexOverride'
  local f=acceptedFixture({opening=guard=='pickup' and 100 or 99,perfect=true,index=index})
  zoneMode(f,'missing')
  if guard=='indexOverride' then
   f.hub.IndexApprovedGarage=f.garage
   f.hub.IndexApprovedSerial=f.hub.IndexAuctionSerial
   f.hub.IndexApprovedRunId=f.runIds.Farming
  elseif guard=='pickup' then
   f.hub.PickupPauseBidAllowed=function() return false end
  end
  f.bid();f.pause();f.advance(.69)
  local expected=guard=='indexOverride' and 1 or 0
  assert(f.counts.bids==expected and f.counts.pauses==expected,
   'ordinary fallback changed '..guard..' eligibility or pause ordering')
  if expected==1 then ordinary(f.bidRecords[1],'index-approved fallback') end
  if guard=='pickup' then
   f.hub.PickupPauseBidAllowed=function() return true end
   f.advance(.69)
   assert(f.counts.bids==1 and f.counts.pauses==1,'ordinary fallback failed to resume after the pickup gate cleared')
   ordinary(f.bidRecords[1],'pickup-gated fallback')
  end
  f.stop()
 end
 do
  local f=fixture({opening=100,perfect=true,onPosition=function(state) state.MinimumStartingBid=101 end})
  zoneMode(f,'hidden');f.bid();f.pause();f.advance(.69)
  assert(f.counts.position>0 and f.counts.bids==0 and f.counts.pauses==0,
   'ordinary fallback bypassed a minimum-price change during positioning')
  f.stop()
 end
 print('PASS ordinary fallback preserves minimum/index OR approval, pickup gating and final eligibility rechecks')

 for _,mode in ipairs({'hidden','missing'}) do
  local f=fixture({opening=100,perfect=true,enabled=false,farming=false,pauseEnabled=false})
  f.hub.ActiveAuctionAreaGarage=nil
  zoneMode(f,mode);f.bid();f.advance(.55)
  assert(f.counts.bids==1,'unknown garage stalled ordinary bidding with a '..mode..' perfect zone')
  ordinary(f.bidRecords[1],'unknown-garage '..mode..' fallback')
  f.stop()
 end
 do
  local f=fixture({opening=100,perfect=true,enabled=false,farming=false,pauseEnabled=false})
  f.hub.ActiveAuctionAreaGarage=nil
  f.bid();f.advance(.03)
  f.setPerfectProof(table.freeze({start=99,stamp=100+f.now()}));f.advance(.1)
  assert(f.counts.bids==0,'visible perfect zone with unknown garage fell through to an ordinary/wrong-target bid')
  f.toggle(true,f.garage);f.advance(.02)
  local proof=table.freeze({start=99,stamp=100+f.now()})
  f.setPerfectProof(proof);f.advance(.05)
  assert(f.counts.bids==1 and f.bidRecords[1].kind=='PerfectBid'
   and f.bidRecords[1].garage==f.garage and f.bidRecords[1].proof==proof,
   'visible perfect zone did not resume after the scoped garage event')
  f.stop()
 end
 print('PASS unknown garage allows time for a scoped perfect bid before ordinary fallback')

 for _,kind in ipairs({'instance','name','id'}) do
  local f=acceptedFixture({opening=100,perfect=true,holdPause=true},2)
  f.pause();f.advance(.03)
  paired(f,1)
  local winner=kind=='instance' and f.otherPlayer or kind=='name' and f.otherPlayer.Name or f.otherPlayer.UserId
  f.update(110,'Bidding',winner,120,f.garage);f.advance(.22)
  assert(f.counts.bids==1 and f.counts.resumes==1 and f.counts.pauses==1,'rival failed to release: '..kind)
  f.advance(.2)
  paired(f,2)
  assert(f.counts.bids==2 and f.counts.pauses==2,'rebid waited for a perfect hit: '..kind)
  f.stop()
 end
 print('PASS a rival during the first pause releases it, then rebids and pauses without a perfect hit')

 do
  local f=fixture({opening=100,perfect=true,ignorePause=true})
  f.toggle(true,f.garage);f.bid();f.pause();f.advance(.04)
  paired(f,1)
  assert(f.hub.SetAutoBid(false),'actual Auto Bid setter did not stop')
  f.button.Active=false;f.advance(2)
  assert(f.counts.bids==1 and f.counts.pauses==1 and not f.hub.HasPauseDestination(),
   'cancelled pause kept retrying')
  assert(f.hub.SetAutoBid(true),'actual Auto Bid setter did not restart')
  f.advance(.3)
  assert(f.counts.bids==1 and f.counts.pauses==1,'restart revived a cancelled pause')
  f.button.Active=true;f.advance(.1)
  paired(f,2)
  assert(f.counts.bids==2 and f.counts.pauses==2,'restart did not pair the next valid bid')
  f.stop()
 end
 print('PASS actual Auto Bid stop cancels outstanding retries and restart waits for a fresh BID')

 do
  local f=fixture({opening=100,onBid=function() error('simulated rejected bid dispatch') end})
  f.toggle(true,f.garage)
  f.bid();f.pause();f.advance(.12)
  assert(f.counts.bids==1 and #f.pauseRecords==0 and not f.hub.HasPauseDestination(),
   'failed bid dispatch was followed by a pause')
  f.stop()
 end
 print('PASS a bid transport error cannot send a pause')
end

do
 local function start(options)
  local f=fixture(options or {opening=100,deactivateAfterBid=true})
  f.toggle(true,f.garage)
  f.bid();f.pause();f.advance(0)
  paired(f,1)
  assert(f.counts.bids==1 and #f.pauseRecords==1 and not f.hub.HasPauseDestination(),
   'first eligible tick should send exactly one pair without moving')
  f.advance(.05)
  return f
 end

 do
  local target=object('Model','Preferred')
  local f=start({opening=100,ignorePause=true,root={},teleport=true,area='Christmas',
   garageName='Christmas Garage 4',enabled=false,noBidUpdate=true,noChat=true,
   entries={{name='Christmas Garage 3',garage=target,index=3,price=65,available=true,affordable=true}}})
  f.advance(.15)
  assert(f.counts.teleports==0 and not f.hub.HasPauseDestination(),'a request moved before the heading')
  f.pausedUI(true);f.advance(.055)
  assert(f.counts.teleports==0 and not f.hub.HasPauseDestination(),'skipped the new heading settle window')
  f.advance(1.5)
  assert(f.counts.teleports==1 and f.counts.entries==0 and f.counts.bids==1 and f.counts.pauses==1,
   'fresh heading with no price or bidder information failed to stage once')
  f.advance(2)
  assert(f.counts.teleports==1 and f.counts.pauses==1 and f.counts.bids==1 and not f.hub.AuctionCompletion)
  f.stop()
 end
 print('PASS a fresh pause heading alone stages the next garage after settling without counting a win')

 do
  local f=start({opening=100,pausedUI=true,holdPause=true})
  f.advance(.25)
  assert(not f.hub.HasPauseDestination() and f.counts.teleports==0,'stale pre-bid heading authorized departure')
  f.pausedUI(false);f.advance(.05);f.pausedUI(true);f.advance(.15)
  assert(f.hub.AuctionBidContext.pauseStatus=='confirmed','fresh heading failed to replace stale heading')
  f.stop()
 end
 print('PASS a pre-existing pause heading cannot acknowledge a new bid')
 for _,mode in ipairs({'event','panel'}) do
  local f=fixture({opening=100,ignorePause=true})
  f.toggle(true,f.garage)
  if mode=='event' then
   f.update(110,'Bidding',f.otherPlayer,120,f.garage)
  else
   local price=object('TextLabel','Price')
   price.Parent=f.container;price.Text='CURRENT $110.00 → NEXT $120.00'
   table.insert(f.container.children,price)
  end
  f.bid();f.pause();f.advance(.02)
  paired(f,1)
  f.update(110,'Bidding',f.otherPlayer,120,f.garage)
  f.pausedUI(true);f.advance(.4)
  assert(f.counts.resumes==0 and f.counts.bids==1 and f.counts.pauses==1
   and f.hub.AuctionBidContext.pauseStatus=='confirmed' and f.hub.HasPauseDestination(),
   'rival at the pre-bid '..mode..' price cancelled a fresh heading')
  f.update(120,'Bidding',f.otherPlayer,130,f.garage);f.advance(.18)
  paired(f,2)
  assert(f.counts.resumes==1 and f.counts.bids==2 and f.counts.pauses==2,
   'a higher rival did not release once and acquire a new pause after '..mode)
  f.stop()
 end
 print('PASS prior rival at the original quote cannot cancel a pause, while a higher rival still rearms it')

 for _,kind in ipairs({'instance','name','id','idString','username'}) do
  local f=start()
  f.advance(.8)
  assert(not f.button.Active and f.counts.bids==1 and f.counts.pauses==1,
   'disabled BID stranded or repeated the paired pause')
  local winner=({instance=f.player,name=f.player.Name,id=f.player.UserId,idString=tostring(f.player.UserId),
   username='@'..f.player.Name:lower()})[kind]
  f.update(110,'Bidding',winner,120,f.garage);f.advance(.15)
  assert(f.counts.pauses==1 and f.hub.AuctionBidContext.leader==f.player,
   'late winning update lost the bidder or duplicated the pause: '..kind)
  f.button.Active=true
  f.update(110,'Bidding',winner,120,f.garage);f.advance(.65)
  assert(f.counts.pauses==1 and f.counts.bids==1,'repeated a bid or pause while leading')
  f.stop()
 end
 print('PASS one pause with disabled BID and a delayed local confirmation in all supported formats')

 for _,order in ipairs({'chat first','price first'}) do
  local f=start({opening=10000,deactivateAfterBid=true,ignorePause=true})
  local npc=object('Model','Auctioneer')
  local function announce(amount,raw,name)
   if order=='price first' then f.update(amount,'Bidding',nil,amount+1000,f.garage) end
   f.chat(npc,'<b>$'..raw..'.00</b> from '..name..'!','Chat')
   if order=='chat first' then f.update(amount,'Bidding',nil,amount+1000,f.garage) end
  end
  announce(12000,'12,000',f.player.Name)
  f.advance(.18)
  assert(f.counts.bids==1 and f.counts.pauses==1 and not f.hub.HasPauseDestination())
  announce(13000,'13,000','Greta')
  f.button.Active=true;f.advance(.22)
  paired(f,2)
  assert(f.counts.bids==2 and f.counts.pauses==2 and not f.hub.HasPauseDestination(),
   'NPC outbid did not rearm a single fresh pair')
  announce(14000,'14,000',f.player.Name)
  f.advance(.2)
  assert(f.counts.bids==2 and f.counts.pauses==2 and not f.hub.HasPauseDestination())
  f.pausedUI(true);f.advance(2)
  assert(f.counts.bids==2 and f.counts.pauses==2 and f.hub.AuctionBidContext.pauseAmount==14000,
   'the regained lead did not get a separate confirmed pause')
  f.stop()
 end
 print('PASS auctioneer, price and NPC outbid callbacks in both orders rearm only the fresh bid')

 do
  local f=start({opening=10000,deactivateAfterBid=true,ignorePause=true})
  local npc=object('Model','Auctioneer')
  local line='$12,000.00 from '..f.player.Name..'!'
  f.chat(npc,line,'Chat');f.advance(.9)
  f.update(12000,'Bidding',nil,13000,f.garage)
  f.chat(object('Model','Greta'),line,'Chat');f.chat(npc,line,'Other')
  f.chat(npc,line..' trailing','Chat')
  f.chat(npc,'$14,000.00 from '..f.player.Name..'!','Chat')
  f.advance(1)
  assert(f.counts.bids==1 and not f.hub.AuctionBidContext.leader and not f.hub.HasPauseDestination(),
   'stale, unrelated or malformed auctioneer announcement authorized a departure')
  f.stop()
 end
 print('PASS uncorroborated or stale announcements do not authorize movement')

 do
  local target=object('Model','Preferred')
  local moved
  local f=fixture({opening=25000,ignorePause=true,root={},area='Christmas',garageName='Christmas Garage 4',
   entries={{name='Christmas Garage 3',garage=target,index=3,price=65,available=true,affordable=true}},
   onTeleport=function(g) moved=g;return true end})
  f.toggle(true,f.garage)
  local price=object('TextLabel','Price')
  price.Parent=f.container;table.insert(f.container.children,price)
  f.button.Text='BID';price.Text='CURRENT $27,500.00 → NEXT $30,000.00'
  f.update(27500,'Bidding','Connie',30000,f.garage)
  f.bid();f.pause();f.farm();f.advance(.05)
  paired(f,1)
  assert(f.counts.resumes==0,'previous rival at the pre-bid price cancelled this pause')
  f.button.Active=false;f.button.Text='WINNING'
  price.Text='CURRENT $30,000.00 → NEXT $32,500.00'
  f.advance(.35)
  assert(f.counts.bids==1 and f.counts.pauses==1 and not moved and f.counts.entries==0)
  f.pausedUI(true);f.advance(1.5)
  assert(moved==target and f.counts.teleports==1 and f.counts.entries==0,
   'did not stage once at the next fallback garage while keeping its prompt idle')
  f.close(true);f.advance(.5)
  assert(f.counts.entries==0 and f.hub.PickupTransitionBlocked(),'live pause allowed overlap after panel closure')
  f.sold();f.pausedUI(false);f.advance(.2)
  assert(f.counts.entries==1 and f.records[1].garage==target and f.counts.pauses==1 and f.counts.bids==1,
   'the completed auction did not hand off promptly to the selected next garage')
  f.stop()
 end
 print('PASS $30,000 WINNING panel, confirmed pause, single staging move and next garage only after sale')

 do
  local f=fixture({enabled=false})
  f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
  f.bid();f.pause();f.advance(.2)
  assert(f.counts.bids==0,'farm bid was sent before the garage loaded')
  f.toggle(true,f.garage);f.advance(.15)
  assert(f.counts.bids==1)
  f.update(110,'Bidding',f.player,120,f.garage);f.advance(.2)
  assert(f.counts.pauses==1,'late area-open event lost the first pause')
  f.stop()
 end
 print('PASS the farm waits for garage identity when its bidding panel loads first')

 do
  local f=start({opening=100,holdPause=true})
  f.update(110,'Bidding',nil,120,f.garage)
  f.advance(3)
  assert(f.counts.bids==1 and f.counts.pauses==1 and not f.hub.AuctionCompletion
   and not f.hub.HasPauseDestination() and f.counts.resumes==0,
   'unresolved higher price caused a second action or allowed departure')
  f.update(110,'Bidding',f.player,120,f.garage)
  f.advance(.2)
  assert(f.counts.bids==1 and f.counts.pauses==1 and f.hub.AuctionBidContext.pauseAmount==110,
   'late same-price resolution duplicated an action or stranded a fresh heading')
  f.stop()
 end
 print('PASS higher quote holds departure pending resolution without repeating a bid or pause')

 do
  local f=start({opening=100})
  f.container.children={}
  f.update(110,f.player.Name,nil,120,f.garage)
  f.advance(.1)
  assert(f.counts.pauses==1,'BID removal after the bid stranded its pause')
  local replacement=object('TextButton','BidButton')
  replacement.Parent=f.container
  f.container.children={replacement}
  f.advance(1.5)
  assert(f.counts.bids==1 and f.counts.pauses==1,'replaced BID started a second bid')
  f.stop()
 end
 print('PASS replacing the BID control in the same auction does not lose or repeat the pause')

 do
  local attempts=0
  local f=start({opening=100,onPause=function()
   attempts+=1
   if attempts==1 then error('simulated pause transport failure') end
  end})
  f.update(110,'Bidding',f.player,120,f.garage)
  f.advance(.4)
  assert(attempts==1 and f.counts.bids==1 and f.counts.pauses==0,'failed pause retried too early')
  f.advance(1.5)
  assert(attempts==2 and f.counts.bids==1 and f.counts.pauses==1,'pause retry attempts='..attempts..' bid='..f.counts.bids..' pause='..f.counts.pauses)
  f.stop()
 end
 print('PASS a failed pause retries only the pause without bidding again')

 do
  local f=start({opening=100})
  f.update(110,'Bidding',f.player,120,f.garage)
  f.advance(.1)
  assert(f.counts.bids==1 and f.counts.pauses==1)
  f.update(120,'Bidding',f.otherPlayer,130,f.garage)
  f.advance(.17)
  paired(f,2);assert(f.counts.bids==2 and f.counts.pauses==2,'outbid did not get a fresh window')
  f.update(120,'Bidding',f.otherPlayer,130,f.garage)
  f.advance(1.5)
  assert(f.counts.bids==2 and f.counts.pauses==2,'an unchanged rival update repeated an action')
  f.update(130,'Bidding',f.player,140,f.garage);f.advance(.2)
  assert(f.counts.bids==2 and f.counts.pauses==2,'the new leader acknowledgement failed to pause')
  f.stop()
 end
 print('PASS a confirmed outbid after a pause rearms exactly once, including duplicate rival reports')

 do
  local f=start()
  f.update(110,'Bidding',f.otherPlayer,120,f.garage)
  f.advance(.1)
  assert(f.counts.pauses==1 and f.counts.resumes==1 and not f.hub.HasPauseDestination())
  f.update(120,'Bidding',f.player,130,f.garage)
  f.advance(.3)
  assert(f.counts.bids==1 and f.hub.AuctionBidContext.leader==f.player,
   'higher local response after a rival was missed or repeated the bid')
  f.stop()
 end
 print('PASS a higher local response can supersede a rival update already in flight')

 do
  local f=fixture({opening=100})
  f.toggle(true,f.garage)
  f.update(110,'Bidding',f.player,120,f.garage)
  f.bid();f.pause();f.advance(.7)
  assert(f.counts.bids==0 and f.counts.pauses==0,'pre-existing lead was reused as an acknowledgement')
  f.stop()
 end
 print('PASS a pre-existing lead causes neither a self-bid nor a pause')

 do
  local f=fixture({opening=100})
  f.toggle(true,f.garage)
  f.update(110,'Bidding',nil,120,f.garage)
  f.bid();f.pause();f.advance(.03)
  f.update(110,'Bidding',f.otherPlayer,120,f.garage)
  f.update(120,'Bidding',nil,130,f.garage)
  f.advance(1.2)
  assert(f.counts.bids==1 and f.counts.pauses==1 and f.counts.resumes==0 and not f.hub.HasPauseDestination(),
   'late identity at the old price triggered a rebid or departure')
  f.update(120,'Bidding',f.otherPlayer,130,f.garage);f.advance(.2)
  paired(f,2);assert(f.counts.bids==2 and f.counts.pauses==2,'fresh rival at a higher price failed to rearm')
  f.stop()
 end
 print('PASS resolving the previous price is not a new outbid')

 do
  local f=fixture({opening=100,enabled=false,farming=false})
  f.hub.ActiveAuctionAreaGarage=nil
  f.bid();f.pause();f.advance(.14)
  assert(f.counts.bids==0 and f.counts.pauses==0,'manual auction sent an unpaired bid before the garage arrived')
  f.advance(1.5)
  assert(f.counts.bids==0 and f.counts.pauses==0,'timeout bypassed garage scope')
  f.toggle(true,f.garage);f.advance(.05)
  paired(f,1)
  assert(f.counts.bids==1 and f.counts.pauses==1,'manual auction did not start when the garage arrived')
  f.stop()
 end
 print('PASS manual entry waits for a garage and sends a single bid and pause together')

 for _,feed in ipairs({'unconfirmed','noEvent','starting','unresolved','unknownName','otherGarage'}) do
  local f=start({opening=100,ignorePause=true,deactivateAfterBid=true,noBidUpdate=feed=='noEvent',enabled=feed~='noEvent'})
  local g=f.garage
  if feed=='unresolved' then f.update(110,'Bidding',nil,120,g)
  elseif feed=='unknownName' then f.update(110,'Bidding','TestPlayerTwo',120,g)
  elseif feed=='starting' then f.update(110,'Starting',f.player,120,g)
  elseif feed=='otherGarage' then f.update(110,'Bidding',f.player,120,object('Model','Unrelated')) end
  f.advance(.015)
  assert(f.counts.pauses==1 and not f.hub.HasPauseDestination(),'unrelated update caused early staging: '..feed)
  f.advance(2)
  assert(f.counts.pauses>=1 and f.counts.pauses<=3 and f.counts.bids==1
   and not f.hub.AuctionCompletion and not f.hub.HasPauseDestination() and f.counts.resumes==0,
   'unconfirmed pause was treated as acknowledged: '..feed)
  if feed=='unconfirmed' or feed=='noEvent' then assert(f.counts.pauses==3,'lost retries without bidder data') end
  f.stop()
 end
 print('PASS unconfirmed requests do not duplicate bids, move or count as wins in any feed mode')

 for _,identity in ipairs({'name','handle','player','id'}) do
  for _,scope in ipairs({'explicit','omitted','false'}) do
   local f=start({opening=100,holdPause=true})
   local g
   if scope=='explicit' then g=f.garage elseif scope=='false' then g=false end
   local function report(amount,player)
    local name=identity=='name' and player.Name or identity=='handle' and '@'..player.Name or 'Bidding'
    local instance=identity=='player' and player or identity=='id' and player.UserId or nil
    f.update(amount,name,instance,amount+10,g)
   end
   report(110,f.player)
   f.advance(0)
   assert(f.counts.pauses==1,'confirmed lead repeated the paired pause')
   f.advance(.005)
   assert(not f.hub.HasPauseDestination(),'brief lead authorized an early departure')
   report(120,f.otherPlayer)
   f.advance(.03)
   report(110,f.player)
   f.advance(.23)
   paired(f,2)
   assert(f.counts.pauses==2 and f.counts.resumes==1 and f.counts.bids==2 and not f.hub.HasPauseDestination(),
    'crossed pause was not released for a fresh bid: '..identity..' '..scope)
   report(130,f.player)
   f.advance(0)
   assert(f.counts.pauses==2,'regained lead was not paused in the same turn')
   report(130,f.player);f.advance(.1)
   assert(f.counts.pauses==2 and f.counts.bids==2,'duplicate pause on recovered lead: '..identity..' '..scope)
   report(140,f.otherPlayer);f.advance(.5)
   paired(f,3);assert(f.counts.pauses==3 and f.counts.resumes==2 and f.counts.bids==3,'post-pause rival failed to rearm: '..identity..' '..scope)
   f.stop()
  end
 end
 print('PASS delayed rivals cancel a brief lead for username, handle, player and ID with or without garage metadata')

 for _,phase in ipairs({'before event poll','in flight','on retry','on heading'}) do
  local f=start({opening=100,ignorePause=true})
  local price=object('TextLabel','Price')
  price.Parent=f.container;table.insert(f.container.children,price)
  f.button.Text='WINNING';price.Text='CURRENT $110.00'
  f.update(110,'Bidding',f.player,120,f.garage)
  if phase~='before event poll' then
   f.advance(0)
   assert(f.counts.pauses==1)
  end
  if phase=='on heading' then
   f.pausedUI(true)
   table.remove(f.container.children,1) -- Price outlives BID for a frame.
  end
  if phase=='on retry' then f.advance(.443) end
  price.Text='CURRENT $120.00'
  f.advance(phase=='on retry' and .08 or .03)
  local bid=f.hub.AuctionBidContext
  assert(bid.latestAmount==120 and not bid.leader and not f.hub.HasPauseDestination(),
   'visible higher price was ignored '..phase)
  f.close(true);f.pausedUI(true)
  f.update(110,'Bidding',f.player,120,f.garage);f.advance(.6)
  local sent=1
  assert(f.counts.pauses==sent and f.counts.resumes==0 and f.counts.bids==1 and not f.hub.HasPauseDestination(),
   'unknown higher quote triggered an action '..phase)
  f.update(120,'Bidding',f.otherPlayer,130,f.garage);f.advance(.35)
  assert(f.counts.resumes==sent and not f.hub.HasPauseDestination(),
   'closed panel did not distinguish a manual pause from an outstanding request '..phase)
  f.stop()
 end
 print('PASS a higher quote blocks retries and movement even after the panel closes')

 do
  local f=start({opening=100,holdPause=true,disableWhilePaused=true})
  f.update(110,'Bidding',f.player,120,f.garage)
  f.advance(0)
  assert(f.counts.pauses==1 and not f.button.Active)
  f.update(120,'Bidding',f.otherPlayer,130,f.garage)
  f.advance(.04)
  assert(f.counts.resumes==1 and f.button.Active and f.counts.bids==1 and not f.hub.HasPauseDestination())
  f.advance(.24)
  paired(f,2)
  assert(f.counts.bids==2 and f.counts.pauses==2)
  f.update(130,'Bidding',f.player,140,f.garage);f.advance(0)
  assert(f.counts.pauses==2 and not f.button.Active and not f.hub.HasPauseDestination())
  f.advance(.25)
  assert(f.counts.resumes==1 and f.counts.bids==2 and f.hub.AuctionBidContext.pauseAmount==130)
  f.stop()
 end
 print('PASS crossed pause restores BID then immediately pairs the fresh bid and pause')

 do
  local f=start({opening=100,ignorePause=true})
  f.update(110,'Bidding',f.player,120,f.garage);f.advance(0)
  f.update(120,'Bidding',f.otherPlayer,130,f.garage);f.advance(.10)
  assert(f.counts.pauses==1 and f.counts.bids==1 and f.counts.resumes==0)
  f.pausedUI(true);f.advance(.10)
  assert(f.counts.resumes==1 and not f.hub.HasPauseDestination(),
   'a late heading for a crossed request was not released')
  f.advance(.15)
  paired(f,2)
  f.pausedUI(true);f.advance(.25)
  assert(f.counts.resumes==1 and f.counts.pauses==2 and f.counts.bids==2,
   'old rival at the pre-bid price released the next pause')
  f.stop()
 end
 print('PASS a late crossed pause releases once and the previous rival cannot release a new pause')

 do
  local f=start({opening=100})
  local npc=object('Model','Auctioneer')
  local price=object('TextLabel','Price')
  price.Parent=f.container;price.Text='CURRENT $110.00';table.insert(f.container.children,price)
  f.button.Text='WINNING'
  f.update(110,'Bidding',f.player,120,f.garage)
  f.chat(npc,'$120.00 from Greta!','Chat');f.advance(.1)
  assert(f.counts.pauses==1 and f.counts.bids==1 and not f.hub.HasPauseDestination(),
   'ignored an imminent rival announcement')
  price.Text='CURRENT $120.00';f.button.Text='BID';f.advance(.8)
  paired(f,2)
  assert(f.counts.pauses==2 and f.counts.bids==2 and f.counts.resumes==0,
   'corroborated auctioneer line failed to cancel the old lead and allow one rebid')
  f.stop()
 end
 print('PASS a pending higher auctioneer announcement blocks departure until its price can be verified')

 for _,bad in ipairs({'prefix','not a player','wrong player','starting','different garage','new price'}) do
  local f=start({opening=100,deactivateAfterBid=true,ignorePause=true})
  if bad=='prefix' then f.update(110,f.player.Name..'2',nil,120,f.garage)
  elseif bad=='not a player' then f.update(110,'Bidding',object('Folder',f.player.Name),120,f.garage)
  elseif bad=='wrong player' then f.update(110,f.player.Name,f.otherPlayer,120,f.garage)
  elseif bad=='starting' then f.update(110,'Starting',f.player,120,f.garage)
  elseif bad=='different garage' then f.update(110,f.player.Name,nil,120,object('Model','Wrong garage'))
  elseif bad=='new price' then
   f.update(110,f.player.Name,nil,120,f.garage)
   f.update(120,'Bidding',nil,130,f.garage)
  end
  f.advance(1)
  assert(f.counts.bids==1 and not f.hub.HasPauseDestination() and f.hub.AuctionBidContext.leader~=f.player,
   'invalid identity authorized a departure: '..bad)
  f.stop()
 end
 print('PASS partial names, contradictory fields and an unclaimed higher price provide no proof of a lead')

 do
  local f=start({opening=100})
  f.advance(.25)
  f.update(110,f.otherPlayer.Name,nil,120,f.garage)
  f.advance(.8)
  paired(f,2);assert(f.counts.bids==2 and f.counts.pauses==2,'late rival failed to rearm a single bid/pause')
  f.update(120,'Bidding',f.player,130,f.garage);f.advance(.15)
  assert(f.counts.bids==2 and f.counts.pauses==2,'fresh confirmation repeated the paired pause')
  f.stop()
 end
 print('PASS a late rival gets exactly one fresh bid and immediate pause')

 for _,invalid in ipairs({'rival','stale','tied','newSerial','newRun','stopped','minimum','closed'}) do
  local f=start({opening=100,ignorePause=true,deactivateAfterBid=true})
  local g=f.garage
  if invalid=='rival' then f.update(110,'Bidding',f.otherPlayer,120,g)
  elseif invalid=='stale' or invalid=='tied' then
   f.update(120,'Bidding',f.otherPlayer,130,g)
   f.update(invalid=='stale' and 110 or 120,'Bidding',f.player,130,g)
  elseif invalid=='closed' then f.close(true)
  else
   if invalid=='newSerial' then
    f.toggle(false,g);f.toggle(true,g);f.update(100,'Starting',nil,110,g)
   elseif invalid=='newRun' then f.runIds.Farming+=1
   elseif invalid=='stopped' then f.hub.SetAutoBid(false)
   elseif invalid=='minimum' then f.state.MinimumStartingBid=101 end
   f.update(110,'Bidding',f.player,120,g)
  end
  f.advance(.95)
  assert(f.counts.pauses==1 and not f.hub.HasPauseDestination(),'invalid confirmation authorized retry or departure: '..invalid)
  f.stop()
 end
 print('PASS a rival, stale bid or lifecycle change cancels pending pause retries')

 do
  local f=start()
  f.update(110,'Bidding',nil,120,f.garage);f.advance(.004)
  assert(f.counts.pauses==1 and not f.hub.HasPauseDestination())
  f.update(110,'Bidding',f.player,120,f.garage);f.advance(0)
  assert(f.counts.pauses==1 and not f.hub.HasPauseDestination(),'same-price resolution waited to pause or moved early')
  f.advance(.1)
  assert(f.counts.pauses==1,'delayed resolution never paused')
  f.stop()
 end
 for _,kind in ipairs({'unknown','rival'}) do
  local f=start()
  f.update(110,'Bidding',f.player,120,f.garage)
  f.update(120,'Bidding',kind=='rival' and f.otherPlayer or nil,130,f.garage)
  f.advance(.6)
  assert(f.counts.pauses==1 and not f.hub.HasPauseDestination(),
   'a newer '..kind..' leader failed to prevent a pending departure')
  f.stop()
 end
 print('PASS unresolved prices may gain an identity and newer updates invalidate a stale lead')

 do
  local f=start({opening=100})
  f.update(110,'Bidding',f.player,120,f.garage);f.advance(.5)
  assert(f.counts.bids==1 and f.counts.pauses==1,'first lead did not pause exactly once')
  f.update(120,'Bidding',f.otherPlayer,130,f.garage);f.advance(.045)
  paired(f,2);assert(f.counts.bids==2 and f.counts.pauses==2,'rebid must get its own pause window')
  f.update(130,'Bidding',f.player,140,f.garage);f.advance(.5)
  assert(f.counts.bids==2 and f.counts.pauses==2,'regained lead failed to rearm a single pause')
  f.stop()
 end
 print('PASS losing a confirmed lead rearms bidding and regaining it pauses once')

 do
  local f=start()
  f.update(110,'Bidding',f.player,120,f.garage);f.advance(.3)
  assert(f.counts.pauses==1)
  local second=object('Model','Second garage',{StartingBid=100})
  f.toggle(false,f.garage);f.toggle(true,second)
  f.update(100,'Starting',nil,110,second)
  f.button.Active=true;f.advance(.035)
  paired(f,2);assert(f.counts.bids==2 and f.counts.pauses==2,'the next auction inherited a lead')
  f.update(120,'Bidding',f.player,130,f.garage);f.advance(.025)
  assert(f.counts.pauses==2 and not f.hub.AuctionBidContext.leader,'a late confirmation applied to another garage')
  f.update(110,'Bidding',f.player,120,second);f.advance(.15)
  assert(f.counts.pauses==2,'the next auction inherited a pause latch')
  f.stop()
 end
 print('PASS each auction has its own bid and pause window even when the panel stays open')
end

do
 local f=fixture({opening=100,pickupEnabled=true})
 f.hub.CapturePickupGarage(f.garage,1)
 local staged={garage=f.garage,serial=1}
 f.hub.PickupPauseStage=staged
 f.toggleFarming(false)
 assert(not f.state.Farming and f.runIds.Farming==2,'Farming toggle did not stop farming')
 assert(f.counts.pickupCancels==0 and f.hub.PickupPauseStage==staged,'stopping Farming erased independent auction tracking')
 local current,bidding,waiting=f.farmTargets()
 assert(current==nil and bidding==nil and waiting==nil,'stopping Farming retained entry workers')
 assert(f.hub.ActiveAuctionAreaGarage==f.garage,'stopping Farming forgot the server-provided garage')
 f.sold();f.close(true)
 assert(f.hub.HasCompletedAuction(f.garage) and #f.pickupBegins==1,'auction won after Farming OFF was not handed to pickup')
 local pending=f.pendingPickup()
 f.toggleFarming(true)
 assert(f.pendingPickup()==pending and f.counts.pickupCancels==0,'starting Farming erased the won garage')
 f.toggleFarming(false)
 assert(f.pendingPickup()==pending and f.counts.pickupCancels==0 and f.hub.PickupBusy(),'stopping Farming while collecting erased the job')
 f.stop()
 print('PASS actual Farming toggle preserves the same auction and pickup through OFF and ON changes')
end

do
 local f=fixture({opening=100,pickupEnabled=true})
 f.pickup(37500,6)
 assert(f.hub.PendingPickupWinObservation and #f.pickupBegins==0,'expected pending pickup-start confirmation')
 f.toggleFarming(false)
 f.close(true);f.advance(.15)
 assert(f.hub.HasCompletedAuction(f.garage) and #f.pickupBegins==1,'farm run change cancelled the pending pickup-start result')
 assert(f.pickupBegins[1].garage==f.garage and not f.state.Farming,'pending observation selected a different garage or restarted farming')
 f.stop()
 print('PASS pending pickup-start confirmation survives disabling Farming before panel closure')
end

do
 local f=fixture({opening=100,pickupEnabled=true})
 f.close(true);f.sold();assert(f.hub.HasCompletedAuction())
 local pending=f.pendingPickup()
 for _,preserve in ipairs({false,true}) do
  f.runIds.Farming+=1
  f.stopFarmingWorkers(preserve)
  assert(f.pendingPickup()==pending and f.counts.pickupCancels==0,'generic farming stop cancelled independently enabled pickup')
 end
 f.stop();f.stopFarmingWorkers(true)
 assert(not f.hub.PickupBusy() and f.counts.pickupCancels==1,'hub destruction failed to cancel pickup')
 local off=fixture({opening=100,pickupEnabled=false})
 off.stopFarmingWorkers(true)
 assert(off.counts.pickupCancels==1 and not off.hub.PickupBusy(),'disabled pickup retained a background job')
 print('PASS stopping farming workers preserves pickup except its own OFF state or hub destruction')
end

do
 local f=fixture()
 local parse=f.hub.ParseMinimumStartingBid
 for raw,value in pairs({['0']=0,['250,000']=250000,['$ 250,000']=250000,['1.5K']=1500,['2m']=2000000,['3B']=3e9,['1T']=1e12}) do
  assert(parse(raw)==value,'valid amount rejected: '..raw)
 end
 for _,raw in ipairs({'','-1','1,00','1,0000','1.2.3','12USD','1e3','NaN','inf','$','1..2'}) do
  assert(parse(raw)==nil,'invalid amount accepted: '..raw)
 end
 assert(parse(math.huge)==nil and parse(0/0)==nil and parse(-1)==nil and parse({})==nil)
 assert(f.hub.SetMinimumStartingBid('1.5M') and f.state.MinimumStartingBid==1500000)
 assert(not f.hub.SetMinimumStartingBid('oops') and f.state.MinimumStartingBid==1500000)
 print('PASS numeric, currency and suffix input validation')
end

do
 for _,price in ipairs({99,100,101}) do
  local f=fixture({opening=price})
  assert(f.hub.MinimumBidAllowed()==(price>=100),'threshold boundary '..price)
 end
 local f=fixture({opening=99})
 assert(f.hub.CaptureMinimumStartingBid()==99)
 f.hub.ObserveMinimumStartingBidUpdate(10000,'Current',nil,20000,f.garage)
 f.hub.ObserveMinimumStartingBidUpdate(10000,'Starting',nil,20000,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==99,'opening price changed during auction')
 assert(not f.hub.MinimumBidAllowed(),'rising price admitted rejected opening')
 f.hub.IndexAuctionSerial=2
 f.hub.ObserveMinimumStartingBidUpdate(10000,'Starting',nil,20000,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==10000,'new serial retained old snapshot')
 local other=object('Model','Other')
 assert(f.hub.ObserveMinimumStartingBidUpdate(1,'Starting',nil,20000,other)==nil,'other garage observation accepted')
 f.hub.ActiveAuctionAreaOpen=false
 assert(f.hub.CaptureMinimumStartingBid()==nil and not f.hub.MinimumBidAllowed())
 f.state.MinimumBidEnabled=false
 assert(f.hub.MinimumBidAllowed(),'disabled filter blocked old behavior')
 print('PASS inclusive threshold, immutable opening price and auction identity')
end

do
 local f=fixture({attributes={NetWorth=999999,Price=999999,CurrentBid=999999,NextBid=999999}})
 local nested=object('NumberValue','StartingPrice');nested.Value=999999
 table.insert(f.garage.children[1].children[1].children,nested)
 local nextBid=object('TextLabel','CurrentBid');nextBid.Text='$999,999'
 f.container.children={nextBid}
 assert(f.hub.CaptureMinimumStartingBid()==nil and not f.hub.MinimumBidAllowed())
 local explicit=object('TextLabel','StartingBid');explicit.Text='$100'
 f.container.children={explicit};f.garage.attributes.StartingBid=999999
 assert(f.hub.CaptureMinimumStartingBid()==nil,'unverified UI/attribute price used')
 for _,stage in ipairs({'Current','Bid','Sold','starting',''}) do
  f.hub.ObserveMinimumStartingBidUpdate(999999,stage,nil,999999,f.garage)
  assert(f.hub.CaptureMinimumStartingBid()==nil,'non-Starting update used')
 end
 f.hub.ObserveMinimumStartingBidUpdate('100','Starting',nil,1000000,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==nil,'nonnumeric event amount used')
 f.hub.ObserveMinimumStartingBidUpdate(99,'Starting',nil,1000000,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==99 and not f.hub.MinimumBidAllowed(),'next bid substituted for opening')
 print('PASS only verified Starting amount; next bids, net worth, UI and prices excluded')
end

do
 local f=fixture()
 f.close(true)
 assert(f.hub.BeginMinimumBidAuction(f.garage,1))
 f.update(2500,'Starting',nil,2750,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==nil,'pending amount leaked before active auction')
 assert(f.hub.BeginMinimumBidAuction(f.garage,1),'retry failed to preserve pending entry')
 f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==2500,'update-before-area-open was lost')
 f.toggle(false)
 assert(f.hub.CaptureMinimumStartingBid()==nil)
 f.toggle(true,f.garage);f.update(99,'Starting',nil,2750,false)
 assert(f.hub.CaptureMinimumStartingBid()==99,'false garage did not bind known active auction')
 f.toggle(false);f.hub.BeginMinimumBidAuction(f.garage,1)
 f.update(1000,'Starting',nil,1100,false)
 f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==1000,'false garage update did not bind armed pending auction')
 f.toggle(false);f.hub.BeginMinimumBidAuction(f.garage,1)
 f.update(1100,'Starting',nil,1200,nil)
 f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==1100,'missing garage update did not bind armed pending auction')
 f.toggle(false);f.update(1000,'Starting',nil,1100,false)
 f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==nil,'unarmed numeric update carried into the next auction')
 f.toggle(false);f.hub.BeginMinimumBidAuction(f.garage,1)
 f.update(1000,'Starting',nil,1100,object('Model','Other'))
 f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==nil,'explicit mismatched garage bound to pending auction')
 f.toggle(false);f.hub.BeginMinimumBidAuction(f.garage,1)
 f.update(1000,'Starting',nil,1100,f.garage)
 f.runIds.Farming=2;f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==nil,'stale farming run pending update was used')
 f.toggle(false);f.hub.BeginMinimumBidAuction(f.garage,2)
 f.update(1000,'Starting',nil,1100,f.garage)
 f.toggle(true,object('Model','Different'))
 assert(f.hub.CaptureMinimumStartingBid()==nil,'pending opening migrated to another garage')
 print('PASS actual event wiring, update ordering and stale/unbound pending rejection')
end

do
 for _,worker in ipairs({'bid','pause'}) do
  for _,opening in ipairs({99,100,101}) do
   local f=fixture({opening=opening})
   f[worker]();f.advance(.19)
   assert((f.counts.bids>0)==(opening>=100),worker..' threshold bypass')
   assert(opening>=100 or f.counts.pauses==0,'rejected auction paused')
   f.stop()
  end
  local f=fixture();f[worker]();f.advance(.2);assert(f.counts.bids==0,worker..' unknown opening bid');f.stop()
  local race=fixture({opening=100,onPosition=function(state) state.MinimumStartingBid=101 end})
  race[worker]();race.advance(.19);assert(race.counts.bids==0,worker..' raced threshold update');race.stop()
  local disabled=fixture({enabled=false});disabled[worker]();disabled.advance(.19)
  assert(disabled.counts.bids>0,worker..' disabled behavior changed');disabled.stop()
 end
 print('PASS both bidding workers block low/unknown opening prices and recheck before send')
end

do
 for _,worker in ipairs({'bid','pause'}) do
  for _,case in ipairs({{amount='100,000.00',value=100000,outline=false,match=true},
   {amount='100,000.00',value=100000,outline=true,match=true},
   {amount='150,000.00',value=150000,outline=false,match=true},
   {amount='99,999.00',value=99999,outline=true,match=true},
   {amount='99,999.00',value=99999,outline=false,match=false}}) do
   local f=fixture({minimum=100000,index=true,outline=case.outline,noBidUpdate=true})
   local npc=object('Model','Auctioneer');npc.Parent=nil
   f.chat(npc,'Starting bid: $'..case.amount..'!','Chat')
   assert(f.hub.CaptureMinimumStartingBid()==case.value,'exact Auctioneer opening chat was not captured')
   local result
   f.task.spawn(function() result=f.check() end)
   f[worker]();f.advance(2)
   assert((result=='matched')==case.match,worker..' chat OR result mismatch')
   assert((f.counts.bids>0)==case.match,worker..' chat opening did not gate bids correctly')
   assert((f.counts.leaves>0)==not case.match,worker..' chat OR leave mismatch')
   f.stop()
  end
 end
 print('PASS exact Auctioneer chat alone drives inclusive OR eligibility and both bid workers')
end

do
 for _,delay in ipairs({.5,4.08}) do
  local f=fixture({minimum=100000,index=true,noBidUpdate=true})
  f.task.delay(delay,function()
   f.chat(object('Model','Auctioneer'),'Starting bid: $100,000.00!','Chat')
  end)
  f.run(f.check,6)
  assert(f.counts.leaves==0,'delayed eligible opening chat did not cancel the pending skip')
  assert(f.hub.IndexBidAllowed() and f.run(f.check)=='matched','delayed chat did not qualify auction')
 end
 print('PASS delayed chat qualifies during index scan and cancels skip before the first leave request')
end

do
 local f=fixture({minimum=100000,index=true})
 local npc=object('Model','Auctioneer')
 for _,payload in ipairs({
  {object('Model','Merchant'),'Starting bid: $100,000.00!','Chat'},
  {'Auctioneer','Starting bid: $100,000.00!','Chat'},
  {npc,'Starting bid: $100,000.00!','Other'},
  {npc,'Current bid: $100,000.00!','Chat'},
  {npc,'Next bid: $100,000.00!','Chat'},
  {npc,'Requires net worth $100,000.00!','Chat'},
  {npc,'Starting bid: $1,00!','Chat'},
  {npc,'Starting bid: $100,000.00! trailing text','Chat'},
  {npc,'Starting bid: $-100,000.00!','Chat'},
  {npc,'Starting bid: $1.2.3!','Chat'},
  {npc,'Starting bid: $nan!','Chat'},
 }) do
  f.chat(table.unpack(payload));assert(f.hub.CaptureMinimumStartingBid()==nil,'unverified/malformed NPC opening accepted')
 end
 f.chat(npc,'Starting bid: $99,999.00!','Chat')
 f.chat(npc,'Starting bid: $150,000.00!','Chat')
 f.update(150000,'Starting',nil,160000,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==99999,'later opening event replaced the captured price')
 assert(not f.hub.MinimumBidAllowed(),'higher later update admitted lower opening')
 f.close(true)
 f.chat(npc,'Starting bid: $150,000.00!','Chat')
 f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==nil,'outside-auction chat carried into new auction')
 f.update(100000,'Starting',nil,110000,f.garage)
 f.chat(npc,'Starting bid: $99,999.00!','Chat')
 assert(f.hub.CaptureMinimumStartingBid()==100000,'chat replaced an already verified numeric opening')
 print('PASS NPC speaker/kind/format validation and immutable per-auction opening price')
end

do
 local npc=object('Model','Auctioneer');npc.Parent=nil
 local f=fixture()
 f.close(true);assert(f.hub.BeginMinimumBidAuction(f.garage,1))
 f.chat(npc,'Starting bid: $100,000.00!','Chat')
 assert(f.hub.CaptureMinimumStartingBid()==nil,'armed chat became active before Toggle')
 f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==100000,'armed chat before Toggle was lost')
 f.toggle(false);assert(f.hub.BeginMinimumBidAuction(f.garage,1))
 f.chat(npc,'Starting bid: $200,000.00!','Chat')
 f.runIds.Farming=2;f.toggle(true,f.garage)
 assert(f.hub.CaptureMinimumStartingBid()==nil,'old-run chat was applied to a later run')
 f.toggle(false);assert(f.hub.BeginMinimumBidAuction(f.garage,2))
 f.chat(npc,'Starting bid: $200,000.00!','Chat')
 f.toggle(true,object('Model','Other'))
 assert(f.hub.CaptureMinimumStartingBid()==nil,'queued chat moved to another garage')
 f.toggle(false);assert(f.hub.BeginMinimumBidAuction(f.garage,2))
 f.hub.IndexAuctionSerial+=1
 f.chat(npc,'Starting bid: $200,000.00!','Chat')
 assert(f.hub.MinimumBidPendingAuction.amount==nil,'wrong-serial pending chat accepted')
 print('PASS pre-Toggle chat binds only the armed current-run/current-serial garage')
end

do
 local f=fixture({opening=99,replies={
  {result=false},{result={ok=false}},{result={success=false}},{result=true,close=true}}})
 assert(f.run(f.check)=='skipped')
 assert(f.counts.leaves==4,'rejected leave not retried')
 assert(f.completed()==f.garage and f.hub.ActiveAuctionAreaOpen==false)
 assert(f.hub.MinimumBidSkipUntil[f.garage]>f.now() and not f.hub.IndexSkipUntil[f.garage])
 assert(f.hub.IndexLeaveRequest==nil and f.hub.AuctionFilterLeavingSerial==nil)
 assert(f.state.Farming and f.state.AutoBid,'successful skip stopped automation')
 print('PASS minimum-only rejection; rejected leaves retry and confirm closure')
end

do
 local f=fixture({opening=99,replies={{result=false,close=true},{result=true,close=true}}})
 f.task.delay(.8,function() f.open() end)
 assert(f.run(f.check)=='skipped' and f.counts.leaves==2,'hidden UI falsely confirmed rejected request')
 local pending=fixture({opening=99,replies={{result=true,delay=2,close=true}}})
 local result
 pending.task.spawn(function() result=pending.check() end)
 pending.advance(.5)
 assert(result==nil and pending.counts.leaves==1 and pending.hub.IndexLeaveRequest,'pending call was replayed')
 pending.advance(3)
 assert(result=='skipped' and pending.counts.leaves==1)
 print('PASS rejected replies and unresolved requests cannot prematurely resume farming')
end

do
 local delayed=fixture()
 delayed.task.delay(.2,function() delayed.hub.ObserveMinimumStartingBidUpdate(100,'Starting',nil,110,delayed.garage) end)
 assert(delayed.run(delayed.check)=='matched' and delayed.counts.leaves==0)
 local unknown=fixture()
 assert(unknown.run(unknown.check)=='skipped' and unknown.now()>=4 and unknown.counts.bids==0)
 local off=fixture()
 off.task.delay(.2,function() off.state.MinimumBidEnabled=false end)
 assert(off.run(off.check)=='disabled' and off.counts.leaves==0)
 local preLeave=fixture({opening=99})
 preLeave.task.delay(.05,function() preLeave.state.MinimumStartingBid=99 end)
 preLeave.run(preLeave.check)
 assert(preLeave.counts.leaves==0 and preLeave.hub.MinimumBidAllowed())
 local inFlight=fixture({opening=99,replies={{result=true,delay=.3,disable=true,close=true}}})
 assert(inFlight.run(inFlight.check)=='skipped','toggle off abandoned already-sent leave')
 local closedInFlight=fixture({opening=99,replies={{result=true,delay=.3,disable=true,close=true,serverClose=true}}})
 assert(closedInFlight.run(closedInFlight.check)=='skipped','area close erased leave latch before cleanup')
 assert(closedInFlight.completed()==closedInFlight.garage and closedInFlight.hub.AuctionFilterLeavingSerial==nil)
 print('PASS delayed opening data, safe unknown timeout, threshold edits and toggle changes')
end

do
 local cases={
  {opening=99,index=true,outline=true,expected='matched'},
  {opening=100,index=true,outline=false,expected='matched'},
  {opening=101,index=true,outline=false,expected='matched'},
  {opening=99,index=true,outline=false,expected='skipped'},
  {index=true,outline=true,expected='matched'},
  {index=true,outline=false,expected='skipped'},
  {opening=99,index=true,outline=true,enabled=false,expected='matched'},
  {opening=101,index=true,outline=false,enabled=false,expected='skipped'},
  {opening=99,index=false,outline=true,expected='skipped'},
  {opening=100,index=false,outline=false,expected='matched'},
  {opening=99,index=false,outline=false,enabled=false,expected='disabled'},
 }
 for number,options in ipairs(cases) do
  local f=fixture(options)
  assert(f.run(f.check)==options.expected,'OR truth table case '..number)
  assert((f.counts.leaves>0)==(options.expected=='skipped'),'wrong leave outcome case '..number)
  if options.expected~='skipped' then assert(f.hub.IndexBidAllowed(),'eligible case blocked '..number) end
 end
 print('PASS OR filter truth table, unknown price and unchanged single/both-off behavior')
end

do
 for _,worker in ipairs({'bid','pause'}) do
  local f=fixture({opening=99,index=true})
  local result
  f.task.spawn(function() result=f.check() end)
  f[worker]()
  f.advance(.35)
  assert(f.counts.leaves==0 and f.counts.bids==0 and result==nil,worker..' skipped/bid before delayed index scan')
  f.outline.Enabled=true
  f.advance(.35)
  assert(result=='matched' and f.counts.bids>0 and f.counts.leaves==0,worker..' did not bid on low highlighted auction')
  f.stop()
  local high=fixture({opening=100,index=true})
  high[worker]();high.advance(.2)
  assert(high.counts.bids>0 and high.counts.leaves==0,worker..' blocked matching price without highlight')
  high.stop()
 end
 local unknown=fixture({index=true})
 unknown.task.delay(.5,function() unknown.outline.Enabled=true end)
 assert(unknown.run(unknown.check)=='matched' and unknown.counts.leaves==0,'unknown price overrode delayed index')
 print('PASS both bidding workers accept price OR delayed index without premature leave')
end

do
 local combined=fixture({opening=99,index=true,outline=true})
 assert(combined.run(combined.check)=='matched' and combined.hub.IndexBidAllowed())
 combined.state.MinimumStartingBid=1000000
 assert(combined.hub.IndexBidAllowed(),'threshold edit cancelled valid index qualification')
 combined.state.AutoCompleteIndex=false
 assert(not combined.hub.IndexBidAllowed(),'disabling index retained its price override')
 assert(combined.run(combined.check)=='skipped','minimum not reapplied after index disabled')
 local stale=fixture({opening=99,index=true,outline=true})
 assert(stale.run(stale.check)=='matched')
 stale.hub.IndexApprovedSerial=0
 assert(not stale.hub.IndexBidAllowed(),'stale serial approval accepted')
 stale.hub.IndexApprovedSerial=1;stale.hub.IndexApprovedRunId=0
 assert(not stale.hub.IndexBidAllowed(),'stale run approval accepted')
 stale.hub.IndexApprovedRunId=1;stale.hub.IndexApprovedGarage=object('Model','Other')
 assert(not stale.hub.IndexBidAllowed(),'other garage approval accepted')
 local enabledLate=fixture({opening=99})
 enabledLate.task.delay(.05,function() enabledLate.state.AutoCompleteIndex=true;enabledLate.outline.Enabled=true end)
 enabledLate.run(enabledLate.check)
 assert(enabledLate.counts.leaves==0,'newly enabled highlighted index ignored before leave')
 assert(enabledLate.run(enabledLate.check)=='matched' and enabledLate.hub.IndexBidAllowed())
 print('PASS live filter edits preserve valid index overrides and reject stale approvals')
end

do
 local pending=fixture({opening=99,index=true,replies={{result=true,delay=1,close=true}}})
 local result
 pending.task.spawn(function() result=pending.check() end)
 pending.advance(1.1)
 assert(pending.counts.leaves==1 and pending.hub.IndexLeaveRequest,'expected pending no-match leave')
 pending.outline.Enabled=true
 pending.state.MinimumStartingBid=0
 pending.state.MinimumBidEnabled=false;pending.state.AutoCompleteIndex=false
 assert(not pending.hub.IndexBidAllowed(),'control edits bypassed already-sent leave')
 pending.bid();pending.pause();pending.advance(.4)
 assert(pending.counts.bids==0,'bidding restarted during pending leave')
 pending.advance(2)
 assert(result=='skipped' and pending.counts.leaves==1 and pending.hub.AuctionFilterLeavingSerial==nil)
 pending.stop()
 print('PASS already-sent leave blocks bidding despite highlight or toggle changes')
end

do
 local f=fixture({opening=100})
 f.task.delay(.12,function() f.state.MinimumStartingBid=101 end)
 local finished,reason=f.run(f.wait)
 assert(finished==false and reason=='filter_skipped' and f.counts.leaves==1)
 local qualified=fixture({opening=99,index=true,outline=true})
 assert(qualified.run(qualified.check)=='matched')
 qualified.task.delay(.1,function() qualified.state.MinimumStartingBid=1000000 end)
 qualified.task.delay(.25,function() qualified.close(true);qualified.hub.PickupStartSerial=1 end)
 assert(qualified.run(qualified.wait)==true and qualified.counts.leaves==0,'waiting discarded index price override')
 local priceOnly=fixture({opening=100,index=true})
 priceOnly.task.delay(.2,function() priceOnly.close(true);priceOnly.hub.PickupStartSerial=1 end)
 assert(priceOnly.run(priceOnly.wait)==true and priceOnly.counts.leaves==0,'waiting required index despite matching price')
 local indexOff=fixture({opening=99,index=true,outline=true})
 assert(indexOff.run(indexOff.check)=='matched')
 indexOff.task.delay(.1,function() indexOff.state.AutoCompleteIndex=false end)
 local offFinished,offReason=indexOff.run(indexOff.wait)
 assert(offFinished==false and offReason=='filter_skipped','waiting ignored index disable below minimum')
 local closed=fixture({opening=100})
 closed.close(true);closed.hub.ActiveAuctionAreaGarage=nil;closed.hub.ResetMinimumStartingBid()
 closed.hub.PickupStartSerial=1
 assert(closed.run(closed.wait)==true,'minimum filter hijacked completed auction closure')
 local nextGarage=object('Model','Fallback')
 local options={opening=99}
 options.entries={{name='Preferred',garage=false,index=2,price=200,available=true,affordable=true},
  {name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}
 local farm=fixture(options);options.entries[1].garage=farm.garage
 farm.farm();farm.advance(2)
 assert(farm.counts.leaves==1 and farm.counts.entries==1)
 assert(farm.records[1].garage==nextGarage and farm.records[1].area=='Area A','did not continue selected area')
 assert(farm.hub.MinimumBidSkipUntil[farm.garage]>farm.now())
 print('PASS live threshold changes interrupt waiting and confirmed skips continue selected-area farming')
end

do
 for _,event in ipairs({'sold','pickup','won'}) do
  local f=fixture({opening=100,noChat=event~='sold',noPickup=event=='won'})
  local result
  f.task.spawn(function() result=table.pack(f.wait()) end)
  f[event]();f.advance(.25)
  assert(result==nil and not f.hub.HasCompletedAuction() and f.effectiveOpen(),event..' hid an active countdown')
  assert(f.hub.PendingAuctionCompletion and f.hub.ActiveAuctionAreaOpen)
  f.close(false);f.advance(.15)
  assert(result and result[1]==true,event..' did not complete promptly after the panel closed')
  assert(not f.effectiveOpen() and f.effectiveBid()==nil)
  assert(f.counts.leaves==0 and f.completed()==f.garage,'completion was treated as a rejected auction')
  assert(f.run(f.waitCurrent,.1)==true,'restart lost completion after recapturing counters')
 end
 local cleared=fixture({opening=99,index=true,outline=true})
 assert(cleared.run(cleared.check)=='matched')
 cleared.task.delay(.05,function()
  cleared.hub.IndexApprovedSerial=nil;cleared.outline.Enabled=false;cleared.ready(false)
  cleared.sold();cleared.close(false)
 end)
 assert(cleared.run(cleared.wait,.2)==true,'cleared index approval triggered post-win rescan')
 local scanning=fixture({index=true})
 scanning.task.delay(.1,function() scanning.sold();scanning.close(false) end)
 assert(scanning.run(scanning.check,.2)=='finished','completion during filter scan was missed')
 print('PASS completion waits for visible countdown to close, then finishes promptly')
end

do
 for _,worker in ipairs({'bid','pause'}) do
  local f=fixture({opening=100})
  f[worker]();f.advance(.01)
  assert(f.counts.bids>0,'worker did not start before completion test')
  f.sold();f.close(false)
  local beforeBids,beforePauses=f.counts.bids,f.counts.pauses
  f.advance(.5)
  assert(f.counts.bids==beforeBids and f.counts.pauses==beforePauses,worker..' sent after completion')
  f.stop()
 end
 for _,filters in ipairs({{enabled=false,index=false},{enabled=true,index=false},
  {enabled=false,index=true},{enabled=true,index=true}}) do
  local nextGarage=object('Model','Fallback')
  filters.opening=100;filters.outline=true
  filters.entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}
  local next=fixture(filters)
  if filters.index then assert(next.run(next.check)=='matched') end
  next.sold();next.farm();next.advance(.3)
  assert(next.rawOpen() and next.effectiveOpen() and next.counts.entries==0,'farmer left an active bidding/countdown panel')
  next.close(false);next.advance(.15)
  assert(next.counts.entries==1 and next.records[1].garage==nextGarage,'farmer did not resume promptly after panel closure')
 end
 print('PASS no handoff during countdown for every filter mode; prompt next entry after closure')
end

do
 local f=fixture({opening=100})
 f.sold();f.close(false);assert(f.hub.HasCompletedAuction())
 local nextGarage=object('Model','Fallback')
 assert(f.hub.BeginMinimumBidAuction(nextGarage,1))
 local pending=f.hub.MinimumBidPendingAuction
 f.sold();f.pickup();f.won()
 assert(f.hub.MinimumBidPendingAuction==pending,'duplicate completion erased next pending entry')
 f.open();f.toggle(true,nextGarage)
 f.update(100,'Starting',nil,110,nextGarage)
 f.pickup();f.won()
 assert(not f.hub.HasCompletedAuction(),'late secondary completion events closed the next auction')
 assert(not f.hub.HasCompletedAuction() and f.hub.IndexBidAllowed(),'new serial retained old completion latch')
 assert(f.effectiveOpen() and f.effectiveBid()~=nil)
 f.hub.CompleteFarmingAuction(f.garage)
 assert(not f.hub.HasCompletedAuction() and f.hub.ActiveAuctionAreaGarage==nextGarage,'stale worker completed another garage')
 f.toggle(false,f.garage)
 assert(f.hub.ActiveAuctionAreaGarage==nextGarage and f.hub.ActiveAuctionAreaOpen
  and f.hub.CaptureMinimumStartingBid()==100,'late old-garage close cleared new active auction')
 local reused=fixture({opening=100})
 local oldSerial=reused.hub.IndexAuctionSerial
 reused.sold();reused.close(false);assert(reused.hub.HasCompletedAuction())
 reused.open();reused.toggle(true,reused.garage)
 reused.update(100,'Starting',nil,110,reused.garage)
 reused.hub.CompleteFarmingAuction(reused.garage,oldSerial)
 assert(not reused.hub.HasCompletedAuction() and reused.hub.IndexBidAllowed(),'stale serial completed a reused garage')
 for _,sameGarage in ipairs({false,true}) do
  local queued=fixture({opening=100})
  queued.sold();queued.close(false);assert(queued.hub.HasCompletedAuction())
  local target=sameGarage and queued.garage or object('Model','Next')
  assert(queued.hub.BeginMinimumBidAuction(target,1))
  queued.update(500,'Starting',nil,550,target)
  local entry=queued.hub.MinimumBidPendingAuction
  if sameGarage then queued.toggle(false) else queued.toggle(false,queued.garage) end
  assert(queued.hub.MinimumBidPendingAuction==entry and entry.amount==500,'old close erased next queued opening')
  queued.open();queued.toggle(true,target)
  assert(queued.hub.CaptureMinimumStartingBid()==500 and queued.hub.IndexBidAllowed(),'queued opening lost after old close')
 end
 print('PASS duplicate/stale completion preserves next attempt and fresh serial allows bidding')
end

do
 local f=fixture({opening=100})
 local npc=object('Model','Auctioneer')
 for _,args in ipairs({
  {object('Model','Merchant'),'Sold to TestPlayer','Chat'},
  {npc,'Sold to TestPlayer','Other'},
  {npc,'Sold to TestPlayer2','Chat'},
  {npc,'Sold to NotTestPlayer','Chat'},
  {npc,'The previous auction was sold to TestPlayer','Chat'},
  {'Auctioneer','Sold to TestPlayer','Chat'},
 }) do
  f.chat(table.unpack(args))
  assert(not f.hub.PendingAuctionCompletion and not f.hub.HasCompletedAuction(),'unverified sold message completed auction')
 end
 f.hub.AuctioneerSoldSerial=20;f.hub.PickupStartSerial=20
 local result
 f.task.spawn(function() result=table.pack(f.wait()) end)
 f.advance(.3)
 assert(result==nil and f.effectiveOpen() and not f.hub.PendingAuctionCompletion,'stale global counters completed current auction')
 f.close(false);f.advance(.1)
 assert(result==nil and not f.hub.HasCompletedAuction(),'stale counters became a completion after panel hid while area stayed active')
 f.stop()
 local previous=fixture({opening=100})
 previous.sold();assert(previous.hub.PendingAuctionCompletion)
 local other=object('Model','Other')
 previous.toggle(true,other);previous.update(100,'Starting',nil,110,other)
 assert(previous.hub.PendingAuctionCompletion==nil,'new serial retained previous pending completion')
 local waiting
 previous.task.spawn(function() waiting=table.pack(previous.wait()) end)
 previous.advance(.2)
 assert(waiting==nil and not previous.hub.HasCompletedAuction(),'previous sold counter completed the next auction')
 previous.stop()
 print('PASS strict sold identity/winner checks and stale counters cannot finish another auction')
end

do
 local f=fixture({opening=100})
 f.toggle(false,f.garage)
 f.sold()
 assert(f.hub.PendingAuctionCompletion and not f.hub.HasCompletedAuction() and f.rawOpen(),'close-before-sold lost active auction context')
 f.advance(.1)
 assert(not f.hub.HasCompletedAuction(),'close-before-sold masked visible countdown')
 f.close(false)
 assert(f.run(f.wait,.2)==true and f.completed()==f.garage,'close-before-sold failed to complete after panel hid')
 print('PASS area-close before sold retains context while respecting visible countdown')
end

do
 local nextGarage=object('Model','Fallback')
 local f=fixture({opening=100,pickupEnabled=true,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 f.toggle(true,f.garage)
 assert(#f.pickupCaptures==1 and f.pickupCaptures[1].garage==f.garage,'active auction was not captured for pickup')
 f.sold();f.farm();f.advance(.2)
 assert(#f.pickupBegins==0 and f.counts.entries==0,'pickup began before confirmed auction closure')
 f.close(false);f.advance(.3)
 assert(#f.pickupBegins==1 and f.pickupBegins[1].garage==f.garage,'confirmed winner did not begin scoped pickup')
 assert(f.counts.entries==0,'farmer selected next garage while pickup remained pending')
 f.finishPickup();f.advance(.2)
 assert(f.counts.entries==1 and f.records[1].garage==nextGarage,'farmer did not continue when pickup finished')
 print('PASS confirmed win pickup blocks the next farming transition until collection completes')
end

do
 local f=fixture({opening=100,pickupEnabled=true,farming=false})
 f.toggle(true,f.garage)
 assert(#f.pickupCaptures==1,'manual auction was not captured with pickup enabled')
 f.sold()
 assert(f.hub.PendingAuctionCompletion and #f.pickupBegins==0,'manual own win began pickup before countdown closed')
 f.close(false)
 assert(f.hub.HasCompletedAuction() and #f.pickupBegins==1,'manual own win did not begin pickup')
 assert(f.pickupBegins[1].garage==f.garage and f.pickupBegins[1].serial==f.hub.IndexAuctionSerial)
 assert(f.completed()==nil and not f.hub.FarmCompletedInstances[f.garage], 'manual pickup changed farming completion state')
 assert(f.hub.ActiveAuctionAreaOpen and f.hub.ActiveAuctionAreaGarage==f.garage,'manual pickup cleared the live auction context')
 assert(f.counts.entries==0 and not f.state.Farming,'manual pickup started farming')
 f.sold();assert(#f.pickupBegins==1,'duplicate manual winner started another pickup')
 print('PASS Auto Pickup handles manual own wins without enabling or mutating farming')
end

do
 for _,closeFirst in ipairs({false,true}) do
  local f=fixture({opening=100,pickupEnabled=true,farming=false})
  assert(f.hub.AuctionCompletionSource=='sold','fixture requires an existing NPCChat remote')
  if closeFirst then f.close(true) end
  f.pickup()
  if not closeFirst then
   assert(#f.pickupBegins==0 and not f.hub.PendingAuctionCompletion,'PickupStart queued a visible auction completion')
   f.advance(.2);f.close(true);f.advance(.1)
  end
  assert(#f.pickupBegins==1 and f.hub.HasCompletedAuction(),'own PickupStart was ignored because NPCChat existed')
  assert(f.completed()==nil and f.hub.PickupStartSerial==0,'manual pickup modified farming counters')
 end
 print('PASS manual PickupStart works before or after close despite the NPCChat source preference')
end

do
 local f=fixture({opening=100,pickupEnabled=true,farming=false})
 f.pickup();f.advance(.7)
 assert(not f.hub.PendingPickupWinObservation and not f.hub.PendingAuctionCompletion and #f.pickupBegins==0,
  'unclosed PickupStart persisted beyond its bounded observation')
 f.close(true)
 assert(not f.hub.HasCompletedAuction() and #f.pickupBegins==0,'expired PickupStart completed a later closure')
 local hidden=fixture({opening=100,pickupEnabled=true,farming=false})
 hidden.close(false);hidden.pickup();hidden.advance(.7)
 assert(not hidden.hub.HasCompletedAuction() and #hidden.pickupBegins==0,
  'hidden pre-countdown panel made a stale PickupStart finish an active auction')
 for _,invalidate in ipairs({'serial','filter','off'}) do
  local pending=fixture({opening=100,pickupEnabled=true,farming=false})
  pending.pickup();pending.advance(.1)
  if invalidate=='serial' then pending.toggle(true,object('Model','Next'))
  elseif invalidate=='filter' then pending.hub.AuctionFilterLeavingSerial=pending.hub.IndexAuctionSerial
  else pending.state.AutoPickupWonItems=false end
  pending.close(true);pending.advance(.5)
  assert(#pending.pickupBegins==0 and not pending.hub.PendingAuctionCompletion,
   'pending PickupStart survived '..invalidate..' invalidation')
 end
 print('PASS stale PickupStart expires and cannot cross auction, filter-leave or pickup toggle boundaries')
end

do
 local f=fixture({opening=100,farming=false})
 f.sold()
 assert(f.hub.LastOwnWonAuction and f.hub.LastOwnWonAuction.garage==f.garage,'strict own win was not remembered for late enable')
 assert(not f.hub.PendingAuctionCompletion and not f.hub.AuctionCompletion and #f.pickupBegins==0,
  'disabled manual pickup changed auction behavior')
 assert(f.hub.AuctioneerSoldSerial==0 and f.completed()==nil and f.hub.ActiveAuctionAreaOpen)
 f.state.AutoPickupWonItems=true
 assert(not f.hub.EnableWonPickup() and #f.pickupCaptures==1 and #f.pickupBegins==0,
  'late enable began pickup while the countdown remained visible')
 f.close(true)
 assert(f.hub.HasCompletedAuction() and #f.pickupBegins==1,'late enable lost the remembered manual win')
 local closed=fixture({opening=100,farming=false})
 closed.sold();closed.close(true);closed.state.AutoPickupWonItems=true
 assert(closed.hub.EnableWonPickup() and #closed.pickupBegins==1,'late enable missed an already closed manual win')
 local completed=fixture({opening=100})
 completed.sold();completed.close(false);assert(completed.hub.HasCompletedAuction())
 completed.state.Farming=false;completed.state.AutoPickupWonItems=true
 assert(completed.hub.EnableWonPickup() and #completed.pickupBegins==1,'late enable missed a previously completed won auction')
 local stale=fixture({opening=100,farming=false})
 stale.sold();stale.toggle(true,object('Model','Next'));stale.close(true)
 stale.state.AutoPickupWonItems=true;stale.hub.EnableWonPickup()
 assert(#stale.pickupBegins==0 and not stale.hub.PendingAuctionCompletion,'late enable reused a prior auction win')
 print('PASS late enable resumes current recorded wins and ignores prior auction proof')
end

do
 local f=fixture({opening=100,pickupEnabled=false})
 f.close(true);f.pickup()
 assert(not f.hub.HasCompletedAuction() and not f.hub.PendingAuctionCompletion and not f.hub.PendingPickupWinObservation,
  'pickup OFF changed the existing completion-source gate')
 local manual=fixture({opening=100,pickupEnabled=false,farming=false})
 manual.close(true);manual.pickup();manual.won();manual.advance(1)
 assert(not manual.hub.AuctionCompletion and #manual.pickupBegins==0 and not manual.hub.LastOwnWonAuction,
  'disabled manual pickup consumed unrelated completion signals')
 print('PASS pickup OFF preserves original source selection and manual auction behavior')
end

do
 local f=fixture({opening=100,farming=false})
 f.sold();f.close(true)
 f.togglePickup(true)
 assert(#f.pickupBegins==1 and f.hub.PickupBusy(),'actual toggle callback did not start a remembered manual win')
 f.hub.PendingPickupWinObservation={garage=f.garage,serial=f.hub.IndexAuctionSerial}
 f.togglePickup(false)
 assert(not f.hub.PickupBusy() and not f.hub.PendingPickupWinObservation,'actual toggle OFF did not cancel pickup and pending win observation')
 print('PASS actual Auto Pickup toggle starts a late manual win and cancels active work on OFF')
end

do
 for _,winnerEvent in ipairs({'sold','pickup'}) do
  local nextGarage=object('Model','Fallback')
  local f=fixture({opening=100,pickupEnabled=true,
   entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
  f.toggle(true,f.garage);f.farm();f.advance(.1);f.close(true)
  f.advance(2)
  assert(f.counts.entries==0 and #f.pickupBegins==0 and f.state.Farming,
   'panel closure entered the next garage before delayed '..winnerEvent)
  assert(f.actualEntry(nextGarage)=='pickup_pending' and f.counts.teleports==0,
   'real FarmGarage teleported while the previous result was unresolved')
  f[winnerEvent]();f.advance(.3)
  assert(#f.pickupBegins==1 and f.counts.entries==0,'delayed own win did not retain the handoff for collection')
  assert(f.actualEntry(nextGarage)=='pickup_pending' and f.counts.teleports==0,
   'real FarmGarage teleported during collection')
  f.hub.FinishedWonPickup={garage=f.garage,serial=f.hub.IndexAuctionSerial}
  f.advance(.3)
  assert(f.counts.entries==0 and f.actualEntry(nextGarage)=='pickup_pending',
   'finished item record released farming while the pickup worker still owned its follow-up visit')
  f.finishPickup();f.advance(.3)
  assert(f.counts.entries==1 and f.records[1].garage==nextGarage,'collection completion did not release next-garage farming')
 end
 print('PASS delayed own-win signals hold both farm selection and real entry teleport until pickup finishes')
end

do
 local nextGarage=object('Model','Fallback')
 local f=fixture({opening=100,pickupEnabled=true,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 f.toggle(true,f.garage);f.farm();f.advance(.1);f.close(true)
 f.garage.Parent=nil;f.advance(1)
 assert(f.counts.entries==0 and f.actualEntry(nextGarage)=='pickup_pending' and f.counts.teleports==0,
  'garage removal was treated as a loss before the delayed own-win result')
 f.sold();f.advance(.2)
 assert(#f.pickupBegins==1 and f.counts.entries==0,'removed garage lost its delayed own-win handoff')
 f.finishPickup();f.advance(.3)
 assert(f.counts.entries==1,'completed removed-garage pickup did not release farming')
 print('PASS garage removal cannot release a pending win while captured items may still exist')
end

do
 local nextGarage=object('Model','Fallback')
 local f=fixture({opening=100,pickupEnabled=true,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 f.toggle(true,f.garage);f.farm();f.advance(.1)
 f.chat(object('Model','Auctioneer'),'Sold to OtherPlayer','Chat')
 f.advance(.2)
 assert(f.counts.entries==0 and f.rawOpen(),'other winner made farming leave a still-visible countdown')
 f.close(true);f.advance(1.3)
 assert(f.counts.entries==1 and #f.pickupBegins==0,'confirmed loss did not release farming')
 local direct=fixture({opening=100,pickupEnabled=true})
 direct.toggle(true,direct.garage);direct.close(true)
 direct.chat(object('Model','Auctioneer'),'Sold to OtherPlayer','Chat')
 assert(direct.actualEntry(nextGarage)=='start_failed' and direct.counts.teleports==1,
  'real FarmGarage remained blocked after a proven loss')
 print('PASS strict other-winner loss releases the handoff only after the countdown closes')
end

do
 local nextGarage=object('Model','Fallback')
 local f=fixture({opening=99,pickupEnabled=true,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 f.toggle(true,f.garage);f.farm();f.advance(2)
 assert(f.counts.leaves==1 and f.counts.entries==1 and #f.pickupBegins==0,
  'minimum-bid skip was stranded by the pickup result guard')
 local missing=fixture({opening=100,pickupEnabled=true,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 missing.toggle(true,missing.garage);missing.farm();missing.advance(.1);missing.close(true)
 missing.advance(10) -- Include the existing selected-tier fallback grace after result expiry.
 assert(missing.counts.entries==1 and missing.records[1].garage==nextGarage and #missing.pickupBegins==0,
  'unresolved closed auction permanently prevented the next farming entry')
 assert(missing.state.AutoBid and missing.state.AutoPickupWonItems and missing.counts.pendingPickupCancels==1,
  'unresolved-result recovery disabled a toggle or failed to release its unconfirmed capture')
 assert(missing.hub.PickupHandoff.outcome=='expired','unresolved result was incorrectly reported as a win or loss')
 print('PASS confirmed filter skip and expired unresolved result both release next-garage farming')
end

do
 local nextGarage=object('Model','Fallback')
 local f=fixture({opening=100,pickupEnabled=true,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 f.toggle(true,f.garage);f.farm();f.advance(.1);f.close(true);f.advance(2)
 assert(f.counts.entries==0,'unresolved result did not receive a replication grace period')
 f.toggleFarming(false);f.advance(2);f.toggleFarming(true);f.advance(9)
 assert(f.counts.entries==1 and f.records[1].garage==nextGarage,
  'Farming OFF then ON remained blocked until Auto Pickup was toggled')
 assert(f.state.AutoPickupWonItems and f.state.AutoBid and f.counts.pickupCancels==0,
  'Farming restart disabled pickup or cancelled independent confirmed work')
 assert(f.counts.pendingPickupCancels==1 and f.hub.PickupHandoff.outcome=='expired',
  'Farming restart did not retire exactly the stale unconfirmed auction')
 print('PASS actual Farming OFF/ON recovers a missing result without cycling Auto Pickup')
end

do
 local f=fixture({opening=100,pickupEnabled=true})
 f.toggle(true,f.garage);f.close(true)
 assert(f.hub.PickupTransitionBlocked(),'unresolved result was released before its grace')
 f.advance(9)
 assert(not f.hub.PickupTransitionBlocked() and f.state.Farming and f.state.AutoBid,
  'expiring unknown result disabled farming or bidding')
 local handoff=f.hub.PickupHandoff
 for _=1,4 do
  f.advance(1)
  assert(not f.hub.PickupTransitionBlocked() and f.hub.PickupHandoff==handoff,
   'stale ClosedAuctionContext rearmed an expired handoff')
 end
 assert(f.counts.pendingPickupCancels==1 and #f.pickupBegins==0,'expired handoff repeatedly cancelled or invented pickup')
 f.sold()
 assert(f.hub.HasCompletedAuction(f.garage) and #f.pickupBegins==1 and f.hub.PickupBusy(),
  'late proven own win before the next auction was discarded by the expiry sentinel')
 assert(f.hub.PickupTransitionBlocked(),'late confirmed pickup did not reclaim movement ownership')
 f.finishPickup()
 assert(not f.hub.PickupTransitionBlocked(),'completed late pickup did not release farming')
 print('PASS expired handoff stays retired but accepts a late verified win before the next auction')
end

do
 local nextGarage=object('Model','Fallback')
 local f=fixture({opening=100,pickupEnabled=true,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 f.toggle(true,f.garage);f.farm();f.advance(.1);f.close(true);f.advance(7.5)
 assert(f.counts.entries==0 and f.counts.pendingPickupCancels==0,'grace released a still-pending own-win result')
 f.sold();f.advance(12)
 assert(f.counts.entries==0 and #f.pickupBegins==1 and f.hub.PickupBusy(),
  'confirmed pickup/full-capacity wait was expired like an unknown result')
 assert(f.state.Farming and f.state.AutoBid and f.counts.pendingPickupCancels==0,
  'live confirmed pickup was cancelled or toggles changed after the grace deadline')
 f.finishPickup();f.advance(.3)
 assert(f.counts.entries==1,'resolved pickup failed to release the next garage')
 print('PASS late win within grace retains confirmed pickup ownership beyond the unknown-result deadline')
end

do
 for _,kind in ipairs({'visible','server-open','paused'}) do
  local f=fixture({opening=100,pickupEnabled=true})
  f.toggle(true,f.garage)
  if kind=='server-open' then f.close(false)
  elseif kind=='paused' then f.close(true);f.pausedUI(true) end
  for _=1,12 do f.hub.PickupTransitionBlocked();f.advance(1) end
  assert(f.counts.pendingPickupCancels==0 and f.hub.PickupHandoff.outcome~='expired',
   kind..' auction was expired while it still owned the player')
  assert(f.state.Farming and f.state.AutoBid,'active auction switched farming or bidding off')
  if kind=='paused' then
   assert(f.hub.PickupTransitionBlocked(),'visible pause UI failed to hold the next farming transition')
   f.pausedUI(false)
   assert(f.hub.PickupTransitionBlocked(),'closing pause UI skipped the delayed-result grace')
   f.advance(9)
   assert(not f.hub.PickupTransitionBlocked() and f.counts.pendingPickupCancels==1,
    'cleared paused UI retained the old handoff indefinitely')
  end
 end
 print('PASS visible auctions, server-open auctions and live pause UI cannot expire as stale results')
end

do
 local nextGarage=object('Model','Fallback')
 local f=fixture({opening=100,pickupEnabled=false,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 f.farm();f.advance(.1);f.close(true);f.advance(1.3)
 assert(f.counts.entries==1,'pickup OFF changed the legacy closed-auction handoff')
 local off=fixture({opening=100,pickupEnabled=true,
  entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
 off.toggle(true,off.garage);off.farm();off.advance(.1);off.close(true);off.advance(.3)
 assert(off.counts.entries==0)
 off.togglePickup(false);off.advance(1.3)
 assert(off.counts.entries==1 and not off.hub.PickupHandoff,'toggle OFF did not release an unresolved handoff')
 print('PASS disabled pickup retains the original handoff and disabling releases a pending result')
end

do
 local nextGarage=object('Model','Fallback')
 local f=fixture({opening=100,pickupEnabled=true})
 f.toggle(true,f.garage);f.sold();f.close(false)
 assert(f.hub.HasCompletedAuction() and #f.pickupBegins==1 and f.hub.PickupBusy())
 local serial=f.hub.IndexAuctionSerial
 f.state.Farming=false;f.hub.CancelWonPickup()
 assert(not f.hub.PickupBusy(),'fixture did not cancel the first pickup job')
 f.state.Farming=true
 assert(f.actualEntry(nextGarage)=='pickup_pending' and f.counts.teleports==0,
  'resuming farming escaped the uncollected won garage')
 assert(#f.pickupBegins==2 and f.pickupBegins[2].garage==f.garage and f.pickupBegins[2].serial==serial,
  'resuming farming did not recreate exactly the cancelled garage pickup')
 assert(f.actualEntry(nextGarage)=='pickup_pending' and #f.pickupBegins==2,
  'repeated farm transition checks duplicated the resumed pickup job')
 f.finishPickup()
 assert(f.actualEntry(nextGarage)=='start_failed' and f.counts.teleports==1 and #f.pickupBegins==2,
  'finished pickup was restarted or continued blocking the next garage')
 print('PASS farming restart resumes a cancelled won-garage pickup once and never restarts finished pickup')
end

do
 local cases=0
 for _,pauseEnabled in ipairs({false,true}) do
  for _,farming in ipairs({false,true}) do
   for _,mode in ipairs({'pickup','lostfound','both'}) do
    for _,result in ipairs({'sold','banner'}) do
     local f=fixture({opening=100,pauseEnabled=pauseEnabled,farming=farming,
      pickupEnabled=mode~='lostfound',lostFoundEnabled=mode~='pickup'})
     f.toggle(true,f.garage);f.pause();f[result]();f.advance(3)
     assert(f.rawOpen() and not f.hub.AuctionCompletion and #f.pickupBegins==0 and #f.lostFoundVisits==0,
      'natural countdown started post-auction work: '..mode..'/'..result)
     f.close(true);f.advance(.2)
     assert(f.hub.AuctionCompletion and f.hub.AuctionCompletion.garage==f.garage,
      'confirmed own win was lost during natural final countdown: '..mode..'/'..result)
     if mode=='lostfound' then
      assert(#f.pickupBegins==0 and #f.lostFoundVisits==1 and f.hub.PostAuctionLostFoundBusy(),
       'Lost Found alone did not receive the completed auction')
     else
      assert(#f.pickupBegins==1 and f.pickupBegins[1].garage==f.garage and #f.lostFoundVisits==0,
       'pickup must own the garage before its follow-up Lost Found visit')
     end
     f[result]();f.advance(.2)
     assert(#f.pickupBegins<=1 and #f.lostFoundVisits<=1,'duplicate result duplicated post-auction work')
     if not pauseEnabled then assert(f.counts.pauses==0,'Pause OFF sent a pause request') end
     if not farming then assert(not f.state.Farming and f.counts.entries==0,'manual completion enabled farming') end
     f.stop();cases+=1
    end
   end
  end
 end
 print('PASS '..cases..' natural completion cases: pause on/off, manual/farming, pickup/Lost Found/both and delayed own-win closure')
end

do
 for _,mode in ipairs({'pickup','lostfound'}) do
  for _,event in ipairs({'pickup','won'}) do
   for _,closeFirst in ipairs({false,true}) do
    local f=fixture({opening=100,farming=false,pauseEnabled=false,
     pickupEnabled=mode=='pickup',lostFoundEnabled=mode=='lostfound'})
    assert(f.hub.AuctionCompletionSource=='sold','fallback fixture must retain NPCChat')
    f.toggle(true,f.garage)
    if closeFirst then f.close(true) end
    f[event]()
    if not closeFirst then
     assert(not f.hub.AuctionCompletion and #f.pickupBegins==0 and #f.lostFoundVisits==0,
      'fallback result bypassed the visible countdown')
     f.advance(.2);f.close(true)
    end
    f.advance(.2)
    assert(f.hub.AuctionCompletion and (mode=='pickup' and #f.pickupBegins==1 or mode=='lostfound' and #f.lostFoundVisits==1),
     'secondary '..event..' was ignored for '..mode..' because NPCChat exists')
    f.stop()
   end
  end
 end
 print('PASS pickup/notification fallback for each consumer before or after natural closure')
end

do
 local nextGarage=object('Model','Fallback')
 for _,result in ipairs({'sold','banner','pickup','won'}) do
  local f=fixture({opening=100,pauseEnabled=false,pickupEnabled=false,lostFoundEnabled=true,
   entries={{name='Fallback',garage=nextGarage,index=1,price=100,available=true,affordable=true}}})
  f.toggle(true,f.garage);f.farm();f.advance(.1);f.close(true);f.advance(1)
  assert(f.counts.entries==0,'Lost Found-only handoff left before the own-win result')
  f[result]();f.advance(.2)
  assert(#f.lostFoundVisits==1 and f.counts.entries==0 and f.hub.PickupTransitionBlocked(),
   'Lost Found visit did not reserve the completed-auction handoff')
  assert(f.actualEntry(nextGarage)=='pickup_pending' and f.counts.teleports==0,
   'real entry teleported away during a Lost Found visit')
  f.finishLostFound();f.advance(.3)
  assert(f.counts.entries==1 and #f.lostFoundVisits==1,'finished Lost Found visit did not release exactly once')
  f.stop()
 end
 print('PASS Lost Found-only completion owns movement until its visit finishes for all result sources')
end

do
 local f=fixture({opening=100,pauseEnabled=false,pickupEnabled=true,lostFoundEnabled=true,farming=false})
 f.toggle(true,f.garage);f.pickup();f.advance(.1)
 local handoff=f.hub.PickupHandoff
 f.togglePickup(false)
 assert(f.hub.PickupHandoff==handoff and f.hub.PendingPickupWinObservation,
  'pickup OFF erased a result still needed by Lost Found')
 f.close(true);f.advance(.2)
 assert(#f.pickupBegins==0 and #f.lostFoundVisits==1,'remaining Lost Found consumer did not finish pending own win')
 f.stop()
 local loss=fixture({opening=100,pauseEnabled=false,lostFoundEnabled=true,farming=false})
 loss.toggle(true,loss.garage);loss.chat(object('Model','Auctioneer'),'Sold to OtherPlayer','Chat');loss.close(true)
 assert(not loss.hub.PickupTransitionBlocked() and #loss.lostFoundVisits==0 and #loss.pickupBegins==0,
  'another player win triggered own post-auction work')
 loss.stop()
 print('PASS independent consumer toggles preserve needed results and confirmed losses never start collection')
end

do
 for _,mode in ipairs({'pickup','lostfound','both'}) do
  local f=fixture({opening=100,pauseEnabled=true,farming=false,
   pickupEnabled=mode~='lostfound',lostFoundEnabled=mode~='pickup',
   area='Admin Event',garageName='Admin Storage Unit 3'})
  f.toggle(true,f.garage);f.pause();f.advance(.5)
  assert(f.counts.pauses==0 and not f.hub.PickupPauseStage and not f.hub.PauseLostFoundVisit,
   'unsupported Admin pause requested or staged early movement')
  f.sold();f.advance(1)
  assert(not f.hub.AuctionCompletion and #f.pickupBegins==0 and #f.lostFoundVisits==0,
   'Admin work started before natural completion')
  f.close(true);f.advance(.2)
  assert(f.hub.AuctionCompletion and (mode=='lostfound' and #f.lostFoundVisits==1 or mode~='lostfound' and #f.pickupBegins==1),
   'Admin natural completion was blocked by Pause setting')
  f.stop()
 end
 print('PASS Admin Event ignores unsupported Pause requests and completes naturally with each consumer mode')
end

-- Natural auction: the local pickup-start event is emitted without zone exit.
do
 local cases=0
 for _,pauseEnabled in ipairs({false,true}) do
 for _,farming in ipairs({false,true}) do
  for _,mode in ipairs({'pickup','lostfound','both'}) do
   for _,when in ipairs({'before-hide','after-hide'}) do
    local f=fixture({opening=100,pauseEnabled=pauseEnabled,farming=farming,
     pickupEnabled=mode~='lostfound',lostFoundEnabled=mode~='pickup',
     area='Admin Event',garageName='Admin Storage Unit 3'})
    f.toggle(true,f.garage);f.pause();f.advance(.3)
    assert(f.hub.ActiveAuctionAreaOpen and f.rawOpen(),'fixture must observe a live auction')
    if when=='before-hide' then
     f.pickup(37500,6);f.advance(1)
     assert(not f.hub.AuctionCompletion and #f.pickupBegins==0 and #f.lostFoundVisits==0,
      'pickup-start may not skip a visible countdown')
     f.close(false)
    else
     f.close(false);f.advance(.1);f.pickup(37500,6)
    end
    f.advance(.3)
    assert(f.hub.AuctionCompletion and f.hub.AuctionCompletion.garage==f.garage,
     'natural pickup-start requires an auction-zone exit: '..mode..'/'..when)
    assert(mode=='lostfound' and #f.lostFoundVisits==1 or mode~='lostfound' and #f.pickupBegins==1,
     'natural pickup-start did not dispatch the enabled consumer')
    assert(f.counts.pauses==0,'natural Admin auction made an unsupported pause request')
    if not farming then assert(not f.state.Farming and f.counts.entries==0,'manual collection enabled farming') end
    f.pickup(37500,6);f.advance(.2)
    assert(#f.pickupBegins<=1 and #f.lostFoundVisits<=1,'repeated pickup-start duplicated collection')
    f.stop();cases+=1
   end
  end
 end
 end
 print('PASS '..cases..' typed pickup-start cases without an auction-zone exit')
end

-- A payload is not enough without a visible auction belonging to this context.
do
 local hidden=fixture({opening=100,pauseEnabled=false,farming=false,pickupEnabled=true})
 hidden.close(false);hidden.pause();hidden.pickup(37500,6);hidden.advance(1)
 assert(not hidden.hub.AuctionCompletion and #hidden.pickupBegins==0,
  'typed pickup-start invented a win before observing this auction')
 hidden.stop()
 for _,args in ipairs({{}, {37500}, {'37500',6}, {37500,'6'}, {-1,6}, {37500,-1}, {37500,1.5}, {math.huge,6}, {37500,math.huge}, {0/0,6}}) do
  local f=fixture({opening=100,pauseEnabled=false,farming=false,pickupEnabled=true})
  f.pause();f.advance(.3);f.pickup(table.unpack(args));f.close(false);f.advance(1)
  assert(not f.hub.AuctionCompletion and #f.pickupBegins==0,'malformed pickup payload confirmed an open area')
  f.stop()
 end
 print('PASS unobserved auction and malformed payloads cannot confirm an open-area win')
end

do
 for _,invalidate in ipairs({'serial','filter','off','lost'}) do
  local f=fixture({opening=100,pauseEnabled=false,farming=false,pickupEnabled=true})
  f.pause();f.advance(.3);f.pickup(37500,6);f.advance(.1)
  if invalidate=='serial' then f.toggle(true,object('Model','Next'))
  elseif invalidate=='filter' then f.hub.AuctionFilterLeavingSerial=f.hub.IndexAuctionSerial
  elseif invalidate=='off' then f.state.AutoPickupWonItems=false
  else f.chat(object('Model','Auctioneer'),'Sold to OtherPlayer','Chat') end
  f.close(false);f.advance(1)
  assert(not f.hub.AuctionCompletion and #f.pickupBegins==0,
   'pending typed pickup result survived '..invalidate..' invalidation')
  f.stop()
 end
 print('PASS typed pickup signal cannot cross serial, leave, disable or confirmed loss')
end

-- A real pause and a long-lived bidding panel are not natural completion.
do
 local paused=fixture({opening=100,pauseEnabled=false,farming=false,pickupEnabled=true})
 paused.pause();paused.advance(.3);paused.pausedUI(true)
 paused.pickup(37500,6);paused.close(false);paused.advance(.5)
 assert(not paused.hub.AuctionCompletion and #paused.pickupBegins==0,
  'typed pickup signal collected while the paused label remained visible')
 paused.stop()
 local expired=fixture({opening=100,pauseEnabled=false,farming=false,pickupEnabled=true})
 expired.pause();expired.advance(.3);expired.pickup(37500,6);expired.advance(3.5)
 assert(not expired.hub.AuctionCompletion and not expired.hub.PendingPickupWinObservation,
  'typed pickup signal did not expire while bidding remained visible')
 expired.close(false);expired.advance(.3)
 assert(not expired.hub.AuctionCompletion and #expired.pickupBegins==0,
  'expired typed pickup signal completed an unrelated later closure')
 expired.stop()
 print('PASS paused UI and expired natural-closing evidence cannot begin collection')
end


-- Renewed bidding after the pickup signal invalidates its closing evidence.
do
 for _,change in ipairs({'higher','equal','other-garage'}) do
  local f=fixture({opening=100,pauseEnabled=false,farming=false,pickupEnabled=true})
  f.pause();f.advance(.3);f.update(100,'Bidding',nil,110,f.garage)
  f.pickup(100,6);f.advance(.1)
  if change=='higher' then f.update(110,'Bidding',nil,120,f.garage)
  elseif change=='equal' then f.update(100,'Bidding',nil,110,f.garage)
  else f.update(110,'Bidding',nil,120,object('Model','Other Garage')) end
  f.close(false);f.advance(.3)
  if change=='higher' then
   assert(not f.hub.AuctionCompletion and #f.pickupBegins==0,
    'higher bid after pickup-start still authorized collection')
  else
   assert(f.hub.AuctionCompletion and #f.pickupBegins==1,
    'duplicate or unrelated bid cancelled valid natural completion: '..change)
  end
  f.stop()
 end
 print('PASS renewed current-garage bidding invalidates pickup evidence while duplicate and unrelated updates do not')
end


-- Final bid echoes at or below the declared pickup price are not new bidding.
do
 for _,hadBid in ipairs({false,true}) do
  for _,amount in ipairs({37000,37500}) do
   local f=fixture({opening=100,pauseEnabled=false,farming=false,pickupEnabled=true})
   f.pause();f.advance(.3)
   if hadBid then f.update(100,'Bidding',nil,110,f.garage) end
   f.pickup(37500,6);f.advance(.1)
   f.update(amount,'Bidding',nil,amount+100,f.garage)
   f.close(false);f.advance(.3)
   assert(f.hub.AuctionCompletion and #f.pickupBegins==1,
    'final winning-bid echo cancelled a matching pickup price')
   f.stop()
  end
 end
 print('PASS first and later final bid echoes at or below pickup price preserve natural completion')
end

-- A pickup result cheaper than this auction's known bid is stale, even after exit.
do
 for _,prior in ipairs({'higher','equal','lower','other-garage','other-serial'}) do
  for _,closed in ipairs({false,true}) do
   local f=fixture({opening=100,pauseEnabled=false,farming=false,pickupEnabled=true})
   f.pause();f.advance(.3)
   if prior=='other-garage' then f.update(40000,'Bidding',nil,41000,object('Model','Other Garage'))
   elseif prior=='other-serial' then
    f.hub.PickupCompletionBid={garage=f.garage,serial=f.hub.IndexAuctionSerial-1,amount=40000}
   else
    local amount=prior=='higher' and 40000 or prior=='equal' and 37500 or 37000
    f.update(amount,'Bidding',nil,amount+100,f.garage)
   end
   f.close(closed);f.pickup(37500,6);f.advance(.3)
   if prior=='higher' then
    assert(not f.hub.AuctionCompletion and #f.pickupBegins==0 and not f.hub.PendingPickupWinObservation,
     'pickup price below a known current bid fell back to weaker confirmation')
   else
    assert(f.hub.AuctionCompletion and #f.pickupBegins==1,
     'compatible or stale-context bid blocked typed pickup result: '..prior)
   end
   f.stop()
  end
 end
 print('PASS known current higher bids reject stale prices without weak fallback; equal, lower and unrelated bids allow completion')
end


-- Selected-auction rotation uses the real entry, bid, pause and leave paths.
local function rotatingFixture(options)
 options=options or {}
 options.enabled=options.enabled==true
 options.rotating=options.rotating~=false
 options.pauseEnabled=options.pauseEnabled~=false
 options.area='Lucky Beach';options.garageName='Beach Locker'
 local f
 if not options.onTeleport then
  options.onTeleport=function(g)
   if options.rotating then
    assert(f.hub.IsFarmRotationAuction(g),'fallback was not marked before entry movement')
    assert(not f.hub.IndexBidAllowed(),'rotation allowed a bid during entry')
   end
   f.open();f.toggle(true,g);return true
  end
 end
 f=fixture(options)
 f.state.SelectedAuction='Surf Shack'
 f.close(true)
 f.hub.ClosedAuctionContext=nil;f.hub.PickupHandoff=nil
 return f,options
end

-- Ordinary fallback bidding must remain exactly as before when this option is off.
do
 local f=rotatingFixture({rotating=false,pauseEnabled=false,opening=100})
 f.bid()
 f.task.delay(1,function() f.sold();f.close(true) end)
 assert(f.run(function() return f.actualEntry(f.garage,'Beach Locker') end)=='finished')
 assert(f.counts.bids>0 and f.counts.leaves==0 and not f.hub.FarmRotationTarget)
 f.stop()
 print('PASS rotation OFF preserves ordinary fallback bidding and completion')
end

-- Rotation is established before entry can open bidding and overrides bid/index/price choices.
do
 for _,mode in ipairs({'none','minimum','index','both'}) do
  local f=rotatingFixture({opening=100,minimum=1,enabled=mode=='minimum' or mode=='both',
   index=mode=='index' or mode=='both',outline=true,pickupEnabled=true,lostFoundEnabled=true})
  f.bid();f.pause()
  local result=f.run(function() return f.actualEntry(f.garage,'Beach Locker') end)
  assert(result=='filter_skipped',mode..': '..tostring(result)..' leaves='..f.counts.leaves..' bids='..f.counts.bids)
  assert(f.counts.leaves==1 and f.counts.bids==0 and f.counts.pauses==0,'rotation bid or paused: '..mode)
  assert(not f.hub.FarmRotationTarget and f.hub.FarmCompletedInstances[f.garage])
  assert(#f.pickupBegins==0 and #f.lostFoundVisits==0,'leaving a rotation auction invented a win')
  assert(f.state.SelectedArea=='Lucky Beach' and f.state.SelectedAuction=='Surf Shack')
  f.stop()
 end
 print('PASS rotation arms before actual entry and skips fallback without bidding pause or filter overrides')
end

-- Available selected auctions retain priority, and manually entered auctions are never disposable.
do
 local options={entries={}}
 local f=rotatingFixture(options)
 local preferred=object('Model','Surf Shack')
 options.entries={{name='Beach Locker',garage=f.garage,price=1000,index=2,available=true,affordable=true},
  {name='Surf Shack',garage=preferred,price=100,index=1,available=true,affordable=true}}
 assert(f.run(function() return f.actualEntry(f.garage,'Beach Locker') end)=='priority_changed')
 assert(f.counts.teleports==0 and f.counts.leaves==0)
 local name,g=f.hub.FindFarmableAuction('Lucky Beach')
 assert(name=='Surf Shack' and g==preferred)
 f.open();f.toggle(true,f.garage);f.bid();f.pause();f.advance(.25)
 assert(not f.hub.IsFarmRotationAuction(f.garage) and f.counts.leaves==0 and f.counts.bids>0,
  'toggle made a manual auction disposable')
 f.stop()
 print('PASS selected priority is preserved and manually entered auctions never inherit rotation')
end

-- A rejected leave retries only this garage; an unresolved request cannot start another.
do
 local f=rotatingFixture({opening=100,replies={{result=false},{result=true,close=true,serverClose=true}}})
 f.bid();f.pause()
 assert(f.run(function() return f.actualEntry(f.garage,'Beach Locker') end)=='filter_skipped')
 assert(f.counts.leaves==2 and f.counts.bids==0 and f.counts.pauses==0)
 f.stop()
 local pending,options=rotatingFixture({replies={{result=true,delay=2,close=true,serverClose=true}},entries={}})
 local result
 pending.task.spawn(function() result=pending.actualEntry(pending.garage,'Beach Locker') end)
 pending.advance(.7)
 assert(pending.hub.IndexLeaveRequest and pending.counts.leaves==1 and result==nil)
 options.entries={{name='Surf Shack',garage=object('Model','Surf Shack'),price=10,index=1,available=true,affordable=true}}
 pending.farm();pending.advance(.5)
 assert(pending.counts.entries==0 and pending.counts.leaves==1,'entered or replayed leave while previous request unresolved')
 pending.advance(2)
 assert(result=='filter_skipped' and pending.counts.entries==1 and pending.records[1].name=='Surf Shack')
 pending.stop()
 print('PASS rejected rotation leaves retry and unresolved replies block next-auction entry')
end

-- Editing controls before a leave cancels disposal; after send the request must be retired safely.
do
 for _,change in ipairs({'toggle','area','selection','run'}) do
  local f=rotatingFixture()
  local result
  f.task.spawn(function() result=f.actualEntry(f.garage,'Beach Locker') end)
  f.advance(.05)
  if change=='toggle' then f.state.RotateUnavailableAuctions=false
  elseif change=='area' then f.state.SelectedArea='Junk Yard'
  elseif change=='selection' then f.state.SelectedAuction='Beach Locker'
  else f.runIds.Farming+=1 end
  f.advance(.6)
  assert(f.counts.leaves==0,'stale rotation left after '..change)
  assert(not f.hub.IsFarmRotationAuction(f.garage),'stale marker survived '..change)
  f.stop()
 end
 local f=rotatingFixture({replies={{result=true,delay=1,close=true,serverClose=true}}})
 local result
 f.task.spawn(function() result=f.actualEntry(f.garage,'Beach Locker') end)
 f.advance(.6);assert(f.hub.IndexLeaveRequest)
 f.state.RotateUnavailableAuctions=false;f.state.SelectedAuction='Beach Locker';f.bid()
 f.advance(.5);assert(f.counts.bids==0 and result==nil,'control edits escaped an in-flight leave')
 f.advance(1)
 assert(result=='filter_skipped' and f.counts.leaves==1 and not f.hub.IndexLeaveRequest)
 f.stop()
 print('PASS rotation control edits cancel unsent work and retain already-sent leave ownership')
end

-- A previous won garage keeps priority over rotation until its pickup has finished.
do
 local f=fixture({opening=100,pickupEnabled=true,rotating=true,enabled=false})
 f.close(true);f.sold();assert(f.hub.HasCompletedAuction() and f.pendingPickup())
 f.state.SelectedAuction='Surf Shack'
 local target=object('Model','Beach Locker')
 assert(f.run(function() return f.actualEntry(target,'Beach Locker') end)=='pickup_pending')
 assert(f.counts.teleports==0 and f.counts.leaves==0 and not f.hub.FarmRotationTarget)
 assert(f.pendingPickup().garage==f.garage)
 f.stop()
 print('PASS won-item collection remains ahead of a new rotation auction')
end


-- Actual farming reselects within this area after each confirmed disposal.
do
 local f,options
 options={actualFarm=true,entries={}}
 options.onTeleport=function(g)
  assert(f.state.SelectedArea=='Lucky Beach' and f.state.SelectedAuction=='Surf Shack')
  assert(not f.rawOpen() and not f.hub.ActiveAuctionAreaOpen,'next rotation started before closure')
  if g.Name=='Surf Shack' then
   assert(not f.hub.IsFarmRotationAuction(g),'preferred auction was marked disposable')
   f.state.Farming=false;return true
  end
  assert(f.hub.IsFarmRotationAuction(g) and not f.hub.IndexBidAllowed())
  f.open();f.toggle(true,g);return true
 end
 f=rotatingFixture(options)
 local other=object('Model','Beach Crate')
 local preferred=object('Model','Surf Shack')
 options.entries={{name='Beach Locker',garage=f.garage,price=100,index=2,available=true,affordable=true},
  {name='Beach Crate',garage=other,price=90,index=1,available=true,affordable=true}}
 options.replies={{result=true,close=true,serverClose=true},{result=true,close=true,serverClose=true,run=function()
  table.insert(options.entries,{name='Surf Shack',garage=preferred,price=10,index=3,available=true,affordable=true})
 end}}
 f.bid();f.pause();f.farm();f.advance(4)
 assert(f.counts.leaves==2 and f.counts.entries==3,'rotation did not continue to the newly available selection')
 assert(f.records[1].name=='Beach Locker' and f.records[2].name=='Beach Crate' and f.records[3].name=='Surf Shack')
 for _,record in ipairs(f.records) do assert(record.area=='Lucky Beach') end
 assert(f.counts.bids==0 and f.counts.pauses==0 and not f.state.Farming)
 f.stop()
 print('PASS full rotation loop retires fallbacks and resumes exact selected type within its area')
end

-- OFF must retire an uncommitted marker immediately; re-enabling cannot skip a live auction.
do
 local f=rotatingFixture()
 f.task.spawn(function() f.actualEntry(f.garage,'Beach Locker') end)
 f.advance(.05);assert(f.hub.IsFarmRotationAuction(f.garage))
 f.toggleRotation(false);f.toggleRotation(true)
 assert(not f.hub.IsFarmRotationAuction(f.garage),'OFF/ON revived a retired fallback marker')
 f.bid();f.advance(.7)
 assert(f.counts.bids>0 and f.counts.leaves==0,'re-enabled rotation disposed of a now-normal auction')
 f.stop()
 for _,change in ipairs({'area','selection','run'}) do
  local f=rotatingFixture()
  f.task.spawn(function() f.actualEntry(f.garage,'Beach Locker') end)
  f.advance(.05)
  if change=='area' then f.state.SelectedArea='Junk Yard'
  elseif change=='selection' then f.state.SelectedAuction='Beach Locker'
  else f.runIds.Farming=2 end
  assert(not f.hub.IsFarmRotationAuction(f.garage))
  f.state.SelectedArea='Lucky Beach';f.state.SelectedAuction='Surf Shack';f.runIds.Farming=1
  assert(not f.hub.IsFarmRotationAuction(f.garage),'invalidated marker revived after restoring '..change)
  f.stop()
 end
 print('PASS cancelled rotation cannot revive when toggles or selections are restored')
end


-- Restart preserves an accepted leave even when the area-close event never arrives.
do
 local f,options=rotatingFixture({replies={{result=true,delay=1.2,close=true}},entries={}})
 local result
 f.task.spawn(function() result=f.actualEntry(f.garage,'Beach Locker') end)
 f.advance(.6);assert(f.hub.IndexLeaveRequest and f.hub.FarmRotationTarget.leaving)
 f.toggleFarming(false);f.advance(.2);assert(result~=nil)
 options.entries={{name='Surf Shack',garage=object('Model','Surf Shack'),price=10,index=1,available=true,affordable=true}}
 f.toggleFarming(true);f.advance(2.5)
 assert(f.counts.leaves==1 and f.counts.entries==1,'restart lost or replayed the accepted rotation leave')
 assert(f.records[1].name=='Surf Shack' and not f.hub.FarmRotationTarget and not f.hub.IndexLeaveRequest)
 f.stop()
 print('PASS farming restart retains accepted rotation leave until hidden-UI closure settles')
end

'''

if rotation_frontend:
    assert re.search(r'RotateUnavailableAuctions\s*=\s*false', source)
    assert "['Rotate to Selected Auction']='RotateUnavailableAuctions'" in source
    harness += r'''
do
 local farming={}
 local rows,calls={},{}
 local function backendState(key,default) return default end
 local function backendToggle(key,value) table.insert(calls,{key=key,value=value}) end
 local function toggle(page,label,description,initial,callback)
  assert(page==farming);table.insert(rows,{label=label,initial=initial,callback=callback})
 end
''' + rotation_frontend + r'''
 assert(#rows==2 and rows[1].label=='Pause Auction' and rows[2].label=='Rotate to Selected Auction')
 assert(rows[2].initial==false,'rotation must default OFF')
 rows[2].callback(true);rows[2].callback(false)
 assert(#calls==2 and calls[1].key=='RotateUnavailableAuctions' and calls[1].value==true
  and calls[2].key=='RotateUnavailableAuctions' and calls[2].value==false)
 print('PASS actual Farming toggle appears directly under Pause Auction and routes ON/OFF to the default-off backend option')
end
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'minimum_bid.lua'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
