"""Exercise actual gem selection and acknowledged crack flow without a crack GUI.

python tests/test_mining_gems.py /path/to/luau [decoded-source.lua]
Uses the strict Roblox runtime fixture from test_mining_runtime.py.
"""
import ast
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv)>2:
    source=Path(sys.argv[2]).read_text()
else:
    wrapper=(Path(__file__).resolve().parents[1]/'StorageHunters').read_text()
    raw=base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"',wrapper,re.M)))
    key=b'SYNDICATE40'
    source=bytes((b-key[i%len(key)]-(i+1)%251)%256 for i,b in enumerate(raw)).decode()
tree=ast.parse(Path(__file__).with_name('test_mining_runtime.py').read_text())
fixture=next(ast.literal_eval(item.value) for item in tree.body if isinstance(item,ast.Assign) and any(isinstance(target,ast.Name) and target.id=='fixture' for target in item.targets))
start=source.index(" section(testing,'CRYSTAL CAVERN')")
end=source.index(" section(testing,'QUEST AUTOMATION')",start)
mining=source[start:end]

extensions=r'''
local visualOpen=false
local visualParams
local failVisual=false
local visualHits={}
local bar=rs.Modules.MiningSeasonCrackBar
function bar.IsOpen() return visualOpen end
function bar.Close() visualOpen=false end
function bar.Open(params) visualParams=params;if failVisual then error('UI unavailable') end;visualOpen=true end
function bar.SetHits(hits) table.insert(visualHits,hits) end
-- There is intentionally no PlayerGui / crack cursor hierarchy in this fixture.
-- The real crackPerfect function remains in the extracted controller.
local starts,hitCalls,cancels,serverHits=0,0,0,0
local trace={}
local startResponse
local dropFeedback=false
local holdReward=false
local activeKey
local activeNeed=2
local lastSentAt
local function emit(packet)
 local listener=assert(listeners[feedback.OnClientEvent],'missing feedback listener')
 listener(packet)
end
local start=node('StartCrack','RemoteFunction',remotes)
function start:InvokeServer(key)
 starts+=1;table.insert(trace,'start:'..key)
 if startResponse then return startResponse end
 activeKey=key;serverHits=0;lastSentAt=nil
 return {ok=true,Need=activeNeed,Zone=.12,Speed=1.5,Shrink=.9,Drift=.25,Glow=1}
end
local hit=node('CrackHit','RemoteEvent',remotes)
function hit:FireServer(key)
 assert(key==activeKey,'hit another session')
 if lastSentAt then assert(now-lastSentAt>=config.Crack.MinHitGapSeconds,'hit faster than server limit') end
 lastSentAt=now;hitCalls+=1;serverHits+=1;table.insert(trace,'hit:'..key)
 if dropFeedback then return end
 if serverHits>=activeNeed then
  emit({Type='Crack',Key=key,Hits=serverHits})
  if not holdReward then
   local model=blocks:FindFirstChild(key);if model then remove(model) end
   table.insert(trace,'reward:'..key);emit({Type='Reward',Key=key})
  end
 else emit({Type='Crack',Key=key,Hits=serverHits}) end
end
local miss=node('CrackMiss','RemoteEvent',remotes)
function miss:FireServer() error('owned automation should not send misses') end
local cancel=node('CancelCrack','RemoteEvent',remotes)
function cancel:FireServer() cancels+=1;activeKey=nil end
local originalDig=dig.FireServer
function dig:FireServer(key) table.insert(trace,'dig:'..key);originalDig(self,key) end
'''

