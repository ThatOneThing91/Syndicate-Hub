"""Exercise actual Harvest Brew automation with mocked Roblox world and remotes.

python tests/test_harvest_brew.py /path/to/luau [protected-build]
python tests/test_harvest_brew.py /path/to/luau --decoded /path/to/source.lua
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau=sys.argv[1]
if len(sys.argv)>2 and sys.argv[2]=='--decoded':
    source=Path(sys.argv[3]).read_text()
else:
    build=Path(sys.argv[2]) if len(sys.argv)>2 else Path(__file__).resolve().parents[1]/'StorageHunters'
    wrapper=build.read_text()
    raw=base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"',wrapper,re.M)))
    key=b'SYNDICATE40'
    source=bytes((byte-key[i%len(key)]-(i+1)%251)%256 for i,byte in enumerate(raw)).decode()
begin=source.index('-- Thanksgiving Harvest Brew automation.')
end=source.index('-- End Thanksgiving Harvest Brew automation.',begin)
automation=source[begin:end]

harness=r'''
local function signal()
 local listeners={}
 return {
  Connect=function(_,callback)
   local connection={connected=true}
   function connection:Disconnect() self.connected=false end
   table.insert(listeners,{connection=connection,callback=callback});return connection
  end,
  fire=function(_,...)
   for _,entry in ipairs(listeners) do if entry.connection.connected then entry.callback(...) end end
  end,
 }
end
local function copy(value)
 if type(value)~='table' then return value end
 local result={};for key,child in pairs(value) do result[key]=copy(child) end;return result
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
 local position=type(x)=='table' and x or vector(x,y,z)
 return setmetatable({Position=position},cfMeta)
end
function cfMeta.__mul(a,b) return cf(a.Position+b.Position) end
function cfMeta.__sub(a,b) return cf(a.Position-b) end
function cfMeta.__index(a,key)
 if key=='LookVector' then return vector(0,0,-1) end
 if key=='RightVector' then return vector(1,0,0) end
 if key=='PointToObjectSpace' then return function(self,point) return point-self.Position end end
end
local CFrame={new=cf,lookAt=function(position) return cf(position) end,Angles=function() return cf() end}
local function make(options)
 options=options or {}
 local now=0
 local jobs={}
 local os={clock=function() return now end}
 local task={}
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
 local function runFor(seconds) local deadline=now+seconds;while now<deadline do pump() end end
 local function untilDone(predicate,seconds)
  local deadline=now+(seconds or 20)
  while now<deadline do if predicate() then return end;pump() end
  assert(predicate(),'Harvest Brew automation stalled')
 end
 local moves={}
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
   if rawget(self,'trackMoves') then table.insert(moves,{root=self,position=value.Position,at=now}) end
  else rawset(self,key,value) end
 end
 local function node(name,class,parent,attributes)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={},attributes=attributes or {},AncestryChanged=signal(),Destroying=signal(),signals={}},nodeMeta)
  if parent then table.insert(parent.children,result) end
  return result
 end
 function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
 function methods:FindFirstChild(name,recursive)
  assert(type(name)=='string')
  for _,child in ipairs(self.children) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChild(name,true);if found then return found end end end
 end
 function methods:WaitForChild(name) return self:FindFirstChild(name) end
 function methods:FindFirstChildWhichIsA(class,recursive)
  for _,child in ipairs(self.children) do if child:IsA(class) then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChildWhichIsA(class,true);if found then return found end end end
 end
 function methods:FindFirstChildOfClass(class) return self:FindFirstChildWhichIsA(class) end
 function methods:GetChildren() return table.clone(self.children) end
 function methods:GetDescendants()
  local results={}
  for _,child in ipairs(self.children) do table.insert(results,child);for _,descendant in ipairs(child:GetDescendants()) do table.insert(results,descendant) end end
  return results
 end
 function methods:GetAttribute(name) return self.attributes[name] end
 function methods:GetAttributes() return table.clone(self.attributes) end
 function methods:GetPropertyChangedSignal(name) if not self.signals[name] then self.signals[name]=signal() end;return self.signals[name] end
 function methods:IsDescendantOf(parent) local p=self.Parent;while p do if p==parent then return true end;p=p.Parent end;return false end
 function methods:GetPivot() return self:IsA('BasePart') and self.CFrame or self.PrimaryPart.CFrame end
 function methods:GetBoundingBox() local part=self.PrimaryPart or self:FindFirstChildWhichIsA('BasePart',true);return part.CFrame,part.Size end
 function methods:GetFullName() return self.Parent and self.Parent:GetFullName()..'.'..self.Name or self.Name end
 local workspace=node('Workspace','Workspace')
 function workspace:GetServerTimeNow() return now end
 local player=node('Logan','Player',nil,{UserId=123})
 player.UserId=123;player.CharacterAdded=signal()
 local function newCharacter(x)
  local character=node('Character','Model',workspace)
  local root=node('HumanoidRootPart','Part',character);root.CFrame=cf(x or 0,5,0);root.Size=vector(2,2,1);root.trackMoves=true
  local humanoid=node('Humanoid','Humanoid',character);humanoid.Health=100;humanoid.HipHeight=2
  return character,root,humanoid
 end
 local character,root,humanoid=newCharacter(0)
 player.Character=character
 local Players={LocalPlayer=player}
 local areas=node('Areas','Folder',workspace)
 local thanksgiving=node('Thanksgiving','Model',areas)
 local cauldron=node('Thanksgiving Cauldron',options.partCauldron and 'Part' or 'Model',thanksgiving)
 local interactionPart=cauldron
 if cauldron:IsA('Model') then interactionPart=node('Interaction','Part',cauldron);cauldron.PrimaryPart=interactionPart end
 interactionPart.CFrame=cf(100,5,0);interactionPart.Size=vector(6,6,6)
 local prompt=node('BrewPrompt','ProximityPrompt',interactionPart)
 prompt.ActionText='Brew';prompt.ObjectText='Thanksgiving Cauldron';prompt.Enabled=true;prompt.MaxActivationDistance=12
 local mines=node('The Mines','Model',areas)
 local wrongCauldron=node('Mixing Cauldron','Part',mines);wrongCauldron.CFrame=cf(-100,5,0);wrongCauldron.Size=vector(6,6,6)
 local replicated=node('ReplicatedStorage','ReplicatedStorage')
 local modules=node('Modules','Folder',replicated)
 local itemsModule=node('Items','ModuleScript',modules)
 local harvestId='70001'
 local items={
  [harvestId]={Name='Harvest Brew'},['70002']={Name='Harvest Brew Seeds'},
  ['70003']={Name='Crystal Brew'},['70004']={Name='Harvest Brew Potion'},
 }
 local function require(module) assert(module==itemsModule,'unexpected module required');return items end
 local events=node('Events','Folder',replicated)
 local inventoryFolder=node('Inventory','Folder',events)
 local inventoryRemote=node('GetPlayerInventory','RemoteFunction',inventoryFolder)
 local cauldronFolder=node('ThanksgivingCauldron','Folder',events)
 local brewRemote=node('Brew','RemoteFunction',cauldronFolder)
 local game={GetService=function(_,name)
  if name=='Players' then return Players elseif name=='ReplicatedStorage' then return replicated elseif name=='RunService' then return RunService end
  error('unexpected service: '..tostring(name))
 end}
 local records={}
 local aliases,reverseAliases={},{}
 local aliasSequence=0
 local function add(guid,id,quantity,shape)
  if not aliases[guid] then
   aliasSequence+=1
   aliases[guid]=string.format('%08x-0000-0000-0000-%012x',aliasSequence,aliasSequence)
   reverseAliases[aliases[guid]]=guid
  end
  guid=aliases[guid]
  records[guid]={id=tostring(id or harvestId),quantity=quantity or 1,shape=shape or 'key'}
 end
 local function snapshot()
  local entries={}
  for guid,record in pairs(records) do
   local data={ItemId=record.id,Quantity=record.quantity}
   if record.shape=='field' then data.GUID=guid;table.insert(entries,data)
   elseif record.shape=='nested' then entries[guid]={ItemData=data}
   elseif record.shape=='nestedGuid' then data.UUID=guid;table.insert(entries,{ItemData=data})
   else entries[guid]=data end
  end
  return options.envelope and {Inventory={Items=entries}} or entries
 end
 local inventoryBlocked=false
 local inventoryFailure=false
 local inventoryMalformed=false
 local inventoryPayload=nil
 local brewBlocked=false
 local brewFailure=false
 local brewResult={ok=true}
 local brewDelay=options.brewDelay or .1
 local consumeDelay=0
 local noConsume=false
 local afterBrew
 local calls={inventory=0,brew={},inFlight=0,peak=0,consumed={},inventoryReturns={}}
 local pendingProof
 function inventoryRemote:InvokeServer()
  calls.inventory+=1
  local data=snapshot();local counts={};for guid,record in pairs(records) do counts[guid]=record.quantity end
  while inventoryBlocked do task.wait(.05) end
  task.wait(.05)
  if inventoryFailure then error('temporary inventory read failure') end
  if inventoryMalformed then return nil end
  if inventoryPayload~=nil then return copy(inventoryPayload) end
  table.insert(calls.inventoryReturns,{at=now,counts=counts})
  if pendingProof and (counts[pendingProof.guid] or 0)<pendingProof.quantity then pendingProof=nil end
  return copy(data)
 end
 local function consume(guid)
  local record=assert(records[guid],'duplicate consumption')
  record.quantity-=1;table.insert(calls.consumed,guid)
  if record.quantity<=0 then records[guid]=nil end
 end
 function brewRemote:InvokeServer(guid)
  assert(type(guid)=='string' and records[guid],'Brew requires an available inventory GUID')
  assert(items[records[guid].id].Name=='Harvest Brew','consumed an unauthorized item')
  assert(not pendingProof,'sent another Brew before confirming prior inventory consumption')
  calls.inFlight+=1;calls.peak=math.max(calls.peak,calls.inFlight);assert(calls.inFlight==1,'overlapping Brew requests')
  local request={guid=guid,at=now};table.insert(calls.brew,request)
  while brewBlocked do task.wait(.05) end
  task.wait(brewDelay)
  calls.inFlight-=1;request.done=now
  if brewFailure then error('temporary Brew failure') end
  if brewResult==false or type(brewResult)=='table' and brewResult.ok==false then return brewResult end
  if not noConsume then
   pendingProof={guid=guid,quantity=records[guid].quantity}
   if consumeDelay>0 then task.delay(consumeDelay,function() consume(guid) end) else consume(guid) end
  end
  if afterBrew then afterBrew(guid) end
  return brewResult
 end
 local gui=node('SyndicateHub','ScreenGui',player)
 local HubDestroyed=false
 local event={}
 local rowSpecs={}
 local UDim2={new=function() return {} end}
 local function row() local r={};rowSpecs[r]={description={Text=''}};return r end
 local function section() end
 local notices,warnings={},{}
 local function notify(message) table.insert(notices,message) end
 local function warn(message) table.insert(warnings,message) end
 local function connect(event,callback) return event:Connect(callback) end
 local toggleSetters={}
 local toggleName,toggleValue
 local function toggle(_,name,_,default,callback)
  assert(not toggleName,'unexpected second toggle');toggleName=name;toggleValue=default==true
  toggleSetters[name]=function(value)
   if value==toggleValue then return true end
   toggleValue=value;callback(value);return true
  end
 end
 local function typeof(value)
  if getmetatable(value)==cfMeta then return 'CFrame' end
  if getmetatable(value)==vectorMeta then return 'Vector3' end
  return type(value)
 end
'''+automation+r'''
 return {
  enable=function(value) assert(toggleName,'Harvest Brew toggle missing');toggleSetters[toggleName](value) end,
  enabled=function() return toggleValue end,
  add=add,
  quantity=function(guid) guid=aliases[guid] or guid;return records[guid] and records[guid].quantity or 0 end,
  pump=pump,runFor=runFor,untilDone=function(predicate,seconds)
   local ok,err=pcall(untilDone,predicate,seconds)
   assert(ok,tostring(err)..' | inventory='..calls.inventory..', brew='..#calls.brew..', warnings='..table.concat(warnings,' / '))
  end,
  home=function() return player.Character and player.Character:FindFirstChild('HumanoidRootPart').Position.X end,
  inventoryFailure=function(value) inventoryFailure=value end,
  inventoryMalformed=function(value) inventoryMalformed=value end,
  inventoryPayload=function(value) inventoryPayload=value end,
  inventoryBlocked=function(value) inventoryBlocked=value end,
  brewBlocked=function(value) brewBlocked=value end,
  brewFailure=function(value) brewFailure=value end,
  brewResult=function(value) brewResult=value end,
  consumeDelay=function(value) consumeDelay=value end,
  noConsume=function(value) noConsume=value end,
  afterBrew=function(callback) afterBrew=callback and function(guid) callback(reverseAliases[guid] or guid) end or nil end,
  move=function(x) player.Character:FindFirstChild('HumanoidRootPart').CFrame=cf(x,5,0) end,
  respawn=function(x)
   humanoid.Health=0;character.Parent=nil
   local new,newRoot,newHumanoid=newCharacter(x)
   player.Character=new;character=new;root=newRoot;humanoid=newHumanoid;player.CharacterAdded:fire(new)
  end,
  close=function() HubDestroyed=true;gui.Destroying:fire();gui.Parent=nil;gui.AncestryChanged:fire(gui,nil) end,
  removeCauldron=function() thanksgiving.children={};cauldron.Parent=nil end,
  multipleCauldrons=function()
   thanksgiving.children={}
   local group=node('Cauldrons','Folder',thanksgiving)
   cauldron.Parent=group;table.insert(group.children,cauldron)
   local other=node('Second Cauldron','Model',group)
   local part=node('Interaction','Part',other);part.CFrame=cf(150,5,0);part.Size=vector(6,6,6);other.PrimaryPart=part
   local otherPrompt=node('BrewPrompt','ProximityPrompt',part);otherPrompt.ActionText='Brew';otherPrompt.Enabled=true
  end,
  calls=calls,moves=moves,notices=notices,warnings=warnings,
 }
end
local tests=0
local failures={}
local function test(name,fn)
 local ok,err=pcall(fn)
 if ok then tests+=1;print('PASS '..name)
 else table.insert(failures,name..': '..tostring(err));print('FAIL '..name..': '..tostring(err)) end
end

test('drains exact Harvest Brew GUIDs from key, field and nested shapes serially',function()
 local e=make({envelope=true})
 e.add('guid-key',nil,1,'key');e.add('guid-field',nil,1,'field');e.add('guid-nested',nil,1,'nested');e.add('guid-nested-guid',nil,1,'nestedGuid')
 e.add('seed-guid','70002');e.add('other-brew-guid','70003');e.add('near-name-guid','70004')
 e.enable(true);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==4 and #e.calls.brew==4 and e.calls.peak==1)
 assert(e.quantity('seed-guid')==1 and e.quantity('other-brew-guid')==1 and e.quantity('near-name-guid')==1)
 assert(e.home()==0,'did not restore original position after empty inventory')
end)
test('confirmed empty starts off without consuming or travelling',function()
 local e=make();e.add('other','70003');e.enable(true);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.brew==0 and e.home()==0 and #e.moves==0)
end)
test('inventory read errors and nil responses are not treated as empty',function()
 for _,mode in ipairs({'error','nil'}) do
  local e=make();e.add('brew-1')
  if mode=='error' then e.inventoryFailure(true) else e.inventoryMalformed(true) end
  e.enable(true);e.runFor(3)
  assert(e.enabled() and #e.calls.brew==0 and e.home()==0,'read failure disabled or travelled')
  e.inventoryFailure(false);e.inventoryMalformed(false)
  e.untilDone(function() return not e.enabled() end)
  assert(#e.calls.consumed==1 and e.home()==0)
 end
end)
test('wrapped loading metadata cannot masquerade as confirmed empty inventory',function()
 local e=make();e.add('waiting-brew');e.inventoryPayload({Inventory={Status='loading'}})
 e.enable(true);e.runFor(3)
 assert(e.enabled() and #e.calls.brew==0 and #e.moves==0,'wrapped metadata was treated as empty')
 e.inventoryPayload(nil);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==1 and e.home()==0)
end)
test('stacked GUID consumption waits for authoritative quantity decrement',function()
 local e=make();e.add('stack-guid',nil,2,'nested');e.consumeDelay(.8)
 e.enable(true);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.brew==2 and #e.calls.consumed==2 and e.calls.brew[2].at-e.calls.brew[1].done>=.8)
 assert(e.home()==0)
end)
test('new stock arriving during the active run is included before auto-off',function()
 local e=make();e.add('first')
 e.afterBrew(function(guid) if guid=='first' then e.add('arrived-later',nil,1,'field') end end)
 e.enable(true);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==2 and e.quantity('arrived-later')==0 and e.home()==0)
end)
test('ambiguous Brew reply advances only after inventory confirms consumption',function()
 local e=make();e.add('ambiguous-one');e.add('ambiguous-two');e.brewResult(nil);e.consumeDelay(.6)
 e.enable(true);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==2 and #e.calls.brew==2 and e.home()==0)
end)
test('part cauldron and its prompt are supported',function()
 local e=make({partCauldron=true});e.add('brew-part');e.enable(true);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==1 and e.home()==0)
end)
test('manual off returns while Brew is pending and late return cannot teleport again',function()
 local e=make();e.add('pending');e.brewBlocked(true);e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end);assert(e.home()~=0)
 e.enable(false);e.runFor(.2);assert(e.home()==0,'off did not restore during pending RPC')
 e.move(40);e.brewBlocked(false);e.runFor(2)
 assert(e.home()==40 and #e.calls.brew==1 and not e.enabled(),'old completion moved character or kept brewing')
end)
test('manual off during movement settling prevents the first Brew request',function()
 local e=make();e.add('settling');e.enable(true)
 e.untilDone(function() return e.home()~=0 and #e.calls.brew==0 end)
 e.enable(false);e.runFor(1)
 assert(e.home()==0 and #e.calls.brew==0 and e.quantity('settling')==1,'cancelled settle still submitted Brew')
end)
test('GUI close returns while Brew is pending',function()
 local e=make();e.add('pending');e.brewBlocked(true);e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end);e.close();e.runFor(.2)
 assert(e.home()==0,'GUI close stranded character')
 e.brewBlocked(false);e.runFor(1);assert(#e.calls.brew==1 and e.home()==0)
end)
test('watchdog returns home while a Brew invocation remains hung',function()
 local e=make();e.add('pending');e.brewBlocked(true);e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end)
 e.untilDone(function() return e.home()==0 end,15)
 assert(e.calls.inFlight==1 and #e.calls.brew==1,'watchdog overlapped or abandoned RPC lock')
 e.runFor(3);assert(#e.calls.brew==1 and e.home()==0)
 e.enable(false);e.brewBlocked(false);e.runFor(1)
end)
test('watchdog returns home if the post-Brew inventory read hangs',function()
 local e=make();e.add('one');e.add('two')
 e.afterBrew(function() e.inventoryBlocked(true) end)
 e.enable(true);e.untilDone(function() return #e.calls.consumed==1 end)
 e.untilDone(function() return e.home()==0 end,15)
 assert(#e.calls.brew==1,'hung inventory read allowed another Brew')
 e.enable(false);e.inventoryBlocked(false);e.runFor(1)
 assert(e.home()==0 and #e.calls.brew==1)
end)
test('respawn is not moved to a dead character saved position',function()
 local e=make();e.add('pending');e.brewBlocked(true);e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end);e.respawn(250);e.enable(false)
 e.brewBlocked(false);e.runFor(2)
 assert(e.home()==250,'restored new character to old origin')
end)
test('quick off/on retains the RPC lock and captures the new original position',function()
 local e=make();e.add('one');e.add('two');e.brewBlocked(true);e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end)
 e.enable(false);e.move(50);e.enable(true);e.runFor(.5)
 assert(#e.calls.brew==1 and e.calls.peak==1,'new run overlapped the old Brew RPC')
 e.brewBlocked(false);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==2 and e.calls.peak==1 and e.home()==50,'new run lost its original position')
end)
test('old hung RPC still expires a re-enabled run and blocks further enable until it exits',function()
 local e=make();e.add('one');e.add('two');e.brewBlocked(true);e.enable(true)
 e.untilDone(function() return e.calls.inFlight==1 end)
 e.enable(false);e.move(50);e.enable(true)
 e.untilDone(function() return not e.enabled() end,15)
 assert(e.calls.inFlight==1 and #e.calls.brew==1 and e.home()==50,'old hung RPC bypassed watchdog or moved new origin')
 e.enable(true);e.runFor(.3)
 assert(not e.enabled() and #e.calls.brew==1,'expired physical RPC allowed re-enable')
 e.brewBlocked(false);e.runFor(1);e.enable(true)
 e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==2 and e.calls.peak==1 and e.home()==50)
end)
test('Brew exception returns home without treating remaining stock as empty',function()
 local e=make();e.add('retry-brew');e.brewFailure(true);e.enable(true)
 e.untilDone(function() return #e.calls.brew>0 and e.calls.inFlight==0 and e.home()==0 end)
 assert(e.enabled() and e.quantity('retry-brew')==1,'Brew error falsely completed the toggle')
 e.brewFailure(false);e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==1 and e.home()==0)
end)
test('inventory error after travel returns home and keeps the toggle recoverable',function()
 local e=make();e.add('first');e.add('second')
 e.afterBrew(function() e.inventoryFailure(true) end)
 e.enable(true);e.untilDone(function() return #e.calls.consumed==1 end)
 e.untilDone(function() return e.home()==0 end,15)
 assert(e.enabled() and #e.calls.brew==1,'read error after Brew was treated as empty or allowed another GUID')
 e.inventoryFailure(false);e.afterBrew(nil)
 e.untilDone(function() return not e.enabled() end)
 assert(#e.calls.consumed==2 and e.home()==0)
end)
test('missing Thanksgiving cauldron cannot redirect brewing to another area',function()
 local e=make();e.add('one');e.removeCauldron();e.enable(true);e.runFor(5)
 assert(e.enabled() and #e.calls.brew==0 and e.home()==0 and #e.moves==0)
 e.enable(false)
end)
test('a grouping folder cannot hide multiple physical cauldron candidates',function()
 local e=make();e.add('one');e.multipleCauldrons();e.enable(true);e.runFor(5)
 assert(e.enabled() and #e.calls.brew==0 and #e.moves==0 and e.home()==0,'ambiguous grouped cauldrons authorized travel')
 e.enable(false)
end)
assert(#failures==0,table.concat(failures,'\n'))
print('PASS '..tests..' actual Harvest Brew lifecycle and inventory scenarios')
'''
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory)/'harvest_brew.luau'
    path.write_text(harness)
    subprocess.run([luau,str(path)],check=True)
