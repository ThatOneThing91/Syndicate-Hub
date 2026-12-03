"""Run automation regressions: python tests/test_automation.py /path/to/luau."""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

wrapper=(Path(__file__).resolve().parents[1]/'StorageHunters').read_text()
raw=base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"',wrapper,re.M)))
key=b'SYNDICATE40'
s=bytes((b-key[i%len(key)]-(i+1)%251)%256 for i,b in enumerate(raw)).decode()
def block(a,b): return s[s.index(a):s.index(b,s.index(a))]
scripts={}
scripts['bait']=r'''
local now=0
local os={clock=function() return now end}
local jobs={}
local task={spawn=function(fn) table.insert(jobs,coroutine.create(fn)) end,wait=function() coroutine.yield() end}
local function tick(n)
 for i=1,n do
  now+=.05
  local ready=jobs;jobs={}
  for _,co in ipairs(ready) do
   local ok,err=coroutine.resume(co);assert(ok,err)
   if coroutine.status(co)~='dead' then table.insert(jobs,co) end
  end
 end
end
local HubDestroyed=false
local gui={Parent=true}
local shop={}
local rowSpecs={}
local UDim2={new=function() return {} end}
local function row() local r={};rowSpecs[r]={description={}};return r end
local selectBait,enableBait
local function dropdown(_,_,_,_,fn) selectBait=fn end
local function toggle(_,_,_,_,fn) enableBait=fn end
local function connect() end
local function warn() end
local baitItems={{name='Worm',max=5},{name='Minnow',max=8},{name='Shrimp',max=3},{name='Squid',max=3}}
local stock={Worm=5,Minnow=8,Shrimp=0,Squid=0}
local update
local calls=0
local inFlight=0
local failOnce=false
local restockDuringBuy=false
local buy={IsA=function() return true end}
function buy:InvokeServer(name,quantity)
 assert(quantity==1);inFlight+=1;assert(inFlight==1);task.wait();inFlight-=1
 if failOnce then failOnce=false;return {ok=false,reason='busy'} end
 assert(stock[name]>0);stock[name]-=1;calls+=1
 if restockDuringBuy then stock.Minnow=8;restockDuringBuy=false end
 update();return {ok=true}
end
local function getBaitRemote(name) if name=='Buy' then return buy end end
'''+block('local baitSelected={}','\nend)\nif not baitInitOK')+r'''
update=function()
 local shop={}
 for _,b in ipairs(baitItems) do shop[b.name]={Left=stock[b.name],Max=b.max,Price=50} end
 onBaitChanged({Shop=shop,RestockSeconds=60})
end
update();selectBait({'Worm','Minnow'});enableBait(true);tick(50)
assert(calls==13 and stock.Worm==0 and stock.Minnow==0)
assert(baitShopState.Worm.left==0 and baitShopState.Minnow.left==0)
stock.Worm=5;restockDuringBuy=true;update();tick(50);assert(calls==26)
stock.Worm=5;failOnce=true;update();tick(100);assert(calls==31)
enableBait(false);stock.Worm=5;update();tick(25);assert(calls==31)
enableBait(true);tick(25);assert(calls==36)
stock.Shrimp=3;update();tick(25);assert(calls==36)
selectBait({'Shrimp'});tick(25);assert(calls==39)
print('PASS bait: full stock, in-flight restock, transient failures, selection and cancellation')
'''
scripts['capsule']=block(' local function capsuleState(', ' local function updateCapsuleStatus(')+r'''
assert(capsuleState(nil,100)=='unknown')
assert(capsuleState({},100)=='empty')
assert(capsuleState({Locked=true},100)=='locked')
assert(capsuleState({ItemData={},Ready=true},100)=='ready')
assert(capsuleState({ItemData={},Ready=false,EndsAt=200},100)=='running')
assert(capsuleState({ItemData={},EndsAt=99},100)=='unknown')
local _,text=capsuleState({ItemData={},EndsAt=165},100)
assert(text=='Processing · 1:05 remaining')
local capsuleActionBusy=false
local gui={Parent=true}
local HubDestroyed=false
local workspace={GetServerTimeNow=function() return 100 end}
local capsuleSlot={ItemData={},Ready=false,EndsAt=200}
local refreshSuccess=true
local function refreshCapsuleStatus() return refreshSuccess end
local function refreshCapsuleItems() return true end
local function invalidateCapsule() end
local capsuleItemsByOption={}
local capsuleEligibleGuids={}
local invoked=0
local response={ok=false,reason='Not ready'}
local remote={IsA=function() return true end,InvokeServer=function() invoked+=1;return response end}
local function capsuleFolder() return {FindFirstChild=function() return remote end} end
local notifications={}
local function notify(text) table.insert(notifications,text) end
local function warn() end
'''+block(' local function capsuleAction('," action(testing,'Collect Capsule Slot 1'")+r'''
capsuleAction('CollectItem');assert(invoked==0)
capsuleSlot={Empty=true};capsuleAction('CollectItem');assert(invoked==0)
capsuleSlot={Ready=true};capsuleAction('CollectItem');assert(invoked==1)
assert(not notifications[#notifications]:find('collected',1,true))
response={ok=true};capsuleAction('CollectItem');assert(invoked==2)
assert(notifications[#notifications]=='Capsule item collected.')
refreshSuccess=false;capsuleAction('CollectItem');assert(invoked==2 and not capsuleActionBusy)
print('PASS capsule: status, countdown, readiness, collect guards and failed result')
'''
scripts['rollers']=r'''
local now=10
local os={clock=function() return now end}
local waits={}
local task={wait=function(t) table.insert(waits,t);now+=t end}
local gui={Parent=true}
local HubDestroyed=false
local autoRollMode='one'
local rollToken=1
local rollBusy=false
local stopped
local calls=0
local inventoryCalls=0
local cancelOnFetch=false
local results={{ok=true},{ok=false,reason='busy'},{ok=true,RetryAfter=.6},{ok=false,InventoryFull=true}}
local remote={IsA=function(_,kind) return kind=='RemoteFunction' end}
function remote:InvokeServer(amount) assert(amount==1);calls+=1;return results[calls] end
local function fetchInventory() inventoryCalls+=1;if cancelOnFetch then autoRollMode=nil end;return {} end
local function inventoryIsFull() return false end
local function getMarketRollRemote() return remote end
local function setRollStatus() end
local function stopRoll(message) stopped=message;autoRollMode=nil end
'''+block(' local function rollWorker(', ' setRollMode=function')+r'''
rollWorker('one',1)
assert(calls==4 and inventoryCalls==1 and stopped)
assert(waits[1]==.15 and waits[2]==.35 and waits[3]==.6)
autoRollMode='one';cancelOnFetch=true;calls=0
rollWorker('one',1);assert(calls==0)
local prizeMode='single'
local prizeToken=1
local prizeQuantity={single=1}
local prizeCost={single=25}
local prizeBusy=false
local function notify() end
local function restorePrizeHome() end
local function teleportToPrizeStand() return true end
local function stopPrizeForFull() stopped=true;prizeMode=nil end
local folder={FindFirstChild=function() return remote end}
local events={FindFirstChild=function() return folder end}
local game={GetService=function() return {FindFirstChild=function() return events end} end}
'''+block('local function prizeWorker(', 'local function setPrizeMode(')+r'''
calls=0;waits={};stopped=false
prizeWorker('single',1)
assert(calls==4 and stopped and not prizeBusy)
assert(waits[1]==.15 and waits[2]==.35 and waits[3]==.6)
print('PASS rollers: fast success, busy retry, cooldown, inventory-full stopping and cancellation')
'''
pre=r'''
local now=10
local os={clock=function() return now end}
local mineEnabled=true
local mineToken=1
local gui={Parent=true}
local sent={}
local task={wait=function(t) now+=t or .016;if now>60 then error('mining stalled') end end}
local workspace={GetServerTimeNow=function() return now end}
local seasonConfig={Reach=24,DigPingSeconds=.2,Crack={MinHitGapSeconds=.18,IdleTimeoutSeconds=20},Color={}}
function seasonConfig.ParseKey(s) local x,y,z=s:match('^(%-?%d+),(%-?%d+),(%-?%d+)$');return tonumber(x),tonumber(y),tonumber(z) end
function seasonConfig.LayerFor(depth) return {Name='Dirt',BreakSeconds=1.5} end
function seasonConfig.JewelMinNetWorth(index) return index*100 end
function seasonConfig.BreakSecondsFor() return 1.5 end
local grid={X=2,Z=2,Depth=2}
local children={}
local folder={}
function folder:GetChildren() return children end
function folder:FindFirstChild(key)
 for _,child in ipairs(children) do if child.Name==key then return child end end
end
local function model(key,kind)
 local m={Name=key,Parent=folder,kind=kind}
 m.PrimaryPart={Parent=m,IsA=function() return true end}
 function m:IsA(class) return class=='Model' end
 function m:GetAttribute(name) if name=='Kind' then return self.kind elseif name=='JewelIndex' then return self.jewelIndex end end
 return m
end
local function remove(m)
 m.Parent=nil
 for i,v in ipairs(children) do if v==m then table.remove(children,i);break end end
end
local player={FindFirstChild=function() return {FindFirstChild=function() return {Value=1000,GetAttribute=function() return 1000 end} end} end}
local function findBlocksFolder() return folder end
local function readMiningGrid() return grid end
local tool={Name='Pickaxe',GetAttribute=function() return 150 end}
local function equippedPickaxe() return tool end
local function cavernReady() return true end
local function openCavern() return true end
local statuses={}
local function setMineStatus(s) table.insert(statuses,s) end
local function mineAlive(token) return mineEnabled and token==mineToken and gui.Parent~=nil end
local crackBar={}
local opened=false
local crackParams
function crackBar.IsOpen() return opened end
function crackBar.Close() opened=false end
function crackBar.Open(params) opened=true;crackParams=params end
function crackBar.SetHits(hits) assert(hits==1) end
local feedback
local feedbackSignal={}
local function connect(signal,fn) assert(signal==feedbackSignal);feedback=fn end
local remotes={Feedback={OnClientEvent=feedbackSignal}}
local function findMiningRemotes() return {FindFirstChild=function(_,name) return remotes[name] end},nil,remotes.Dig end
local function crackPerfect() crackParams.OnHit(true);return true end
local function approachMiningBlock() return true end
local function warn() end
'''
selection=block(' local function describeMiningBlock(', ' local function approachMiningBlock(')
cracking=block(' local mineCrack\n', ' local function crackPerfect(')
worker=block(' local function miningWorker(token)', "\n toggle(testing,'Auto Mine Crystal Cavern'")
test=pre+selection+cracking+worker+r'''
children={model('0,1,0','Dirt'),model('1,0,0','Dirt'),model('0,0,0','Dirt'),model('2,0,0','Dirt'),model('-1,0,0','Dirt'),model('0,0,1','Bedrock')}
local picked=nextMiningBlock(folder,grid)
assert(picked.key=='0,0,0','zero-based shallowest cell not selected')
mineRetryAt[children[3]]=now+1;mineRetryAt[children[2]]=now+1
local target,layer,waiting=nextMiningBlock(folder,grid)
assert(target==nil and layer==0 and waiting,'skipped blocked upper layer')
now+=2
children={model('0,1,0','Dirt'),model('1,0,0','Dirt'),model('0,0,0','Dirt')}
local pingCounts={}
local lastPing={}
local completed={}
local hits=0
local activeNode
local startCalls=0
remotes.StartCrack={InvokeServer=function(_,key)
 startCalls+=1
 if startCalls==1 then return {ok=false,reason='busy'} end
 activeNode=key;hits=0
 return {ok=true,Need=2,Zone=.25,Speed=1,Shrink=1,Drift=0,Glow=0}
end}
remotes.CancelCrack={FireServer=function() activeNode=nil end}
remotes.CrackMiss={FireServer=function() error('unexpected miss') end}
remotes.CrackHit={FireServer=function(_,key)
 assert(key==activeNode);hits+=1
 if hits==1 then feedback({Type='Crack',Key=key,Hits=hits})
 else
  for _,m in ipairs(children) do if m.Name==key and m.kind=='Crystal' then remove(m);break end end
  table.insert(completed,'gem:'..key)
  feedback({Type='Reward',Key=key})
  if #children==0 then mineEnabled=false end
 end
end}
remotes.Dig={FireServer=function(_,key)
 for _,m in ipairs(children) do
  if m.Name==key then
   assert(m.kind=='Dirt','sent Dig to a gem')
   if lastPing[key] then assert(now-lastPing[key]>=.199 and now-lastPing[key]<.3,'incorrect dig cadence') end
   lastPing[key]=now
   pingCounts[key]=(pingCounts[key] or 0)+1
   table.insert(sent,key)
   if pingCounts[key]==3 then
    remove(m);table.insert(completed,'dirt:'..key)
    if key=='0,0,0' then table.insert(children,model(key,'Crystal')) end
   end
   break
  end
 end
 if #children==0 then mineEnabled=false end
end}
miningWorker(1)
assert(table.concat(completed,'|')=='dirt:0,0,0|gem:0,0,0|dirt:1,0,0|dirt:0,1,0',
 'resumed layers before collecting the busy crystal: '..table.concat(completed,'|'))
assert(startCalls==2,'busy gem did not retry')
assert(#sent==9,'did not hold each dirt block until removed')
assert(not mineCrack and not opened)
-- Old or disabled crack callbacks must never submit another hit.
local prior=hits
mineToken=2;crackParams.OnHit(true);assert(hits==prior)
print('PASS mining: zero coordinates, same-layer retry, continuous dirt pings, gem start/hits/reward, next layer, stale callbacks')
'''
scripts['mining']=test

with tempfile.TemporaryDirectory() as directory:
    for name,content in scripts.items():
        path=Path(directory)/(name+'.luau')
        path.write_text(content)
        subprocess.run([sys.argv[1],str(path)],check=True)
