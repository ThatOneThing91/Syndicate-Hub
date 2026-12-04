"""Run the actual automatic locksmith controller with deterministic remote timing.

python tests/test_auto_safes.py /path/to/luau [protected-build]
python tests/test_auto_safes.py /path/to/luau --decoded /path/to/source.lua
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) > 2 and sys.argv[2] == '--decoded':
    source = Path(sys.argv[3]).read_text()
else:
    build = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / 'StorageHunters'
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', build.read_text(), re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte-key[i % len(key)]-(i+1) % 251) % 256 for i, byte in enumerate(raw)).decode()
start = source.index('-- Auto safe opening controller.')
end = source.index('-- End auto safe opening controller.', start)
controller = source[start:end]

harness = r'''
local function copy(value)
 if type(value)~='table' then return value end
 local result={};for key,child in pairs(value) do result[key]=copy(child) end;return result
end
local function safe(guid,start,duration)
 return {ItemGUID=guid,ItemData={UUID=guid,ItemId='safe-fixture'},StartTime=start,Duration=duration}
end
local function fixture()
 local now=0
 local jobs={}
 local task={}
 function task.spawn(fn,...)
  local args=table.pack(...)
  jobs[#jobs+1]={at=now,co=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)}
 end
 function task.wait(seconds) return coroutine.yield(math.max(tonumber(seconds) or .016,.001)) end
 function task.delay(seconds,fn,...)
  local args=table.pack(...)
  jobs[#jobs+1]={at=now+seconds,co=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)}
 end
 local function tick(seconds)
  local deadline=now+seconds
  local count=0
  while true do
   local index,at
   for i,job in ipairs(jobs) do if job.at<=deadline and (not at or job.at<at) then index,at=i,job.at end end
   if not index then break end
   local job=table.remove(jobs,index);now=math.max(now,at)
   local ok,delay=coroutine.resume(job.co);assert(ok,delay)
   if coroutine.status(job.co)~='dead' then job.at=now+(delay or .001);jobs[#jobs+1]=job end
   count+=1;assert(count<10000,'controller stopped yielding')
  end
  now=deadline
 end
 local os={clock=function() return now end}
 local workspace={GetServerTimeNow=function() return 1000+now end}
 local State={AutoOpenSafes=false}
 local HubDestroyed=false
 local ShopPage={}
 local toggle
 local function CreateToggle(_,name,key,callback)
  assert(name=='Auto Open Safes' and key=='AutoOpenSafes')
  assert(not toggle,'registered duplicate safe toggles');toggle=callback
 end
 local warnings={}
 local function warn(...) warnings[#warnings+1]=table.pack(...) end
 local server={unlockedCount=3,slots={}}
 local eligible={}
 local hooks={}
 local calls={}
 local inflight,peak=0,0
 local function slotAt(index) return server.slots[index] or server.slots[tostring(index)] end
 local defaults={
  GetSlotState=function() return copy(server) end,
  GetLockableItems=function() return {items=copy(eligible)} end,
  StartLocksmith=function(index,guid,source,vehicleGUID)
   assert(type(index)=='number' and index>=1 and index<=3 and index<=server.unlockedCount,'started a locked slot')
   assert(not slotAt(index),'started an occupied slot')
   for position,item in ipairs(eligible) do
    if item.guid==guid then
     assert(item.source==source and item.vehicleGUID==vehicleGUID,'StartLocksmith lost source or vehicle GUID')
     table.remove(eligible,position)
     server.slots[index]=safe(guid,workspace:GetServerTimeNow(),60)
     return {ok=true}
    end
   end
   return {ok=false,reason='safe missing'}
  end,
  OpenSafe=function(index)
   assert(slotAt(index),'opened an empty slot')
   return {ok=true}
  end,
  ClaimItem=function(index)
   assert(slotAt(index),'claimed an empty slot')
   server.slots[index]=nil;server.slots[tostring(index)]=nil
   return {ok=true}
  end,
 }
 local remotes={}
 for name,handler in pairs(defaults) do
  local remote={}
  function remote:IsA(class) return class=='RemoteFunction' end
  function remote:InvokeServer(...)
   inflight+=1;peak=math.max(peak,inflight);assert(inflight==1,'overlapping safe RPCs')
   local args=table.pack(...)
   calls[#calls+1]={name=name,args=args,at=now}
   local ok,result=pcall(function()
    if hooks[name] then
     local values=table.pack(hooks[name](table.unpack(args,1,args.n)))
     if values.n>0 then return values[1] end
    end
    return handler(table.unpack(args,1,args.n))
   end)
   inflight-=1
   if not ok then error(result) end
   return result
  end
  remotes[name]=remote
 end
 local folderPresent=true
 local folder={FindFirstChild=function(_,name) return remotes[name] end}
 local events={FindFirstChild=function(_,name) if name=='Locksmith' and folderPresent then return folder end end}
 local storage={FindFirstChild=function(_,name) if name=='Events' then return events end end}
 local game={GetService=function(_,name) assert(name=='ReplicatedStorage');return storage end}
'''+controller+r'''
 assert(toggle,'controller failed to register its toggle')
 return {
  tick=tick,server=server,eligible=eligible,hooks=hooks,calls=calls,warnings=warnings,
  enable=function(value) State.AutoOpenSafes=value;toggle(value) end,
  destroy=function() HubDestroyed=true end,
  wait=task.wait,delay=task.delay,now=function() return now end,
  folder=function(value) folderPresent=value end,
  remove=function(name) remotes[name]=nil end,
  inflight=function() return inflight,peak end,
  count=function(name)
   local count=0;for _,call in ipairs(calls) do if call.name==name then count+=1 end end;return count
  end,
 }
end
local count=0
local function test(name,fn) fn();count+=1;print('PASS '..name) end
local function addItems(e,n)
 for index=1,n do e.eligible[#e.eligible+1]={guid='safe-'..index,source=index%2==0 and 'Vehicle' or 'Inventory',vehicleGUID=index%2==0 and 'vehicle-'..index or nil} end
end
test('enabling immediately fills all unlocked slots with one eligibility snapshot',function()
 local e=fixture();addItems(e,3);e.enable(true);e.tick(2)
 assert(e.calls[1] and e.calls[1].name=='GetSlotState' and e.calls[1].at<.1,'startup retained the five-second delay')
 assert(e.count('StartLocksmith')==3 and e.count('GetLockableItems')==1,'empty slots were not filled in one pass')
 local seen={}
 for _,call in ipairs(e.calls) do if call.name=='StartLocksmith' then
  local slot,guid,source,vehicle=table.unpack(call.args,1,call.args.n)
  assert(not seen[guid] and slot>=1 and slot<=3);seen[guid]=true
  assert(source==(slot%2==0 and 'Vehicle' or 'Inventory'))
  assert(vehicle==(slot%2==0 and 'vehicle-'..slot or nil))
 end end
 local _,peak=e.inflight();assert(peak==1)
end)
test('numeric and string slot keys are occupied and slots above three stay untouched',function()
 local e=fixture();e.server.unlockedCount=99
 e.server.slots[1]=safe('numeric',1000,100)
 e.server.slots['2']=safe('string',1000,100)
 e.server.slots[4]=safe('fourth',900,1)
 addItems(e,3);e.enable(true);e.tick(2)
 assert(e.count('StartLocksmith')==1 and e.count('OpenSafe')==0 and e.count('ClaimItem')==0)
 for _,call in ipairs(e.calls) do if call.name=='StartLocksmith' then assert(call.args[1]==3) end end
end)
test('locked slots are not filled and do not trigger an inventory read',function()
 local e=fixture();e.server.unlockedCount=0;addItems(e,3);e.enable(true);e.tick(2)
 assert(e.count('StartLocksmith')==0 and e.count('GetLockableItems')==0)
end)
test('missing or invalid timers never invent readiness',function()
 for _,timer in ipairs({{}, {StartTime=900}, {Duration=1}, {StartTime=-1,Duration=1}, {StartTime=0/0,Duration=1}, {StartTime=900,Duration=math.huge}}) do
  local e=fixture();e.server.unlockedCount=1
  local item=safe('timer',nil,nil);for key,value in pairs(timer) do item[key]=value end
  e.server.slots[1]=item;e.enable(true);e.tick(3)
  assert(e.count('OpenSafe')==0 and e.count('ClaimItem')==0,'invalid timer became ready')
 end
end)
test('ready safe is opened, claimed and its slot refilled promptly',function()
 local e=fixture();e.server.unlockedCount=1;e.server.slots['1']=safe('finished',900,1)
 addItems(e,1);e.enable(true);e.tick(2)
 assert(e.count('OpenSafe')==1 and e.count('ClaimItem')==1 and e.count('StartLocksmith')==1)
 local order={};for _,call in ipairs(e.calls) do if call.name=='OpenSafe' or call.name=='ClaimItem' or call.name=='StartLocksmith' then order[#order+1]=call.name end end
 assert(table.concat(order,',')=='OpenSafe,ClaimItem,StartLocksmith')
end)
test('all three ready slots are claimed and refilled in one fresh eligibility pass',function()
 local e=fixture()
 for index=1,3 do e.server.slots[tostring(index)]=safe('finished-'..index,900,1) end
 addItems(e,3);e.enable(true);e.tick(2)
 assert(e.count('OpenSafe')==3 and e.count('ClaimItem')==3 and e.count('StartLocksmith')==3)
 assert(e.count('GetLockableItems')==1,'refill repeatedly fetched identical eligibility')
end)
test('explicit OpenSafe rejections never progress to a claim',function()
 for _,result in ipairs({false,{ok=false},{success=false}}) do
  local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('rejected',900,1)
  e.hooks.OpenSafe=function() return result end;e.enable(true);e.tick(3)
  assert(e.count('OpenSafe')>=1 and e.count('ClaimItem')==0)
 end
end)
test('legacy nil and string OpenSafe replies preserve claim intent',function()
 for _,kind in ipairs({'nil','string'}) do
  local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('legacy',900,1)
  e.hooks.OpenSafe=function() if kind=='string' then return 'request sent' end;return nil end
  e.enable(true);e.tick(2)
  assert(e.count('OpenSafe')==1 and e.count('ClaimItem')==1 and not next(e.server.slots))
 end
end)
test('rejected starts retry the same available safe instead of remembering success',function()
 for _,result in ipairs({false,{ok=false},{success=false}}) do
  local e=fixture();e.server.unlockedCount=1;addItems(e,1)
  e.hooks.StartLocksmith=function() if e.count('StartLocksmith')==1 then return result end end
  e.enable(true);e.tick(6)
  assert(e.count('StartLocksmith')==2 and e.server.slots[1] and e.server.slots[1].ItemGUID=='safe-1')
 end
end)
test('persistently rejected or errored first GUID does not starve the second safe',function()
 for _,kind in ipairs({'rejected','error'}) do
  local e=fixture();e.server.unlockedCount=1;addItems(e,2)
  e.hooks.StartLocksmith=function(_,guid)
   if guid=='safe-1' then
    if kind=='error' then error('first safe unavailable') end
    return {ok=false,reason='first safe unavailable'}
   end
  end
  e.enable(true);e.tick(4)
  assert(e.count('StartLocksmith')==2,'bad first GUID was retried ahead of the usable safe')
  assert(e.server.slots[1] and e.server.slots[1].ItemGUID=='safe-2','usable second GUID was starved')
  local starts={};for _,call in ipairs(e.calls) do if call.name=='StartLocksmith' then starts[#starts+1]=call.args[2] end end
  assert(starts[1]=='safe-1' and starts[2]=='safe-2')
 end
end)
test('rejected claims retry collection without reopening the same safe',function()
 for _,result in ipairs({false,{ok=false},{success=false}}) do
  local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('opened',900,1)
  e.hooks.ClaimItem=function() if e.count('ClaimItem')==1 then return result end end
  e.enable(true);e.tick(4)
  assert(e.count('OpenSafe')==1 and e.count('ClaimItem')==2 and not next(e.server.slots))
 end
end)
test('unconfirmed claim replies never free or refill an unchanged slot',function()
 for _,kind in ipairs({'nil','string','accepted'}) do
  local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('still-present',900,1)
  addItems(e,1)
  e.hooks.ClaimItem=function()
   if kind=='string' then return 'request sent' end
   if kind=='accepted' then return {ok=true} end
   return nil
  end
  e.enable(true);e.tick(4)
  assert(e.count('OpenSafe')==1 and e.count('ClaimItem')>=2 and e.count('StartLocksmith')==0,
   'unconfirmed claim incorrectly freed the slot')
  assert(e.server.slots[1].ItemGUID=='still-present')
 end
end)
test('accepted start waits for authoritative occupancy before retrying its GUID',function()
 local e=fixture();e.server.unlockedCount=1;addItems(e,1)
 e.hooks.StartLocksmith=function() return {ok=true} end
 e.enable(true);e.tick(1)
 assert(e.count('StartLocksmith')==1 and e.count('OpenSafe')==0 and e.count('ClaimItem')==0)
 e.tick(2.5)
 assert(e.count('StartLocksmith')==2,'unconfirmed start did not respect its bounded reservation')
end)
test('a different safe in the same slot resets the accepted-open phase',function()
 local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('first',900,1)
 e.hooks.ClaimItem=function() return false end;e.enable(true);e.tick(.8)
 assert(e.count('OpenSafe')==1 and e.count('ClaimItem')>=1)
 e.server.slots[1]=safe('replacement',900,1);e.tick(3)
 assert(e.count('OpenSafe')==2,'new safe inherited an older safe open state')
end)
test('quick off/on preserves a physical read lock and discards its old-run result',function()
 local e=fixture();e.server.unlockedCount=1
 e.hooks.GetSlotState=function()
  if e.count('GetSlotState')==1 then e.wait(1);return {unlockedCount=1,slots={[1]=safe('stale',900,1)}} end
 end
 e.enable(true);e.tick(.05);assert(e.inflight()==1)
 e.enable(false);e.enable(true);e.tick(.2)
 assert(#e.calls==1,'reenabling spawned an overlapping physical worker')
 e.tick(1.5)
 assert(e.count('GetSlotState')>=2 and e.count('OpenSafe')==0 and e.count('ClaimItem')==0)
 local _,peak=e.inflight();assert(peak==1)
end)
test('disabling after any remote prevents later actions in the same pass',function()
 for _,remote in ipairs({'GetSlotState','GetLockableItems','StartLocksmith','OpenSafe','ClaimItem'}) do
  local e=fixture();e.server.unlockedCount=1
  if remote=='OpenSafe' or remote=='ClaimItem' then e.server.slots[1]=safe('ready',900,1) else addItems(e,1) end
  local countAtStop
  e.hooks[remote]=function()
   e.enable(false);countAtStop=#e.calls
   if remote=='GetSlotState' then return copy(e.server) end
   if remote=='GetLockableItems' then return {items=copy(e.eligible)} end
   return {ok=true}
  end
  e.enable(true);e.tick(3)
  assert(countAtStop and #e.calls==countAtStop,'calls continued after disabling at '..remote)
 end
end)
test('disable during a yielding open prevents a later claim',function()
 local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('held-open',900,1)
 e.hooks.OpenSafe=function() e.wait(1);return {ok=true} end
 e.enable(true);e.tick(.1);assert(e.count('OpenSafe')==1 and e.inflight()==1)
 e.enable(false);e.tick(2)
 assert(e.count('ClaimItem')==0 and e.count('GetSlotState')==1 and e.inflight()==0)
end)
test('disable during the open-to-claim settle delay prevents claiming',function()
 local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('settling',900,1)
 e.hooks.OpenSafe=function() e.delay(.1,function() e.enable(false) end);return {ok=true} end
 e.enable(true);e.tick(1)
 assert(e.count('OpenSafe')==1 and e.count('ClaimItem')==0 and e.count('GetSlotState')==1)
end)
test('reenabling after an accepted open resumes claim without opening it again',function()
 local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('accepted-open',900,1)
 e.hooks.OpenSafe=function() e.enable(false);return {ok=true} end
 e.enable(true);e.tick(.2)
 assert(e.count('OpenSafe')==1 and e.count('ClaimItem')==0)
 e.hooks.OpenSafe=nil;e.enable(true);e.tick(2)
 assert(e.count('OpenSafe')==1 and e.count('ClaimItem')==1)
end)
test('destroying the hub cancels follow-up calls after a yielding inventory read',function()
 local e=fixture();e.server.unlockedCount=1;addItems(e,1)
 e.hooks.GetLockableItems=function() local result={items=copy(e.eligible)};e.wait(1);return result end
 e.enable(true);e.tick(.1);e.destroy();e.tick(2)
 assert(e.count('StartLocksmith')==0 and e.inflight()==0)
end)
test('temporary server errors retry at bounded intervals',function()
 local e=fixture();e.hooks.GetSlotState=function() error('temporary read failure') end
 e.enable(true);e.tick(10)
 assert(e.count('GetSlotState')>=2 and e.count('GetSlotState')<=11,'read errors were not throttled')
 assert(e.count('StartLocksmith')==0 and e.count('OpenSafe')==0)
 e.hooks.GetSlotState=nil;e.server.unlockedCount=1;addItems(e,1);e.tick(3)
 assert(e.count('StartLocksmith')==1,'transient read error permanently stopped the worker')
end)
test('open errors cannot claim and claim errors retry without reopening',function()
 local e=fixture();e.server.unlockedCount=1;e.server.slots[1]=safe('open-error',900,1)
 e.hooks.OpenSafe=function() error('open unavailable') end;e.enable(true);e.tick(3)
 assert(e.count('OpenSafe')>=1 and e.count('ClaimItem')==0)
 e.hooks.OpenSafe=nil;e.tick(3)
 assert(e.count('ClaimItem')==1 and not next(e.server.slots))
 local c=fixture();c.server.unlockedCount=1;c.server.slots[1]=safe('claim-error',900,1)
 c.hooks.ClaimItem=function() error('claim unavailable') end;c.enable(true);c.tick(3)
 assert(c.count('OpenSafe')==1 and c.count('ClaimItem')>=2)
 c.hooks.ClaimItem=nil;c.tick(3)
 assert(c.count('OpenSafe')==1 and not next(c.server.slots))
end)
test('late locksmith folder recovers without retoggling',function()
 local e=fixture();e.folder(false);e.server.unlockedCount=1;addItems(e,1)
 e.enable(true);e.tick(2);assert(#e.calls==0)
 e.folder(true);e.tick(3);assert(e.count('StartLocksmith')==1)
end)
print('PASS '..count..' automatic-safe controller scenarios')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'auto-safes.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
