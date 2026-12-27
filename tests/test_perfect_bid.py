"""Exercise the real perfect-bid driver against the supplied game's timing rules.

Usage: python tests/test_perfect_bid.py /path/to/luau /path/to/plain-source.lua

An explicit editable source is required. This test never opens the packaged
StorageHunters build. Game state, time, positioning and the remote are mocked;
the driver, reader, visibility gates and submission callback are extracted
unchanged from the candidate source.
"""
from pathlib import Path
import subprocess
import sys
import tempfile


if len(sys.argv) != 3:
    raise SystemExit(__doc__.strip())

luau = sys.argv[1]
source = Path(sys.argv[2]).read_text()
start = source.index("local function createPerfectAuctionBidDriver(deps)")
end = source.index("-- End perfect-zone auction bid driver.", start)
controller = source[start:end]
reader_start = source.index("local function createPerfectAuctionBidReader(deps)")
reader_end = source.index("-- End live perfect-bid reader.", reader_start)
reader = source[reader_start:reader_end]
binding_start = source.index(
    "-- Bind the shared driver to the current auction and the game's own hit reader."
)


def binding_callback(name):
    prefix = f"{name} = "
    callback_start = source.index(prefix + "function(", binding_start) + len(prefix)
    callback_end = source.index("\n        end,", callback_start) + len("\n        end")
    return source[callback_start:callback_end]


same_start = source.index("    local function sameAuction(", binding_start)
zone_start = source.index("    local function findZone(", same_start)
zone_end = source.index("    local function contextFor(", zone_start)
bindings = (
    source[same_start:zone_start]
    + "local function makeZoneResolver(typeof)\n"
    + source[zone_start:zone_end]
    + "return findZone\nend\n"
    + "local function makeProductionSubmit(BidEvent)\nreturn "
    + binding_callback("submit")
    + "\nend\nlocal function makeProductionVisibility(ThisHubInstance)\nreturn "
    + binding_callback("visible")
    + "\nend\nlocal productionEnabled = "
    + binding_callback("enabled")
    + "\nlocal readerSameContext = "
    + binding_callback("sameContext")
    + "\n"
)

