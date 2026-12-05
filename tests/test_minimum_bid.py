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
events = block('do\n    local update = AuctionEvents:FindFirstChild("UpdateCurrentWinningBid")',
               'ThisHubInstance.EnsureBidPosition = function()')
gate = block('ThisHubInstance.IndexBidAllowed = function()', 'local AutoBidLoopRunning')
bid = block('local AutoBidLoopRunning', 'ThisHubInstance.SetAutoBid = function')
pause = block('local function FireAuctionPause()', '\nStartPauseAuctionWatcher()')
leave = block('ThisHubInstance.IndexSkipUntil = setmetatable', 'local function FarmGarage(')
wait = block('local function WaitForAuctionFinished(', 'local NetWorthRejectedGarages =')
route = block('ThisHubInstance.FindFarmableAuction = function', 'ThisHubInstance.FormatAuctionOption =')
farm = block('local function StartFarming(', '\nlocal function GetMyVehicle(')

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
 function value:IsA(kind) return kind==self.ClassName or kind=='GuiButton' and self.ClassName=='TextButton' end
 function value:GetAttribute(key) return self.attributes[key] end
 function value:GetChildren() return self.children end
 function value:GetDescendants()
  local result={}
  local function visit(node) for _,child in ipairs(node.children) do table.insert(result,child);visit(child) end end
  visit(self);return result
 end
 function value:FindFirstChild(name) for _,child in ipairs(self.children) do if child.Name==name then return child end end end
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
  Farming=true,AutoBid=true,PauseAuction=true,AutoCompleteIndex=options.index==true,
  SelectedArea='Area A',SelectedAuction='Preferred'}
 local RunIds={Farming=1}
 local HubDestroyed=false
 local garage=object('Model','Preferred',options.attributes or {})
 if options.opening~=nil then garage.attributes.StartingBid=options.opening end
 local outline=object('Highlight','SpotOutline');outline.Enabled=options.outline==true
 garage.children={object('Folder','Floorspace',nil,{object('Model','Item',nil,{outline})})}
 local container=object('Frame','Auction')
 local bidButton=object('TextButton','Bid')
 local uiOpen=true
 local buttonReady=true
 local ThisHubInstance={ActiveAuctionAreaOpen=true,ActiveAuctionAreaGarage=garage,IndexAuctionSerial=1,
  AuctionSnapshots={},FarmFallbackMissingSince={},FarmEntryRetryAfter={},FarmCompletedInstances={},
  PickupStartSerial=0,AuctioneerSoldSerial=0}
 local AuctionWonSerial=0
 local PendingGarageEntry={Garage=garage}
 local FarmingCompletedGarage
 local FarmingCurrentGarage=garage
 local FarmingBidGarage=garage
 local FarmingWaitingGarage=garage
 local FarmingBidRunId=1
 local PauseWatcherStarted=false
 local counts={bids=0,pauses=0,leaves=0,entries=0,position=0}
 local notifications={}
 local enterRecords={}
 local function GetAuctionContainer() return container end
 local function AuctionIsOpen() return uiOpen end
 local function GetBidButton() if uiOpen and buttonReady then return bidButton end end
 local function GetGaragePrompt(g) return g.prompt end
 local function Notify(title,message) table.insert(notifications,{title=title,message=message}) end
 local function TeleportToBidEntrySquare() end
 local function TeleportToSelectedLostFound() end
 local function WasNetWorthRejected() return false end
 local BidEvent={FireServer=function() counts.bids+=1 end}
 local RequestAuctionPause={FireServer=function() counts.pauses+=1 end}
 function ThisHubInstance.EnsureBidPosition()
  counts.position+=1
  if options.onPosition then options.onPosition(State,ThisHubInstance) end
 end
 function ThisHubInstance.SetToggle(key,value) State[key]=value end
 function ThisHubInstance.SetAutoBid(value) State.AutoBid=value end
 function ThisHubInstance.IsFarmGarageAvailable(g) return not ThisHubInstance.FarmCompletedInstances[g] end
 function ThisHubInstance.ScanFarmAuctions(area)
  assert(area==State.SelectedArea,'farmer escaped selected area')
  return {entries=options.entries or {}}
 end
 local leaveRemote={IsA=function(_,kind) return kind=='RemoteFunction' end}
 local updateEvent={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=signal()}
 local toggleEvent={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=signal()}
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
  if name=='UpdateCurrentWinningBid' then return updateEvent end
  if name=='ToggleAuctionArea' then return toggleEvent end
 end}
 local ReplicatedStorage={FindFirstChild=function(_,name)
  if name=='Events' then return {FindFirstChild=function(_,child) if child=='Auction' then return AuctionEvents end end} end
 end}
 local function FarmGarage(name,area,runId,g)
  assert(not uiOpen and not ThisHubInstance.ActiveAuctionAreaOpen,'entered another garage before leaving')
  counts.entries+=1;table.insert(enterRecords,{name=name,area=area,garage=g})
  State.Farming=false
  return 'finished'
 end
