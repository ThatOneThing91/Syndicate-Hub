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
 local moves,notices,warnings,promptCalls={}, {}, {}, {}
 local onPrompt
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
 local function addPrompt(model,name,actionText,enabled)
  local attachment=node('CharmAttachment','Attachment',model.PrimaryPart)
  attachment.WorldPosition=model.PrimaryPart.Position
  attachment.WorldCFrame=model.PrimaryPart.CFrame
  local prompt=node(name,'ProximityPrompt',attachment)
  prompt.ActionText=actionText or '';prompt.ObjectText=model.Name
  prompt.Enabled=enabled~=false;prompt.HoldDuration=0;prompt.MaxActivationDistance=12
  return prompt
 end
 local function fireproximityprompt(prompt)
  assert(prompt:IsA('ProximityPrompt') and prompt.Enabled~=false,'fired an invalid charm prompt')
  local call={prompt=prompt,at=now,position=root.CFrame}
  table.insert(promptCalls,call)
  if onPrompt then onPrompt(call) end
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
 local backendEnv=options.backendEnv or {}
 local function getgenv() return backendEnv end
 local calls={claims={},status={},inFlight=0,peak=0}
 local blocked=false
 local reply=nil
 local statusReply,statusHook
 local claimFailure=false
 local onClaim
 function remote:InvokeServer(mode,guid)
  assert(mode=='claim' or mode=='status','invented CharmClaim mode')
  assert(type(guid)=='string' and #guid==36,'claim lacks dynamic UUID')
  if mode=='status' then
   local request={guid=guid,at=now,position=root.CFrame}
   table.insert(calls.status,request)
   if statusHook then return statusHook(request,#calls.status) end
   return statusReply
  end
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
  add=add,addPrompt=addPrompt,plot=plot,foreignPlot=foreignPlot,plots=plots,node=node,player=player,root=root,humanoid=humanoid,
  install=install,screen=screen,screens=screens,originalPose=originalPose,backendEnv=backendEnv,
  pump=pump,runFor=runFor,untilDone=untilDone,wait=task.wait,now=function() return now end,
  calls=calls,moves=moves,notices=notices,warnings=warnings,promptCalls=promptCalls,
  blocked=function(value) blocked=value end,reply=function(value) reply=value end,
  statusReply=function(value) statusReply=value end,statusHook=function(value) statusHook=value end,
  failure=function(value) claimFailure=value end,onClaim=function(value) onClaim=value end,
  onPrompt=function(value) onPrompt=value end,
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
local function idle(e)
 local ledger=e.backendEnv.__SyndicateCharmClaimLedgerV1
 ledger=ledger and ledger['123']
 return e.calls.inFlight==0 and (not ledger or ledger.pending==nil)
end
local function finished(e) return #e.calls.claims>0 and idle(e) end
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
 for _,request in ipairs(e.calls.status) do assert(request.guid==uuid(2),'status probe targeted a weaker or foreign gavel') end
 noSuccess(e)
end)
test('cooldown on strongest never causes weaker-gavel sweep',function()
 local e=make();e.add(1,20);e.add(2,45);e.reply(false)
 e.screen.enable(true);e.runFor(20)
 assert(#e.calls.claims==1 and e.calls.claims[1].guid==uuid(2),'cooldown swept additional gavels')
 assert(e.home()==e.originalPose);noSuccess(e)
end)
test('hourly deadline survives repeated ticks and off/on toggles',function()
 local e=make();e.add(1,25);e.reply(true);e.screen.enable(true);e.untilDone(function() return finished(e) end)
 local first=e.calls.claims[1].at
 for _=1,5 do e.screen.enable(false);e.screen.enable(true);e.runFor(.2) end
 assert(#e.calls.claims==1,'toggle restart reset hourly throttle')
 e.pump(first+3598-e.now());e.runFor(.5);assert(#e.calls.claims==1,'claimed before one hour')
 e.pump(3);e.untilDone(function() return #e.calls.claims==2 and idle(e) end)
 assert(e.calls.claims[2].at-first>=3600,'hourly interval too short')
end)
test('reexecution preserves deadline and cannot create duplicate trips',function()
 local e=make();e.add(1,25);e.reply(true);e.screen.enable(true);e.untilDone(function() return finished(e) end)
 local first=e.calls.claims[1].at
 e.screen.close();local fresh=e.install();fresh.enable(true);e.runFor(2)
 assert(#e.calls.claims==1,'new GUI forgot previous attempt')
 e.pump(first+3601-e.now());e.untilDone(function() return #e.calls.claims==2 and idle(e) end)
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
test('unknown scalar table and nil replies never announce collected diamonds or wait an hour',function()
 for _,mode in ipairs({'nil','table','string','conflict'}) do
  local e=make();e.add(1,25)
  if mode=='table' then e.reply({amount=25}) elseif mode=='conflict' then e.reply({ok=true,success=false})
  elseif mode=='string' then e.reply('success') end
  e.screen.enable(true);e.untilDone(function() return finished(e) end);e.runFor(3)
  assert(#e.calls.claims==1 and e.home()==e.originalPose);noSuccess(e)
  local first=e.calls.claims[1].at
  e.untilDone(function() return #e.calls.claims==2 and idle(e) end,35)
  local gap=e.calls.claims[2].at-first
  assert(gap>=30 and gap<=35,'unconfirmed result did not use bounded short retry: '..gap)
  assert(e.home()==e.originalPose);noSuccess(e)
 end
end)
test('claim exception restores and retries after the short delay without retry spam',function()
 local e=make();e.add(1,25);e.failure(true);e.screen.enable(true);e.runFor(20)
 assert(#e.calls.claims==1 and e.calls.inFlight==0 and e.home()==e.originalPose)
 e.untilDone(function() return #e.calls.claims==2 and idle(e) end,15)
 assert(e.calls.claims[2].at-e.calls.claims[1].at>=30 and e.home()==e.originalPose)
 noSuccess(e)
end)
test('rejected claims retain a short deadline across toggles and reexecution',function()
 local e=make();e.add(1,20);e.add(2,45);e.reply(false)
 e.screen.enable(true);e.untilDone(function() return finished(e) end)
 local first=e.calls.claims[1].at
 for _=1,5 do e.screen.enable(false);e.screen.enable(true);e.runFor(.2) end
 assert(#e.calls.claims==1,'rejected claim toggle restart caused immediate repeat')
 e.runFor(26);e.screen.close();local fresh=e.install();fresh.enable(true);e.runFor(1)
 assert(#e.calls.claims==1,'reexecution forgot rejected attempt retry deadline')
 e.untilDone(function() return #e.calls.claims==2 and idle(e) end,8)
 assert(e.calls.claims[2].guid==uuid(2),'retry swept a weaker gavel')
 local gap=e.calls.claims[2].at-first
 assert(gap>=30 and gap<=35,'rejected claim was delayed for an hour: '..gap)
 assert(e.home()==e.originalPose);noSuccess(e)
end)
test('a rejected claim can recover and only then starts the hourly wait',function()
 local e=make();e.add(1,25);e.reply(false)
 e.screen.enable(true);e.untilDone(function() return finished(e) end)
 e.reply(true)
 e.untilDone(function() return #e.calls.claims==2 and idle(e) end,35)
 local accepted=e.calls.claims[2].done
 e.runFor(35);assert(#e.calls.claims==2,'confirmed claim kept the rejection retry cadence')
 e.screen.enable(false);e.screen.enable(true);e.runFor(1);assert(#e.calls.claims==2)
 e.pump(accepted+3598-e.now());e.runFor(.2);assert(#e.calls.claims==2,'confirmed cooldown ended early')
 e.pump(3);e.untilDone(function() return #e.calls.claims==3 and idle(e) end)
 assert(e.calls.claims[3].at-accepted>=3600,'hourly wait did not start from confirmed success')
end)
test('late confirmed reply preserves hourly cooldown across cancellation and reexecution',function()
 local e=make();e.add(1,25);e.reply(true);e.blocked(true)
 e.screen.enable(true);e.untilDone(function() return e.calls.inFlight==1 end)
 e.screen.enable(false);e.screen.close();local fresh=e.install();fresh.enable(true)
 e.runFor(2);assert(#e.calls.claims==1,'new GUI overlapped the pending request')
 e.blocked(false);e.untilDone(function() return e.calls.inFlight==0 end)
 local accepted=e.calls.claims[1].done
 e.runFor(35);assert(#e.calls.claims==1,'late confirmed reply was forgotten by the new GUI')
 e.pump(accepted+3598-e.now());e.runFor(.2);assert(#e.calls.claims==1)
 e.pump(3);e.untilDone(function() return #e.calls.claims==2 and idle(e) end)
 assert(e.calls.claims[2].at-accepted>=3600 and e.home()==e.originalPose)
end)
test('prompt claim stays on the strongest own gavel and confirmed readiness change avoids duplicate claim',function()
 local e=make()
 local weak=e.add(1,20);local strong=e.add(2,45);local foreign=e.add(3,50,nil,e.foreignPlot)
 e.addPrompt(weak,'DiamondCharmClaim','Claim Diamonds')
 local selected=e.addPrompt(strong,'DiamondCharmClaim','Claim Diamonds')
 e.addPrompt(foreign,'DiamondCharmClaim','Claim Diamonds')
 e.statusHook(function(request)
  assert(request.guid==uuid(2),'read another gavel while claiming strongest')
  return {Ready=#e.promptCalls==0}
 end)
 e.screen.enable(true)
 e.untilDone(function() return #e.promptCalls==1 and e.home()==e.originalPose end)
 assert(e.promptCalls[1].prompt==selected and #e.calls.claims==0,'prompt confirmation was followed by a duplicate direct claim')
 e.runFor(35);assert(#e.promptCalls==1 and #e.calls.claims==0,'confirmed prompt stayed on short retry cadence')
 e.screen.enable(false);e.screen.enable(true);e.runFor(2);assert(#e.promptCalls==1)
end)
test('countdown prompt blocks trips and claim transition confirms without response schema',function()
 local e=make();local target=e.add(1,25)
 local prompt=e.addPrompt(target,'CharmClaimPrompt','Ready in 60 minutes')
 e.statusReply({});e.screen.enable(true);e.runFor(65)
 assert(#e.moves==0 and #e.promptCalls==0 and #e.calls.claims==0,'countdown caused travel')
 prompt.ActionText='Collect'
 e.onPrompt(function() prompt.ActionText='Ready in 60 minutes' end)
 e.untilDone(function() return #e.promptCalls==1 and idle(e) end,35)
 assert(e.home()==e.originalPose and #e.calls.claims==0)
 e.runFor(65);assert(#e.promptCalls==1,'collected charm retried')
 e.screen.enable(false);e.screen.enable(true);e.runFor(35)
 assert(#e.promptCalls==1,'toggle bypassed countdown')
end)
test('only an enabled explicit charm claim prompt can be fired',function()
 local e=make();local target=e.add(1,25)
 e.addPrompt(target,'Talk','Talk')
 e.addPrompt(target,'RemoveDiamondCharm','Remove Diamond Charm')
 e.addPrompt(target,'ForgeDiamondCharm','Claim Diamond Charm Forge')
 e.addPrompt(target,'DiamondCharmClaim','Claim Diamonds',false)
 e.reply(true);e.screen.enable(true);e.untilDone(function() return finished(e) end)
 assert(#e.promptCalls==0,'unrelated disabled or destructive charm prompt fired')
 assert(#e.calls.claims==1 and e.calls.claims[1].guid==uuid(1))
end)
test('unchanged prompt readiness falls back to one direct claim for the same gavel',function()
 local e=make();local target=e.add(1,25)
 local prompt=e.addPrompt(target,'DiamondCharmClaim','Claim Diamonds')
 e.statusReply({Ready=true});e.reply(true)
 e.screen.enable(true);e.untilDone(function() return finished(e) end)
 assert(#e.promptCalls==1 and e.promptCalls[1].prompt==prompt)
 assert(#e.calls.claims==1 and e.calls.claims[1].guid==uuid(1),'prompt fallback duplicated or changed gavel')
 assert(e.calls.claims[1].at>e.promptCalls[1].at and e.home()==e.originalPose)
end)
test('a fired prompt with unknown status cannot create a one-hour success deadline',function()
 for _,afterNotReady in ipairs({false,true}) do
  local e=make();local target=e.add(1,25)
  e.addPrompt(target,'DiamondCharmClaim','Claim Diamonds')
  e.statusHook(function()
   if afterNotReady and #e.promptCalls>0 then return {Ready=false} end
   return nil
  end)
  e.screen.enable(true)
  e.untilDone(function() return #e.promptCalls==1 and idle(e) end)
  assert(#e.calls.claims==0 and e.home()==e.originalPose,'unknown prompt result triggered a second independent claim path')
  noSuccess(e)
  -- Let the next preflight be unknown again; false before travel correctly
  -- waits without a trip and is covered separately.
  e.statusHook(function() return nil end)
  e.untilDone(function() return #e.promptCalls==2 and idle(e) end,35)
  assert(#e.calls.claims==0 and e.promptCalls[2].at-e.promptCalls[1].at>=30)
  noSuccess(e)
 end
end)
test('a failed prompt activation permits one direct claim for that same target',function()
 local e=make();local target=e.add(1,25)
 e.addPrompt(target,'DiamondCharmClaim','Claim Diamonds')
 e.onPrompt(function() error('prompt activation unavailable') end)
 e.reply(true);e.screen.enable(true);e.untilDone(function() return finished(e) end)
 assert(#e.promptCalls==1 and #e.calls.claims==1 and e.calls.claims[1].guid==uuid(1))
 assert(e.home()==e.originalPose)
end)
test('ownership changing after the prompt prevents the direct fallback claim',function()
 local e=make();local target=e.add(1,25)
 e.addPrompt(target,'DiamondCharmClaim','Claim Diamonds');e.statusReply({Ready=true})
 e.onPrompt(function() e.plot:SetAttribute('OwnerUserId',999) end)
 e.screen.enable(true);e.runFor(3)
 assert(#e.promptCalls==1 and #e.calls.claims==0,'stale ownership allowed a post-prompt claim')
 assert(e.home()==e.originalPose,'changed ownership left character at the gavel')
end)
test('an old unconfirmed hourly ledger is migrated without preserving a false success wait',function()
 local ledger={lastAttemptAt=1700001000,nextAttemptAt=1700004600}
 local e=make({backendEnv={__SyndicateCharmClaimLedgerV1={['123']=ledger}}})
 e.add(1,25);e.reply(true);e.screen.enable(true)
 e.untilDone(function() return finished(e) end,10)
 assert(#e.calls.claims==1 and e.home()==e.originalPose,'legacy failed-attempt hour was kept')
end)
test('a hanging status probe retains the physical lease through timeout and reexecution',function()
 local e=make();local target=e.add(1,25);local hold=true
 e.addPrompt(target,'DiamondCharmClaim','Claim Diamonds')
 e.statusHook(function() while hold do e.wait(.05) end;return nil end)
 e.screen.enable(true);e.untilDone(function() return #e.calls.status==1 end)
 e.untilDone(function() return e.home()==e.originalPose end,20)
 e.screen.close();local fresh=e.install();fresh.enable(true)
 e.pump(3700);e.runFor(2)
 assert(#e.calls.status==1 and #e.calls.claims==0 and #e.promptCalls==0,'pending status probe allowed an overlapping trip')
 hold=false;e.runFor(2)
 assert(#e.calls.claims==0 and #e.promptCalls==0,'cancelled status completion still fired a claim')
end)
test('status-rejected TrophyUid is replaced only by one eligible own-model identity',function()
 for _,mode in ipairs({'one-alternative','all-rejected','ambiguous-alternatives'}) do
  local e=make();local attributes={GUID=uuid(7)}
  if mode=='ambiguous-alternatives' then attributes.Guid=uuid(8) end
  local target=e.add(1,25,attributes)
  e.statusHook(function(request)
   if request.guid==uuid(1) or mode=='all-rejected' then return {ok=false,reason='invalid'} end
   return nil
  end)
  e.reply(true);e.screen.enable(true);e.runFor(3)
  if mode=='one-alternative' then
   assert(#e.calls.claims==1 and e.calls.claims[1].guid==uuid(7),'reused rejected TrophyUid or failed to select its unique alternative')
   assert(e.home()==e.originalPose)
  else
   assert(#e.calls.claims==0 and #e.promptCalls==0 and #e.moves==0,'rejected or ambiguous identities authorized a claim trip')
  end
 end
end)
test('a not-ready alias does not block the unknown preferred gavel identity',function()
 local e=make();e.add(1,25,{GUID=uuid(7)})
 e.statusHook(function(request)
  if request.guid==uuid(7) then return {Ready=false} end
  return nil
 end)
 e.reply(true);e.screen.enable(true);e.untilDone(function() return finished(e) end)
 assert(#e.calls.claims==1 and e.calls.claims[1].guid==uuid(1),'not-ready secondary alias blocked the preferred identity')
end)
test('a fully not-ready strongest gavel waits without visiting a weaker ready gavel',function()
 local e=make();e.add(1,20);e.add(2,45)
 e.statusHook(function(request) return {Ready=request.guid==uuid(1)} end)
 e.screen.enable(true);e.runFor(3)
 assert(#e.calls.claims==0 and #e.promptCalls==0 and #e.moves==0,'known not-ready gavel caused a pointless claim trip')
 for _,request in ipairs(e.calls.status) do assert(request.guid==uuid(2),'checked a weaker gavel') end
end)
assert(#failures==0,table.concat(failures,'\n'))
print('PASS '..count..' actual Diamond Charm integration scenarios; no live server success asserted')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'charm_claim.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
