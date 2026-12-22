"""Reproduce the reported Snowball layout and verify game-observed quota behavior.

Runs the real collector/wiring against the existing Roblox-like fixture, extended
with a game simulator that accepts distinct proximity entries and clears the
entire personal set after ten accepted snowballs. CanTouch is deliberately false.

Regression evidence: published v6.85 collected zero of twenty CanTouch=false
Snowballs. The initial eleven-case suite failed ten cases; only the touch-enabled
control passed. Additional cases cover failed movement and toggle rearming.
"""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile
from seasonal_source import read_source, section

HERE = Path(__file__).resolve().parent
LUAU = sys.argv[1] if len(sys.argv) > 1 else "luau"
COMPILER = sys.argv[2] if len(sys.argv) > 2 else "luau-compile"
FIXTURE = HERE / "test_seasonal_wiring.py"
if not FIXTURE.exists():
    FIXTURE = HERE.parent / "Syndicate-Hub/tests/test_seasonal_wiring.py"


def literal(name):
    for statement in ast.parse(FIXTURE.read_text()).body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in statement.targets
        ):
            return ast.literal_eval(statement.value)
    raise AssertionError(f"Missing fixture literal: {name}")


def replace_once(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new, 1)


source = read_source(sys.argv[3] if len(sys.argv) > 3 else None)
collector = section(source, "local function createSeasonalCollector(deps)", "-- End seasonal collection controller.")
wiring = section(source, "-- Seasonal collection runtime wiring.", "\nend)()\n-- SYNDICATE_CHRISTMAS_COLLECTION_END")

prelude = literal("prelude")
prelude = replace_once(prelude,
    "local checks=0\nlocal function check(name,callback) callback();checks+=1;print('PASS '..name) end",
    """local checks,failures=0,{}
local function check(name,callback)
 local ok,reason=pcall(callback)
 if ok then checks+=1;print('PASS '..name)
 else failures[#failures+1]=name;print('FAIL '..name..': '..tostring(reason)) end
end""")
prelude = replace_once(prelude,
    "if key=='CFrame' and self.Name=='HumanoidRootPart' then f.moves[#f.moves+1]=item end",
    """if key=='CFrame' and self.Name=='HumanoidRootPart' then
      f.moves[#f.moves+1]=item
      if f.onMove then f.onMove(self,item) end
     end""")
prelude = replace_once(prelude,
    "if state==0 and options.hideOnTouch then part.Transparency=1 end",
    """if state==0 and options.hideOnTouch then part.Transparency=1 end
  if state==0 and f.onTouch then f.onTouch(root,part) end""")
prelude = replace_once(prelude,
    "local CFrame={new=frame}",
    """local CFrame={new=function(x,y,z)
  return frame(type(x)=='number' and vec(x,y,z) or x or vec())
 end}""")
prelude = replace_once(prelude,
    "vector.__sub=function(a,b) return vec(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end",
    """vector.__sub=function(a,b) return vec(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
 vector.__mul=function(a,b)
  if type(a)=='number' then return vec(a*b.X,a*b.Y,a*b.Z) end
  return vec(a.X*b,a.Y*b,a.Z*b)
 end""")

