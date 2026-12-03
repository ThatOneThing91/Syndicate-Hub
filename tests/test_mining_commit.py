"""Regression: a detected crystal must finish before layer digging resumes.

python tests/test_mining_commit.py /path/to/luau [decoded-source.lua]
"""
import ast
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

def constant(filename,name):
    tree=ast.parse(Path(__file__).with_name(filename).read_text())
    return next(ast.literal_eval(item.value) for item in tree.body if isinstance(item,ast.Assign) and any(isinstance(target,ast.Name) and target.id==name for target in item.targets))
if len(sys.argv)>2:
    source=Path(sys.argv[2]).read_text()
else:
    wrapper=(Path(__file__).resolve().parents[1]/'StorageHunters').read_text()
    raw=base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"',wrapper,re.M)))
    key=b'SYNDICATE40'
    source=bytes((b-key[i%len(key)]-(i+1)%251)%256 for i,b in enumerate(raw)).decode()
start=source.index(" section(testing,'CRYSTAL CAVERN')")
end=source.index(" section(testing,'QUEST AUTOMATION')",start)
fixture=constant('test_mining_runtime.py','fixture')
extensions=constant('test_mining_gems.py','extensions')
checks=r'''
local originalStart=start.InvokeServer
local originalHit=hit.FireServer
local scenario=0
local selectedGem,dirt
local function later(delay,fn)
 local generation=scenario
 task.spawn(function() task.wait(delay);if generation==scenario then fn() end end)
end
local function gem(key)
 local model=block(key);model.attributes.Kind='Crystal';return model
end
local function reset()
 enable(false);scenario+=1
 for _=1,5 do tick() end
 for _,model in ipairs(blocks:GetChildren()) do remove(model) end
 table.clear(trace);table.clear(pings);table.clear(lastPing);table.clear(completed);table.clear(warnings)
 starts=0;hitCalls=0;cancels=0;serverHits=0
 startResponse=nil;dropFeedback=false;holdReward=false;failVisual=false;lastSentAt=nil
 activeKey=nil;activeNeed=2
 start.InvokeServer=originalStart;hit.FireServer=originalHit
 selectedGem=gem('0,0,0');dirt=block('1,0,0')
 root.CFrame=CFrame.new(100,10,0)
 player.attributes.CrystalCavernEndsAt=now+1000
end
local function noDig()
 for _,event in ipairs(trace) do assert(event:sub(1,4)~='dig:','returned to dirt before crystal completed: '..table.concat(trace,'|')) end
end
local function rewardedBeforeDig()
 local rewardAt=table.find(trace,'reward:0,0,0')
 assert(rewardAt,'reward was not confirmed')
 for i,event in ipairs(trace) do if event:sub(1,4)=='dig:' then assert(i>rewardAt,'dig before reward') end end
end
local function runFor(seconds) local deadline=now+seconds;while now<deadline do tick() end end
attachMineFeedback()

-- Busy, reach, transport failures and incomplete start replies all retain the
-- selected crystal through their retry interval, including movement settling.
for _,failure in ipairs({'busy','reach','connection','missingNeed'}) do
 reset()
 local attempts=0
 function start:InvokeServer(key)
  attempts+=1
  assert(key=='0,0,0','switched crystals while retrying')
  if attempts==1 then
   assert(mineGem and mineGem.settledAt and now-mineGem.settledAt>=.499,'start before movement settled')
   if failure=='connection' then error('simulated connection interruption') end
   startResponse=failure=='missingNeed' and {ok=true} or {ok=false,reason=failure}
   local result=originalStart(self,key);startResponse=nil;return result
  end
  noDig()
  return originalStart(self,key)
 end
 enable(true)
 untilDone(function() return attempts>=1 end)
 runFor(1)
 noDig();assert(mineGem and mineGem.key=='0,0,0','transient rejection discarded selected crystal')
 untilDone(function() return #completed==1 end)
 assert(attempts==2,'did not retry same crystal once')
 rewardedBeforeDig();assert(#warnings==0)
end

-- Acknowledgments may be delayed, and a completed hit count may precede Reward
-- by several seconds. No extra hits, cancellation or layer digging in that gap.
reset()
function hit:FireServer(key)
 hitCalls+=1;serverHits+=1;table.insert(trace,'hit:'..key)
 if serverHits==1 then
  later(2.2,function() emit({Type='Crack',Key=key,Hits=1}) end)
 else
  assert(serverHits==2,'extra hit while awaiting reward')
  emit({Type='Crack',Key=key,Hits=2})
  later(4,function() noDig();remove(selectedGem);table.insert(trace,'reward:'..key);emit({Type='Reward',Key=key}) end)
 end
end
enable(true)
untilDone(function() return mineCrack and mineCrack.hits==2 end)
gem('0,1,0') -- A second newly exposed gem must not replace the owned session.
runFor(3)
noDig();assert(starts==1 and hitCalls==2 and cancels==0,'abandoned or restarted while reward delayed')
untilDone(function() return table.find(trace,'reward:0,0,0')~=nil end)
assert(cancels==0 and not mineCrack,'reward did not complete owned session')
enable(false)

-- Removal before Reward is not success, nor a signal to dig. A same-key model
-- replacement keeps the same accepted session until late Reward arrives.
reset()
function hit:FireServer(key)
 hitCalls+=1;serverHits+=1
 emit({Type='Crack',Key=key,Hits=serverHits})
 if serverHits==2 then
  remove(selectedGem)
  later(1,function() noDig();selectedGem=gem(key) end)
  later(3,function() noDig();remove(selectedGem);table.insert(trace,'reward:'..key);emit({Type='Reward',Key=key}) end)
 end
end
enable(true)
untilDone(function() return #completed==1 end)
assert(starts==1 and hitCalls==2 and cancels==0,'streaming replacement restarted accepted session')
rewardedBeforeDig()

-- Reward may arrive first: don't reopen the already-rewarded replicated model.
reset()
function hit:FireServer(key)
 hitCalls+=1;serverHits+=1;emit({Type='Crack',Key=key,Hits=serverHits})
 if serverHits==2 then
  table.insert(trace,'reward:'..key);emit({Type='Reward',Key=key})
  later(2,function() remove(selectedGem) end)
 end
end
enable(true);untilDone(function() return #completed==1 end);runFor(2.5)
assert(starts==1,'reopened rewarded model before replication removal');rewardedBeforeDig()

-- A full inventory waits on this crystal; explicit net-worth rejection can skip.
for _,reason in ipairs({'full','networth'}) do
 reset()
 local attempts=0
 function start:InvokeServer(key)
  attempts+=1
  if attempts==1 then
   startResponse={ok=false,reason=reason}
   local result=originalStart(self,key);startResponse=nil;return result
  end
  noDig();return originalStart(self,key)
 end
 enable(true)
 if reason=='full' then
  untilDone(function() return attempts==1 end);runFor(2)
  noDig();assert(mineGem,'full inventory dropped crystal')
  untilDone(function() return #completed==1 end);rewardedBeforeDig()
 else
  untilDone(function() return #completed==1 end)
  assert(attempts==1 and hitCalls==0 and not mineGem,'net-worth-locked gem did not release')
 end
end

-- Session-level failures, including the visual Cancel callback, retry the same
-- committed goal. Lost acknowledgments remain bounded to one resend per session.
for _,failure in ipairs({'lostAck','CrackFailed','visualCancel'}) do
 reset()
 function hit:FireServer(key)
  if starts==1 then
   hitCalls+=1;table.insert(trace,'hit:'..key)
   if failure=='CrackFailed' then emit({Type='CrackFailed',Key=key,Reason='idle'})
   elseif failure=='visualCancel' then visualParams.OnCancel() end
  else noDig();originalHit(self,key) end
 end
 enable(true);untilDone(function() return #completed==1 end)
 assert(starts==2,'session failure did not retry same gem')
 assert(hitCalls==(failure=='lostAck' and 4 or 3),'incorrect bounded session retries')
 rewardedBeforeDig()
end

-- An explicit late Reward can complete an accepted goal during retry backoff.
-- Keyless/unrelated rewards must not release it; the retired local target must
-- not be reacquired while its rewarded model remains replicated.
reset()
function hit:FireServer(key)
 hitCalls+=1
 if hitCalls==1 then
  later(6.6,function()
   noDig()
   assert(not mineCrack and mineGem and mineGem.accepted,'late reward was not delivered during retry backoff')
   emit({Type='Reward'})
   assert(mineGem,'keyless late reward released retained crystal')
   emit({Type='Reward',Key='1,1,0'})
   assert(mineGem,'unrelated late reward released retained crystal')
   table.insert(trace,'reward:'..key);emit({Type='Reward',Key=key})
  end)
 end
end
enable(true);untilDone(function() return #completed==1 end);runFor(2)
assert(starts==1 and hitCalls==2 and not mineGem,'late reward reopened or reacquired rewarded model')
assert(selectedGem.Parent==blocks,'late reward fixture unexpectedly removed replicated model')
rewardedBeforeDig()

-- A selected goal that never had an accepted StartCrack cannot consume a late
-- matching reward on its own authority.
reset();startResponse={ok=false,reason='busy'}
enable(true);untilDone(function() return starts==1 end)
emit({Type='Reward',Key='0,0,0'})
assert(mineGem and not mineGem.accepted,'unaccepted goal consumed a reward')
noDig()

-- Missing controls and a temporarily unequipped pickaxe retain the goal.
reset();remove(start)
enable(true);untilDone(function() return mineGem~=nil end);runFor(3)
noDig();assert(starts==0 and mineGem,'missing controls abandoned crystal')
remove(pickaxe);runFor(1);noDig();assert(mineGem,'unequip abandoned crystal')
pickaxe.Parent=character;table.insert(character.children,pickaxe)
start.Parent=remotes;table.insert(remotes.children,start)
untilDone(function() return #completed==1 end);rewardedBeforeDig()

-- A truly vanished node can release after the grace period without claiming a
-- reward. Turning off releases immediately and blocks late callback sends.
reset()
function hit:FireServer() hitCalls+=1;remove(selectedGem) end
enable(true);untilDone(function() return hitCalls==1 end);runFor(4)
noDig();assert(mineGem,'removed node released before reward grace')
untilDone(function() return #completed==1 end)
assert(not mineGem and not mineStatus.Text:find('collected',1,true),'vanished node claimed collected')
enable(false);assert(not mineGem and not mineCrack,'off retained active crystal')
local previousHits=hitCalls
visualParams.OnHit();assert(hitCalls==previousHits,'late hit after disable')
print('PASS committed mining: same crystal through transient retries, movement settle, delayed reward, streamed replacement, full inventory, session restarts and disappearance grace; no early dirt')
'''
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory)/'mining_commit.luau'
    path.write_text(fixture+extensions+source[start:end]+checks)
    subprocess.run([sys.argv[1],str(path)],check=True)
