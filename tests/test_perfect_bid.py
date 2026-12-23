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


target_prefix = "targetReady = "
target_start = source.index(target_prefix, binding_start) + len(target_prefix)
target_end = source.index(",\n", target_start)
bindings = (
    "local function makeProductionSubmit(BidEvent)\nreturn "
    + binding_callback("submit")
    + "\nend\nlocal function makeProductionVisibility(ThisHubInstance)\nreturn "
    + binding_callback("visible")
    + "\nend\nlocal productionTargetReady = "
    + source[target_start:target_end]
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
  return {serial=f.serial,garage=f.garage,button=button,open=f.open}
 end
 function deps.same(a,b)
  return a.serial==b.serial and a.garage==b.garage and a.button==b.button and a.open==b.open
 end
 function deps.current(context)
  f.currentChecks+=1
  if f.onCurrent then f.onCurrent(context,f.currentChecks) end
  return f.enabled and f.open and f.allowed and not f.destroyed
   and context.serial==f.serial and context.garage==f.garage and context.button==f.button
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

test('stopped timing with a visible perfect zone never falls back to an ordinary bid',function()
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

local function readerFixture()
 local f={unlocked=true,visible=true,targetReady=true,clock=100,pressCalls=0,moduleReads=0,
  proof=table.freeze({start=99,stamp=100,origin='game'}),context={}}
 local gameClient={}
 function gameClient.press()
  f.pressCalls+=1
  if f.onPress then return f.onPress() end
  return f.proof
 end
 f.gameClient=gameClient
 f.read=createPerfectAuctionBidReader({
  unlocked=function() return f.unlocked end,
  visible=function(context) assert(context==f.context);return f.visible end,
  targetReady=function(context) assert(context==f.context);return f.targetReady end,
  client=function() f.moduleReads+=1;return f.gameClient end,
  serverTime=function() return f.clock end,
 })
 function f.sample() return f.read(f.context) end
 return f
end

local function wiredReaderFixture()
 local f=fixture();local r=readerFixture();local calls={}
 local remote={FireServer=function(_,...) calls[#calls+1]=table.pack(...) end}
 local submit=makeProductionSubmit(remote)
 f.onRead=function(context)
  r.context=context;r.clock=f.clock
  return r.read(context)
 end
 f.onSubmit=submit
 return f,r,calls
end

test('locked perfect bidding retains normal mode without loading the client',function()
 for _,unlock in ipairs({false,'true',1}) do
  local f=readerFixture();f.unlocked=unlock
  assert(f.sample()=='normal' and f.moduleReads==0 and f.pressCalls==0)
 end
 local f=readerFixture();f.unlocked=nil
 assert(f.sample()=='normal' and f.moduleReads==0)
end)

test('missing or hidden perfect UI uses normal mode and visible UI resumes its live proof',function()
 local f=readerFixture();f.visible=nil
 assert(f.sample()=='normal' and f.moduleReads==0 and f.pressCalls==0)
 f.visible=false
 assert(f.sample()=='normal' and f.moduleReads==0 and f.pressCalls==0)
 f.visible=true
 local mode,proof=f.sample();assert(mode=='perfect' and proof==f.proof and f.pressCalls==1)
end)

test('physical zone availability is independent of target readiness and requires both dimensions',function()
 local context={container={}}
 local moduleReads=0
 local proof={start=99,stamp=100}
 local visible=makeProductionVisibility({AuctionGuiVisible=function(zone,container)
  assert(container==context.container)
  return not zone.hidden
 end})
 local read=createPerfectAuctionBidReader({
  unlocked=function() return true end,
  visible=visible,
  targetReady=productionTargetReady,
  serverTime=function() return 100 end,
  client=function() moduleReads+=1;return {press=function() return proof end} end,
 })
 local function zone(width,height,hidden)
  return {AbsoluteSize={X=width,Y=height},hidden=hidden,
   IsA=function(_,class) return class=='GuiObject' end}
 end
 for _,knownTarget in ipairs({false,true}) do
  context.garage=knownTarget and {PerfectBidEnabled=true} or nil
  context.zone=nil
  assert(read(context)=='normal','absent zone blocked ordinary bidding')
  for _,unavailable in ipairs({zone(15,8,true),zone(0,8,false),zone(15,0,false)}) do
   context.zone=unavailable
   assert(read(context)=='normal','hidden or zero-size zone blocked ordinary bidding')
  end
 end
 assert(moduleReads==0,'unavailable zone loaded the perfect client')
 context.garage=nil;context.zone=zone(15,8,false)
 assert(read(context)=='waiting' and moduleReads==0,'visible zone with no target sent an ordinary bid')
 context.garage={PerfectBidEnabled=true}
 local mode,actual=read(context)
 assert(mode=='perfect' and actual==proof and moduleReads==1)
end)

test('missing and hidden zones dispatch ordinary bids with exactly zero remote arguments',function()
 for _,case in ipairs({{name='missing'},{name='hidden',visible=false}}) do
  local f,r,calls=wiredReaderFixture()
  f.garage.PerfectBidEnabled=true;r.visible=case.visible
  local receipt,why=f.try()
  assert(receipt and receipt.mode=='normal' and why=='sent',case.name)
  assert(#f.submissions==1 and f.submissions[1].proof==nil)
  assert(#calls==1 and calls[1].n==0,'ordinary fallback sent timing arguments')
  assert(r.moduleReads==0 and r.pressCalls==0,'unavailable zone read the cached perfect sample')
 end
end)

test('ordinary fallback shares its cooldown and recent receipt with Pause and later perfect bids',function()
 local f,r,calls=wiredReaderFixture();r.visible=false
 local ordinary=f.try();assert(ordinary and ordinary.mode=='normal')
 assert(f.driver.Recent()==ordinary and f.try(true)==ordinary)
 assert(#calls==1 and calls[1].n==0 and f.prepares==1)
 f.advance(.29);r.visible=true;r.proof={start=99,stamp=f.clock}
 local early,why=f.try()
 assert(not early and why=='cooldown' and #calls==1,'zone appeared and bypassed shared cooldown')
 f.advance(.02);r.proof=table.freeze({start=99,stamp=f.clock})
 local perfect=f.try()
 assert(perfect and perfect~=ordinary and perfect.mode=='perfect')
 assert(#calls==2 and calls[2].n==3 and calls[2][1]=='PerfectBid')
 assert(calls[2][2]==f.garage and calls[2][3]==r.proof)
 assert(f.driver.Recent()==perfect and f.try(true)==perfect and #calls==2)
end)

test('visible perfect zones wait between valid hits without ordinary fallback',function()
 local f,r,calls=wiredReaderFixture();r.proof=nil
 local receipt,why=f.try()
 assert(not receipt and why=='timing' and f.prepares==0 and #calls==0)
 r.proof=table.freeze({start=99,stamp=f.clock})
 assert(f.try() and #calls==1 and calls[1].n==3 and calls[1][3]==r.proof)
 f.advance(.31);r.proof=nil
 receipt,why=f.try()
 assert(not receipt and why=='timing' and #calls==1 and f.prepares==1)
end)

test('zone visibility changes during positioning cancel both modes before stable retry',function()
 for _,initiallyVisible in ipairs({false,true}) do
  local f,r,calls=wiredReaderFixture();r.visible=initiallyVisible
  f.onPrepare=function() r.visible=not initiallyVisible end
  local receipt,why=f.try()
  assert(not receipt and why=='timing' and #calls==0 and #f.submissions==0)
  f.onPrepare=nil
  receipt,why=f.try()
  assert(receipt and why=='sent' and #calls==1,'cancelled mode change consumed the next opportunity')
  if r.visible then
   assert(receipt.mode=='perfect' and calls[1].n==3 and calls[1][3]==r.proof)
  else
   assert(receipt.mode=='normal' and calls[1].n==0)
  end
 end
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
 local readsBeforeHide=r.moduleReads
 f.advance(.31);r.visible=false
 local ordinary=f.try()
 assert(ordinary and ordinary.mode=='normal' and #calls==2 and calls[2].n==0)
 assert(r.moduleReads==readsBeforeHide,'ordinary fallback read the former perfect frame')
 f.advance(.31);r.visible=true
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

test('missing client, missing press, misses and client errors keep perfect bidding waiting',function()
 local clients={false,{}, {press=true}, {press=function() return nil end},
  {press=function() return false end}, {press=function() error('client unavailable') end}}
 for _,gameClient in ipairs(clients) do
  local f=readerFixture();f.gameClient=gameClient
  assert(f.sample()=='waiting')
 end
 local f=readerFixture();f.gameClient=nil;assert(f.sample()=='waiting')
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
  local f=readerFixture();f.clock=clock;assert(f.sample()=='waiting')
 end
 local f=readerFixture();f.clock=nil;assert(f.sample()=='waiting')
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
 local f=fixture();local r=readerFixture()
 local window={start=100,speed=8,phase=0,center=.5,width=.2,pixels=400}
 local gameClient=client(window);r.gameClient=gameClient
 f.onRead=function(context)
  r.context=context;r.clock=f.clock
  return r.read(context)
 end
 f.clock=100.05;gameClient.sample(f.clock)
 assert(not f.try() and f.prepares==0 and #f.submissions==0)
 f.clock=100.08;gameClient.sample(f.clock)
 local receipt=f.try();assert(receipt and receipt.mode=='perfect' and #f.submissions==1)
 assert(near(f.submissions[1].proof.stamp,100.0625))
 assert(window.start==100 and window.speed==8 and window.width==.2 and window.center==.5)
end)

test('actual reader prevents a previously perfect frame from going stale during preparation',function()
 local f=fixture();local r=readerFixture()
 f.onRead=function(context)
  r.context=context;r.clock=f.clock
  return r.read(context)
 end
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