extension = r'''
 -- The game simulation accepts proximity independently of CanTouch and never
 -- exposes a fabricated count attribute/remote to the production code.
 f.round=0;f.accepted=0;f.totalAccepted=0;f.cleared=0;f.targets={};f.byPart={}
 f.visited={};f.visits={};f.quotaAt=nil;f.returnCount=0;f.returnsByRoot={}
 f.homeByRoot={[f.root]=f.origin};f.moveHistory={};f.serial=0
 f.ignored={};f.rejectedMoves={};f.rejectedAttempts={};f.invalidVisits=0;f.afterQuotaVisits=0
 if options.noTouchApi then firetouchinterest=nil end
 function methods:GetPivot()
  if self:IsA('BasePart') then return self.CFrame end
  if self.PrimaryPart then return self.PrimaryPart.CFrame end
  for _,child in ipairs(self:GetDescendants()) do if child:IsA('BasePart') then return child.CFrame end end
  return frame(vec())
 end
 local originalRespawn=f.respawn
 function f.respawn()
  originalRespawn();f.homeByRoot[f.root]=f.root.CFrame;f.respawnOrigin=f.root.CFrame
 end
 local function present(target)
  return target.round==f.round and target.item.Parent and target.item:IsDescendantOf(f.snow)
 end
 local function clearRound(round)
  if round~=f.round or f.clearedRound==round then return end
  f.clearedRound=round;f.cleared+=1;f.clearedAt=clock
  for _,target in ipairs(f.targets) do
   if target.round==round and target.item.Parent then target.item.Parent=nil end
  end
  if type(f.onCleared)=='function' then f.onCleared() end
 end
 local function accept(target)
  if not present(target) or target.accepted or not target.valid or f.ignored[target.index]
   or f.accepted>=10 then return end
  target.accepted=true;f.accepted+=1;f.totalAccepted+=1
  if options.individualRemoval then target.item.Parent=nil end
  if f.accepted==10 then
   f.quotaAt=clock
   if type(f.onQuota)=='function' then f.onQuota() end
   if options.noClear then return end
   local delay=options.clearDelay or 0
   if delay>0 then task.delay(delay,function() clearRound(target.round) end)
   else clearRound(target.round) end
  end
 end
 f.onMove=function(root,destination)
  f.moveHistory[#f.moveHistory+1]={root=root,destination=destination,at=clock}
  if destination==f.homeByRoot[root] then
   f.returnCount+=1;f.returnsByRoot[root]=(f.returnsByRoot[root] or 0)+1
  end
  if root~=f.root then return end
  for _,target in ipairs(f.targets) do
   if present(target) and f.rejectedMoves[target.index]
    and (destination.Position-target.part.Position).Magnitude<=3 then
    -- Model a movement attempt that the world rejects: the player remains
    -- outside pickup distance, so no touch/proximity acceptance occurs.
    root.props.CFrame=f.homeByRoot[root]
    f.rejectedAttempts[target.index]=(f.rejectedAttempts[target.index] or 0)+1
    return
   end
  end
  for _,target in ipairs(f.targets) do
   if present(target) and (destination.Position-target.part.Position).Magnitude<=3 then
    if not f.visited[target] then
     f.visited[target]=true;f.visits[#f.visits+1]=target
     if not target.valid then f.invalidVisits+=1 end
     if f.accepted>=10 and not target.accepted then f.afterQuotaVisits+=1 end
    end
    if not options.touchOnly then accept(target) end
   end
  end
 end
 f.onTouch=function(root,part)
  local target=f.byPart[part]
  if options.touchOnly and root==f.root and target and part.CanTouch then accept(target) end
 end
 local function addTarget(index,mode,owner,properties)
  f.serial+=1
  local position=vec(200+f.serial*25,0,0)
  local partProps={CanTouch=options.canTouch==true,CanCollide=false,CFrame=frame(position)}
  for key,value in pairs(properties or {}) do partProps[key]=value end
  local item,part
  if mode=='nested' then
   item=node('Model','Snowball',owner)
   local inner=node('Model','Snowball',item)
   part=node('Part','Snowball',inner,partProps)
   item.PrimaryPart=part;inner.PrimaryPart=part
   node('Part','Decoration',item,{CFrame=frame(position),CanTouch=false})
  else
   item=node('Part','Snowball',owner,partProps);part=item
  end
  local target={item=item,part=part,index=index,round=f.round,valid=true}
  f.targets[#f.targets+1]=target
  if item:IsA('BasePart') then f.byPart[item]=target end
  for _,child in ipairs(item:GetDescendants()) do if child:IsA('BasePart') then f.byPart[child]=target end end
  return target
 end
 function f.spawnRound(count,mode,properties)
  f.round+=1;f.accepted=0;f.quotaAt=nil;f.visited={};f.visits={};f.ignored={}
  local owner=f.snow
  if mode=='nested' then
   local wrapper=f.snow:FindFirstChild('Regions') or node('Folder','Regions',f.snow)
   owner=node('Folder','Snowball',wrapper) -- A name-only container is not a collectible.
  end
  local result={}
  for index=1,count do result[index]=addTarget(index,mode,owner,properties) end
  return result
 end
 function f.addIrrelevant()
  for index=1,7 do
   f.serial+=1;local part=node('Part','Decoration'..index,f.snow,{CFrame=frame(vec(200+f.serial*25,0,0))})
   f.targets[#f.targets+1]={item=part,part=part,round=f.round,valid=false,index=-index}
  end
  node('Model','Snowball',f.snow) -- No spatial body.
  node('StringValue','Snowball',f.snow) -- An invalid exact-name node.
  local foreign=node('Folder','ForeignSnowballs',workspace)
  node('Part','Snowball',foreign,{CanTouch=false,CFrame=frame(vec(1200,0,0))})
 end
 function f.untilTrue(predicate,seconds)
  local limit=clock+seconds
  while clock<limit and not predicate() do f.advance(.025) end
  assert(predicate(),'condition did not become true')
 end
 f.now=function() return clock end
'''

