"""Run the actual UI mining block without backend globals or replacement helpers.

python tests/test_mining_runtime.py /path/to/luau [decoded-source.lua]
Without a source argument this tests the repository's protected StorageHunters.
"""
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
start=source.index(" section(testing,'CRYSTAL CAVERN')")
end=source.index(" section(testing,'QUEST AUTOMATION')",start)
mining=source[start:end]

fixture=r'''
local now=10
local os={clock=function() return now end}
local jobs={}
local task={}
function task.spawn(fn) table.insert(jobs,{co=coroutine.create(fn),wake=now}) end
function task.wait(delay) return coroutine.yield(delay or .016) end
local function tick()
 now+=.05
 local active=jobs;jobs={}
 for _,job in ipairs(active) do
  if job.wake<=now then
   local ok,delay=coroutine.resume(job.co)
   assert(ok,delay)
   if coroutine.status(job.co)~='dead' then job.wake=now+(delay or 0);table.insert(jobs,job) end
  else table.insert(jobs,job) end
 end
end
local function untilDone(predicate)
 for _=1,600 do if predicate() then return end;tick() end
 error('runtime mining simulation stalled')
end
local vectorMeta={}
local function vector(x,y,z) return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},vectorMeta) end
function vectorMeta.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vectorMeta.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vectorMeta.__index(a,key) if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end end
local Vector3={new=vector,zero=vector()}
local cfMeta={}
local function cf(x,y,z) return setmetatable({Position=vector(x,y,z)},cfMeta) end
local CFrame={new=cf}
local faultOnce=false
function cfMeta.__index(a,key)
 if key=='PointToObjectSpace' then return function(self,point)
  if faultOnce then faultOnce=false;error('simulated transient origin read') end
  return point-self.Position
 end end
end
function cfMeta.__mul(a,b) local p=a.Position+b.Position;return cf(p.X,p.Y,p.Z) end
local methods={}
local nodeMeta={__index=function(self,key)
 if key=='Position' and rawget(self,'CFrame') then return self.CFrame.Position end
 return methods[key]
end}
local function node(name,class,parent,attributes)
 local n=setmetatable({Name=name,ClassName=class,Parent=parent,children={},attributes=attributes or {}},nodeMeta)
 if parent then table.insert(parent.children,n) end
 return n
end
function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
function methods:FindFirstChild(name,recursive)
 assert(type(name)=='string','FindFirstChild requires a string')
 for _,child in ipairs(self.children) do if child.Name==name then return child end end
 if recursive then
  for _,child in ipairs(self:GetDescendants()) do if child.Name==name then return child end end
 end
end
function methods:FindFirstChildOfClass(class)
 for _,child in ipairs(self.children) do if child:IsA(class) then return child end end
end
function methods:FindFirstChildWhichIsA(class,recursive)
 for _,child in ipairs(self.children) do if child:IsA(class) then return child end end
 if recursive then
  for _,child in ipairs(self:GetDescendants()) do if child:IsA(class) then return child end end
 end
end
function methods:GetChildren() return table.clone(self.children) end
function methods:GetDescendants()
 local found={}
 for _,child in ipairs(self.children) do
  table.insert(found,child)
  for _,descendant in ipairs(child:GetDescendants()) do table.insert(found,descendant) end
 end
 return found
end
function methods:GetAttribute(key) return self.attributes[key] end
local function remove(n)
 for i,child in ipairs(n.Parent.children) do if child==n then table.remove(n.Parent.children,i);break end end
 n.Parent=nil
end
local workspace=node('Workspace','Workspace')
function workspace:GetServerTimeNow() return now end
local areas=node('Areas','Folder',workspace)
local mines=node('The Mines','Folder',areas)
local decoy=node('Old Miner','Model',node('Other Area','Folder',areas))
local decoyPart=node('HumanoidRootPart','Part',decoy);decoyPart.CFrame=cf(-1000,10,0)
local oldMiner=node('Old Miner','Model',node('NPC','Folder',mines))
local minerPart=node('HumanoidRootPart','Part',oldMiner);minerPart.CFrame=cf(500,10,100)
oldMiner.PrimaryPart=minerPart
local minerPrompt=node('NPCQuestPrompt','ProximityPrompt',node('PromptAttachment','Attachment',minerPart))
minerPrompt.MaxActivationDistance=8
local season=node('MiningSeason','Folder',mines)
local blocks=node('Blocks','Folder',season)
local origin=node('Origin','Part',season,{BlockSize=4,GridX=2,GridZ=1,Depth=2})
origin.CFrame=cf()
local player=node('Player','Player',nil,{InMiningSeason=true,CrystalCavernEndsAt=1000,CrystalCavernReadyAt=0})
local character=node('Character','Model',workspace)
player.Character=character
local root=node('HumanoidRootPart','Part',character)
root.CFrame=cf(100,10,0);root.Size=vector(2,2,1)
local humanoid=node('Humanoid','Humanoid',character);humanoid.HipHeight=2
local pickaxe=node('Pickaxe','Tool',character,{ItemId='70',MiningSpeed=150})
local stats=node('leaderstats','Folder',player)
local netWorth=node('Net Worth','StringValue',stats,{RawValue=1000});netWorth.Value='$1,234.50'
local config={
 AreaName='The Mines',OldMinerName='Old Miner',UseDistance=30,FolderName='MiningSeason',BlocksFolderName='Blocks',Reach=24,DigPingSeconds=.2,
 InsideAttribute='InMiningSeason',EndsAtAttribute='CrystalCavernEndsAt',ReadyAtAttribute='CrystalCavernReadyAt',
 OpenFeeDiamonds=15,Color={},Crack={MinHitGapSeconds=.18,IdleTimeoutSeconds=20},
}
-- These APIs and field names come from the supplied MiningSeasonConfig.
function config.ReadGrid(part)
 return {Origin=part.CFrame,Block=part:GetAttribute('BlockSize'),X=part:GetAttribute('GridX'),Z=part:GetAttribute('GridZ'),Depth=part:GetAttribute('Depth')}
end
function config.ParseKey(key)
 local x,y,z=key:match('^(%-?%d+),(%-?%d+),(%-?%d+)$');return tonumber(x),tonumber(y),tonumber(z)
end
function config.CellCFrame(grid,x,y,z)
 return grid.Origin*CFrame.new((x-(grid.X-1)/2)*grid.Block,-(y+.5)*grid.Block,(z-(grid.Z-1)/2)*grid.Block)
end
function config.LayerFor(depth) return {Name=depth==1 and 'Dirt' or 'Stone',BreakSeconds=1.5} end
function config.BreakSecondsFor(layer) return layer.BreakSeconds end
function config.JewelMinNetWorth() return 0 end
local grid=config.ReadGrid(origin)
local function block(key)
 local model=node(key,'Model',blocks,{Kind='Dirt'})
 local body=node('Block','Part',model)
 local x,y,z=config.ParseKey(key)
 body.CFrame=config.CellCFrame(grid,x,y,z);body.Size=vector(4,4,4)
 model.PrimaryPart=body
 return model
end
local shallow=block('0,0,0');block('1,0,0');block('0,1,0')
local rs=node('ReplicatedStorage','ReplicatedStorage')
rs.Modules={MiningConfig={Pickaxes={['70']={}}},MiningSeasonConfig=config,MiningSeasonCrackBar={IsOpen=function() return false end,Close=function() end}}
local require=function(module) return module end
local game={GetService=function(_,service) assert(service=='ReplicatedStorage');return rs end}
local events=node('Events','Folder',rs)
local remotes=node('MiningSeason','Folder',events)
local feedback=node('Feedback','RemoteEvent',remotes);feedback.OnClientEvent={}
local dig=node('Dig','RemoteEvent',remotes)
local pings,lastPing,completed={},{},{}
function dig:FireServer(key)
 local model=assert(blocks:FindFirstChild(key),'dug a removed block')
 assert((model.PrimaryPart.Position-root.Position).Magnitude<=config.Reach,'dig outside pickaxe reach')
 pings[key]=(pings[key] or 0)+1
 if lastPing[key] then assert(now-lastPing[key]>=.199,'dig faster than configured cadence') end
 lastPing[key]=now
 if pings[key]==3 then table.insert(completed,key);remove(model) end
end
local open=node('Open','RemoteFunction',remotes)
local openCalls=0
function open:InvokeServer()
 assert((root.Position-minerPart.Position).Magnitude<=6,'opened cavern before reaching Old Miner')
 openCalls+=1;player.attributes.CrystalCavernEndsAt=now+900;return {ok=true}
end
local gui={Parent=true,AncestryChanged={}}
local testing={}
local rowSpecs={}
local UDim2={new=function() return {} end}
local function row() local r={};rowSpecs[r]={description={}};return r end
local function section() end
local enable
local function toggle(_,_,_,_,callback) enable=callback end
local listeners={}
local function connect(signal,callback) listeners[signal]=callback end
local warnings={}
local function warn(message) table.insert(warnings,message) end
-- Intentionally no GetRoot global: backend locals are invisible to the UI chunk.
'''

