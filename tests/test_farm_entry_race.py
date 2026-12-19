"""Exercise real farm entry, target selection and loop with contested garages.

Run: python tests/test_farm_entry_race.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/candidate.lua
Only Roblox world/transport boundaries are mocked; scheduler time is bounded.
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


def block(start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


availability = block('ThisHubInstance.FarmCompletedInstances =', 'ThisHubInstance.CheckAuctionFunds =')
selection = block('ThisHubInstance.FindFarmableAuction =', 'ThisHubInstance.FormatAuctionOption =')
entry = block('local function FarmGarage(', 'local function GetMyVehicle()')
# Production recovery helpers, if present, belong immediately before FarmGarage.
helper_start = source.find('ThisHubInstance.ReleaseUnconfirmedFarmEntry = function(')
if helper_start >= 0:
    entry = source[helper_start:source.index('local function FarmGarage(')] + entry

harness = r'''
local function fixture()
 local f={now=0,sequence=0,queue={},moves={},presses={},completed={},notifications={},waits={},pickups=false,open=false}
 local function enqueue(at,thread)
  f.sequence+=1;table.insert(f.queue,{at=at,sequence=f.sequence,thread=thread})
 end
 local task={}
 function task.spawn(fn,...)
  local args=table.pack(...);local thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)
  enqueue(f.now,thread);return thread
 end
 function task.delay(seconds,fn) enqueue(f.now+seconds,coroutine.create(fn)) end
 function task.wait(seconds) return coroutine.yield(seconds or .016) end
 function f:run(seconds)
  local untilTime=self.now+seconds;local steps=0
  while true do
   table.sort(self.queue,function(a,b) return a.at<b.at or a.at==b.at and a.sequence<b.sequence end)
   local event=self.queue[1]
   if not event or event.at>untilTime then break end
   table.remove(self.queue,1);self.now=event.at
   local ok,wait=coroutine.resume(event.thread);assert(ok,wait)
   if coroutine.status(event.thread)~='dead' then enqueue(self.now+(wait or 0),event.thread) end
   steps+=1;assert(steps<50000,'scheduler spin')
  end
  self.now=untilTime
 end
 f.after=task.delay
 local os={clock=function() return f.now end}
 local workspace={}
 local vector=setmetatable({}, {__sub=function() return {Magnitude=0} end})
 local root={Position=vector,CFrame={}}
 local function garage(id,index,name)
  local g={id=id,Name=name or 'Surf Shack Garage',Parent=workspace,index=index,
   prompt={Enabled=true,HoldDuration=0,MaxActivationDistance=10},destination={Position=vector,CFrame={}}}
  function g:IsDescendantOf(parent) return self.Parent==parent end
  return g
 end
 f.a=garage('taken',2);f.b=garage('next',1)
 f.garages={f.a,f.b}
 local HubDestroyed=false
 local State={Farming=true,SelectedArea='Lucky Beach',SelectedAuction='Surf Shack Garage',AutoBid=true}
 local RunIds={Farming=1}
 local ThisHubInstance={IndexAuctionSerial=0,PickupStartSerial=0,AuctioneerSoldSerial=0,
  AuctionSnapshots={},FarmEntryRetryAfter={},FarmFallbackMissingSince={},IndexSkipUntil={},MinimumBidSkipUntil={}}
 local FarmingCurrentGarage,FarmingWaitingGarage,FarmingBidGarage,FarmingBidRunId,FarmingCompletedGarage,PendingGarageEntry
 local AuctionWonSerial=0
 local function GetRoot() if not f.noRoot then return root end end
 local function GetGaragePrompt(g) return g and g.Parent and g.prompt end
 local function GetGarageDestination(g) return g and g.Parent and g.destination end
 local function GetGarageByNameForArea(_,name)
  for _,g in ipairs(f.garages) do if g.Parent and g.Name==name then return g end end
 end
 local function AuctionIsOpen() return f.open end
 local function GetBidButton() return f.bidButton end
 local function WasNetWorthRejected(_,_) return false end
 local function CanAffordGarage(g) return not g.unaffordable end
 local function Notify(title,message) table.insert(f.notifications,{title,message}) end
 local function TeleportToGarage(g)
  table.insert(f.moves,{garage=g,at=f.now})
  if f.onMove then return f.onMove(g)~=false end
  return true
 end
 local function FireGaragePrompt(g)
  table.insert(f.presses,{garage=g,at=f.now})
  if f.onPress then return f.onPress(g) end
  return true
 end
 local function TeleportToBidEntrySquare() f.bidMoves=(f.bidMoves or 0)+1 end
 local function WaitForAuctionFinished()
  table.insert(f.waits,{garage=FarmingCurrentGarage,at=f.now})
  while State.Farming and not f.finish do task.wait(.05) end
  return f.finish==true
 end
 ThisHubInstance.IsOwnAuctionDrop=function(g) return g~=nil and not g.foreignDrop end
 ThisHubInstance.CanEnterOwnedAuctionDrop=ThisHubInstance.IsOwnAuctionDrop
 ThisHubInstance.QuestTravelBusy=function() return false end
 ThisHubInstance.QuestTravelPending=function() return false end
 ThisHubInstance.EnsureBidPosition=function() f.ensures=(f.ensures or 0)+1 end
 ThisHubInstance.PickupTransitionBlocked=function() return f.pickups end
 ThisHubInstance.HasCompletedAuction=function(g) return g and f.completed[g] or false end
 ThisHubInstance.CheckAuctionFilters=function() return 'disabled' end
 ThisHubInstance.IsFarmRotationAuction=function() return false end
 ThisHubInstance.AuctionFiltersAllowed=function() return true end
 ThisHubInstance.BeginMinimumBidAuction=function() end
 ThisHubInstance.CancelMinimumBidAuction=function(g,run) f.cancelledMinimum={g,run} end
 ThisHubInstance.SetToggle=function(key,value) State[key]=value end
 ThisHubInstance.SetAutoBid=function(value) State.AutoBid=value end
''' + availability + r'''
 ThisHubInstance.ScanFarmAuctions=function(area)
  local snapshot={entries={}}
  for _,g in ipairs(f.garages) do
   table.insert(snapshot.entries,{name=g.Name,garage=g,index=g.index,price=100,
    affordable=not g.unaffordable,available=ThisHubInstance.IsFarmGarageAvailable(g)})
  end
  ThisHubInstance.AuctionSnapshots[area]=snapshot
  return snapshot
 end
''' + selection + entry + r'''
 f.state=State;f.hub=ThisHubInstance;f.ids=RunIds
 function f:start(g)
  self.open=true;self.bidButton={};ThisHubInstance.ActiveAuctionAreaOpen=true
  ThisHubInstance.ActiveAuctionAreaGarage=g;ThisHubInstance.IndexAuctionSerial+=1
 end
 function f:farm() StartFarming(1) end
 function f:visit(g)
  ThisHubInstance.FarmEntryTarget={area=State.SelectedArea,name=g.Name,garage=g,selection=State.SelectedAuction}
  task.spawn(function() self.result=FarmGarage(g.Name,State.SelectedArea,1,g);self.returned=true;self.returnedAt=self.now end)
 end
 function f:locks() return PendingGarageEntry,FarmingBidGarage,FarmingCurrentGarage end
 function f:select() return ThisHubInstance.FindFarmableAuction(State.SelectedArea) end
 function f:destroy() HubDestroyed=true end
 return f
end
local cases=0
local function check(name,fn) fn();cases+=1;print('PASS '..name) end
local function presses(f,g)
 local count=0;for _,v in ipairs(f.presses) do if v.garage==g then count+=1 end end;return count
end
local function moved(f,g)
 for _,v in ipairs(f.moves) do if v.garage==g then return true end end;return false
end
local function nextStarts(f)
 f.onPress=function(g) if g==f.b then f:start(g) end;return true end
end

check('disabled prompt after arrival releases the taken unit and starts another',function()
 local f=fixture();nextStarts(f)
 f.onMove=function(g) if g==f.a then g.prompt.Enabled=false end end
 f:farm();f:run(25)
 assert(moved(f,f.b),'farm remained committed to taken garage with disabled prompt')
 assert(#f.waits==1 and f.waits[1].garage==f.b,'next available auction did not enter normal wait')
 assert(presses(f,f.a)==0,'disabled prompt was fired')
 assert(f.hub.FarmEntryTarget==nil or f.hub.FarmEntryTarget.garage~=f.a)
 assert(f.state.Farming,'contention disabled farming')
end)

check('removed prompt without model removal recovers the same live farming loop',function()
 local f=fixture();nextStarts(f)
 f.onMove=function(g) if g==f.a then g.prompt=nil end end
 f:farm();f:run(25)
 assert(moved(f,f.b) and #f.waits==1,'missing prompt stalled target commitment')
 assert(f.state.Farming)
end)

check('prompt becoming unavailable immediately after firing does not stall',function()
 local f=fixture()
 f.onPress=function(g)
  if g==f.a then g.prompt.Enabled=false else f:start(g) end
  return true
 end
 f:farm();f:run(25)
 assert(presses(f,f.a)==1 and moved(f,f.b) and #f.waits==1)
end)

check('enabled but unacknowledged unit receives five retries then another instance starts',function()
 local f=fixture();nextStarts(f)
 f:farm();f:run(40)
 assert(presses(f,f.a)>=5,'normal start failure lost required same-unit retries')
 assert(moved(f,f.b),'enabled but unacknowledged target never released')
 assert(#f.waits==1 and f.waits[1].garage==f.b)
 local switchAt
 for _,move in ipairs(f.moves) do if move.garage==f.b then switchAt=move.at;break end end
 for _,press in ipairs(f.presses) do
  if press.garage==f.a then assert(press.at<switchAt,'old target retried after switching') end
 end
end)

check('per-instance recovery cooldown also applies to the selected auction name',function()
 local f=fixture();f.hub.FarmEntryRetryAfter[f.a]=f.now+12
 local name,g=f:select()
 assert(name==f.state.SelectedAuction and g==f.b,'selected name bypassed instance cooldown')
 f:run(13);local _,restored=f:select();assert(restored==f.a,'expired cooldown permanently hid unit')
end)

check('five failed teleports retain one target then release it for a working unit',function()
 local f=fixture();nextStarts(f)
 f.onMove=function(g) return g~=f.a end
 f:farm();f:run(8)
 local attempts=0
 for _,move in ipairs(f.moves) do if move.garage==f.a then attempts+=1 end end
 assert(attempts==5 and presses(f,f.a)==0,'failed teleport budget did not remain on one target')
 assert(moved(f,f.b) and #f.waits==1 and f.waits[1].garage==f.b)
end)

check('transient teleport failures do not abandon the selected unit',function()
 local f=fixture();local tries=0
 f.onMove=function(g) if g==f.a then tries+=1;return tries>=3 end;return true end
 f.onPress=function(g) f:start(g);return true end
 f:farm();f:run(10)
 assert(tries==3 and not moved(f,f.b) and #f.waits==1)
 assert(not f.hub.FarmEntryRetryAfter[f.a])
end)

check('slow local start wins over unavailable prompt and never switches units',function()
 local f=fixture()
 f.onPress=function(g)
  if presses(f,g)==1 then
   g.prompt.Enabled=false;f.after(2.5,function() f:start(g) end)
  end
  return true
 end
 f:farm();f:run(12)
 assert(#f.waits==1 and f.waits[1].garage==f.a and not moved(f,f.b))
 assert(not f.hub.FarmEntryRetryAfter[f.a],'valid local start was penalized')
end)

check('local start on the fifth ordinary attempt retains the committed garage',function()
 local f=fixture();f.onPress=function(g) if presses(f,g)==5 then f:start(g) end;return true end
 f:farm();f:run(15)
 assert(presses(f,f.a)==5 and #f.waits==1 and not moved(f,f.b))
end)

check('confirmed local area countdown protects the garage before the bidding panel appears',function()
 local f=fixture()
 f.onPress=function(g)
  g.prompt.Enabled=false;f.hub.ActiveAuctionAreaOpen=true
  f.hub.ActiveAuctionAreaGarage=g;f.hub.IndexAuctionSerial+=1
  return true
 end
 f:farm();f:run(15)
 assert(#f.waits==1 and not moved(f,f.b),'local countdown mistaken for competitor taking unit')
end)

check('a local open and close between polls cannot strand an obsolete entry serial',function()
 local f=fixture();nextStarts(f)
 f.onMove=function(g) if g==f.a then g.prompt.Enabled=false end end
 f.after(.8,function()
  -- Both events can be delivered before the next farm worker tick.
  f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.a;f.hub.IndexAuctionSerial+=1
  f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
 end)
 f:farm();f:run(20)
 assert(moved(f,f.b),'old entry serial kept retrying an unreleasable garage')
 assert(#f.waits==1 and f.waits[1].garage==f.b and f.state.Farming)
end)

check('a missing character after arrival cannot hold an unconfirmed entry forever',function()
 local f=fixture();f.onMove=function() f.noRoot=true end
 f:visit(f.a);f:run(20)
 assert(f.returned and f.result=='unavailable','missing root stalled entry')
 assert(f.returnedAt<20 and presses(f,f.a)==0)
 local pending,bid,current=f:locks();assert(not pending and not bid and not current)
end)

check('flapping prompt availability cannot reset the absolute no-progress deadline',function()
 local f=fixture();f.onMove=function() f.noRoot=true end
 for tick=1,20 do
  f.after(tick,function() f.a.prompt.Enabled=not f.a.prompt.Enabled end)
 end
 f:visit(f.a);f:run(20)
 assert(f.returned and f.result=='unavailable' and f.returnedAt<20)
 assert(presses(f,f.a)==0 and f.hub.FarmEntryRetryAfter[f.a])
end)

check('pickup hold during entry prevents recovery from teleporting to another unit',function()
 local f=fixture()
 f.onMove=function(g) if g==f.a then g.prompt.Enabled=false;f.pickups=true end end
 f:farm();f:run(25)
 assert(not moved(f,f.b),'pickup handoff lost movement ownership')
 assert(f.state.Farming)
end)

check('confirmed completion during startup is preserved rather than retried',function()
 local f=fixture()
 f.onPress=function(g)
  f.completed[g]=true;f.hub.IndexAuctionSerial+=1;f.pickups=true;return true
 end
 f:visit(f.a);f:run(1)
 assert(f.returned and (f.result=='finished' or f.result=='pickup_pending'))
 assert(not f.hub.FarmEntryRetryAfter[f.a] and not moved(f,f.b))
end)

check('turning farming off cancels a contested entry without later movement',function()
 local f=fixture();f.onMove=function(g) g.prompt.Enabled=false end
 f:visit(f.a);f.after(.7,function() f.state.Farming=false end);f:run(25)
 assert(f.returned and f.result=='stopped' and #f.moves==1)
 local pending,bid=f:locks();assert(pending==nil and bid==nil)
end)

check('changing the area or selected auction cancels the old entry',function()
 for _,key in ipairs({'SelectedArea','SelectedAuction'}) do
  local f=fixture();f.onMove=function(g) g.prompt.Enabled=false end
  f:visit(f.a);f.after(.7,function() f.state[key]='Changed selection' end);f:run(25)
  assert(f.returned and f.result=='priority_changed' and #f.moves==1,key)
  local pending,bid=f:locks();assert(pending==nil and bid==nil,key)
 end
end)

check('a replaced farming run cannot switch the old worker to another auction',function()
 local f=fixture();f.onMove=function(g) g.prompt.Enabled=false end
 f:visit(f.a);f.after(.7,function() f.ids.Farming=2 end);f:run(25)
 assert(f.returned and f.result=='stopped' and #f.moves==1)
end)

check('recovery cannot clear a confirmed, protected or newer entry',function()
 local guards={
  function(f) f.open=true end,
  function(f) f.hub.ActiveAuctionAreaOpen=true end,
  function(f) f.hub.IndexAuctionSerial+=1 end,
  function(f) f.completed[f.a]=true end,
  function(f) f.pickups=true end,
  function(f) f.state.Farming=false end,
  function(f) f.ids.Farming+=1 end,
  function(f) f.hub.FarmEntryTarget={garage=f.b} end,
 }
 for index,guard in ipairs(guards) do
  local f=fixture();f.onMove=function(g) g.prompt.Enabled=false end
  f:visit(f.a);f:run(.5);guard(f)
  local pending,bid=f:locks();local target=f.hub.FarmEntryTarget
  assert(not f.hub.ReleaseUnconfirmedFarmEntry(f.a,'Lucky Beach',1,0),'guard '..index)
  local afterPending,afterBid=f:locks()
  assert(pending==afterPending and bid==afterBid and f.hub.FarmEntryTarget==target,'guard erased newer state '..index)
  assert(not f.hub.FarmEntryRetryAfter[f.a])
 end
end)

check('releasing an unconfirmed entry clears only its pending automation state',function()
 local f=fixture();f.state.AutoCompleteIndex=true
 f.onMove=function(g) g.prompt.Enabled=false end
 f:visit(f.a);f:run(.5)
 f.hub.FarmRotationTarget={garage=f.a,entrySerial=0}
 f.hub.AuctionSnapshots['Lucky Beach']={}
 assert(f.hub.ReleaseUnconfirmedFarmEntry(f.a,'Lucky Beach',1,0))
 local pending,bid,current=f:locks()
 assert(not pending and not bid and not current and not f.hub.FarmEntryTarget)
 assert(not f.hub.FarmRotationTarget and not f.hub.AuctionSnapshots['Lucky Beach'])
 assert(not f.hub.IndexScanPending and not f.hub.IndexReturnCFrame)
 assert(f.cancelledMinimum and f.cancelledMinimum[1]==f.a and f.cancelledMinimum[2]==1)
 assert(f.hub.FarmEntryRetryAfter[f.a]>f.now and f.state.Farming)
end)

print('PASS contested farm entry cases: '..cases)
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'farm_entry_race.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)
