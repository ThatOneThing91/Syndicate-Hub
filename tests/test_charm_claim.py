"""Run the released Diamond Charm block against a deterministic Roblox fixture.

python tests/test_charm_claim.py /path/to/luau [protected-build]
python tests/test_charm_claim.py /path/to/luau --decoded /path/to/source.lua
python tests/test_charm_claim.py /path/to/luau --block /path/to/block.lua

These tests verify scheduling, targeting, cancellation and transport semantics;
they do not establish the live server's still-unverified claim response schema.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau = sys.argv[1]
if len(sys.argv) > 2 and sys.argv[2] in ('--decoded', '--block'):
    source = Path(sys.argv[3]).read_text()
else:
    build = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / 'StorageHunters'
    wrapper = build.read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte - key[i % len(key)] - (i + 1) % 251) % 256 for i, byte in enumerate(raw)).decode()
if len(sys.argv) > 2 and sys.argv[2] == '--block':
    automation = source
else:
    begin = source.index('-- Plot Diamond Charm collection.')
    end = source.index('-- End Plot Diamond Charm collection.', begin)
    automation = source[begin:end]

harness = r'''
local function signal()
 local listeners={}
 return {Connect=function(_,callback)
  local connection={connected=true}
  function connection:Disconnect() self.connected=false end
  table.insert(listeners,{connection=connection,callback=callback});return connection
 end,fire=function(_,...)
  for _,entry in ipairs(table.clone(listeners)) do
   if entry.connection.connected then entry.callback(...) end
  end
 end}
end
local vectorMeta={}
local function vector(x,y,z) return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},vectorMeta) end
function vectorMeta.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vectorMeta.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vectorMeta.__mul(a,b) if type(a)=='number' then a,b=b,a end;return vector(a.X*b,a.Y*b,a.Z*b) end
function vectorMeta.__div(a,b) return vector(a.X/b,a.Y/b,a.Z/b) end
function vectorMeta.__index(a,key)
 if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end
 if key=='Unit' then return a/a.Magnitude end
end
local Vector3={new=vector,zero=vector()}
local cfMeta={}
local function cf(x,y,z)
 return setmetatable({Position=type(x)=='table' and x or vector(x,y,z)},cfMeta)
end
function cfMeta.__add(a,b) return cf(a.Position+b) end
function cfMeta.__sub(a,b) return cf(a.Position-b) end
function cfMeta.__mul(a,b) return cf(a.Position+b.Position) end
function cfMeta.__index(a,key)
 if key=='LookVector' then return vector(0,0,-1) end
 if key=='RightVector' then return vector(1,0,0) end
 if key=='PointToObjectSpace' then return function(self,point) return point-self.Position end end
end
local CFrame={new=cf,lookAt=function(position) return cf(position) end,Angles=function() return cf() end}
local function uuid(index) return string.format('%08x-0000-0000-0000-%012x',index,index) end
local function make(options)
 options=options or {}
 local now=1000
 local jobs={}
 local task={}
 local os={clock=function() return now end,time=function() return 1700000000+math.floor(now) end}
 local function schedule(fn,wake,...)
  local args={...};local job={thread=coroutine.create(function() fn(table.unpack(args)) end),wake=wake}
  table.insert(jobs,job);return job
 end
 function task.spawn(fn,...) return schedule(fn,now,...) end
 function task.defer(fn,...) return schedule(fn,now,...) end
 function task.delay(seconds,fn,...) return schedule(fn,now+seconds,...) end
 function task.wait(seconds) return coroutine.yield(seconds or .016) end
 function task.cancel(job) job.cancelled=true end
 local RunService={Heartbeat=signal(),RenderStepped=signal()}
 local function pump(seconds)
  seconds=seconds or .05;now+=seconds
  RunService.Heartbeat:fire(seconds);RunService.RenderStepped:fire(seconds)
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
  while now<deadline do pump(math.min(.05,deadline-now)) end
 end
 local function untilDone(predicate,seconds)
  local deadline=now+(seconds or 15)
  while now<deadline do if predicate() then return end;pump() end
  assert(predicate(),'Diamond Charm fixture timed out')
 end
 local moves,notices,warnings={}, {}, {}
 local methods={}
 local nodeMeta={}
 function nodeMeta.__index(self,key)
  if key=='CFrame' then return rawget(self,'_cf') end
  if key=='Position' then return self.CFrame.Position end
  return methods[key]
 end
 function nodeMeta.__newindex(self,key,value)
  if key=='CFrame' then
   rawset(self,'_cf',value)
   if rawget(self,'trackMoves') then table.insert(moves,{root=self,pose=value,at=now}) end
  else rawset(self,key,value) end
 end
 local function node(name,class,parent,attributes)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={},attributes=attributes or {},
   AncestryChanged=signal(),Destroying=signal(),signals={}},nodeMeta)
  if parent then table.insert(parent.children,result) end
  return result
 end
 function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
 function methods:GetChildren()
  local result={};for _,child in ipairs(self.children) do if child.Parent==self then table.insert(result,child) end end;return result
 end
 function methods:GetDescendants()
  local result={}
  for _,child in ipairs(self:GetChildren()) do
   table.insert(result,child);for _,descendant in ipairs(child:GetDescendants()) do table.insert(result,descendant) end
  end
  return result
 end
 function methods:FindFirstChild(name,recursive)
  assert(type(name)=='string')
  for _,child in ipairs(self:GetChildren()) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self:GetChildren()) do local found=child:FindFirstChild(name,true);if found then return found end end end
 end
 function methods:WaitForChild(name) return self:FindFirstChild(name) end
 function methods:FindFirstChildWhichIsA(class,recursive)
  for _,child in ipairs(self:GetChildren()) do if child:IsA(class) then return child end end
  if recursive then for _,child in ipairs(self:GetChildren()) do local found=child:FindFirstChildWhichIsA(class,true);if found then return found end end end
 end
 function methods:FindFirstChildOfClass(class) return self:FindFirstChildWhichIsA(class) end
 function methods:GetAttribute(name) return self.attributes[name] end
 function methods:GetAttributes() return table.clone(self.attributes) end
 function methods:SetAttribute(name,value) self.attributes[name]=value;if self.signals[name] then self.signals[name]:fire() end end
 function methods:GetAttributeChangedSignal(name) if not self.signals[name] then self.signals[name]=signal() end;return self.signals[name] end
 function methods:GetPropertyChangedSignal(name) return self:GetAttributeChangedSignal(name) end
 function methods:IsDescendantOf(parent) local p=self.Parent;while p do if p==parent then return true end;p=p.Parent end;return false end
 function methods:GetPivot() return self:IsA('BasePart') and self.CFrame or self.PrimaryPart.CFrame end
 function methods:GetBoundingBox() local part=self.PrimaryPart or self:FindFirstChildWhichIsA('BasePart',true);return part.CFrame,part.Size end
 function methods:GetFullName() return self.Parent and self.Parent:GetFullName()..'.'..self.Name or self.Name end
 function methods:Destroy() self.Destroying:fire();self.Parent=nil;self.AncestryChanged:fire(self,nil) end
 local workspace=node('Workspace','Workspace')
 function workspace:GetServerTimeNow() return 1700000000+now end
 local player=node('Logan','Player',nil,{})
 player.UserId=123;player.CharacterAdded=signal()
 local function newCharacter(x)
  local character=node('Character','Model',workspace)
  local root=node('HumanoidRootPart','Part',character);root.CFrame=cf(x or 0,5,0);root.Size=vector(2,2,1);root.trackMoves=true
  local humanoid=node('Humanoid','Humanoid',character);humanoid.Health=100;humanoid.HipHeight=2
  return character,root,humanoid
 end
 local character,root,humanoid=newCharacter(0)
 player.Character=character
 local originalPose=root.CFrame
 local Players={LocalPlayer=player}
 local plots=node('_Plots','Folder',workspace)
 local plot=node('Plot1','Model',plots,{OwnerUserId=123})
 local foreignPlot=node('Plot2','Model',plots,{OwnerUserId=999})
 local allTargets={}
 local function add(index,roll,attributes,parent)
  local data={ItemId='gavel-fixture',CharmItemId='1455',CharmRoll=roll,TrophyUid=uuid(index)}
  for key,value in pairs(attributes or {}) do data[key]=value end
  local model=node('Gavel '..index,'Model',parent or plot,data)
  local part=node('Handle','Part',model);part.CFrame=cf(index*10+100,5,0);part.Size=vector(4,4,4);model.PrimaryPart=part
  allTargets[uuid(index)]=model
  return model
 end
 local replicated=node('ReplicatedStorage','ReplicatedStorage')
 local events=node('Events','Folder',replicated)
 local ui=node('UI','Folder',events)
 local remote=node('CharmClaim','RemoteFunction',ui)
 local modules=node('Modules','Folder',replicated)
 local itemsModule=node('Items','ModuleScript',modules)
 local forgeModule=node('CharmForgeConfig','ModuleScript',modules)
 local charmsModule=node('Charms','ModuleScript',modules)
 local itemDefinitions={['gavel-fixture']={Name='Fixture Gavel',Trophy=true,Interactive='Trophy',Category='Trophy'}}
 local function require(module)
  if module==itemsModule then return itemDefinitions end
  if module==forgeModule then return {ClaimSeconds=3600} end
  if module==charmsModule then return {} end
  error('unexpected module required: '..module.Name)
 end
 local game={JobId='fixture-server',PlaceId=12345,GetService=function(_,name)
  if name=='Players' then return Players elseif name=='ReplicatedStorage' then return replicated elseif name=='RunService' then return RunService end
  error('unexpected service: '..tostring(name))
 end}
 local backendEnv={}
 local function getgenv() return backendEnv end
 local calls={claims={},status={},inFlight=0,peak=0}
 local blocked=false
 local reply=nil
 local claimFailure=false
 local onClaim
 function remote:InvokeServer(mode,guid)
  assert(mode=='claim' or mode=='status','invented CharmClaim mode')
  assert(type(guid)=='string' and #guid==36,'claim lacks dynamic UUID')
  if mode=='status' then table.insert(calls.status,{guid=guid,at=now});return nil end
  calls.inFlight+=1;calls.peak=math.max(calls.peak,calls.inFlight)
  assert(calls.inFlight==1,'overlapping live CharmClaim requests')
  local request={guid=guid,at=now,position=root.CFrame};table.insert(calls.claims,request)
  if onClaim then onClaim(request) end
  while blocked do task.wait(.05) end
  task.wait(.1)
  calls.inFlight-=1;request.done=now
  if claimFailure then error('temporary claim failure') end
  return reply
 end
 local screens={}
 local function install()
  local gui=node('SyndicateHub','ScreenGui',player)
  local HubDestroyed=false
  local shop={}
  local rowSpecs={}
  local function row()
   local r={};rowSpecs[r]={description={Text='',Parent=r},heading={Text='',Parent=r}};return r
  end
  local UDim2={new=function() return {} end,fromOffset=function() return {} end}
  local function section() end
  local function notify(message) table.insert(notices,message) end
  local function warn(message) table.insert(warnings,message) end
  local function connect(event,callback) return event:Connect(callback) end
  local toggleSetters={}
  local name,enabled
  local function toggle(_,label,description,default,callback)
   assert(name==nil,'unexpected extra charm toggle');name=label;enabled=default==true
   local r=row();rowSpecs[r].description.Text=description
   toggleSetters[label]=function(value,runCallback)
    if value==enabled then return true end
    enabled=value
    if runCallback~=false then callback(value) end
    return true
   end
   return r
  end
  local function getRoot() return player.Character and player.Character:FindFirstChild('HumanoidRootPart') end
  local function backendState() return false end
  local function typeof(value)
   if getmetatable(value)==cfMeta then return 'CFrame' elseif getmetatable(value)==vectorMeta then return 'Vector3' end
   return type(value)
  end
'''+automation+r'''
  local screen={
   enable=function(value) assert(name,'Diamond Charm toggle not installed');toggleSetters[name](value) end,
   enabled=function() return enabled end,
   close=function() HubDestroyed=true;gui:Destroy() end,
   gui=gui,rows=rowSpecs,
  }
  table.insert(screens,screen);return screen
 end
 local screen=install()
 return {
  add=add,plot=plot,foreignPlot=foreignPlot,plots=plots,node=node,player=player,root=root,humanoid=humanoid,
  install=install,screen=screen,screens=screens,originalPose=originalPose,backendEnv=backendEnv,
  pump=pump,runFor=runFor,untilDone=untilDone,now=function() return now end,
  calls=calls,moves=moves,notices=notices,warnings=warnings,
  blocked=function(value) blocked=value end,reply=function(value) reply=value end,
  failure=function(value) claimFailure=value end,onClaim=function(value) onClaim=value end,
  home=function() return root.CFrame end,
  move=function(x) root.CFrame=cf(x,5,0) end,
  respawn=function(x)
   humanoid.Health=0;character.Parent=nil
   character,root,humanoid=newCharacter(x);player.Character=character;player.CharacterAdded:fire(character)
  end,
  removeRemote=function() remote.Parent=nil end,
  restoreRemote=function() remote.Parent=ui end,
 }
end
local count=0
local failures={}
local function test(name,fn)
 local ok,err=pcall(fn)
 if ok then count+=1;print('PASS '..name)
 else table.insert(failures,name..': '..tostring(err));print('FAIL '..name..': '..tostring(err)) end
end
local function finished(e) return #e.calls.claims>0 and e.calls.inFlight==0 end
local function noSuccess(e)
 for _,message in ipairs(e.notices) do
  local lower=message:lower()
  assert(not lower:find('collected',1,true) and not lower:find('claimed',1,true),'unverified result presented as collected: '..message)
 end
 for _,screen in ipairs(e.screens) do
  for _,spec in pairs(screen.rows) do
   local text=spec.description.Text:lower()
   assert(not text:find('collected',1,true) and not text:find('claimed',1,true),'unverified status presented as collected: '..text)
  end
 end
end

test('visible Shop toggle claims strongest owned Diamond Charm only and restores exact pose',function()
 local e=make();e.add(1,20);e.add(2,45);e.add(3,50,nil,e.foreignPlot)
 e.screen.enable(true);e.untilDone(function() return finished(e) end)
 assert(#e.calls.claims==1 and e.calls.claims[1].guid==uuid(2),'wrong gavel selected')
 assert(e.home()==e.originalPose,'original position or orientation was not restored')
 assert(#e.calls.status==0,'unknown status schema unexpectedly used as readiness proof')
 noSuccess(e)
end)
test('cooldown on strongest never causes weaker-gavel sweep',function()
 local e=make();e.add(1,20);e.add(2,45);e.reply(false)
 e.screen.enable(true);e.runFor(20)
 assert(#e.calls.claims==1 and e.calls.claims[1].guid==uuid(2),'cooldown swept additional gavels')
 assert(e.home()==e.originalPose);noSuccess(e)
end)
test('hourly deadline survives repeated ticks and off/on toggles',function()
 local e=make();e.add(1,25);e.screen.enable(true);e.untilDone(function() return finished(e) end)
 local first=e.calls.claims[1].at
 for _=1,5 do e.screen.enable(false);e.screen.enable(true);e.runFor(.2) end
 assert(#e.calls.claims==1,'toggle restart reset hourly throttle')
 e.pump(first+3598-e.now());e.runFor(.5);assert(#e.calls.claims==1,'claimed before one hour')
 e.pump(3);e.untilDone(function() return #e.calls.claims==2 and e.calls.inFlight==0 end)
 assert(e.calls.claims[2].at-first>=3600,'hourly interval too short')
end)
test('reexecution preserves deadline and cannot create duplicate trips',function()
 local e=make();e.add(1,25);e.screen.enable(true);e.untilDone(function() return finished(e) end)
 local first=e.calls.claims[1].at
 e.screen.close();local fresh=e.install();fresh.enable(true);e.runFor(2)
 assert(#e.calls.claims==1,'new GUI forgot previous attempt')
 e.pump(first+3601-e.now());e.untilDone(function() return #e.calls.claims==2 and e.calls.inFlight==0 end)
 assert(e.calls.claims[2].at-first>=3600 and e.home()==e.originalPose)
end)
test('no own gavel waits without travelling or consuming the first attempt',function()
 local e=make();e.add(9,50,nil,e.foreignPlot);e.screen.enable(true);e.runFor(10)
 assert(#e.calls.claims==0 and #e.moves==0,'foreign/missing target caused travel')
 e.add(1,25);e.untilDone(function() return finished(e) end)
 assert(e.calls.claims[1].guid==uuid(1) and e.home()==e.originalPose)
end)
test('stock loan nested inventory and invalid rolls cannot become charm targets',function()
 local e=make()
 e.add(1,50,{IsStockItem=true});e.add(2,50,{ClubhouseLoan=true});e.add(3,0);e.add(4,.5);e.add(5,0/0)
 e.add(6,math.huge);e.add(7,50,{CharmItemId='1456'})
 local inventory=e.node('Inventory','Model',e.plot,{GUID=uuid(80)})
 e.add(8,50,nil,inventory)
 e.screen.enable(true);e.runFor(10)
 assert(#e.calls.claims==0 and #e.moves==0,'ineligible charm caused a trip')
 e.add(9,15);e.untilDone(function() return finished(e) end);assert(e.calls.claims[1].guid==uuid(9))
end)
test('plot switching clubhouse and duplicate own plots delay all travel',function()
 for _,mode in ipairs({'switching','clubhouse','duplicate'}) do
  local e=make();e.add(1,25)
  local second
  if mode=='switching' then e.player:SetAttribute('PlotSlotSwitching',true)
  elseif mode=='clubhouse' then e.player:SetAttribute('InClubhouse',true)
  else second=e.node('DuplicateOwn','Model',e.plots,{OwnerUserId=123}) end
  e.screen.enable(true);e.runFor(8);assert(#e.calls.claims==0 and #e.moves==0,mode..' did not gate target')
  e.player:SetAttribute('PlotSlotSwitching',nil);e.player:SetAttribute('InClubhouse',nil)
  if second then second.Parent=nil end
  e.untilDone(function() return finished(e) end)
 end
end)
test('TrophyUid is preferred over unrelated generic identity aliases',function()
 local e=make();e.add(1,25,{GUID=uuid(2),Guid=uuid(3)})
 e.screen.enable(true);e.untilDone(function() return finished(e) end)
 assert(e.calls.claims[1].guid==uuid(1),'claim used generic inventory identity instead of TrophyUid')
end)
test('missing TrophyUid accepts one UUID but rejects conflicting fallback UUIDs',function()
 for _,ambiguous in ipairs({false,true}) do
  local e=make();local target=e.add(1,25,{GUID=uuid(7),Guid=ambiguous and uuid(8) or uuid(7)})
  target:SetAttribute('TrophyUid',nil)
  e.screen.enable(true);e.runFor(8)
  if ambiguous then assert(#e.calls.claims==0 and #e.moves==0,'ambiguous fallback GUID authorized a claim')
  else assert(#e.calls.claims==1 and e.calls.claims[1].guid==uuid(7),'unique fallback GUID was not used') end
 end
end)
test('off restores while RPC is pending and late response cannot move again',function()
 local e=make();e.add(1,25);e.blocked(true);e.screen.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end);assert(e.home()~=e.originalPose)
 e.screen.enable(false);e.runFor(.2);assert(e.home()==e.originalPose,'off stranded character')
 e.move(700);e.blocked(false);e.runFor(2)
 assert(e.home().Position.X==700 and #e.calls.claims==1 and not e.screen.enabled(),'late completion repeated restoration')
end)
test('off during movement settling restores and prevents the claim RPC',function()
 local e=make();e.add(1,25);e.screen.enable(true)
 e.untilDone(function() return e.home()~=e.originalPose and #e.calls.claims==0 end)
 e.screen.enable(false);e.runFor(2)
 assert(e.home()==e.originalPose and #e.calls.claims==0,'cancelled settling still claimed or stranded character')
end)
test('hung claim watchdog restores and retains physical RPC lock across off/on and reexec',function()
 local e=make();e.add(1,25);e.blocked(true);e.screen.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end)
 e.untilDone(function() return e.home()==e.originalPose end,20)
 assert(e.calls.inFlight==1,'watchdog fabricated RPC completion')
 e.screen.enable(false);e.screen.enable(true);e.screen.close()
 local fresh=e.install();fresh.enable(true)
 e.pump(3700);e.runFor(2)
 assert(#e.calls.claims==1 and e.calls.inFlight==1 and e.calls.peak==1,'hung RPC overlapped after new GUI/hour')
 e.blocked(false);e.untilDone(function() return e.calls.inFlight==0 end)
 e.runFor(8);assert(e.calls.peak==1,'new attempt overlapped old physical request')
end)
test('GUI destruction restores the old living character exactly once',function()
 local e=make();e.add(1,25);e.blocked(true);e.screen.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end);e.screen.close();e.runFor(.2)
 assert(e.home()==e.originalPose,'GUI destruction stranded character')
 e.move(600);e.blocked(false);e.runFor(2)
 assert(e.home().Position.X==600 and #e.calls.claims==1)
end)
test('respawn never inherits old character saved pose',function()
 local e=make();e.add(1,25);e.blocked(true);e.screen.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end);e.respawn(900);e.screen.enable(false)
 e.blocked(false);e.runFor(3)
 assert(e.home().Position.X==900,'restored respawned character to dead character origin')
end)
test('queued target owner removal or identity changes prevent claim',function()
 for _,mode in ipairs({'owner','removed','identity'}) do
  local e=make();local target=e.add(1,25);e.screen.enable(true)
  if mode=='owner' then e.plot:SetAttribute('OwnerUserId',999)
  elseif mode=='removed' then target.Parent=nil
  else target:SetAttribute('TrophyUid',uuid(99));target:SetAttribute('CharmItemId','1456') end
  e.runFor(8)
  assert(#e.calls.claims==0 and #e.moves==0,'queued '..mode..' change still claimed or restored without travel')
 end
end)
test('pretravel target invalidation never restores a user who moved since selection',function()
 local e=make();e.add(1,25);e.screen.enable(true)
 e.move(700);local position=e.home();local movementCount=#e.moves
 e.plot:SetAttribute('OwnerUserId',999);e.runFor(3)
 assert(#e.calls.claims==0 and #e.moves==movementCount and e.home()==position,
  'rejected queued travel overwrote the user position with stale origin')
end)
test('ownership identity or stronger gavel change during settling prevents stale claim',function()
 for _,mode in ipairs({'owner','identity','stronger'}) do
  local e=make();local target=e.add(1,25);e.screen.enable(true)
  e.untilDone(function() return e.home()~=e.originalPose and #e.calls.claims==0 end)
  if mode=='owner' then e.plot:SetAttribute('OwnerUserId',999)
  elseif mode=='identity' then target:SetAttribute('TrophyUid',uuid(99))
  else e.add(2,50) end
  e.runFor(3)
  assert(#e.calls.claims==0 and e.home()==e.originalPose,'settling '..mode..' change used stale target')
 end
end)
test('missing remote waits and new remote becomes usable without toggle reset',function()
 local e=make();e.add(1,25);e.removeRemote();e.screen.enable(true);e.runFor(8)
 assert(#e.calls.claims==0 and #e.moves==0,'missing remote caused a pointless trip')
 e.restoreRemote();e.untilDone(function() return finished(e) end)
 assert(e.home()==e.originalPose)
end)
test('unknown scalar table and nil replies never announce collected diamonds',function()
 for _,mode in ipairs({'nil','true','table','string'}) do
  local e=make();e.add(1,25)
  if mode=='true' then e.reply(true) elseif mode=='table' then e.reply({ok=true,success=true,amount=25})
  elseif mode=='string' then e.reply('success') end
  e.screen.enable(true);e.untilDone(function() return finished(e) end);e.runFor(3)
  assert(#e.calls.claims==1 and e.home()==e.originalPose);noSuccess(e)
 end
end)
test('claim exception restores without hourly retry spam',function()
 local e=make();e.add(1,25);e.failure(true);e.screen.enable(true);e.runFor(20)
 assert(#e.calls.claims==1 and e.calls.inFlight==0 and e.home()==e.originalPose)
 noSuccess(e)
end)
assert(#failures==0,table.concat(failures,'\n'))
print('PASS '..count..' actual Diamond Charm integration scenarios; no live server success asserted')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'charm_claim.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