tests = r'''
local total=0
local function test(name,callback)
 local ok,err=pcall(callback)
 assert(ok,name..': '..tostring(err))
 total+=1;print('PASS '..name)
end
local function near(a,b) return math.abs(a-b)<1e-8 end

-- Faithful, isolated fixture of the user-supplied PerfectBidTiming module.
-- The production controller does not implement these equations: it consumes
-- the real PerfectBidClient.press() result, which these equations generate.
local Timing={MaxPixels=14.4,Fraction=.35}
function Timing.width(width,pixels)
 return math.min(width*Timing.Fraction,Timing.MaxPixels/pixels)
end
function Timing.phase(window,at)
 return window.phase+math.max(0,at-window.start)*window.speed
end
function Timing.position(window,at)
 local phase=Timing.phase(window,at)
 local position=1-math.abs(1-phase%2)
 return position,phase%2<1 and 1 or -1
end
function Timing.frameStamp(window,previous,now)
 if not previous or now-previous>.1 then return now end
 local before,after=Timing.phase(window,previous),Timing.phase(window,now)
 local half=Timing.width(window.width,window.pixels)*.5
 if after-before<=2*half then return now end
 for segment=math.floor(before),math.floor(after) do
  local offset=segment%2==0 and window.center or 1-window.center
  local center=segment+offset
  if before>=center-half or center+half>=after then continue end
  return window.start+(center-window.phase)/window.speed
 end
 return now
end
function Timing.hit(window,stamp)
 return math.abs(Timing.position(window,stamp)-window.center)<=Timing.width(window.width,window.pixels)*.5
end
local function client(window)
 local last
 local result={}
 function result.sample(now) last=Timing.frameStamp(window,last,now) end
 function result.press()
  return window and last and Timing.hit(window,last) and {start=window.start,stamp=last} or nil
 end
 function result.stop() window=nil;last=nil end
 return result
end

local function fixture()
 local f={clock=100,serial=1,garage={},button={},enabled=true,open=true,allowed=true,
  held=false,mode='normal',proof=nil,reads=0,prepares=0,submissions={},currentChecks=0}
 local deps={}
 function deps.context(button)
  if not button or button~=f.button or f.noContext then return nil end
  local ctx=f.context and table.clone(f.context) or {}
  ctx.serial,ctx.garage,ctx.button,ctx.open=f.serial,f.garage,button,f.open
  return ctx
 end
 function deps.same(a,b)
  return sameContext(a,b) and a.open==b.open
 end
 function deps.current(context)
  f.currentChecks+=1
  if f.onCurrent then f.onCurrent(context,f.currentChecks) end
  local current=deps.context(f.button)
  return current and f.enabled and f.open and f.allowed and not f.destroyed
   and deps.same(context,current)
 end
 function deps.now() return f.clock end
 function deps.read(context)
  f.reads+=1
  if f.onRead then return f.onRead(context,f.reads) end
  if f.client then return 'perfect',f.client.press() end
  return f.mode,f.proof
 end
 function deps.prepare(context)
  f.prepares+=1
  if f.onPrepare then return f.onPrepare(context) end
  return false -- Correct for an already-positioned, manually entered auction.
 end
 function deps.held() return f.held end
 function deps.submit(context,proof)
  f.submissions[#f.submissions+1]={context=context,proof=proof,at=f.clock}
  if f.onSubmit then return f.onSubmit(context,proof) end
  return true
 end
 f.driver=createPerfectAuctionBidDriver(deps)
 function f.try(reuse) return f.driver.Try(f.button,reuse) end
 function f.advance(amount) f.clock+=amount end
 return f
end

test('absent context and inactive auction states never prepare or submit',function()
 local changes={
  function(f) f.noContext=true end,
  function(f) f.enabled=false end,
  function(f) f.open=false end,
  function(f) f.allowed=false end,
  function(f) f.destroyed=true end,
 }
 for _,change in ipairs(changes) do
  local f=fixture();change(f)
  local receipt,why=f.try()
  assert(not receipt and why=='idle' and f.prepares==0 and #f.submissions==0)
 end
 local f=fixture();assert(not f.driver.Try(nil) and not f.driver.Try({}))
 assert(f.reads==0 and f.prepares==0)
end)

test('ordinary bids pass no timing payload and allow manual-auction positioning',function()
 local f=fixture();local receipt,why=f.try()
 assert(receipt and why=='sent' and receipt.mode=='normal')
 assert(f.prepares==1 and #f.submissions==1 and f.submissions[1].proof==nil)
end)

test('waiting and missing perfect samples do not consume positioning or cooldown',function()
 for _,mode in ipairs({'waiting','perfect','unsupported'}) do
  local f=fixture();f.mode=mode
  for _=1,8 do
   local receipt,why=f.try()
   assert(not receipt and why=='timing')
  end
  assert(f.prepares==0 and #f.submissions==0)
  f.mode='perfect';f.proof={start=99,stamp=100}
  assert(f.try() and #f.submissions==1,'waiting consumed the next actual opportunity')
 end
end)

test('real narrow-zone timing waits outside then submits a skipped-frame perfect sample',function()
 local f=fixture()
 local window={start=100,speed=8,phase=0,center=.5,width=.2,pixels=400}
 assert(near(Timing.width(window.width,window.pixels),.036))
 f.client=client(window)
 f.clock=100.05;f.client.sample(f.clock)
 assert(not f.try() and f.prepares==0 and #f.submissions==0)
 f.clock=100.08;f.client.sample(f.clock)
 local actual=f.client.press();assert(actual and near(actual.stamp,100.0625))
 local receipt=f.try();assert(receipt and receipt.mode=='perfect' and #f.submissions==1)
 local proof=f.submissions[1].proof
 assert(proof.start==100 and near(proof.stamp,100.0625) and proof.stamp<f.clock)
 assert(Timing.hit(window,proof.stamp),'submitted a non-perfect game sample')
end)

test('game frame gaps over 0.1 seconds do not invent a crossing hit',function()
 local f=fixture();local window={start=100,speed=8,phase=0,center=.5,width=.2,pixels=400}
 f.client=client(window);f.clock=100.01;f.client.sample(f.clock)
 f.clock=100.13;f.client.sample(f.clock)
 assert(not f.client.press() and not f.try() and f.prepares==0 and #f.submissions==0)
end)

test('the driver cannot dispatch a perfect mode request without a live sample',function()
 local f=fixture();f.client=client({start=100,speed=1,phase=.5,center=.5,width=.2,pixels=400})
 f.client.sample(100);assert(f.client.press())
 f.client.stop();assert(not f.try() and #f.submissions==0)
end)

test('submission forwards the final game proof object unchanged',function()
 local f=fixture()
 local before=table.freeze({start=98,stamp=99.99,tag='initial game sample'})
 local after=table.freeze({start=98,stamp=100,tag='fresh game sample'})
 f.onRead=function(_,count) return 'perfect',count==1 and before or after end
 assert(f.try())
 assert(f.submissions[1].proof==after,'proof was synthesized, copied or replaced')
 assert(before.stamp==99.99 and after.stamp==100 and after.tag=='fresh game sample')
end)

test('lost timing and changed timing mode after positioning cancel submission',function()
 for _,change in ipairs({'missing','new-window','normal','waiting'}) do
  local f=fixture();f.mode='perfect';f.proof={start=99,stamp=100}
  f.onPrepare=function()
   if change=='missing' then f.proof=nil
   elseif change=='new-window' then f.proof={start=100,stamp=100}
   else f.mode=change end
  end
  local receipt,why=f.try()
  assert(not receipt and why=='timing' and #f.submissions==0,change)
 end
 local f=fixture()
 f.onPrepare=function() f.mode='perfect';f.proof={start=99,stamp=100} end
 assert(not f.try() and #f.submissions==0,'mode changed from ordinary to perfect during positioning')
end)

test('filter, toggle, lifecycle and identity changes during positioning cancel',function()
 local changes={
  function(f) f.allowed=false end,
  function(f) f.enabled=false end,
  function(f) f.open=false end,
  function(f) f.destroyed=true end,
  function(f) f.serial+=1 end,
  function(f) f.garage={} end,
  function(f) f.button={} end,
 }
 for _,change in ipairs(changes) do
  local f=fixture();f.onPrepare=function() change(f) end
  local receipt,why=f.try()
  assert(not receipt and why=='cancelled' and #f.submissions==0)
 end
end)

test('cancellation while obtaining a sample does not perform a late teleport',function()
 local f=fixture()
 f.onRead=function() f.enabled=false;return 'normal' end
 local receipt=f.try()
 assert(not receipt and #f.submissions==0)
 assert(f.prepares==0,'positioning ran after Auto Bid was disabled during sample acquisition')
end)

test('final eligibility check rejects state changed by the second sample read',function()
 local f=fixture()
 f.onRead=function(_,count)
  if count==2 then f.allowed=false end
  return 'normal'
 end
 assert(not f.try() and #f.submissions==0)
end)

test('held pause destinations block submission and release without artificial cooldown',function()
 local f=fixture();f.held=true
 local receipt,why=f.try();assert(not receipt and why=='held' and #f.submissions==0)
 f.held=false;assert(f.try() and #f.submissions==1)
end)

test('Auto Bid and Pause share one receipt and one dispatch',function()
 local f=fixture();f.mode='perfect';f.proof={start=99,stamp=100}
 local auto=f.try();assert(auto)
 local duplicate,why=f.try();assert(not duplicate and why=='cooldown')
 local pause,pauseWhy=f.try(true)
 assert(pause==auto and pauseWhy=='sent' and #f.submissions==1 and f.prepares==1)
 f.advance(.2);f.mode='waiting';f.proof=nil
 assert(f.try(true)==auto and #f.submissions==1,'pause sent another bid after the successful sample')
end)

test('recent receipts do not bypass disabled state or another auction context',function()
 local changes={
  function(f) f.allowed=false end,
  function(f) f.enabled=false end,
  function(f) f.open=false end,
  function(f) f.destroyed=true end,
  function(f) f.serial+=1 end,
  function(f) f.garage={} end,
  function(f) f.button={} end,
 }
 for _,change in ipairs(changes) do
  local f=fixture();local first=f.try();assert(first);change(f)
  assert(f.try(true)~=first and #f.submissions==1)
 end
end)

test('expired receipts are not reused and ordinary requests remain paced',function()
 local f=fixture();local first=f.try();assert(first)
 f.advance(.29);assert(not f.try() and #f.submissions==1)
 f.advance(.22);local fresh=f.try(true)
 assert(fresh and fresh~=first and #f.submissions==2)
 assert(f.submissions[2].at-f.submissions[1].at>=.3)
end)

test('a perfect frame cannot be submitted again after the general cooldown',function()
 local f=fixture();f.mode='perfect';f.proof={start=99,stamp=100};assert(f.try())
 f.advance(.31)
 local receipt,why=f.try();assert(not receipt and why=='duplicate' and #f.submissions==1)
 f.proof={start=99,stamp=f.clock};assert(f.try() and #f.submissions==2)
end)

test('a changed auction context can use its own sample',function()
 local f=fixture();f.mode='perfect';f.proof={start=99,stamp=100};local old=f.try();assert(old)
 f.advance(.31);f.serial+=1;f.garage={}
 local fresh=f.try();assert(fresh and fresh~=old and #f.submissions==2)
 assert(fresh.context.serial==2 and fresh.context.garage==f.garage)
end)

test('reentrant attempts while positioning cannot race the active dispatch',function()
 local f=fixture();local nested
 f.onPrepare=function()
  local receipt,why=f.try();nested=why
  assert(not receipt and #f.submissions==0)
 end
 assert(f.try() and nested=='cooldown' and f.prepares==1 and #f.submissions==1)
end)

test('yielding preparation keeps one owner and rechecks cancellation on resume',function()
 for _,cancel in ipairs({false,true}) do
  local f=fixture();local result
  f.onPrepare=function() coroutine.yield('positioning') end
  local worker=coroutine.create(function() result=table.pack(f.try()) end)
  local ok,yielded=coroutine.resume(worker);assert(ok and yielded=='positioning')
  local other,why=f.try();assert(not other and why=='cooldown' and #f.submissions==0)
  if cancel then f.serial+=1 end
  ok=coroutine.resume(worker);assert(ok and coroutine.status(worker)=='dead')
  if cancel then assert(not result[1] and result[2]=='cancelled' and #f.submissions==0)
  else assert(result[1] and #f.submissions==1) end
 end
end)

test('reset invalidates an in-flight generation without creating overlapping attempts',function()
 local f=fixture();local result
 f.onPrepare=function() coroutine.yield('positioning') end
 local old=coroutine.create(function() result=table.pack(f.try()) end)
 assert(coroutine.resume(old));f.driver.Reset()
 local second,why=f.try();assert(not second and why=='cooldown')
 assert(coroutine.resume(old));assert(not result[1] and result[2]=='cancelled' and #f.submissions==0)
 f.onPrepare=nil;assert(f.try() and #f.submissions==1)
end)

test('reset retires prior receipt while preserving cooldown and submitted-frame identity',function()
 local f=fixture();f.mode='perfect';f.proof={start=99,stamp=100}
 local first=f.try();assert(first);f.driver.Reset()
 local immediate,why=f.try(true)
 assert(not immediate and why=='cooldown' and #f.submissions==1)
 f.advance(.31)
 local replay,replayWhy=f.try(true)
 assert(not replay and replayWhy=='duplicate' and #f.submissions==1,'quick toggling replayed the same perfect sample')
 f.proof={start=99,stamp=f.clock};local second=f.try(true)
 assert(second and second~=first and second.generation~=first.generation and #f.submissions==2)
end)

test('read and positioning errors release the lock for a subsequent valid attempt',function()
 for _,stage in ipairs({'onRead','onPrepare'}) do
  local f=fixture();f[stage]=function() error('fixture failure') end
  local receipt,why=f.try();assert(not receipt and why=='unavailable' and #f.submissions==0)
  f[stage]=nil;assert(f.try() and #f.submissions==1,'lock remained held after '..stage)
 end
end)

test('failed or uncertain perfect dispatch is never retried for that same frame',function()
 for _,failure in ipairs({'throw','false'}) do
  local f=fixture();f.mode='perfect';f.proof={start=99,stamp=100}
  f.onSubmit=function()
   if failure=='throw' then error('transport may already have sent') end
   return false
  end
  local receipt,why=f.try();assert(not receipt and why=='unavailable' and #f.submissions==1)
  f.onSubmit=nil
  assert(not f.try(true) and #f.submissions==1,'failed transport produced a reusable receipt')
  f.advance(.31)
  local duplicate,duplicateWhy=f.try();assert(not duplicate and duplicateWhy=='duplicate' and #f.submissions==1)
  f.proof={start=99,stamp=f.clock};assert(f.try() and #f.submissions==2)
 end
end)

test('ordinary transport failure is throttled and has no extra fallback dispatch',function()
 local f=fixture();f.onSubmit=function() error('transport failure') end
 assert(not f.try() and #f.submissions==1)
 f.onSubmit=nil;assert(not f.try() and #f.submissions==1)
 f.advance(.31);assert(f.try() and #f.submissions==2)
end)

test('reset during dispatch prevents its receipt being reused by a later generation',function()
 local f=fixture()
 f.onSubmit=function() f.driver.Reset();return true end
 local receipt,why=f.try();assert(not receipt and why=='cancelled' and #f.submissions==1)
 f.onSubmit=nil
 assert(not f.try(true) and #f.submissions==1,'reset discarded an uncertain dispatch cooldown')
 f.advance(.31)
 local fresh=f.try(true);assert(fresh and #f.submissions==2)
end)

local function garage(enabled)
 return {PerfectBidEnabled=enabled,GetAttribute=function(self,name)
  assert(name=='PerfectBidEnabled')
  return self[name]
 end}
end

local function zone(root,width,height,visible)
 return {AbsoluteSize={X=width or 15,Y=height or 8},Visible=visible~=false,Parent=root,
  IsA=function(_,class) return class=='GuiObject' end}
end

local function readerFixture()
 local container={}
 local f={unlocked=true,clock=100,pressCalls=0,moduleReads=0,
  proof=table.freeze({start=99,stamp=100,origin='game'}),
  context={serial=1,runId=1,opponentRevision=0,garage=garage(true),began=99.5,
   container=container,zoneRoot=container,zone=zone(container)}}
 local gameClient={}
 function gameClient.press()
  f.pressCalls+=1
  if f.onPress then return f.onPress() end
  return f.proof
 end
 f.gameClient=gameClient
 f.read=createPerfectAuctionBidReader({
  unlocked=function() return f.unlocked end,
  enabled=productionEnabled,
  visible=makeProductionVisibility({AuctionGuiVisible=function(object,root)
   assert(root~=nil and root==object.Parent,'checked the zone against the wrong UI root')
   return object.Visible
  end}),
  sameContext=readerSameContext,
  sameAuction=sameAuction,
  now=function() return f.clock end,
  client=function() f.moduleReads+=1;return f.gameClient end,
  serverTime=function()
   if f.serverTime then return f.serverTime() end
   return f.clock
  end,
 })
 function f.sample() return f.read(table.clone(f.context)) end
 return f
end

local function wiredReaderFixture()
 local f=fixture();local r=readerFixture();local calls={}
 local remote={FireServer=function(_,...) calls[#calls+1]=table.pack(...) end}
 f.context=r.context
 f.garage=r.context.garage
 f.onRead=function(context)
  r.clock=f.clock
  return r.read(context)
 end
 f.onSubmit=makeProductionSubmit(remote)
 return f,r,calls
end

test('pause mode samples once after positioning and takes a genuine hit on the first frame',function()
 local f,r,calls=wiredReaderFixture()
 f.context.quickBid=true
 f.onPrepare=function() assert(f.reads==0);f.advance(.01) end
 local receipt=f.try()
 assert(receipt and receipt.mode=='perfect' and f.prepares==1 and f.reads==1 and r.pressCalls==1)
 assert(#calls==1 and calls[1].n==3 and calls[1][1]=='PerfectBid' and calls[1][2]==f.garage and calls[1][3]==r.proof)
end)

test('pause mode bids normally on the first frame when the perfect hit is unavailable',function()
 for _,change in ipairs({
  function(f,r) r.proof=nil end,
  function(f,r) f.context.zone=nil;r.gameClient=nil end,
  function(f,r) r.unlocked=nil end,
  function(f,r) r.proof={start=99,stamp=99.6} end,
  function(f,r) r.proof={start=101,stamp=101} end,
  function(f,r) r.onPress=function() error('meter unavailable') end end,
  function(f,r) f.onRead=function() error('reader failed') end end,
 }) do
  local f,r,calls=wiredReaderFixture()
  f.context.quickBid=true;change(f,r)
  local receipt=f.try()
  assert(receipt and receipt.at==100 and receipt.mode=='normal' and f.prepares==1 and f.reads==1)
  assert(#calls==1 and calls[1].n==0)
  assert(not f.try() and #calls==1,'second worker sent a duplicate bid')
 end
end)

test('pause mode cancels a stale auction or held departure even on a perfect miss',function()
 for _,change in ipairs({
  function(f) f.serial+=1 end, function(f) f.garage={} end,
  function(f) f.enabled=false end, function(f) f.allowed=false end,
  function(f) f.held=true end, function(f) f.driver.Reset() end,
 }) do
  local f,r,calls=wiredReaderFixture()
  f.context.quickBid=true
  r.onPress=function() change(f);return nil end
  assert(not f.try() and #calls==0)
 end
end)

test('locked account or explicitly disabled garage bids normally immediately',function()
 for _,locked in ipairs({true,false}) do
  local f,r,calls=wiredReaderFixture()
  if locked then r.unlocked=false else f.garage.PerfectBidEnabled=false end
  local receipt=f.try()
  assert(receipt and receipt.mode=='normal' and #calls==1 and calls[1].n==0)
  assert(r.moduleReads==0 and r.pressCalls==0)
 end
end)

test('missing or nonboolean unlock waits briefly but cannot authorize a perfect bid',function()
 for _,value in ipairs({'true',1,'missing'}) do
  local r=readerFixture();r.unlocked=value
  if value=='missing' then r.unlocked=nil end
  assert(r.sample()=='waiting')
  r.clock+=.51;assert(r.sample()=='normal' and r.moduleReads==0)
 end
end)

test('unlock and target may arrive after the first eligible frame',function()
 local f,r,calls=wiredReaderFixture()
 local actual=f.garage
 r.unlocked=nil;f.garage=nil
 assert(not f.try())
 f.advance(.12);r.unlocked=true
 assert(not f.try(true) and r.moduleReads==0)
 f.advance(.1);f.garage=actual;f.context.began=f.clock-.02
 r.proof={start=100,stamp=f.clock}
 local receipt=f.try()
 assert(receipt and receipt.mode=='perfect' and #calls==1)
 assert(calls[1][2]==actual and calls[1][3]==r.proof)
end)

test('unresolved garage cannot consume a proof or stall ordinary bidding',function()
 local f,r,calls=wiredReaderFixture();f.garage=nil
 assert(not f.try() and not f.try(true))
 f.advance(.51)
 local receipt=f.try()
 assert(receipt and receipt.mode=='normal' and #calls==1 and calls[1].n==0)
 assert(r.moduleReads==0)
end)

test('sibling mount is preferred and visibility uses the actual zone root',function()
 local findZone=makeZoneResolver(function(object) return object and 'Instance' or 'nil' end)
 for _,kind in ipairs({'ScreenGui','GuiObject'}) do
  local r=readerFixture()
  local context=r.context
  context.garage.PerfectBidEnabled=nil
  local container=context.container
  local mount={IsA=function(_,class) return class==kind end}
  local button={Parent={Parent=mount}}
  local sibling=zone(mount)
  local nested=zone(container)
  function mount:FindFirstChild(name) assert(name=='PerfectBidZone');return sibling end
  function container:FindFirstChild(name,recursive)
   assert(name=='PerfectBidZone' and recursive);return nested
  end
  context.zone,context.zoneRoot=findZone(button,container)
  assert(context.zone==sibling and context.zoneRoot==mount)
  assert(r.sample()=='perfect','visible zone with pending garage attribute was ignored')
  sibling.Visible=false
  context.zone,context.zoneRoot=findZone(button,container)
  assert(context.zone==nested and context.zoneRoot==container)
  assert(r.sample()=='waiting','reused a frame after remount')
  r.clock+=.02;r.proof={start=99,stamp=r.clock}
  assert(r.sample()=='perfect')
 end
end)

test('missing flag requires a rendered zone, while explicit enablement accepts a scoped live hit',function()
 for _,kind in ipairs({'absent','hidden','noWidth','noHeight'}) do
  local r=readerFixture();local ctx=r.context
  if kind=='absent' then ctx.zone=nil
  elseif kind=='hidden' then ctx.zone.Visible=false
  elseif kind=='noWidth' then ctx.zone.AbsoluteSize.X=0
  else ctx.zone.AbsoluteSize.Y=0 end
  ctx.garage.PerfectBidEnabled=nil
  assert(r.sample()=='waiting' and r.moduleReads==0)
  ctx.garage.PerfectBidEnabled=true
  local mode,proof=r.sample()
  assert(mode=='perfect' and proof==r.proof and r.pressCalls==1,kind)
 end
end)

test('normal farming waits for a late zone and keeps its first valid skipped-frame hit',function()
 local f,r,calls=wiredReaderFixture()
 local window={start=100,speed=8,phase=0,center=.5,width=.2,pixels=400}
 r.gameClient=client(window)
 f.context.zone=nil;f.context.began=90
 assert(not f.try() and not f.try(true) and f.prepares==0)
 f.clock=100.05;r.gameClient.sample(f.clock)
 assert(not f.try() and not f.try(true) and #calls==0)
 f.context.zone=zone(f.context.zoneRoot)
 f.clock=100.08;r.gameClient.sample(f.clock)
 local receipt=f.try(true)
 assert(receipt and receipt.mode=='perfect' and #calls==1 and calls[1].n==3)
 assert(near(calls[1][3].stamp,100.0625) and f.try(true)==receipt and #calls==1)
end)

test('a zero-size zone can finish layout and keep the opening perfect hit',function()
 local f,r,calls=wiredReaderFixture()
 f.context.zone.AbsoluteSize.Y=0;r.proof=nil
 assert(not f.try())
 f.advance(.25);f.context.zone.AbsoluteSize.Y=8
 assert(not f.try() and #calls==0)
 f.advance(.3);r.proof={start=100,stamp=f.clock}
 assert(f.try().mode=='perfect' and #calls==1 and calls[1][3]==r.proof)
end)

test('missing or hidden zone with no sample falls back once with zero arguments',function()
 for _,kind in ipairs({'absent','hidden','zeroSize','unknownFlag'}) do
  local f,r,calls=wiredReaderFixture();r.proof=nil
  if kind=='hidden' then f.context.zone.Visible=false
  elseif kind=='zeroSize' then f.context.zone.AbsoluteSize.Y=0
  else f.context.zone=nil end
  if kind=='unknownFlag' then f.garage.PerfectBidEnabled=nil end
  assert(not f.try() and not f.try(true))
  f.advance(.49);assert(not f.try(true) and #calls==0 and f.prepares==0)
  f.advance(.02)
  local receipt,why=f.try()
  assert(receipt and receipt.mode=='normal' and why=='sent',kind)
  assert(#f.submissions==1 and f.submissions[1].proof==nil)
  assert(f.try(true)==receipt and #calls==1 and calls[1].n==0)
 end
end)

test('ordinary fallback shares its cooldown and recent receipt with Pause and later perfect bids',function()
 local f,r,calls=wiredReaderFixture();f.context.zone=nil;r.proof=nil
 assert(not f.try());f.advance(.51)
 local ordinary=f.try();assert(ordinary and ordinary.mode=='normal')
 assert(f.driver.Recent()==ordinary and f.try(true)==ordinary)
 assert(#calls==1 and calls[1].n==0 and f.prepares==1)
 f.advance(.29);f.context.zone=zone(f.context.zoneRoot);r.proof={start=99,stamp=f.clock}
 local early,why=f.try()
 assert(not early and why=='cooldown' and #calls==1,'zone appeared and bypassed shared cooldown')
 f.advance(.02);r.proof=table.freeze({start=99,stamp=f.clock})
 local perfect=f.try()
 assert(perfect and perfect~=ordinary and perfect.mode=='perfect')
 assert(#calls==2 and calls[2].n==3 and calls[2][1]=='PerfectBid')
 assert(calls[2][2]==f.garage and calls[2][3]==r.proof)
 assert(f.driver.Recent()==perfect and f.try(true)==perfect and #calls==2)
end)

test('visible zone gets its own timing budget after mounting, even at the fallback deadline',function()
 local f,r,calls=wiredReaderFixture();r.proof=nil;f.context.zone=nil
 assert(not f.try())
 f.advance(.5);f.context.zone=zone(f.context.zoneRoot)
 for _=1,4 do
  assert(not f.try() and not f.try(true))
  f.advance(.4)
 end
 assert(#calls==0 and f.prepares==0)
 r.proof={start=100,stamp=f.clock}
 assert(f.try().mode=='perfect' and #calls==1)
 f.advance(.31);r.proof=nil
 local receipt,why=f.try()
 assert(not receipt and why=='timing' and #calls==1 and f.prepares==1)
end)

test('stalled visible timing cannot reset its deadline with remounts and recovers automatically',function()
 local f,r,calls=wiredReaderFixture();r.gameClient=nil
 for _=1,7 do
  f.context.zone=zone(f.context.zoneRoot)
  assert(not f.try() and not f.try(true) and #calls==0)
  f.advance(.25)
 end
 assert(f.try().mode=='normal' and #calls==1 and calls[1].n==0)
 f.advance(.31);local live={start=101,stamp=f.clock}
 r.gameClient={press=function() return live end}
 local receipt=f.try()
 assert(receipt and receipt.mode=='perfect' and #calls==2 and calls[2][3]==live)
end)

test('changed timing during positioning cancels either mode without consuming cooldown',function()
 for _,initiallyPerfect in ipairs({false,true}) do
  local f,r,calls=wiredReaderFixture()
  if not initiallyPerfect then
   f.context.zone=nil;r.proof=nil
   assert(not f.try());f.advance(.51)
  end
  f.onPrepare=function()
   if initiallyPerfect then r.proof=nil else r.proof={start=99,stamp=f.clock} end
  end
  local receipt,why=f.try()
  assert(not receipt and why=='timing' and #calls==0 and #f.submissions==0)
  f.onPrepare=nil;r.proof={start=99,stamp=f.clock}
  receipt,why=f.try()
  assert(receipt and receipt.mode=='perfect' and why=='sent' and #calls==1)
 end
end)

test('new auction rejects reused window and pre-open samples even without a visible zone',function()
 local r=readerFixture();r.context.zone=nil
 assert(r.sample()=='perfect')
 r.context.serial+=1;r.context.garage=garage(true);r.context.began=100.02
 r.clock=100.05;r.proof={start=99,stamp=100.04}
 assert(r.sample()=='waiting','old window passed on the new garage')
 r.proof={start=100,stamp=100.01}
 assert(r.sample()=='waiting','pre-open frame passed on the new garage')
 r.proof={start=100,stamp=100.04}
 assert(r.sample()=='perfect','fresh sample from a window created just before open was discarded')
end)

test('opponent, run, serial or garage change grants a new opportunity after fallback',function()
 for _,change in ipairs({
  function(ctx) ctx.opponentRevision+=1;ctx.after=100.52 end,
  function(ctx) ctx.runId+=1 end,
  function(ctx) ctx.serial+=1 end,
  function(ctx) ctx.garage=garage(true) end,
 }) do
  local r=readerFixture();r.context.zone=nil;r.proof=nil
  assert(r.sample()=='waiting');r.clock+=.51;assert(r.sample()=='normal')
  change(r.context);r.clock+=.04;assert(r.sample()=='waiting')
  if r.context.after then
   r.proof={start=100,stamp=100.51}
   assert(r.sample()=='waiting','sample from before a rival bid was reused')
  end
  r.proof={start=100,stamp=r.clock}
  assert(r.sample()=='perfect')
 end
end)

test('long frames cannot continuously restart the mount or timing wait',function()
 local r=readerFixture();r.context.zone=nil;r.proof=nil
 assert(r.sample()=='waiting')
 r.clock+=.75;assert(r.sample()=='normal')
 r.clock+=.31;assert(r.sample()=='normal','ordinary retry restarted mount grace')
 r.clock+=.65;assert(r.sample()=='normal')
 r=readerFixture();r.proof=nil
 for _=1,3 do assert(r.sample()=='waiting');r.clock+=.75 end
 assert(r.sample()=='normal')
end)

test('short layout flicker allows the next hit but cannot extend a stalled deadline',function()
 local r=readerFixture();r.proof=nil
 assert(r.sample()=='waiting')
 r.clock+=.8;assert(r.sample()=='waiting')
 r.clock+=.02;r.context.zone.Visible=false;assert(r.sample()=='waiting')
 r.clock+=.03;r.context.zone.Visible=true;r.proof={start=100,stamp=r.clock}
 assert(r.sample()=='perfect')
 r=readerFixture();r.proof=nil
 assert(r.sample()=='waiting')
 r.clock+=1.72;assert(r.sample()=='waiting')
 r.context.zone.Visible=false;r.clock+=.04;assert(r.sample()=='normal')
end)

test('a returned bar gets time to reach a hit after an ordinary fallback',function()
 local r=readerFixture();r.proof=nil
 assert(r.sample()=='waiting')
 r.clock+=.2;r.context.zone.Visible=false;assert(r.sample()=='waiting')
 r.clock+=.35;assert(r.sample()=='normal')
 r.clock+=1.3;r.context.zone.Visible=true;assert(r.sample()=='waiting')
 r.clock+=.35;r.proof={start=101.9,stamp=r.clock}
 assert(r.sample()=='perfect')
end)

test('no opening event requires a fresh render before accepting a sample',function()
 local r=readerFixture();r.context.began=nil
 assert(r.sample()=='waiting')
 r.clock+=.03;assert(r.sample()=='waiting')
 r.proof={start=99,stamp=r.clock}
 assert(r.sample()=='perfect')
end)

test('perfect timing resumes from fresh game samples after ordinary fallback',function()
 local f,r,calls=wiredReaderFixture()
 local window={start=100,speed=8,phase=0,center=.5,width=.2,pixels=400}
 local gameClient=client(window);r.gameClient=gameClient
 f.clock=100.05;gameClient.sample(f.clock)
 assert(not f.try() and #calls==0)
 f.clock=100.08;gameClient.sample(f.clock)
 assert(f.try() and #calls==1 and calls[1].n==3)
 assert(near(calls[1][3].stamp,100.0625))
 f.advance(.31);f.context.zone.Visible=false
 assert(not f.try(),'frozen game frame was reused')
 f.advance(.2)
 local ordinary=f.try()
 assert(ordinary and ordinary.mode=='normal' and #calls==2 and calls[2].n==0)
 f.advance(.31);f.context.zone.Visible=true
 local newStart=f.clock
 local newWindow={start=newStart,speed=8,phase=0,center=.5,width=.2,pixels=400}
 gameClient=client(newWindow);r.gameClient=gameClient
 f.clock=newStart+.05;gameClient.sample(f.clock)
 assert(not f.try() and #calls==2,'visible zone missed and fell back to ordinary bidding')
 f.clock=newStart+.08;gameClient.sample(f.clock)
 local perfect=f.try()
 assert(perfect and perfect.mode=='perfect' and #calls==3 and calls[3].n==3)
 assert(calls[3][1]=='PerfectBid' and calls[3][2]==f.garage)
 assert(calls[3][3].start==newStart and near(calls[3][3].stamp,newStart+.0625))
 assert(Timing.hit(newWindow,calls[3][3].stamp))
end)

test('missing client, missing press, misses and client errors wait then fall back',function()
 local clients={false,{}, {press=true}, {press=function() return nil end},
  {press=function() return false end}, {press=function() error('client unavailable') end}}
 for _,gameClient in ipairs(clients) do
  local f=readerFixture();f.gameClient=gameClient
  for _=1,4 do assert(f.sample()=='waiting');f.clock+=.45 end
  assert(f.sample()=='normal')
 end
 local f=readerFixture();f.gameClient=nil;assert(f.sample()=='waiting')
end)

test('a valid sample at the visible timeout wins over ordinary fallback',function()
 local f,r,calls=wiredReaderFixture();r.proof=nil
 for _=1,7 do assert(not f.try());f.advance(.25) end
 r.proof={start=100,stamp=f.clock}
 local receipt=f.try()
 assert(receipt and receipt.mode=='perfect' and #calls==1 and calls[1][3]==r.proof)
end)

test('a rival bid or remounted zone during positioning cancels the in-flight frame',function()
 for _,change in ipairs({
  function(ctx) ctx.opponentRevision+=1;ctx.after=100.01 end,
  function(ctx) ctx.zone=zone(ctx.zoneRoot) end,
  function(ctx) ctx.zoneRoot={};ctx.zone=zone(ctx.zoneRoot) end,
 }) do
  local f,r,calls=wiredReaderFixture()
  f.onPrepare=function() change(f.context) end
  local receipt,why=f.try()
  assert(not receipt and why=='cancelled' and #calls==0)
  f.onPrepare=nil;f.advance(.02)
  assert(not f.try(),'accepted a frame from before the context change')
  f.advance(.02);r.proof={start=99,stamp=f.clock}
  assert(f.try().mode=='perfect' and #calls==1 and calls[1][3]==r.proof)
 end
end)

test('reader rejects malformed, nonfinite, reversed and future sample timestamps',function()
 local proofs={
  true,100,'perfect',{}, {start=99}, {stamp=100},
  {start='99',stamp=100}, {start=99,stamp='100'},
  {start=0/0,stamp=100}, {start=99,stamp=0/0},
  {start=math.huge,stamp=100}, {start=-math.huge,stamp=100},
  {start=99,stamp=math.huge}, {start=99,stamp=-math.huge},
  {start=101,stamp=100}, {start=99,stamp=100.005},
 }
 for _,proof in ipairs(proofs) do
  local f=readerFixture();f.proof=proof;assert(f.sample()=='waiting')
 end
 for _,clock in ipairs({false,'100',0/0,math.huge,-math.huge}) do
  local f=readerFixture();f.serverTime=function() return clock end;assert(f.sample()=='waiting')
 end
 local f=readerFixture();f.serverTime=function() return nil end;assert(f.sample()=='waiting')
 f=readerFixture();f.onPress=function() f.serverTime=function() return 0/0 end;return f.proof end
 assert(f.sample()=='waiting','accepted a sample after the server clock failed')
end)

test('reader preserves fresh genuine past samples and rejects a frozen frame',function()
 local f=readerFixture();f.clock=100.08
 f.proof=table.freeze({start=100,stamp=100.0625,origin='skipped frame'})
 local mode,proof=f.sample();assert(mode=='perfect' and proof==f.proof)
 f.clock=100.21;assert(f.sample()=='perfect','valid render-to-worker allowance was lost')
 f.clock=100.22;assert(f.sample()=='waiting','frozen old perfect frame remained usable')
 f.clock=100;f.proof={start=99,stamp=100.0005}
 assert(f.sample()=='perfect','submillisecond server-clock tolerance was lost')
end)

test('actual reader and driver consume a game-generated crossing without creating a window',function()
 local f,r=wiredReaderFixture()
 local window={start=100,speed=8,phase=0,center=.5,width=.2,pixels=400}
 local gameClient=client(window);r.gameClient=gameClient
 f.clock=100.05;gameClient.sample(f.clock)
 assert(not f.try() and f.prepares==0 and #f.submissions==0)
 f.clock=100.08;gameClient.sample(f.clock)
 local receipt=f.try();assert(receipt and receipt.mode=='perfect' and #f.submissions==1)
 assert(near(f.submissions[1].proof.stamp,100.0625))
 assert(window.start==100 and window.speed==8 and window.width==.2 and window.center==.5)
end)

test('actual reader prevents a previously perfect frame from going stale during preparation',function()
 local f,r=wiredReaderFixture()
 f.onPrepare=function() f.advance(.2) end
 local receipt,why=f.try()
 assert(not receipt and why=='timing' and #f.submissions==0)
end)

print(string.format('PASS all %d perfect-bid driver and reader checks',total))
'''

with tempfile.TemporaryDirectory(prefix="syndicate-perfect-bid-") as directory:
    path = Path(directory) / "perfect_bid_test.luau"
    path.write_text(bindings + "\n" + reader + "\n" + controller + "\n" + tests)
    completed = subprocess.run([luau, str(path)], text=True, capture_output=True)
    print(completed.stdout, end="")
    if completed.returncode:
        print(completed.stderr, file=sys.stderr, end="")
        raise SystemExit(completed.returncode)
