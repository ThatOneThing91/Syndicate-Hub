"""Run actual background controllers against yielding remotes and simulated time.
python tests/test_background_gates.py /path/to/luau [--decoded /path/to/source.lua]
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
    wrapper = (Path(__file__).resolve().parents[1] / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i, b in enumerate(raw)).decode()

def block(a,b):
    start=source.index(a)
    return source[start:source.index(b,start)]

common = r'''
local tests=0
local function test(name,fn) fn();tests+=1;print('PASS '..name) end
local function signal()
 local listeners={}
 return {Connect=function(_,fn) table.insert(listeners,fn);return {Disconnect=function() end} end,
  Fire=function(_,...) for _,fn in ipairs(listeners) do fn(...) end end}
end
local function scheduler()
 local now,jobs=0,{}
 local task={}
 function task.spawn(fn,...)
  local args=table.pack(...)
  local job={co=coroutine.create(function() fn(table.unpack(args,1,args.n)) end),wake=now}
  table.insert(jobs,job);return job
 end
 function task.wait(seconds) return coroutine.yield(seconds or .01) end
 local function pump(dt)
  now+=dt or .01
  local batch=jobs;jobs={}
  for _,job in ipairs(batch) do
   if job.wake<=now then
    local ok,delay=coroutine.resume(job.co);assert(ok,delay)
    if coroutine.status(job.co)~='dead' then job.wake=now+(delay or .01);table.insert(jobs,job) end
   else table.insert(jobs,job) end
  end
 end
 local function runFor(seconds,step)
  local untilAt=now+seconds
  while now<untilAt do pump(math.min(step or .05,untilAt-now)) end
 end
 return task,{clock=function() return now end},runFor,pump
end
'''

pawn = r'''
local function makePawn()
 local task,os,runFor,pump=scheduler()
 local changed,rateChanged=signal(),signal()
 local calls,hold,fail=0,false,false
 local answer={rate=1,secondsUntilNext=600}
 local remote={IsA=function() return true end,InvokeServer=function()
  calls+=1
  local response=answer
  while hold do task.wait(.01) end
  if fail then error('offline') end
  return response
 end}
 local pawn={FindFirstChild=function(_,name)
  if name=='GetPawnState' then return remote end
  if name=='RateChanged' then return {IsA=function() return true end,OnClientEvent=rateChanged} end
 end}
 local inventory={FindFirstChild=function(_,name)
  if name=='InventoryStateChanged' then return {IsA=function() return true end,OnClientEvent=changed} end
 end}
 local events={FindFirstChild=function(_,name) return name=='Pawn' and pawn or name=='Inventory' and inventory end}
 local ReplicatedStorage={FindFirstChild=function() return events end}
 local attrs={}
 local LocalPlayer={GetAttributeChangedSignal=function(_,name) attrs[name]=signal();return attrs[name] end}
 local ThisHubInstance={}
 local HubDestroyed=false
 local function TrackConnection(c) return c end
''' + block('-- Shared background observations.', '-- End shared background observations.') + r'''
 return {read=ThisHubInstance.ReadPawnState,runFor=runFor,spawn=task.spawn,pump=pump,
  calls=function() return calls end,change=function(data) rateChanged:Fire(data) end,
  hold=function(v) hold=v end,fail=function(v) fail=v end,
  answer=function(v) answer=v end,destroy=function() HubDestroyed=true end,
  inventory=function() changed:Fire() end,attr=function(n) attrs[n]:Fire() end,
  revision=function() return ThisHubInstance.InventoryRevision end}
end
test('zero pawn bonus is valid and three consumers share one read',function()
 local e=makePawn()
 for i=1,30 do
  for j=1,3 do local s=e.read();assert(s and s.rate==1);s.rate=99 end
  e.runFor(1)
 end
 assert(e.calls()==1);assert(e.read().secondsUntilNext==570)
 e.inventory();e.attr('InventoryCount');assert(e.revision()==2)
end)
test('pawn change pushes new value, missed events recover at deadline',function()
 local e=makePawn();e.read();e.change({rate=1.25,secondsUntilNext=4})
 assert(e.read().rate==1.25 and e.calls()==1)
 e.answer({rate=.8,secondsUntilNext=300});e.runFor(4.2)
 assert(e.read().rate==.8 and e.calls()==2)
end)
test('yielding pawn read is single-flight and cannot overwrite newer event',function()
 local e=makePawn();e.hold(true);local answer
 e.spawn(function() answer=e.read() end);e.pump()
 assert(e.read()==nil and e.calls()==1)
 e.change({rate=1.5,secondsUntilNext=300});e.hold(false);e.runFor(.1)
 assert(answer.rate==1.5 and e.read().rate==1.5 and e.calls()==1)
end)
test('failed pawn read backs off and destruction stops requests',function()
 local e=makePawn();e.fail(true)
 for i=1,40 do assert(e.read()==nil);e.runFor(.1) end
 assert(e.calls()==1);e.fail(false);e.runFor(1.1);assert(e.read())
 e.destroy();assert(e.read()==nil and e.calls()==2)
end)
'''

rewards = r'''
local function makeRewards()
 local task,os,runFor,pump=scheduler()
 local calls={daily=0,museum=0};local inflight={daily=0,museum=0}
 local hold={};local reply={daily=false,museum=false};local detail={}
 local notify=signal();local callbacks={};local messages={}
 local function remote(kind)
  return {IsA=function() return true end,InvokeServer=function(_,...)
   if kind=='museum' then assert(select(1,...)==1) else assert(select('#',...)==0) end
   calls[kind]+=1;inflight[kind]+=1;assert(inflight[kind]==1)
   while hold[kind] do task.wait(.01) end
   inflight[kind]-=1;return reply[kind],detail[kind]
  end}
 end
 local daily,museum=remote('daily'),remote('museum')
 local events={FindFirstChild=function(_,name)
  if name=='DailyReward' then return {FindFirstChild=function() return daily end} end
  if name=='Museum' then return {FindFirstChild=function() return museum end} end
  if name=='UI' then return {FindFirstChild=function() return {IsA=function() return true end,OnClientEvent=notify} end} end
 end}
 local ReplicatedStorage={FindFirstChild=function() return events end}
 local State={AutoDailyRewards=false,AutoMuseumGift=false}
 local RunIds={MuseumGift=0};local ShopPage={};local HubDestroyed=false
 local function TrackConnection(c) return c end
 local function Notify(_,message) table.insert(messages,message) end
 local function CreateToggle(_,_,key,callback) callbacks[key]=callback;return {} end
''' + block('-- Reward claims use one worker', '-- End reward claim gates.') + r'''
 return {calls=calls,runFor=runFor,pump=pump,messages=messages,
  enable=function(kind,v) callbacks[kind=='daily' and 'AutoDailyRewards' or 'AutoMuseumGift'](v) end,
  reply=function(kind,v,d) reply[kind]=v;detail[kind]=d end,
  hold=function(kind,v) hold[kind]=v end,notice=function(v) notify:Fire(v) end,
  destroy=function() HubDestroyed=true end}
end
test('daily idle requests back off instead of repeating every five seconds',function()
 local e=makeRewards();e.enable('daily',true);e.runFor(59,1);assert(e.calls.daily==1)
 e.runFor(602,1);assert(e.calls.daily<=4 and e.calls.daily>=3)
end)
test('reward toggles cannot duplicate a yielding worker or clear cooldown',function()
 local e=makeRewards();e.hold('daily',true);e.enable('daily',true);e.pump()
 for i=1,10 do e.enable('daily',false);e.enable('daily',true) end
 e.runFor(10);assert(e.calls.daily==1)
 e.hold('daily',false);e.runFor(1);e.enable('daily',false);e.runFor(2);e.enable('daily',true)
 e.runFor(30);assert(e.calls.daily==1)
end)
test('server reward retry duration is honored and success can claim later rewards',function()
 local e=makeRewards();e.reply('daily',{ok=false,RetryAfter=10});e.enable('daily',true)
 e.runFor(9);assert(e.calls.daily==1);e.runFor(2);assert(e.calls.daily==2)
 e.reply('daily',true);e.runFor(11);assert(e.calls.daily==3)
 e.runFor(57);assert(e.calls.daily==3);e.runFor(3);assert(e.calls.daily==4)
end)
test('museum daily-cap notice backs off, unrelated notices do not',function()
 local e=makeRewards();e.enable('museum',true);e.pump()
 e.notice('You can only claim 6 rewards per day from the Museum. Come back tomorrow!')
 e.runFor(3590,1);assert(e.calls.museum==1)
 e.runFor(15,1);assert(e.calls.museum==2)
 local f=makeRewards();f.enable('museum',true);f.pump();f.notice('Daily quest: come back tomorrow!')
 f.runFor(305,1);assert(f.calls.museum==2)
end)
test('museum success waits an hour and stopping during reply sends no toast',function()
 local e=makeRewards();e.reply('museum',true,{Amount=10,Type='Coins'});e.enable('museum',true)
 e.pump();assert(#e.messages==1);e.runFor(3590,1);assert(e.calls.museum==1)
 e.runFor(15,1);assert(e.calls.museum==2)
 local f=makeRewards();f.reply('museum',true);f.hold('museum',true);f.enable('museum',true);f.pump()
 f.enable('museum',false);f.hold('museum',false);f.runFor(2);assert(#f.messages==0)
 f.destroy();f.enable('museum',true);f.runFor(3601,1);assert(f.calls.museum==1)
end)
'''

unload = r'''
local function makeUnload()
 local task,os,runFor,pump=scheduler()
 local HubDestroyed=false;local State={InstantUnload=true};local RunIds={Unload=1};local ThisHubInstance={}
 local calls,transfers=0,0;local hold=false;local items={}
 local playerAttrs={EquippedVehicle='truck',InventoryCount=0,InventoryCap=10}
 local vehicleAttrs={VehicleGUID='truck',CargoWeight=0}
 local vehicle={Parent=true,GetAttribute=function(_,n) return vehicleAttrs[n] end}
 local seat={IsA=function(_,n) return n=='VehicleSeat' end,IsDescendantOf=function(_,v) return v==vehicle end}
 local humanoid={SeatPart=seat}
 local LocalPlayer={Character={FindFirstChildOfClass=function() return humanoid end},GetAttribute=function(_,n) return playerAttrs[n] end}
 local function GetMyVehicle() return vehicle end
 local read={InvokeServer=function(_,id)
  assert(id=='truck');calls+=1
  while hold do task.wait(.01) end
  return items
 end}
 local transfer={FireServer=function(_,ids) transfers+=1;assert(#ids>0) end}
 local remotes={FindFirstChild=function(_,n) return n=='GetVehicleItems' and read or n=='TransferVehicleItemsToInventory' and transfer end}
 local events={FindFirstChild=function() return remotes end}
 local ReplicatedStorage={FindFirstChild=function() return events end}
''' + block('-- Unloading keeps one request', '-- End guarded instant unload.') + r'''
 return {poll=function() InstantUnloadVehicle(vehicle,RunIds.Unload) end,
  spawn=task.spawn,runFor=runFor,pump=pump,calls=function() return calls end,transfers=function() return transfers end,
  weight=function(v) vehicleAttrs.CargoWeight=v end,items=function(v) items=v end,
  capacity=function(n) playerAttrs.InventoryCount=n end,
  seated=function(v) humanoid.SeatPart=v and seat or nil end,hold=function(v) hold=v end,
  toggle=function(v) State.InstantUnload=v;RunIds.Unload+=1 end,
  destroy=function() HubDestroyed=true end}
end
test('empty truck reads sleep and new cargo wakes them',function()
 local e=makeUnload()
 for i=1,14 do e.poll();e.runFor(1) end
 assert(e.calls()==1 and e.transfers()==0)
 e.weight(1);e.items({guid={}});e.poll();assert(e.calls()==2 and e.transfers()==1)
 e.poll();assert(e.calls()==2)
end)
test('unseated/full inventory causes no unload traffic; freed capacity wakes',function()
 local e=makeUnload();e.seated(false);e.poll();assert(e.calls()==0)
 e.seated(true);e.capacity(10);e.poll();assert(e.calls()==0)
 e.capacity(9);e.poll();assert(e.calls()==1)
end)
test('unload requests remain single-flight across toggles and reject stale replies',function()
 local e=makeUnload();e.items({guid={}});e.hold(true);e.spawn(e.poll);e.pump()
 e.toggle(false);e.toggle(true);e.poll();assert(e.calls()==1)
 e.hold(false);e.runFor(.1);assert(e.transfers()==0)
end)
test('leaving seat or filling inventory during read prevents transfer',function()
 for _,change in ipairs({'seat','capacity','destroy'}) do
  local e=makeUnload();e.items({guid={}});e.hold(true);e.spawn(e.poll);e.pump()
  if change=='seat' then e.seated(false) elseif change=='capacity' then e.capacity(10) else e.destroy() end
  e.hold(false);e.runFor(.1);assert(e.transfers()==0)
 end
end)
'''

preview = r'''
test('preview sleeps while minimized, coalesces changes, and recovers missed events',function()
 local Backend={InventoryRevision=0};local target={Visible=true};local root={Visible=true};local gui={Enabled=true}
''' + block(' local reading=false\n local inventoryReadAt', ' local function readInventorySnapshot(') + r'''
 assert(previewReadDue(0));inventoryReadAt=0;inventoryReadRevision=0
 assert(not previewReadDue(5));Backend.InventoryRevision+=1
 assert(not previewReadDue(1));assert(previewReadDue(2))
 root.Visible=false;assert(not previewReadDue(100));root.Visible=true
 target.Visible=false;assert(not previewReadDue(100));target.Visible=true
 gui.Enabled=false;assert(not previewReadDue(100));gui.Enabled=true
 reading=true;assert(not previewReadDue(100));reading=false
 inventoryReadRevision=1;assert(not previewReadDue(14));assert(previewReadDue(15))
end)
'''
# Exercise legacy preview's actual pre-read guard, without constructing its UI.
preview += r'''
test('headless legacy preview never reads inventory',function()
 local HubDestroyed=false;local Gui={Enabled=false};local Main={Visible=true};local TestsPage={Visible=true}
 local LocalPlayer={GetAttribute=function(_,n) return n=='InventoryCount' and 2 or 10 end}
 local InventoryLabel=nil
 local function preview()
''' + block('    local function RefreshLiveInfo()', '        local ok, guids, totalValue, totalSellable, preview = pcall(GetEligibleItems)')[len('    local function RefreshLiveInfo()'):] + r'''
 return 'read'
 end
 assert(preview()==20);Gui.Enabled=true;TestsPage.Visible=false;assert(preview()==20)
 TestsPage.Visible=true;Main.Visible=false;assert(preview()==20);Main.Visible=true;assert(preview()=='read')
end)
'''
fresh_reads = r"""
test('preview and sale requests serialize but each gets a fresh snapshot',function()
 local task,os,runFor,pump=scheduler()
 local gui={Parent=true};local reading=false
 local inventoryReadAt,inventoryReadRevision=-math.huge,-1
 local revision=0
 local function inventoryRevision() return revision end
 local calls,inflight,peak=0,0,0
 local hold=true
 local function readInventorySnapshot()
  calls+=1;inflight+=1;peak=math.max(peak,inflight)
  while hold do task.wait(.01) end
  inflight-=1
  return true
 end
 local function warn() end
""" + block(' local function readFreshInventory(showNotice)', ' if inventoryButton then') + r"""
 local a,b
 task.spawn(function() a=readFreshInventory(false) end)
 task.spawn(function() b=readFreshInventory(false) end)
 runFor(.1);assert(calls==1 and peak==1)
 revision=1;hold=false;runFor(.2)
 assert(a and b and calls==2 and peak==1 and inventoryReadRevision==1)
end)
test('inventory read exception releases the lock for recovery',function()
 local task,os,runFor,pump=scheduler()
 local gui={Parent=true};local reading=false
 local inventoryReadAt,inventoryReadRevision=-math.huge,-1
 local function inventoryRevision() return 2 end
 local broken=true
 local function readInventorySnapshot() if broken then error('temporary read failure') end;return true end
 local function warn() end
""" + block(' local function readFreshInventory(showNotice)', ' if inventoryButton then') + r"""
 assert(not readFreshInventory(false) and not reading and inventoryReadRevision==-1)
 broken=false;assert(readFreshInventory(false) and inventoryReadRevision==2)
end)
"""
harness=common+pawn+rewards+unload+preview+fresh_reads+"\nprint('PASS background scenarios: '..tests)\n"
with tempfile.TemporaryDirectory() as folder:
    testfile=Path(folder)/'background.luau';testfile.write_text(harness)
    subprocess.run([sys.argv[1],str(testfile)],check=True)
