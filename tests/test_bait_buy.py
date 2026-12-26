"""Exercise the actual bait-buy initialization, UI callbacks and remote protocol.

python tests/test_bait_buy.py /path/to/luau [protected-build]
python tests/test_bait_buy.py /path/to/luau --decoded /path/to/source.lua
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
    source = bytes((byte-key[i % len(key)]-(i+1) % 251) % 256 for i, byte in enumerate(raw)).decode()
start = source.index("section(shop,'AUTO BUY BAIT')")
end = source.index('\nend)\nif not baitInitOK', start)
buyer = source[start:end]
start = source.index('-- Isolate preset controller locals')
end = source.index('end -- End isolated automation preset controller scope', start)
presets = source[start:end] + 'end\n'

harness = r'''
local function signal()
 local listeners={}
 return {
  Connect=function(_,fn)
   local connection={active=true}
   function connection:Disconnect() self.active=false end
   table.insert(listeners,{connection=connection,fn=fn})
   return connection
  end,
  fire=function(_,data)
   for _,listener in ipairs(listeners) do if listener.connection.active then listener.fn(data) end end
  end,
 }
end
local function make(options)
 options=options or {}
 local now=0
 local os={clock=function() return now end}
 local jobs={}
 local task={}
 function task.spawn(fn) table.insert(jobs,{thread=coroutine.create(fn),wake=now}) end
 function task.wait(seconds) return coroutine.yield(seconds or .016) end
 local function pump(seconds)
  now+=seconds or .05
  local ready=jobs;jobs={}
  for _,job in ipairs(ready) do
   if job.wake<=now then
    local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
    if coroutine.status(job.thread)~='dead' then job.wake=now+(delay or 0);table.insert(jobs,job) end
   else table.insert(jobs,job) end
  end
 end
 local function runFor(seconds)
  local finish=now+seconds
  while now<finish do pump() end
 end
 local function untilDone(predicate,seconds)
  local finish=now+(seconds or 12)
  while now<finish do if predicate() then return end;pump() end
  assert(predicate(),'bait buyer did not make progress before deadline')
 end
 local HubDestroyed=false
 local gui={Parent=true}
 local shop={}
 local function section() end
 local selectBait,enableBait,applyAutomationPreset,applyAutomationPreset2
 local resizeHooks={}
 local toggleSetters=setmetatable({},{__index=function() return function() return true end end})
 local function quickSellModeSetter() return true end
 local function notify(message) error(message) end
 local selection,active,enabledWith={},false,{}
 local function dropdown(_,title,_,values,callback)
  assert(title=='Bait to auto-buy')
  selectBait=function(names) selection=table.clone(names);callback(names) end
  return {
   Get=function() return table.clone(selection) end,
   SetOptions=function(_,newValues,names,refreshOpen)
    assert(refreshOpen and table.concat(newValues,',')==table.concat(values,','))
    selection=table.clone(names)
   end,
  }
 end
 local function toggle(_,title,_,_,callback)
  assert(title=='Auto Buy Bait')
  enableBait=function(value)
   if active~=value then
    active=value
    if active then table.insert(enabledWith,table.concat(selection,',')) end
    callback(value)
   end
   return true
  end
  toggleSetters[title]=enableBait
 end
 local function connect(event,callback) return event:Connect(callback) end
 local warnings={}
 local function warn(message) table.insert(warnings,message) end
 local names={'Worm','Minnow','Shrimp','Squid'}
 local max={Worm=5,Minnow=8,Shrimp=3,Squid=3}
 local stock={Worm=0,Minnow=0,Shrimp=0,Squid=0}
 for name,count in pairs(options.stock or {}) do stock[name]=count end
 local restockSeconds=options.restockSeconds or 2
 if options.noRestockTimer then restockSeconds=nil end
 local locked={}
 local changedSignal=signal()
 local changed={OnClientEvent=changedSignal,IsA=function(_,class) return class=='RemoteEvent' end}
 local function snapshot()
  local data={Shop={},Locked=table.clone(locked),RestockSeconds=restockSeconds}
  for _,name in ipairs(names) do data.Shop[name]={Left=stock[name],Max=max[name],Price=50} end
  return data
 end
 local calls={buy={},confirmed={},state=0,stateReturned=0,inFlight=0,peak=0}
 local autoChanged=options.autoChanged~=false
 local buyDelay=options.buyDelay or .05
 local stateDelay=options.stateDelay or .05
 local stateFailures=options.stateFailures or 0
 local buyMode='normal'
 local buyHook
 local buy={IsA=function(_,class) return class=='RemoteFunction' end}
 function buy:InvokeServer(name,quantity)
  assert(max[name] and quantity==1,'unexpected bait purchase protocol')
  calls.inFlight+=1;calls.peak=math.max(calls.peak,calls.inFlight)
  assert(calls.inFlight==1,'overlapping purchase requests')
  local request={name=name,quantity=quantity,at=now}
  table.insert(calls.buy,request)
  task.wait(buyDelay)
  calls.inFlight-=1;request.done=now
  if buyHook then buyHook(name) end
  if buyMode=='nil' then return nil end
  if buyMode=='string' then return 'Purchase status unavailable' end
  if buyMode=='error' then error('temporary Buy transport error') end
  if buyMode=='busy' then return {ok=false,reason='busy'} end
  if locked[name] then return {ok=false,reason='locked'} end
  if stock[name]<=0 then return {ok=false,reason='out of stock'} end
  stock[name]-=1;calls.confirmed[name]=(calls.confirmed[name] or 0)+1
  if autoChanged then changedSignal:fire(snapshot()) end
  return {ok=true}
 end
 local getState={IsA=function(_,class) return class=='RemoteFunction' end}
 function getState:InvokeServer()
  calls.state+=1
  local captured=snapshot()
  local shouldFail=stateFailures>0
  if shouldFail then stateFailures-=1 end
  task.wait(stateDelay)
  calls.stateReturned+=1
  if shouldFail then error('initial shop state unavailable') end
  return captured
 end
 local children={Changed=changed,Buy=buy,GetState=options.noGetState and nil or getState}
 if options.noGetState then children.GetState=nil end
 local folderPresent=options.folderPresent~=false
 local folder={FindFirstChild=function(_,name) return children[name] end}
 local events={FindFirstChild=function(_,name) assert(name=='FishingBait');return folderPresent and folder or nil end}
 local replicated={FindFirstChild=function(_,name) assert(name=='Events');return events end}
 local game={GetService=function(_,name) assert(name=='ReplicatedStorage');return replicated end}
'''+buyer+'\n'+presets+r'''
 return {
  preset=applyAutomationPreset,preset2=applyAutomationPreset2,
  selection=function() return table.concat(selection,',') end,
  enabled=function() return active end,enabledWith=enabledWith,
  select=function(names) selectBait(names) end,
  enable=function(value) enableBait(value) end,
  update=function(data) changedSignal:fire(data or snapshot()) end,
  stock=function(name,count) if count~=nil then stock[name]=count end;return stock[name] end,
  lock=function(name,value) locked[name]=value end,
  pump=pump,runFor=runFor,untilDone=untilDone,
  mode=function(value) buyMode=value end,
  buyDelay=function(value) buyDelay=value end,
  stateDelay=function(value) stateDelay=value end,
  autoChanged=function(value) autoChanged=value end,
  buyHook=function(callback) buyHook=callback end,
  remove=function(name) children[name]=nil end,
  restore=function(name) children[name]=name=='GetState' and getState or name=='Buy' and buy or changed end,
  folder=function(value) folderPresent=value end,
  close=function() HubDestroyed=true;gui.Parent=nil end,
  confirmed=function(name) return calls.confirmed[name] or 0 end,
  -- The sole private-state observation checks that ambiguous replies do not
  -- decrement a previously authoritative stock count.
  cachedLeft=function(name) return baitShopState[name] and baitShopState[name].left end,
  calls=calls,warnings=warnings,
 }
end
local tests=0
local function test(name,fn)
 fn();tests+=1;print('PASS '..name)
end

test('main preset replaces prior bait before enabling and restores disabled settings',function()
 local e=make({stock={Worm=5,Minnow=8,Shrimp=3,Squid=3}})
 e.select({'Worm','Minnow'});e.preset(true);e.preset(true)
 assert(e.enabled() and e.selection()=='Shrimp,Squid')
 assert(#e.enabledWith==1 and e.enabledWith[1]=='Shrimp,Squid')
 e.untilDone(function() return e.confirmed('Shrimp')==3 and e.confirmed('Squid')==3 end)
 e.preset(false);e.runFor(3)
 assert(not e.enabled() and e.selection()=='Worm,Minnow')
 assert(#e.calls.buy==6 and e.stock('Worm')==5 and e.stock('Minnow')==8)
 e.close()
end)
test('main preset restores an active manual buyer independently of preset 2',function()
 local e=make({stock={Minnow=2,Shrimp=1,Squid=1}})
 e.select({'Minnow'});e.enable(true);e.preset2(true)
 assert(e.enabled() and e.selection()=='Minnow')
 e.preset(true);e.preset2(false);e.preset2(true)
 assert(e.enabled() and e.selection()=='Shrimp,Squid')
 e.untilDone(function() return e.confirmed('Shrimp')==1 and e.confirmed('Squid')==1 end)
 assert(e.stock('Minnow')==2)
 e.preset(false)
 assert(e.enabled() and e.selection()=='Minnow')
 e.untilDone(function() return e.confirmed('Minnow')==2 end)
 e.preset2(false)
 assert(e.enabled() and e.selection()=='Minnow' and e.calls.peak==1)
 e.close()
end)
test('missed Changed plus failed initial GetState recovers without toggling',function()
 local e=make({stock={Squid=3},stateFailures=1})
 e.select({'Squid'});e.enable(true)
 e.untilDone(function() return e.confirmed('Squid')==3 and e.calls.state>=2 and e.calls.stateReturned>=2 end)
 assert(e.stock('Squid')==0 and e.calls.peak==1)
 e.close()
end)
test('GetState appearing after the Changed binding is retried',function()
 local e=make({noGetState=true})
 e.pump();e.select({'Shrimp'});e.enable(true);e.runFor(.5)
 e.stock('Shrimp',3);e.restore('GetState')
 e.untilDone(function() return e.confirmed('Shrimp')==3 and e.calls.state>0 end)
 assert(e.stock('Shrimp')==0);e.close()
end)
test('unknown cache buys selected Shrimp and Squid without GetState or Changed',function()
 local e=make({noGetState=true,autoChanged=false,stock={Worm=5,Minnow=8,Shrimp=2,Squid=3}})
 e.select({'Squid','Shrimp'});e.enable(true)
 e.untilDone(function() return e.confirmed('Shrimp')==2 and e.confirmed('Squid')==3 end)
 assert(e.stock('Worm')==5 and e.stock('Minnow')==8 and e.calls.peak==1)
 for _,call in ipairs(e.calls.buy) do assert(call.name=='Shrimp' or call.name=='Squid','bought unselected bait') end
 local before=#e.calls.buy;e.runFor(10)
 assert(#e.calls.buy-before<=6,'unknown/sold-out cache caused request spam')
 e.close()
end)
test('silent restock is refreshed without a Changed event or toggle restart',function()
 local e=make({stock={Squid=1}})
 e.select({'Squid'});e.enable(true)
 e.untilDone(function() return e.confirmed('Squid')==1 and e.calls.inFlight==0 end)
 e.stock('Squid',3)
 e.untilDone(function() return e.confirmed('Squid')==4 end)
 assert(e.stock('Squid')==0 and e.calls.state>0);e.close()
end)
test('known sold-out bait waits for the authoritative restock deadline',function()
 local e=make({noGetState=true,restockSeconds=905})
 e.pump();e.update();e.select({'Squid'});e.enable(true)
 e.runFor(30);assert(#e.calls.buy==0,'purchased known sold-out bait before restock')
 e.pump(874);assert(#e.calls.buy==0,'ignored the remaining restock countdown')
 e.stock('Squid',3)
 e.untilDone(function() return e.confirmed('Squid')==3 end)
 assert(e.calls.buy[1].at>=905,'probed before the authoritative restock boundary')
 e.close()
end)
test('known sold-out bait without a timer uses bounded slow recovery probes',function()
 local e=make({noGetState=true,noRestockTimer=true})
 e.pump();e.update();e.select({'Squid'});e.enable(true)
 e.runFor(20);assert(#e.calls.buy==0,'known empty stock caused early request spam')
 e.untilDone(function() return #e.calls.buy==1 and e.calls.buy[1].done end,15)
 e.runFor(15);assert(#e.calls.buy==1,'unavailable bait was repeatedly requested')
 e.close()
end)
test('positive stock drains serially, once per available unit',function()
 local e=make({noGetState=true,stock={Worm=5,Minnow=8,Shrimp=3,Squid=3}})
 e.pump();e.update();e.select({'Shrimp','Squid'});e.enable(true)
 e.untilDone(function() return e.confirmed('Shrimp')==3 and e.confirmed('Squid')==3 end)
 assert(#e.calls.buy==6 and e.calls.peak==1,'stock was not drained once per item')
 assert(e.stock('Worm')==5 and e.stock('Minnow')==8)
 e.close()
end)
for _,mode in ipairs({'nil','string'}) do
 test(mode..' Buy reply neither decrements stock nor spins',function()
  local e=make({noGetState=true,autoChanged=false,stock={Squid=2}})
  e.pump();e.update();e.mode(mode);e.select({'Squid'});e.enable(true)
  e.untilDone(function() return e.calls.buy[1] and e.calls.buy[1].done end)
  assert(e.cachedLeft('Squid')==2,'unconfirmed reply decremented authoritative stock')
  e.runFor(4)
  assert(e.cachedLeft('Squid')==2 and e.confirmed('Squid')==0)
  assert(#e.calls.buy<=3,'ambiguous replies caused rapid repeated purchases')
  e.close()
 end)
end
test('newer Changed prevents an older GetState from resurrecting stock',function()
 local e=make({noGetState=true,autoChanged=false,stock={Squid=3},stateDelay=1})
 e.pump();e.update();e.select({});e.enable(true);e.restore('GetState')
 e.untilDone(function() return e.calls.state==1 end)
 e.stock('Squid',0);e.update();e.select({'Squid'})
 e.untilDone(function() return e.calls.stateReturned==1 end);e.runFor(.2)
 assert(#e.calls.buy==0,'stale GetState overwrote newer sold-out Changed')
 e.close()
end)
test('confirmed purchases invalidate an in-flight GetState snapshot',function()
 local e=make({noGetState=true,autoChanged=false,stock={Squid=2},stateDelay=1})
 e.pump();e.update();e.select({});e.enable(true);e.restore('GetState')
 e.untilDone(function() return e.calls.state==1 end)
 e.select({'Squid'})
 e.untilDone(function() return e.confirmed('Squid')==2 and e.calls.stateReturned==1 end)
 e.runFor(.2)
 assert(#e.calls.buy==2,'old GetState restored stock already purchased')
 e.close()
end)
test('restock Changed during a purchase is not decremented twice',function()
 local e=make({noGetState=true,stock={Squid=1},buyDelay=.2})
 e.pump();e.update();e.select({'Squid'});e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end)
 e.stock('Squid',3);e.update()
 e.untilDone(function() return e.confirmed('Squid')==3 end)
 assert(e.stock('Squid')==0 and #e.calls.buy==3,'new restock was lost or double-decremented')
 e.close()
end)
test('toggle off during an RPC prevents all later purchases',function()
 local e=make({noGetState=true,stock={Shrimp=3,Squid=3},buyDelay=.5})
 e.pump();e.update();e.select({'Shrimp','Squid'});e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end);e.enable(false);e.runFor(2)
 assert(#e.calls.buy==1 and e.calls.inFlight==0,'disabled buyer kept buying after pending RPC')
 e.close()
end)
test('deselecting the in-flight bait stops its subsequent purchases',function()
 local e=make({noGetState=true,stock={Shrimp=3,Squid=3},buyDelay=.4})
 e.pump();e.update();e.select({'Shrimp','Squid'});e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end)
 local removed=e.calls.buy[1].name
 local remaining=removed=='Shrimp' and 'Squid' or 'Shrimp'
 e.select({remaining})
 e.untilDone(function() return e.confirmed(remaining)==3 end)
 local oldCount=0
 for _,request in ipairs(e.calls.buy) do if request.name==removed then oldCount+=1 end end
 assert(oldCount==1 and e.confirmed(removed)==1,'deselected bait was bought again')
 assert(e.calls.peak==1);e.close()
end)
test('toggle off/on preserves RPC serialization and cancels the old run',function()
 local e=make({noGetState=true,stock={Shrimp=3,Squid=3},buyDelay=.5})
 e.pump();e.update();e.select({'Shrimp'});e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end)
 e.enable(false);e.select({'Squid'});e.enable(true)
 e.untilDone(function() return e.confirmed('Squid')==3 end)
 assert(e.confirmed('Shrimp')==1 and e.calls.peak==1,'old buyer resumed or overlapped new run')
 e.close()
end)
test('no selection and a fresh server lock prevent purchases',function()
 local e=make({stock={Worm=5,Minnow=8,Shrimp=3,Squid=3}})
 e.enable(true);e.runFor(3);assert(#e.calls.buy==0,'bought bait without a selection')
 e.lock('Squid',true);e.update();e.select({'Squid'});e.runFor(3)
 assert(#e.calls.buy==0,'bought a server-locked bait');e.close()
end)
test('a stale lock can recover after the server unlocks without another event',function()
 local e=make({noGetState=true,stock={Squid=3}})
 e.pump();e.lock('Squid',true);e.update();e.select({'Squid'});e.enable(true)
 e.lock('Squid',false) -- The authoritative Changed notification was missed.
 e.runFor(20);assert(#e.calls.buy==0,'ignored a recent authoritative lock')
 e.untilDone(function() return e.confirmed('Squid')==3 end,20)
 assert(e.calls.buy[1].at>=30 and e.calls.peak==1,'stale lock recovery was premature or overlapping')
 e.close()
end)
test('late FishingBait folder initializes without replacing the toggle',function()
 local e=make({folderPresent=false,stock={Squid=3}})
 e.select({'Squid'});e.enable(true);e.runFor(1)
 assert(#e.calls.buy==0)
 e.folder(true);e.untilDone(function() return e.confirmed('Squid')==3 end)
 assert(e.calls.peak==1);e.close()
end)
print('PASS '..tests..' actual bait-buy initialization and recovery scenarios')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'bait_buy.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