fixture_end = literal("postlude").split("\ncheck(", 1)[0]
cases = r'''

check('twenty named Snowballs with CanTouch false reach the real ten-item quota',function()
 local f=fixture();f.spawnRound(20);f.addIrrelevant()
 f.set('Auto Snowballs',true);f.advance(60)
 assert(f.accepted==10,'expected ten accepted proximity entries, got '..f.accepted)
 assert(f.cleared==1 and f.returnCount==1,'quota must clear the set and return once')
 assert(f.root.CFrame==f.origin and f.invalidVisits==0)
 assert(f.promptCalls==0 and f.driverCreates==0,'snowballs must not require a prompt or unwrap UI')
end)

check('proximity pickup works without executor firetouchinterest support',function()
 local f=fixture({noTouchApi=true});f.spawnRound(20)
 f.set('Auto Snowballs',true);f.advance(60)
 assert(f.accepted==10 and f.cleared==1 and f.returnCount==1)
 assert(#f.touchCalls==0 and f.promptCalls==0 and f.root.CFrame==f.origin)
end)

check('transparent named spatial Snowballs are not silently excluded',function()
 local f=fixture({noTouchApi=true});f.spawnRound(20,nil,{Transparency=1})
 f.set('Auto Snowballs',true);f.advance(60)
 assert(f.accepted==10 and f.cleared==1 and f.returnCount==1)
end)

check('recursive discovery deduplicates nested Snowball models and parts',function()
 local f=fixture();f.spawnRound(20,'nested');f.addIrrelevant()
 f.menu(true);f.set('Auto Snowballs',true);f.advance(.3)
 local items=f.watchers[2].Items()
 assert(#items==20,'expected 20 distinct spatial snowballs, got '..#items)
 local unique={}
 for _,item in ipairs(items) do assert(not unique[item]);unique[item]=true end
 f.menu(false);f.advance(60)
 assert(f.accepted==10 and f.cleared==1 and f.returnCount==1 and f.invalidVisits==0)
end)

check('ignored early contacts and invalid objects do not consume the quota',function()
 local f=fixture();f.spawnRound(20,'nested');f.addIrrelevant()
 for index=1,4 do f.ignored[index]=true end
 f.set('Auto Snowballs',true);f.advance(90)
 assert(f.accepted==10,'ten attempts are not ten collected snowballs')
 assert(#f.visits>=14,'must continue past ignored contacts')
 assert(f.cleared==1 and f.returnCount==1 and f.invalidVisits==0 and f.promptCalls==0)
end)

check('bounded failed movement attempts do not subtract from ten successful pickups',function()
 local f=fixture({noTouchApi=true});f.spawnRound(20)
 f.rejectedMoves[1]=true;f.rejectedMoves[2]=true
 f.set('Auto Snowballs',true);f.advance(90)
 assert(f.rejectedAttempts[1]==3 and f.rejectedAttempts[2]==3,'failed targets must have bounded retries')
 assert(f.accepted==10 and f.cleared==1 and f.returnCount==1,'failed attempts consumed the success quota')
 assert(f.root.CFrame==f.origin and not f.held)
end)

check('delayed quota clear settles before returning and stale wakes do not restart a trip',function()
 local f=fixture({clearDelay=.8});f.spawnRound(20)
 f.onQuota=function()
  for index=1,16 do f.delay(index*.1,function() f.collectors.personalSnowballs:Wake() end) end
 end
 f.set('Auto Snowballs',true)
 f.untilTrue(function() return f.accepted==10 end,60)
 assert(f.cleared==0 and f.returnCount==0,'must give the observed quota clear time to replicate')
 f.advance(5)
 assert(f.cleared==1 and f.returnCount==1 and f.afterQuotaVisits==0)
 local moves,acquires=#f.moves,f.acquireCalls
 for index=1,10 do f.collectors.personalSnowballs:Wake();f.advance(.1) end
 f.advance(10)
 assert(#f.moves==moves and f.acquireCalls==acquires,'stale wakes caused a second trip')
end)

check('toggle OFF cancels promptly and leaves no late contacts while disabled',function()
 local f=fixture();f.spawnRound(20);f.set('Auto Snowballs',true)
 f.untilTrue(function() return f.accepted>=1 end,2)
 f.set('Auto Snowballs',false)
 local accepted=f.accepted
 assert(f.root.CFrame==f.origin and not f.held and not f.collectors.personalSnowballs:Busy())
 f.advance(5);assert(f.accepted==accepted and f.returnCount==1)
 f.set('Auto Snowballs',true);f.advance(60)
 assert(f.accepted==10 and f.cleared==1 and f.returnCount==2)
end)

check('respawn resumes using the new origin without restoring the old character location',function()
 local f=fixture();f.spawnRound(20);f.set('Auto Snowballs',true)
 f.untilTrue(function() return f.accepted>=1 end,2)
 f.respawn();local newRoot,newOrigin=f.root,f.respawnOrigin
 f.advance(60)
 assert(f.accepted==10 and f.cleared==1 and f.root.CFrame==newOrigin)
 assert(f.returnsByRoot[newRoot]==1 and not f.held)
 for _,move in ipairs(f.moveHistory) do
  assert(not (move.root==newRoot and move.destination==f.origin),'new character returned to the old origin')
 end
end)

check('a later named spawn group rearms collection once with the toggle still on',function()
 local f=fixture();local old=f.spawnRound(20)
 f.set('Auto Snowballs',true);f.advance(60)
 assert(f.cleared==1 and f.returnCount==1)
 for _,target in ipairs(old) do
  target.part.CanTouch=true;target.part.Transparency=.4
 end
 f.advance(3);assert(f.returnCount==1,'removed-object property changes restarted collection')
 f.spawnRound(20,'nested');f.advance(60)
 assert(f.totalAccepted==20 and f.cleared==2 and f.returnCount==2 and f.root.CFrame==f.origin)
end)

check('nested spawns appearing after enable are observed without periodic world scans',function()
 local f=fixture();f.node('Folder','Regions',f.snow)
 f.set('Auto Snowballs',true);f.advance(2)
 assert(f.acquireCalls==0 and #f.moves==0)
 f.spawnRound(20,'nested');f.advance(60)
 assert(f.accepted==10 and f.cleared==1 and f.returnCount==1)
end)

check('OFF ON rearms the same identities after an unconfirmed completed pass',function()
 local f=fixture();f.spawnRound(20)
 for index=1,20 do f.ignored[index]=true end
 f.set('Auto Snowballs',true)
 f.untilTrue(function() return f.returnCount==1 end,60)
 assert(f.accepted==0 and f.cleared==0 and #f.visits==20)
 assert(f.status.personalSnowballs.Text:find('not confirmed',1,true),'uncertain visits must not be reported as collected')
 f.set('Auto Snowballs',false)
 f.ignored={}
 f.set('Auto Snowballs',true);f.advance(60)
 assert(f.accepted==10 and f.cleared==1 and f.returnCount==2,'same-identity ledger parked collection after OFF ON')
end)

check('completed wave rearms when remaining parents are replaced in the same tick',function()
 local f=fixture({individualRemoval=true,noClear=true})
 local original=f.spawnRound(20,'nested')
 f.set('Auto Snowballs',true)
 f.untilTrue(function() return f.returnCount==1 end,60)
 assert(f.accepted==10 and f.watchers[2].Count()==10)
 assert(#f.watchers[2].Items()==0,'the ten remaining original identities should be latched')
 -- Body removal is not removal of the logical collectible. Each outer model
 -- still has its decoration part and must remain part of the finished wave.
 for _,target in ipairs(original) do
  if target.item.Parent then
   local bodyParent=target.part.Parent
   target.item.PrimaryPart=nil
   if bodyParent and bodyParent:IsA('Model') then bodyParent.PrimaryPart=nil end
   target.part.Parent=nil
  end
 end
 assert(f.watchers[2].Count()==10 and #f.watchers[2].Items()==0,
  'removing model bodies prematurely cleared finished-wave identities')
 -- No advance/yield occurs between removal and addition: all deferred removal
 -- observers see the next wave already present in this same folder.
 for _,target in ipairs(original) do if target.item.Parent then target.item.Parent=nil end end
 f.spawnRound(20,'nested')
 f.advance(60)
 assert(f.totalAccepted==20 and f.accepted==10,'synchronous next wave remained parked')
 assert(f.returnCount==2 and f.root.CFrame==f.origin and not f.held,
  'each wave must return once and release its movement lease')
end)

check('touch-based collection still works when parts support touch events',function()
 local f=fixture({touchOnly=true,canTouch=true});f.spawnRound(20)
 f.set('Auto Snowballs',true);f.advance(60)
 assert(f.accepted==10 and f.cleared==1 and f.returnCount==1 and #f.touchCalls>=10)
 assert(f.promptCalls==0 and f.root.CFrame==f.origin)
end)

assert(#failures==0,('%d Snowball hotfix cases failed'):format(#failures))
print('PASS Snowball hotfix behavior cases: '..checks)
'''

with tempfile.TemporaryDirectory() as temp:
    script = Path(temp) / "snowball_hotfix_test.luau"
    script.write_text(collector + "\n" + prelude + "\n" + extension + "\n" + wiring + "\n" + fixture_end + "\n" + cases)
    subprocess.run([COMPILER, "--null", str(script)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([LUAU, str(script)], check=True)
