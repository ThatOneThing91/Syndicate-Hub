"""Exercise the actual Auto Wash worker with mocked Roblox remotes and time.

python tests/test_auto_wash.py /path/to/luau [protected-build]
python tests/test_auto_wash.py /path/to/luau --decoded /path/to/source.lua

The fixture models delayed slot replication and yielding RPCs. It does not
assert live game timing or invent additional washing endpoints.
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
    source = bytes((byte - key[i % len(key)] - (i + 1) % 251) % 256 for i, byte in enumerate(raw)).decode()
if '-- Auto Wash worker.' in source:
    start = source.index('-- Auto Wash worker.')
    end = source.index('-- End Auto Wash worker.', start)
else:
    start = source.index('local WashEvents = ')
    boundary = 'local WrenchShop = ' if 'local WrenchShop = ' in source[start:] else '-- Auto repair worker.'
    end = source.index(boundary, start)
automation = source[start:end]

harness = r'''
local function copy(value)
 if type(value)~='table' then return value end
 local result={};for key,child in pairs(value) do result[key]=copy(child) end;return result
end
local function make(options)
 options=options or {}
 local now=100
 local jobs={}
 local task={}
 local os={clock=function() return now end}
 local function schedule(fn,wake,...)
  local args=table.pack(...)
  local job={thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end),wake=wake}
  table.insert(jobs,job);return job
 end
 function task.spawn(fn,...) return schedule(fn,now,...) end
 function task.defer(fn,...) return schedule(fn,now,...) end
 function task.delay(seconds,fn,...) return schedule(fn,now+seconds,...) end
 function task.wait(seconds) return coroutine.yield(seconds or .016) end
 function task.cancel(job) job.cancelled=true end
 local function pump(seconds)
  now+=seconds or .025
  local ready=jobs;jobs={}
  for _,job in ipairs(ready) do
   if not job.cancelled then
    if job.wake<=now then
     local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
     if coroutine.status(job.thread)~='dead' then job.wake=now+(delay or 0);table.insert(jobs,job) end
    else table.insert(jobs,job) end
   end
  end
 end
 local function runFor(seconds)
  local deadline=now+seconds
  while now<deadline do pump(math.min(.025,deadline-now)) end
 end
 local function untilDone(predicate,seconds)
  local deadline=now+(seconds or 15)
  while now<deadline do if predicate() then return end;pump() end
  assert(predicate(),'Auto Wash fixture timed out')
 end
 local workspace={GetServerTimeNow=function() return 100000+now end}
 local state={unlockedCount=options.unlockedCount==nil and 3 or options.unlockedCount,slots={}}
 local truth={}
 local items={}
 local calls={all={},state={},items={},start={},collect={},claim={},flight=0,peak=0}
 local blocked={}
 local replies={}
 local hasReply={}
 local failures={}
 local effects={}
 local lags={start=0,collect=0,claim=0}
 local afterCall={}
 local remoteDelay=options.remoteDelay or .025
 local stateOverride,itemsOverride
 local stateOverridden,itemsOverridden=false,false
 local names={GetSlotState='state',GetWashableItems='items',StartWash='start',CollectWash='collect',ClaimWashedItem='claim'}
 local function rejection(value)
  return value==false or type(value)=='table' and (value.ok==false or value.success==false or value.Success==false)
 end
 local function deferEffect(kind,fn)
  if lags[kind]>0 then task.delay(lags[kind],fn) else fn() end
 end
 local function removeItem(guid)
  for index=#items,1,-1 do
   local item=items[index]
   if type(item)=='table' and (item.guid or item.GUID or item.Guid or item.uuid or item.UUID or item.itemGuid or item.ItemGuid or item.itemGUID or item.ItemGUID or item.id or item.Id or item.ID)==guid then
    table.remove(items,index)
   end
  end
 end
 local remotes={}
 for name,kind in pairs(names) do
  local remote={Name=name}
  function remote:IsA(class) return class=='RemoteFunction' end
  function remote:InvokeServer(...)
   local args=table.pack(...)
   calls.flight+=1;calls.peak=math.max(calls.peak,calls.flight)
   assert(calls.flight==1,'overlapping Auto Wash RPCs')
   local call={name=name,kind=kind,args=args,at=now};table.insert(calls.all,call);table.insert(calls[kind],call)
   local captured
   if kind=='state' then captured=stateOverridden and copy(stateOverride) or copy(state)
   elseif kind=='items' then captured=itemsOverridden and copy(itemsOverride) or {items=copy(items)} end
   while blocked[kind] do task.wait(.025) end
   task.wait(remoteDelay)
   calls.flight-=1;call.done=now
   if failures[kind] then error('temporary '..name..' failure') end
   local response
   if hasReply[kind] then response=copy(replies[kind])
   elseif kind=='state' or kind=='items' then response=captured
   else response={success=true} end
   if kind=='start' and effects[kind]~=false and not rejection(response) then
    local slot,guid=args[1],args[2]
    if truth[slot] then return {success=false,reason='occupied'} end
    truth[slot]={guid=guid,StartTime=workspace:GetServerTimeNow(),Duration=10000,Washed=false}
    removeItem(guid)
    local value=copy(truth[slot]);deferEffect(kind,function() state.slots[slot]=value end)
   elseif kind=='collect' and effects[kind]~=false and not rejection(response) then
    local slot=args[1]
    if not truth[slot] or truth[slot].Washed then return {success=false,reason='not collecting'} end
    truth[slot].Washed=true
    local value=copy(truth[slot]);deferEffect(kind,function() state.slots[slot]=value end)
   elseif kind=='claim' and effects[kind]~=false and not rejection(response) then
    local slot=args[1]
    if not truth[slot] or not truth[slot].Washed then return {success=false,reason='not washed'} end
    truth[slot]=nil;deferEffect(kind,function() state.slots[slot]=nil end)
   end
   if afterCall[kind] then afterCall[kind](call) end
   return response
  end
  remotes[name]=remote
 end
 local resolvedListeners={}
 remotes.CleaningResolved={IsA=function(_,kind) return kind=='RemoteEvent' end,
  OnClientEvent={Connect=function(_,fn)
   table.insert(resolvedListeners,fn);return {Disconnect=function() end}
  end}}
 local registered=table.clone(remotes)
 if options.missingRemote then remotes[options.missingRemote]=nil end
 local wash={WaitForChild=function(_,name) return assert(remotes[name],'unsupported Wash remote: '..tostring(name)) end,
  FindFirstChild=function(_,name) return remotes[name] end}
 local events={WaitForChild=function(_,name) assert(name=='Wash');return wash end,
  FindFirstChild=function(_,name) return name=='Wash' and wash or nil end}
 local ReplicatedStorage={WaitForChild=function(_,name) assert(name=='Events');return events end,
  FindFirstChild=function(_,name) return name=='Events' and events or nil end}
 local ThisHubInstance={InventoryRevision=0}
 local State={AutoWash=false}
 local RunIds={Wash=0}
 local HubDestroyed=false
 local ShopPage={}
 local callback
 local warnings={}
 local function TrackConnection(c) return c end
 local function warn(...) table.insert(warnings,table.concat({...},' ')) end
 local function CreateToggle(_,name,key,fn)
  assert(name=='Auto Wash' and key=='AutoWash' and callback==nil,'unexpected toggle')
  callback=fn
 end
'''+automation+r'''
 return {
  enable=function(value) State.AutoWash=value;assert(callback,'Auto Wash toggle missing');callback(value) end,
  enabled=function() return State.AutoWash end,
  resolved=function() for _,fn in ipairs(resolvedListeners) do fn() end end,
  add=function(item) table.insert(items,copy(item));ThisHubInstance.InventoryRevision+=1 end,
  slot=function(index,value)
   truth[index]=copy(value);state.slots[index]=copy(value)
  end,
  unlocked=function(value) state.unlockedCount=value end,
  block=function(kind,value) blocked[kind]=value end,
  failure=function(kind,value) failures[kind]=value end,
  effect=function(kind,value) effects[kind]=value end,
  reply=function(kind,value) hasReply[kind]=true;replies[kind]=value end,
  defaultReply=function(kind) hasReply[kind]=nil;replies[kind]=nil end,
  lag=function(kind,value) lags[kind]=value end,
  after=function(kind,fn) afterCall[kind]=fn end,
  stateResponse=function(value) stateOverridden=true;stateOverride=value end,
  defaultState=function() stateOverridden=false end,
  itemsResponse=function(value) itemsOverridden=true;itemsOverride=value end,
  defaultItems=function() itemsOverridden=false end,
  restoreRemote=function(name) remotes[name]=assert(registered[name],'unknown fixture remote') end,
  close=function() HubDestroyed=true;State.AutoWash=false end,
  now=function() return now end,serverNow=function() return workspace:GetServerTimeNow() end,
  runFor=runFor,pump=pump,untilDone=untilDone,calls=calls,state=state,warnings=warnings,knownRemoteNames=names,
 }
end
local function item(guid,condition,source,vehicleGUID)
 return {guid=guid,Condition=condition or 'Dirty',source=source or 'Inventory',vehicleGUID=vehicleGUID}
end
local tests=0
local failures={}
local function test(name,fn)
 local ok,err=pcall(fn)
 if ok then tests+=1;print('PASS '..name)
 else table.insert(failures,name..': '..tostring(err));print('FAIL '..name..': '..tostring(err)) end
end
local function noMutations(e)
 assert(#e.calls.start==0 and #e.calls.collect==0 and #e.calls.claim==0,'unexpected wash mutation')
end
local function minimumGap(calls,seconds)
 for index=2,#calls do assert(calls[index].at-calls[index-1].at>=seconds,'wash mutation retried every worker tick') end
end

test('one eligibility snapshot fills three distinct slots with mint first and broken excluded',function()
 local e=make();e.add(item('dirty','Dirty'));e.add(item('mint','Mint','Vehicle','truck-guid'))
 e.add(item('broken','Broken'))
 local mintBroken=item('mint-broken','Mint');mintBroken.Mutators={Broken=true};e.add(mintBroken)
 e.add(item('third','Dirty'));e.enable(true)
 e.untilDone(function() return #e.calls.start==3 and e.calls.flight==0 end)
 assert(#e.calls.items==1,'fetched eligible items once per slot instead of once per batch')
 assert(e.calls.start[1].args[2]=='mint','mint item was not prioritized')
 local seen={}
 for _,call in ipairs(e.calls.start) do
  local guid=call.args[2];assert(not seen[guid] and guid~='broken' and guid~='mint-broken','duplicate or broken wash item');seen[guid]=true
 end
 assert(e.calls.start[1].args[3]=='Vehicle' and e.calls.start[1].args[4]=='truck-guid','source or vehicle GUID changed')
 assert(e.calls.peak==1)
end)
test('full unfinished slots never fetch eligible inventory',function()
 local e=make()
 for slot=1,3 do e.slot(slot,{guid='occupied-'..slot,StartTime=e.serverNow(),Duration=10000,Washed=false}) end
 e.add(item('unused'));e.enable(true);e.runFor(4)
 assert(#e.calls.state>0 and #e.calls.items==0,'full slots caused unnecessary eligibility reads');noMutations(e)
end)
test('missing zero negative nonnumeric and nonfinite unlocked counts cannot start wash',function()
 local cases={{}, {value=0}, {value=-1}, {value='bad'}, {value=math.huge}, {value=0/0}}
 for _,case in ipairs(cases) do
  local e=make();e.unlocked(case.value);e.add(item('must-wait'));e.enable(true);e.runFor(2)
  noMutations(e);assert(#e.calls.items==0,'invalid unlocked count fetched inventory')
 end
end)
test('malformed missing negative and nonfinite timers never collect unfinished slots',function()
 local cases={
  {}, {Duration=1}, {StartTime=0}, {StartTime=-1,Duration=10},
  {StartTime=1,Duration=-1}, {StartTime='bad',Duration=1},
  {StartTime=math.huge,Duration=1}, {StartTime=1,Duration=math.huge},
  {StartTime=0/0,Duration=1}, {StartTime=1,Duration=0/0},
 }
 for _,data in ipairs(cases) do
  local e=make({unlockedCount=1});data.Washed=false;e.slot(1,data);e.enable(true);e.runFor(2)
  assert(#e.calls.collect==0 and #e.calls.claim==0,'invalid timer authorized collection')
  assert(#e.calls.items==0,'invalid occupied slot was treated as empty')
 end
end)
test('expired wash collects then claims only after Washed state and refills',function()
 local e=make({unlockedCount=1})
 e.slot(1,{guid='finished-old',StartTime=e.serverNow()-10,Duration=1,Washed=false})
 e.add(item('replacement'));e.enable(true)
 e.untilDone(function() return #e.calls.start==1 and e.calls.flight==0 end)
 assert(#e.calls.collect==1 and #e.calls.claim==1,'expired wash did not complete exactly once')
 assert(e.calls.collect[1].at<e.calls.claim[1].at and e.calls.claim[1].at<e.calls.start[1].at,'wrong wash lifecycle order')
 assert(e.calls.start[1].args[2]=='replacement')
end)
test('washed slot claims directly without requiring timer fields',function()
 local e=make({unlockedCount=1});e.slot(1,{guid='washed',Washed=true});e.enable(true)
 e.untilDone(function() return #e.calls.claim==1 and e.calls.flight==0 end)
 assert(#e.calls.collect==0,'already-washed item was collected again')
end)
test('collect and claim replication lag cannot generate per-tick mutation spam',function()
 for _,kind in ipairs({'collect','claim'}) do
  local e=make({unlockedCount=1});e.lag(kind,3)
  e.slot(1,{guid='lagged',StartTime=e.serverNow()-10,Duration=1,Washed=kind=='claim'})
  e.enable(true);e.runFor(2.5)
  local calls=e.calls[kind]
  assert(#calls>=1 and #calls<=2,'slot replication lag repeated '..kind..' every tick')
  minimumGap(calls,1)
  e.untilDone(function() return e.state.slots[1]==nil end)
 end
end)
test('rejected or failed start retries after a cooldown without toggling',function()
 for _,mode in ipairs({'false','ok','success','Success','transport'}) do
  local e=make({unlockedCount=1});e.add(item('retry-me'))
  if mode=='transport' then e.failure('start',true)
  elseif mode=='false' then e.reply('start',false)
  else e.reply('start',{[mode]=false}) end
  e.enable(true);e.untilDone(function() return #e.calls.start>=1 and e.calls.flight==0 end)
  local first=e.calls.start[1].at
  e.runFor(.5);assert(#e.calls.start==1,'rejected start retried without a cooldown')
  assert(e.state.slots[1]==nil,'rejected start was treated as a filled slot')
  e.failure('start',false);e.defaultReply('start')
  e.untilDone(function() return e.state.slots[1]~=nil end,20)
  assert(#e.calls.start>=2 and e.calls.start[2].at-first>=1,'rejected GUID was permanently blocked or immediately retried')
 end
end)
test('explicit rejected collect and claim responses do not advance slot lifecycle',function()
 for _,kind in ipairs({'collect','claim'}) do
  for _,response in ipairs({false,{ok=false},{success=false},{Success=false}}) do
   local e=make({unlockedCount=1})
   e.slot(1,{guid='rejected',StartTime=e.serverNow()-10,Duration=1,Washed=kind=='claim'})
   e.reply(kind,response);e.enable(true);e.runFor(2)
   assert(#e.calls[kind]>=1 and e.state.slots[1]~=nil,'rejected '..kind..' falsely cleared the slot')
   if kind=='collect' then assert(#e.calls.claim==0,'rejected collect advanced to claiming') end
   minimumGap(e.calls[kind],1)
   e.defaultReply(kind);e.untilDone(function() return e.state.slots[1]==nil end,20)
  end
 end
end)
test('toggle off during eligible read prevents StartWash after late return',function()
 local e=make({unlockedCount=1});e.add(item('cancelled'));e.block('items',true);e.enable(true)
 e.untilDone(function() return #e.calls.items==1 end);e.enable(false);e.block('items',false);e.runFor(2)
 assert(#e.calls.start==0 and e.calls.peak==1,'disabled eligible snapshot still started washing')
end)
test('off and on during eligible read retains one physical worker and RPC',function()
 local e=make({unlockedCount=1});e.add(item('one'));e.block('items',true);e.enable(true)
 e.untilDone(function() return #e.calls.items==1 end);e.enable(false);e.enable(true);e.runFor(.5)
 assert(e.calls.flight==1 and e.calls.peak==1 and #e.calls.start==0,'new worker overlapped old read')
 e.block('items',false);e.untilDone(function() return #e.calls.start==1 and e.calls.flight==0 end)
 assert(e.calls.peak==1,'off/on created overlapping workers')
end)
test('off and on during StartWash waits for its existing mutation before resuming',function()
 local e=make({unlockedCount=1});e.add(item('in-flight'));e.block('start',true);e.enable(true)
 e.untilDone(function() return #e.calls.start==1 end);e.enable(false);e.enable(true);e.runFor(.5)
 assert(e.calls.flight==1 and e.calls.peak==1 and #e.calls.start==1,'new worker overlapped pending mutation')
 e.block('start',false);e.runFor(3)
 assert(#e.calls.start==1 and e.state.slots[1]~=nil and e.calls.peak==1,'re-enabled worker duplicated completed StartWash')
end)
test('destroying the hub while eligibility yields prevents all later mutations',function()
 local e=make({unlockedCount=1});e.add(item('destroyed'));e.block('items',true);e.enable(true)
 e.untilDone(function() return #e.calls.items==1 end);e.close();e.block('items',false);e.runFor(2)
 noMutations(e)
end)
test('malformed slot reads wait without inventing free slots',function()
 local cases={{}, {slots='loading',unlockedCount=3}, {slots={},unlockedCount='pending'}}
 for _,response in ipairs(cases) do
  local e=make();e.add(item('waiting'));e.stateResponse(response);e.enable(true);e.runFor(2)
  noMutations(e);assert(#e.calls.items==0,'malformed state fabricated free slots')
  e.defaultState();e.untilDone(function() return #e.calls.start==1 and e.calls.flight==0 end)
 end
end)
test('source and vehicle GUID are forwarded exactly for each selected item',function()
 local e=make({unlockedCount=2})
 e.add({guid='inventory',Condition='Mint',source='Inventory'})
 e.add({GUID='cargo',Condition='Dirty',source='Vehicle',vehicleGUID='real-truck-uuid'})
 e.enable(true);e.untilDone(function() return #e.calls.start==2 and e.calls.flight==0 end)
 assert(e.calls.start[1].args.n==4 and e.calls.start[1].args[2]=='inventory' and e.calls.start[1].args[3]=='Inventory' and e.calls.start[1].args[4]==nil)
 assert(e.calls.start[2].args.n==4 and e.calls.start[2].args[2]=='cargo' and e.calls.start[2].args[3]=='Vehicle' and e.calls.start[2].args[4]=='real-truck-uuid')
 for _,call in ipairs(e.calls.all) do assert(e.knownRemoteNames[call.name]~=nil,'unsupported or paid remote used') end
end)
test('late wash remotes become usable without recreating the hub or toggling',function()
 for _,name in ipairs({'GetSlotState','GetWashableItems','StartWash'}) do
  local e=make({unlockedCount=1,missingRemote=name});e.add(item('late-remote'));e.enable(true);e.runFor(2)
  noMutations(e);assert(e.enabled(),'missing remote disabled auto wash')
  e.restoreRemote(name);e.untilDone(function() return e.state.slots[1]~=nil end)
  assert(#e.calls.start==1,'restored remote failed to recover the worker')
 end
end)
test('nil and ambiguous start replies await delayed slot state without duplicate starts',function()
 for _,mode in ipairs({'nil','ambiguous'}) do
  local e=make({unlockedCount=1});e.add(item('pending-start'));e.lag('start',1.2)
  e.reply('start',mode=='ambiguous' and {request='received'} or nil);e.enable(true)
  e.untilDone(function() return #e.calls.start==1 and e.calls.flight==0 end)
  assert(e.state.slots[1]==nil,'fixture did not delay start confirmation')
  e.runFor(.8);assert(#e.calls.start==1 and e.state.slots[1]==nil,'ambiguous reply was replayed before slot replication')
  e.untilDone(function() return e.state.slots[1]~=nil end)
  e.runFor(1);assert(#e.calls.start==1,'confirmed pending start was submitted again')
 end
end)
test('nil and ambiguous collect replies cannot claim before fresh Washed state',function()
 for _,mode in ipairs({'nil','ambiguous'}) do
  local e=make({unlockedCount=1});e.lag('collect',1.2)
  e.slot(1,{guid='pending-collect',StartTime=e.serverNow()-10,Duration=1,Washed=false})
  e.reply('collect',mode=='ambiguous' and {request='received'} or nil);e.enable(true)
  e.untilDone(function() return #e.calls.collect==1 and e.calls.flight==0 end)
  e.runFor(.8);assert(#e.calls.collect==1 and #e.calls.claim==0,'unknown collect reply advanced before authoritative Washed state')
  e.untilDone(function() return e.state.slots[1]==nil end)
  assert(#e.calls.collect==1 and #e.calls.claim==1,'delayed collection was duplicated')
 end
end)
test('nil and ambiguous claim replies cannot refill until fresh empty slot state',function()
 for _,mode in ipairs({'nil','ambiguous'}) do
  local e=make({unlockedCount=1});e.lag('claim',1.2)
  e.slot(1,{guid='pending-claim',Washed=true});e.add(item('next-item'))
  e.reply('claim',mode=='ambiguous' and {request='received'} or nil);e.enable(true)
  e.untilDone(function() return #e.calls.claim==1 and e.calls.flight==0 end)
  e.runFor(.8);assert(#e.calls.claim==1 and #e.calls.start==0,'unknown claim reply refilled an occupied replicated slot')
  e.untilDone(function() return #e.calls.start==1 and e.calls.flight==0 end)
  assert(#e.calls.claim==1 and e.calls.start[1].args[2]=='next-item')
 end
end)
test('slow ambiguous start collect and claim calls receive a retry gap after completion',function()
 for _,kind in ipairs({'start','collect','claim'}) do
  local e=make({unlockedCount=1});e.reply(kind,nil);e.effect(kind,false);e.block(kind,true)
  if kind=='start' then e.add(item('slow-start'))
  else e.slot(1,{guid='slow-'..kind,StartTime=e.serverNow()-10,Duration=1,Washed=kind=='claim'}) end
  e.enable(true);e.untilDone(function() return #e.calls[kind]==1 end)
  e.runFor(4);e.block(kind,false);e.untilDone(function() return e.calls[kind][1].done~=nil end)
  local finishedAt=e.calls[kind][1].done
  e.runFor(1);assert(#e.calls[kind]==1,'slow '..kind..' RPC consumed its retry delay while still pending')
  e.untilDone(function() return #e.calls[kind]==2 end,10)
  assert(e.calls[kind][2].at-finishedAt>=1.5,'slow '..kind..' replayed immediately after return')
  assert(e.calls.peak==1)
 end
end)
test('occupied GUIDs remain excluded from stale eligibility after the short reservation expires',function()
 local e=make({unlockedCount=1});e.add(item('already-washing','Mint'));e.enable(true)
 e.untilDone(function() return e.state.slots[1]~=nil end);e.runFor(4)
 e.unlocked(2);e.itemsResponse({items={item('already-washing','Mint'),item('fresh-item','Dirty')}})
 e.untilDone(function() return #e.calls.start==2 and e.calls.flight==0 end)
 assert(e.calls.start[2].args[1]==2 and e.calls.start[2].args[2]=='fresh-item','stale eligibility reused an occupied GUID')
end)
test('a false string-key slot is malformed occupied state rather than an empty slot',function()
 local e=make({unlockedCount=1});e.state.slots['1']=false;e.add(item('must-wait'));e.enable(true);e.runFor(2)
 noMutations(e);assert(#e.calls.items==0,'false string-key slot was replaced by an invented empty numeric slot')
end)
test('empty washer sleeps for ten seconds and wakes on new inventory',function()
 local e=make({unlockedCount=1});e.enable(true);e.runFor(9)
 assert(#e.calls.state==1 and #e.calls.items==1,'empty washer still polls every half second')
 local arrived=e.now();e.add(item('new-item'))
 e.untilDone(function() return #e.calls.start==1 and e.calls.flight==0 end,1)
 assert(e.calls.start[1].at-arrived<.75,'inventory event did not wake idle washer promptly')
end)
test('missed inventory signals recover through a bounded fallback',function()
 local e=make({unlockedCount=1});e.enable(true);e.runFor(1)
 e.itemsResponse({items={item('missed-event')}})
 e.untilDone(function() return #e.calls.start==1 end,10)
 assert(#e.calls.items==2,'missed-event fallback generated extra idle inventory reads')
end)
test('busy timers sleep toward expiry without delaying collection',function()
 local e=make({unlockedCount=1});local due=e.serverNow()+8
 e.slot(1,{guid='timed',StartTime=e.serverNow(),Duration=8,Washed=false});e.enable(true)
 e.runFor(4.9);assert(#e.calls.state==1 and #e.calls.collect==0,'unfinished slot polled every half second')
 e.runFor(2.9);assert(#e.calls.state==2 and #e.calls.collect==0,'slot collected before its deadline')
 e.untilDone(function() return #e.calls.collect==1 end,1)
 assert(e.calls.collect[1].at+100000>=due and e.calls.collect[1].at+100000-due<.5,'timer polling missed its deadline')
 assert(#e.calls.items==0,'full timed washer requested eligibility')
end)
test('idle washer stops and restarts cleanly during its long wait',function()
 local e=make({unlockedCount=1});e.enable(true);e.runFor(1);e.enable(false);e.runFor(15)
 assert(#e.calls.state==1 and #e.calls.items==1,'disabled idle worker kept reading')
 e.enable(true);e.runFor(1);assert(#e.calls.state==2 and #e.calls.items==2,'re-enabled washer did not resume')
 e.close();e.runFor(15);assert(#e.calls.state==2 and #e.calls.items==2)
end)
test('completion event wakes a slot before its previous timer deadline',function()
 local e=make({unlockedCount=1});e.slot(1,{guid='early',StartTime=e.serverNow(),Duration=100,Washed=false})
 e.enable(true);e.runFor(1);assert(#e.calls.state==1)
 local resolvedAt=e.now();e.slot(1,{guid='early',Washed=true});e.resolved()
 e.untilDone(function() return #e.calls.claim==1 end,1)
 assert(e.calls.claim[1].at-resolvedAt<.75 and #e.calls.collect==0,'completion event failed to wake the waiting washer')
end)
assert(#failures==0,table.concat(failures,'\n'))
print('PASS '..tests..' actual Auto Wash worker scenarios')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'auto_wash.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
