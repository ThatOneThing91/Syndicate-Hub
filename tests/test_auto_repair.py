"""Exercise the actual auto-repair worker with a deterministic yielding server.

python tests/test_auto_repair.py /path/to/luau [protected-build]
python tests/test_auto_repair.py /path/to/luau --decoded /path/to/source.lua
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
begin = source.index('-- Auto repair worker.')
end = source.index('-- Auto safe opening controller.', begin)
automation = source[begin:end]

harness = r'''
local function copy(value)
 if type(value)~='table' then return value end
 local result={};for key,child in pairs(value) do result[key]=copy(child) end;return result
end
local function broken(rod)
 return {Condition='Broken',Mutators={{name='Broken'}},rod=rod==true}
end
local function make()
 local now,jobs=0,{}
 local task={}
 local function schedule(fn,at) table.insert(jobs,{thread=coroutine.create(fn),at=at}) end
 function task.spawn(fn) schedule(fn,now) end
 function task.wait(seconds) return coroutine.yield(seconds or .016) end
 local function pump(dt)
  now+=dt or .01
  local batch=jobs;jobs={}
  for _,job in ipairs(batch) do
   if job.at<=now then
    local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
    if coroutine.status(job.thread)~='dead' then job.at=now+(tonumber(delay) or .016);table.insert(jobs,job) end
   else table.insert(jobs,job) end
  end
 end
 local function runFor(seconds)
  local finish=now+seconds
  while now<finish do pump(math.min(.01,finish-now)) end
 end
 local function untilDone(predicate,timeout)
  local finish=now+(timeout or 3)
  while not predicate() and now<finish do pump(.01) end
  assert(predicate(),'timed out at '..now)
 end
 local os={clock=function() return now end}
 local calls={read={},repair={},inflight=0,peak=0}
 local inventory={}
 local shape='Inventory'
 local readHold,repairHold,filterHold=false,false,false
 local available=true
 local readError=false
 local repairReply=true
 local repairThrow=false
 local applyRepair=true
 local reject={}
 local warnings={}
 local function warn(value) table.insert(warnings,value) end
 local function enter()
  calls.inflight+=1;calls.peak=math.max(calls.peak,calls.inflight)
  assert(calls.inflight==1,'overlapping inventory/repair workers')
 end
 local function leave() calls.inflight-=1 end
 local read={IsA=function(_,name) return name=='RemoteFunction' end}
 function read:InvokeServer()
  enter();table.insert(calls.read,{at=now})
  local snapshot=copy(inventory)
  while readHold do task.wait(.01) end
  leave()
  if readError then error('inventory unavailable') end
  if shape=='invalid' then return false end
  if shape:sub(1,7)=='denied-' then return {Inventory=snapshot,[shape:sub(8)]=false} end
  if shape=='direct' then return snapshot end
  return {[shape]=snapshot}
 end
 local repair={IsA=function(_,name) return name=='RemoteFunction' end}
 function repair:InvokeServer(guid)
  enter();table.insert(calls.repair,{guid=guid,at=now,reads=#calls.read})
  while repairHold do task.wait(.01) end
  leave()
  if repairThrow then error('temporary repair error') end
  if reject[guid] then return false end
  if applyRepair then
   for key,item in pairs(inventory) do
    local id=type(key)=='string' and key or item.Guid or item.GUID or item.UUID
    if id==guid then item.Condition='Mint';item.Mutators={};item.Broken=false end
   end
  end
  return repairReply
 end
 local items={FindFirstChild=function(_,name) return name=='GetPlayerInventory' and read or nil end}
 local wrench={FindFirstChild=function(_,name) return name=='RepairWithWrench' and repair or nil end}
 local events={FindFirstChild=function(_,name)
  if name=='Inventory' then return items elseif name=='WrenchShop' then return wrench end
 end}
 local ReplicatedStorage={FindFirstChild=function(_,name) return available and name=='Events' and events or nil end}
 local HubDestroyed=false
 local State={AutoRepair=false}
 local RunIds={Repair=0}
 local ThisHubInstance={InventoryRevision=0,IsFishingRodForRepair=function(item)
  while filterHold do task.wait(.01) end
  return item.rod==true
 end}
 local ShopPage={}
 local callback
 local function CreateToggle(_,label,key,fn)
  assert(label=='Auto Repair' and key=='AutoRepair');callback=fn
 end
'''+automation+r'''
 return {
  calls=calls,warnings=warnings,pump=pump,runFor=runFor,untilDone=untilDone,
  enable=function(value) State.AutoRepair=value;callback(value) end,
  destroy=function() HubDestroyed=true;State.AutoRepair=false;RunIds.Repair+=1 end,
  setInventory=function(value) inventory=copy(value);ThisHubInstance.InventoryRevision+=1 end,
  setShape=function(value) shape=value end,
  setReadHold=function(value) readHold=value end,
  setRepairHold=function(value) repairHold=value end,
  setFilterHold=function(value) filterHold=value end,
  setAvailable=function(value) available=value end,
  setReadError=function(value) readError=value end,
  setReply=function(value) repairReply=value end,
  setThrow=function(value) repairThrow=value end,
  setApply=function(value) applyRepair=value end,
  setRejected=function(guid,value) reject[guid]=value end,
  now=function() return now end,
 }
end
local tests=0
local function test(name,fn) fn();tests+=1;print('PASS '..name) end

test('batch repairs every eligible item from one read and protects fishing rods',function()
 local e=make();e.setInventory({a=broken(),b=broken(),rod=broken(true),clean={Condition='Mint'}});e.enable(true)
 e.untilDone(function() return #e.calls.repair==2 end)
 assert(e.calls.repair[1].guid=='a' and e.calls.repair[2].guid=='b')
 assert(e.calls.repair[1].reads==1 and e.calls.repair[2].reads==1,'full inventory fetched once per item')
 e.runFor(2.5);assert(#e.calls.repair==2 and #e.calls.read>=2 and e.calls.peak==1)
end)
test('rejected first GUID cannot starve later eligible items and retries are bounded',function()
 local e=make();e.setInventory({a=broken(),b=broken()});e.setRejected('a',true);e.enable(true)
 e.untilDone(function() return #e.calls.repair==2 end)
 assert(e.calls.repair[1].guid=='a' and e.calls.repair[2].guid=='b')
 e.untilDone(function() return #e.calls.repair==3 end,4)
 assert(e.calls.repair[3].guid=='a' and e.calls.repair[3].at-e.calls.repair[1].at>=2)
 e.setRejected('a',false);e.untilDone(function() return #e.calls.repair==4 end,4)
 e.runFor(3);assert(#e.calls.repair==4)
end)
test('ambiguous or optimistic replies cannot replace inventory confirmation',function()
 for _,reply in ipairs({true,{ok=true},{success=true}}) do
  local e=make();e.setInventory({a=broken()});e.setApply(false);e.setReply(reply);e.enable(true)
  e.untilDone(function() return #e.calls.repair==2 end,4)
  assert(e.calls.repair[2].at-e.calls.repair[1].at>=2)
  assert(e.calls.repair[2].reads>e.calls.repair[1].reads,'retry lacked fresh inventory')
 end
end)
test('transport error backs off but does not permanently blacklist the item',function()
 local e=make();e.setInventory({a=broken()});e.setThrow(true);e.enable(true)
 e.untilDone(function() return #e.calls.repair==1 end);e.runFor(1);assert(#e.calls.repair==1)
 e.setThrow(false);e.untilDone(function() return #e.calls.repair==2 end,3)
 e.runFor(3);assert(#e.calls.repair==2 and #e.warnings==1)
end)
test('inventory failures retain bounded retries without request spin',function()
 local e=make();e.setReadError(true);e.enable(true);e.runFor(3.2)
 assert(#e.calls.read>=3 and #e.calls.read<=4 and #e.calls.repair==0 and #e.warnings==1)
 e.setReadError(false);e.setInventory({a=broken()});e.untilDone(function() return #e.calls.repair==1 end,1.2)
end)
test('late remotes retry without blocking startup or spawning extra workers',function()
 local e=make();e.setAvailable(false);e.enable(true);e.runFor(2.2);assert(#e.calls.read==0)
 e.setInventory({a=broken()});e.setAvailable(true);e.untilDone(function() return #e.calls.repair==1 end,1.2)
 assert(e.calls.peak==1)
end)
test('off or destroy during inventory request prevents all stale repair actions',function()
 for _,destroy in ipairs({false,true}) do
  local e=make();e.setInventory({a=broken()});e.setReadHold(true);e.enable(true)
  e.untilDone(function() return #e.calls.read==1 end)
  if destroy then e.destroy() else e.enable(false) end
  e.setReadHold(false);e.runFor(2);assert(#e.calls.repair==0 and #e.calls.read==1)
 end
end)
test('off and on preserve physical lock and discard the old inventory snapshot',function()
 local e=make();e.setInventory({old=broken()});e.setReadHold(true);e.enable(true)
 e.untilDone(function() return #e.calls.read==1 end)
 e.enable(false);e.setInventory({new=broken()});e.enable(true);e.runFor(.3)
 assert(#e.calls.read==1 and e.calls.inflight==1)
 e.setReadHold(false);e.untilDone(function() return #e.calls.repair==1 end)
 assert(e.calls.repair[1].guid=='new' and e.calls.peak==1)
end)
test('off during repair cannot continue to the next queued item',function()
 local e=make();e.setInventory({a=broken(),b=broken()});e.setRepairHold(true);e.enable(true)
 e.untilDone(function() return #e.calls.repair==1 end);e.enable(false)
 e.setRepairHold(false);e.runFor(2);assert(#e.calls.repair==1 and e.calls.peak==1)
end)
test('off and on during repair cannot overlap workers',function()
 local e=make();e.setInventory({a=broken(),b=broken()});e.setRepairHold(true);e.enable(true)
 e.untilDone(function() return #e.calls.repair==1 end);e.enable(false);e.enable(true);e.runFor(.2)
 assert(#e.calls.repair==1 and e.calls.inflight==1)
 e.setRepairHold(false);e.untilDone(function() return #e.calls.repair==2 end)
 assert(e.calls.repair[2].guid=='b' and e.calls.peak==1)
end)
test('a yielding rod classifier is rechecked before repair',function()
 local e=make();e.setInventory({a=broken()});e.setFilterHold(true);e.enable(true)
 e.untilDone(function() return #e.calls.read==1 end);e.runFor(.1);e.enable(false)
 e.setFilterHold(false);e.runFor(1);assert(#e.calls.repair==0)
end)
test('map keys stay exact and array rows require explicit GUID fields',function()
 local e=make();local map=broken();map.Guid='wrong-alias'
 local array=broken();array.GUID='array-guid'
 e.setInventory({['map-guid']=map,[1]=array,[2]=broken()});e.enable(true)
 e.untilDone(function() return #e.calls.repair==2 end)
 assert(e.calls.repair[1].guid=='array-guid' and e.calls.repair[2].guid=='map-guid')
end)
test('direct and Items inventory wrappers retain the existing API shape',function()
 for _,shape in ipairs({'direct','Items'}) do
  local e=make();e.setShape(shape);e.setInventory({a=broken()});e.enable(true)
  e.untilDone(function() return #e.calls.repair==1 end);assert(e.calls.repair[1].guid=='a')
 end
end)
test('fresh healthy snapshot clears old retry bookkeeping before the item breaks again',function()
 local e=make();e.setInventory({a=broken()});e.enable(true)
 e.untilDone(function() return #e.calls.repair==1 end)
 e.untilDone(function() return #e.calls.read>=2 end)
 e.setInventory({a=broken()});e.untilDone(function() return #e.calls.repair==2 end,1.3)
 assert(e.calls.repair[2].at-e.calls.repair[1].at<2,'confirmed healthy item retained stale retry')
end)
test('explicit inventory failure wrappers are never treated as fresh inventory',function()
 for _,field in ipairs({'ok','success','Success'}) do
  local e=make();e.setInventory({a=broken()});e.setShape('denied-'..field);e.enable(true);e.runFor(1.2)
  assert(#e.calls.repair==0 and #e.calls.read<=2)
  e.setShape('Inventory');e.untilDone(function() return #e.calls.repair==1 end,1.2)
 end
end)
test('malformed inventory does not trigger repairs or a busy loop',function()
 local e=make();e.setInventory({a=broken()});e.setShape('invalid');e.enable(true);e.runFor(2.2)
 assert(#e.calls.repair==0 and #e.calls.read<=3)
 e.setShape('Inventory');e.untilDone(function() return #e.calls.repair==1 end,1.2)
end)
test('unchanged empty repair inventory waits ten seconds and additions wake immediately',function()
 local e=make();e.enable(true);e.runFor(9);assert(#e.calls.read==1)
 e.setInventory({a=broken()});e.untilDone(function() return #e.calls.repair==1 end,.5)
 e.runFor(1);local reads=#e.calls.read;e.runFor(8);assert(#e.calls.read==reads)
end)
print('Passed '..tests..' auto repair tests')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'auto_repair.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