checks=r'''
local function emptyBlocks()
 for _,model in ipairs(blocks:GetChildren()) do remove(model) end
end
local function gem(key,kind,index)
 local model=block(key);model.attributes.Kind=kind or 'Crystal';model.attributes.JewelIndex=index
 return model
end
local function reset()
 enable(false)
 for _=1,5 do tick() end
 emptyBlocks();table.clear(trace);table.clear(pings);table.clear(lastPing);table.clear(completed)
 table.clear(mineRetryAt)
 starts=0;hitCalls=0;cancels=0;serverHits=0
 startResponse=nil;dropFeedback=false;holdReward=false;failVisual=false;lastSentAt=nil
 activeKey=nil;activeNeed=2;mineWaitUntil=0;mineWaitMessage=nil
 mineEnabled=true;mineToken+=1
 player.attributes.CrystalCavernEndsAt=now+1000
end
attachMineFeedback()

-- Prioritize an exposed deep gem over shallow dirt; never target enclosed gems.
reset()
local dirt=block('0,0,0')
local deepGem=gem('1,1,0')
assert(nextMiningBlock(blocks,grid).model==deepGem,'exposed gem lost to shallow dirt')
mineRetryAt[deepGem]=now+2
assert(nextMiningBlock(blocks,grid).model==dirt,'uncommitted candidate scan ignored retry cooldown')
table.clear(mineRetryAt)
deepGem.attributes.JewelIndex=9
local oldWorth=config.JewelMinNetWorth
function config.JewelMinNetWorth() return 1000000 end
assert(nextMiningBlock(blocks,grid).model==dirt,'known locked crystal selected')
config.JewelMinNetWorth=oldWorth;deepGem.attributes.JewelIndex=nil
emptyBlocks()
local enclosed=gem('1,1,1')
for _,key in ipairs({'1,0,1','0,1,1','2,1,1','1,1,0','1,1,2','1,2,1'}) do block(key) end
local larger={Origin=grid.Origin,Block=grid.Block,X=3,Z=3,Depth=3}
assert(nextMiningBlock(blocks,larger,true)==nil,'enclosed replicated gem treated as exposed')
remove(assert(blocks:FindFirstChild('1,0,1')))
assert(nextMiningBlock(blocks,larger,true).model==enclosed,'newly exposed gem not selected')

-- Accepted gem completes with no GUI cursor. Only real acknowledgments count.
reset();dirt=block('0,0,0');deepGem=gem('1,1,0')
enable(true)
untilDone(function() return #completed==1 and deepGem.Parent==nil end)
assert(trace[1]=='start:1,1,0','did not collect gem before dirt')
assert(hitCalls==2 and serverHits==2,'wrong number of acknowledged hits')
assert(table.find(trace,'reward:1,1,0')<table.find(trace,'dig:0,0,0'),'dug before gem reward')
assert(not mineCrack,'completed shot stuck active')

-- Preempt an already-digging dirt target when a crystal appears.
reset();dirt=block('0,0,0');deepGem=nil
local digBeforeGem=false
function dig:FireServer(key)
 table.insert(trace,'dig:'..key)
 if not digBeforeGem then digBeforeGem=true;deepGem=gem('1,1,0') end
 pings[key]=(pings[key] or 0)+1
 if pings[key]>=10 then table.insert(completed,key);remove(assert(blocks:FindFirstChild(key))) end
end
enable(true)
untilDone(function() return deepGem and deepGem.Parent==nil end)
assert(dirt.Parent==blocks and (pings['0,0,0'] or 0)<10,'finished dirt instead of preempting for crystal')
assert(trace[1]=='dig:0,0,0' and table.find(trace,'start:1,1,0'),'crystal did not preempt active dirt')

-- A failed optional visual must not abandon a successful StartCrack.
reset();deepGem=gem('0,0,0');failVisual=true
enable(true)
untilDone(function() return deepGem.Parent==nil end)
assert(hitCalls==2 and cancels==0,'failed visual cancelled accepted gem session')

-- Reject busy/networth/full starts without sending speculative hits.
for _,reason in ipairs({'busy','networth','full'}) do
 reset();deepGem=gem('0,0,0');dirt=block('1,0,0')
 startResponse={ok=false,reason=reason}
 startMiningCrack(describeMiningBlock(deepGem,grid),mineToken)
 assert(not mineCrack and hitCalls==0 and mineRetryAt[deepGem]>now,'rejected start sent hits')
 if reason=='full' then
  assert(mineWaitUntil>now and mineWaitMessage:find('Inventory full',1,true),'full inventory not paused')
  assert(mineGem and mineGem.target.model==deepGem,'full inventory discarded selected crystal')
 elseif reason=='networth' then
  assert(not mineGem and nextMiningBlock(blocks,grid).model==dirt,'known ineligible crystal was not released')
 else assert(mineGem and mineGem.target.model==deepGem,'busy crystal intent was discarded') end
end

-- Lost feedback gets one bounded resend, then cancellation/backoff.
reset();deepGem=gem('0,0,0');dropFeedback=true
enable(true)
untilDone(function() return cancels>0 end)
assert(hitCalls==2,'lost feedback did not use exactly one resend')
assert(not mineCrack and mineRetryAt[deepGem]>now,'unconfirmed hit session was not released')
assert(not mineStatus.Text:find('collected',1,true),'unconfirmed reward claimed')

-- Once Need is confirmed, no further hit is allowed while awaiting Reward.
reset();deepGem=gem('0,0,0');holdReward=true
enable(true)
untilDone(function() return mineCrack and mineCrack.hits==2 end)
local owned=mineCrack
for _=1,15 do tick() end
assert(hitCalls==2 and mineCrack==owned,'sent an extra hit after confirmed Need')
untilDone(function() return cancels>0 end)
assert(hitCalls==2 and deepGem.Parent==blocks,'invented a reward or hit while reward absent')

-- Late callback from a disabled or replaced session cannot submit a hit.
reset();deepGem=gem('0,0,0')
startMiningCrack(describeMiningBlock(deepGem,grid),mineToken)
local stale=visualParams
enable(false)
stale.OnHit();stale.OnMiss();stale.OnCancel()
assert(hitCalls==0 and not mineCrack,'stale callback affected another session')
assert(#warnings==0,'runtime error in gem flow')
print('PASS mining gems: exposure/priority, dirt preemption, missing GUI, accepted/rejected starts, acknowledged hits, reward verification, bounded retry and stale callbacks')
'''
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory)/'mining_gems.luau'
    path.write_text(fixture+extensions+mining+checks)
    subprocess.run([sys.argv[1],str(path)],check=True)