checks=r'''
local target=describeMiningBlock(shallow,grid)
assert(approachMiningBlock(target,grid),'could not approach a real block using the UI-local root')
assert(root.Position.X~=100,'did not move into reach')
assert(findBlocksFolder()==blocks,'did not resolve Areas["The Mines"].MiningSeason.Blocks')
assert(miningWorth()==1000)
netWorth.attributes.RawValue=nil
assert(miningWorth()==1234.50,'formatted worth failed without RawValue')
netWorth.Value='5000'
assert(miningWorth()==5000,'numeric string worth failed without RawValue')
netWorth.Value='not available'
assert(miningWorth()==nil,'unknown worth was not handled')
netWorth.Value='$1,234.50'
local saved=player.Character
player.Character=nil
assert(approachMiningBlock(target,grid)==false,'character respawn should wait without throwing')
player.Character=saved

-- Exercise the complete toggle/worker/error recovery, including real folder,
-- grid, selection, root movement and digging helpers. None is replaced by a stub.
faultOnce=true
enable(true)
untilDone(function() return #warnings>0 end)
assert(mineStatus.Text:find('simulated transient origin read',1,true),'retry hid the actual exception')
assert(mineStatus.Text:find('moving to layer 1',1,true),'retry omitted the failed operation')
untilDone(function() return #completed==3 end)
assert(table.concat(completed,'|')=='0,0,0|1,0,0|0,1,0','did not clear each layer in order')
assert(pings['0,0,0']==3 and pings['1,0,0']==3 and pings['0,1,0']==3,'did not keep digging until removal')
assert(#warnings==1,'mining repeatedly failed after the transient error')
enable(false)
local prior=pings['0,0,0']
for _=1,30 do tick() end
assert(pings['0,0,0']==prior,'disabled worker continued digging')

-- MiningConfig intentionally has no FormatTimeLeft: use the local formatter.
mineEnabled=true;mineToken+=1
player.attributes.CrystalCavernEndsAt=0
player.attributes.CrystalCavernReadyAt=now+1.2
local reopened=false
local cooldownPosition=root.CFrame
task.spawn(function() reopened=openCavern(mineToken) end)
tick()
assert(mineStatus.Text:find('Cavern cooldown: 0:02',1,true),'cooldown display failed')
assert(root.CFrame==cooldownPosition and openCalls==0,'cooldown teleported or opened early')
untilDone(function() return reopened end)
assert(openCalls==1,'did not reopen after cooldown')
mineEnabled=false
print('PASS mining runtime: UI root scope, exact folder, formatted worth, respawn, error detail/recovery, layer digging, cancellation, cooldown')

-- Closed-cavern travel targets the named NPC in the mining area, including
-- prompts parented to attachments; it never chooses the other-area namesake.
mineEnabled=true;mineToken+=1
assert(oldMinerTarget()==minerPart,'did not resolve Old Miner prompt attachment')
local genericPart=node('UnrelatedPart','Part',oldMiner);genericPart.CFrame=cf(900,10,0)
node('GenericPrompt','ProximityPrompt',genericPart).MaxActivationDistance=10
-- A generic prompt appears first in traversal; the documented NPC prompt wins.
table.remove(oldMiner.children,#oldMiner.children);table.insert(oldMiner.children,1,genericPart)
assert(oldMinerTarget()==minerPart,'generic prompt overrode named NPCQuestPrompt')
minerPrompt.Name='ShopPrompt'
assert(oldMinerTarget()==minerPart,'documented ShopPrompt fallback not preferred')
minerPrompt.Name='NPCQuestPrompt';remove(genericPart)
local renamed=node('Cavern Keeper','Model',mines)
local renamedPart=node('HumanoidRootPart','Part',renamed);renamedPart.CFrame=cf(700,10,0)
renamed.PrimaryPart=renamedPart
node('ShopPrompt','ProximityPrompt',renamedPart).MaxActivationDistance=10
config.OldMinerName='Cavern Keeper';config.UseDistance=3
local chosen,reach=oldMinerTarget()
assert(chosen==renamedPart and reach==2,'configured NPC name/direct path or UseDistance ignored')
config.OldMinerName='Old Miner';config.UseDistance=30;remove(renamed)

player.attributes.CrystalCavernEndsAt=0
root.CFrame=minerPart.CFrame*CFrame.new(1,0,0)
local alreadyNear=root.CFrame
local before=openCalls
local nearDone=false
task.spawn(function() nearDone=openCavern(mineToken) end)
untilDone(function() return nearDone end)
assert(root.CFrame==alreadyNear and openCalls==before+1,'already-near opening needlessly teleported')

-- Missing/streaming NPC waits visibly without opening or changing position.
oldMiner.Name='Not the miner'
player.attributes.CrystalCavernEndsAt=0
root.CFrame=cf(100,10,0)
local waitingPosition=root.CFrame
before=openCalls
local loaded=false
task.spawn(function() loaded=openCavern(mineToken) end)
tick()
assert(root.CFrame==waitingPosition and openCalls==before,'missing NPC caused opening or arbitrary teleport')
assert(mineStatus.Text:find('Waiting for Old Miner',1,true),'missing NPC status not exposed')
oldMiner.Name='Old Miner'
untilDone(function() return loaded end)
assert(openCalls==before+1 and (root.Position-minerPart.Position).Magnitude<=6)

-- Cancellation or respawn during the post-teleport settle must not open.
player.attributes.CrystalCavernEndsAt=0
root.CFrame=cf(100,10,0)
before=openCalls
mineToken+=1
local cancelToken=mineToken
local cancelled
 task.spawn(function() cancelled=openCavern(cancelToken) end)
tick()
assert((root.Position-minerPart.Position).Magnitude<=6,'did not teleport before settling')
mineEnabled=false
untilDone(function() return cancelled~=nil end)
assert(cancelled==false and openCalls==before,'disabled opening still fired after teleport')
mineEnabled=true;mineToken+=1
root.CFrame=cf(100,10,0)
local respawned
 task.spawn(function() respawned=openCavern(mineToken) end)
tick();player.Character=nil
for _=1,6 do tick() end
assert(openCalls==before,'respawn during settle opened remotely')
mineEnabled=false;mineToken+=1
untilDone(function() return respawned~=nil end)
player.Character=character

-- Transient remote failures retry in place, rather than teleporting each time.
mineEnabled=true;mineToken+=1
player.attributes.CrystalCavernEndsAt=0
root.CFrame=cf(100,10,0)
local actualOpen=open.InvokeServer
local retryCalls=0
local settledPosition
function open:InvokeServer()
 retryCalls+=1
 if retryCalls==1 then settledPosition=root.CFrame;return {ok=false,reason='Busy'} end
 assert(root.CFrame==settledPosition,'retry teleported despite remaining beside Old Miner')
 return actualOpen(self)
end
local retried=false
task.spawn(function() retried=openCavern(mineToken) end)
untilDone(function() return retried end)
assert(retryCalls==2,'transient opening failure did not retry')
open.InvokeServer=actualOpen
mineEnabled=false
print('PASS Old Miner travel: scoped NPC/prompt, cooldown, already-near, streaming, cancellation, respawn and in-place retry')
'''
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory)/'mining_runtime.luau'
    path.write_text(fixture+mining+checks)
    subprocess.run([sys.argv[1],str(path)],check=True)