'''+core+events+gate+bid+pause+leave+wait+route+farm+r'''
 if options.opening~=nil then
  updateEvent.OnClientEvent:Fire(options.opening,'Starting',nil,options.opening+10,garage)
 end
 return {state=State,hub=ThisHubInstance,garage=garage,container=container,button=bidButton,
  counts=counts,notifications=notifications,records=enterRecords,advance=advance,run=run,task=task,
  bid=StartAutoBidLoop,pause=StartPauseAuctionWatcher,farm=function() StartFarming(1) end,
  check=function() return ThisHubInstance.CheckMinimumBidAuction(garage,1) end,
  checkIndex=function() return ThisHubInstance.CheckIndexAuction(garage,1) end,
  wait=function() return WaitForAuctionFinished(1,0,0,0) end,
  completed=function() return FarmingCompletedGarage end,
  close=function(server) uiOpen=false;if server then toggleEvent.OnClientEvent:Fire(false) end end,
  open=function() uiOpen=true end,
  update=function(...) updateEvent.OnClientEvent:Fire(...) end,
  toggle=function(...) toggleEvent.OnClientEvent:Fire(...) end,
  runIds=RunIds,
  ready=function(value) buttonReady=value end,
  stop=function() HubDestroyed=true end,
  now=function() return now end}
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
 assert(f.hub.CaptureMinimumStartingBid()==nil,'unbound early update was queued')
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
 local f=fixture({opening=99,index=true,outline=true,replies={
  {result=false},{result={ok=false}},{result={success=false}},{result=true,close=true}}})
 assert(f.run(f.check)=='skipped')
 assert(f.counts.leaves==4,'rejected leave not retried')
 assert(f.completed()==f.garage and f.hub.ActiveAuctionAreaOpen==false)
 assert(f.hub.MinimumBidSkipUntil[f.garage]>f.now() and not f.hub.IndexSkipUntil[f.garage])
 assert(f.hub.IndexLeaveRequest==nil and f.hub.MinimumBidLeavingSerial==nil)
 assert(f.state.Farming and f.state.AutoBid,'successful skip stopped automation')
 print('PASS minimum rejection overrides outline; rejected leaves retry and confirm closure')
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
 assert(preLeave.run(preLeave.check)=='pending' and preLeave.counts.leaves==0 and preLeave.hub.MinimumBidAllowed())
 local inFlight=fixture({opening=99,replies={{result=true,delay=.3,disable=true,close=true}}})
 assert(inFlight.run(inFlight.check)=='skipped','toggle off abandoned already-sent leave')
 local closedInFlight=fixture({opening=99,replies={{result=true,delay=.3,disable=true,close=true,serverClose=true}}})
 assert(closedInFlight.run(closedInFlight.check)=='skipped','area close erased leave latch before cleanup')
 assert(closedInFlight.completed()==closedInFlight.garage and closedInFlight.hub.MinimumBidLeavingSerial==nil)
 print('PASS delayed opening data, safe unknown timeout, threshold edits and toggle changes')
end

do
 local combined=fixture({opening=100,index=true,outline=true})
 assert(not combined.hub.IndexBidAllowed(),'minimum bypassed index approval')
 assert(combined.run(combined.checkIndex)=='matched' and combined.hub.IndexBidAllowed())
 combined.state.MinimumStartingBid=101
 assert(not combined.hub.IndexBidAllowed(),'index approval bypassed minimum')
 combined.state.MinimumBidEnabled=false
 assert(combined.hub.IndexBidAllowed(),'disabled minimum blocked approved index')
 combined.hub.IndexApprovedSerial=0
 assert(not combined.hub.IndexBidAllowed(),'stale index approval accepted')
 local minimumOnly=fixture({opening=100})
 assert(minimumOnly.hub.IndexBidAllowed())
 print('PASS independent and combined filters require current approvals')
end

do
 local f=fixture({opening=100})
 f.task.delay(.12,function() f.state.MinimumStartingBid=101 end)
 local finished,reason=f.run(f.wait)
 assert(finished==false and reason=='minimum_bid_skipped' and f.counts.leaves==1)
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
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'minimum_bid.lua'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
