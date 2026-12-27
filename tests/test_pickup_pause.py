"""Run actual outside-auction pause helpers against scoped, rotated world geometry.

python tests/test_pickup_pause.py /path/to/luau [protected-build]
python tests/test_pickup_pause.py /path/to/luau --decoded /path/to/source.lua
python tests/test_pickup_pause.py /path/to/luau --patch /path/to/pickup_pause_patch.py
The --patch mode reads literal fragments with ast; it never executes the patch.
"""
import ast
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau = sys.argv[1]
mode = sys.argv[2] if len(sys.argv) > 2 else None
if mode == '--patch':
    module = ast.parse(Path(sys.argv[3]).read_text())
    fragments = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in module.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in ('HELPERS', 'ENSURE', 'WATCHER')
    }
    source = fragments['HELPERS'] + '\n' + fragments['ENSURE'] + 'local function TeleportToBidEntrySquare()\n'
    if 'WATCHER' in fragments:
        source += fragments['WATCHER'] + '\nStartPauseAuctionWatcher()\n'
elif mode == '--decoded':
    source = Path(sys.argv[3]).read_text()
else:
    build = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / 'StorageHunters'
    wrapper = build.read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte - key[i % len(key)] - (i + 1) % 251) % 256 for i, byte in enumerate(raw)).decode()

start = source.index('-- Auto pickup pause staging:')
end = source.index('-- End auto pickup pause staging.', start)
helpers = source[start:end]
box_checks = ''
box_teleport = ''
if 'ThisHubInstance.AtLostFound = function(' in source:
    start = source.index('ThisHubInstance.AtLostFound = function(')
    box_checks = source[start:source.index('ThisHubInstance.GetLostFoundArea = function(', start)]
    box_teleport = source[source.index('local function TeleportToSelectedLostFound('):start]
visibility = ''
if 'ThisHubInstance.AuctionGuiVisible = function(' in source:
    start = source.index('ThisHubInstance.AuctionGuiVisible = function(')
    visibility = source[start:source.index('local function GetAuctionContainer()', start)]
start = source.index('ThisHubInstance.EnsureBidPosition = function(')
end = source.index('local function TeleportToBidEntrySquare()', start)
ensure = source[start:end]
next_garage = ''
if 'local function GetNextGarageAfter(currentGarage)' in source:
    start = source.index('local function GetNextGarageAfter(currentGarage)')
    next_garage = source[start:source.index('local function TeleportToSelectedLostFound(', start)]
watcher = ''
pause_api = ''
if 'local function StartPauseAuctionWatcher()\n' in source:
    start = source.index('local function StartPauseAuctionWatcher()\n')
    end = source.index('\nStartPauseAuctionWatcher()', start)
    watcher = source[start:end]
    support = source.find('ThisHubInstance.IsAuctionPauseSupported = function()')
    if support >= 0:
        pause_api = source[support:source.index('-- Auto pickup pause staging:', support)]
shared_bid = ''
auto_bid = ''
minimum_bid = ''
if '-- Minimum starting bid:' in source:
    start = source.index('-- Minimum starting bid:')
    minimum_bid = source[start:source.index('-- With both filters enabled,', start)]
if '-- Shared perfect-zone auction bidding.' in source:
    start = source.index('-- Shared perfect-zone auction bidding.')
    end = source.index('-- End shared perfect-zone auction bidding.', start)
    shared_bid = source[start:end]
    if 'local AutoBidLoopRunning' in source[end:]:
        start = source.index('local AutoBidLoopRunning', end)
        auto_bid = source[start:source.index('ThisHubInstance.SetAutoBid = function', start)]

# Register the real backend callbacks so late enables exercise their worker
# lifecycle wiring, rather than merely changing a mock state field.
toggle_registrations = ''
pause_title = ''.join('\\%03d' % ord(char) for char in 'Pause Auction')
toggle_start = re.search(r'(?m)^CreateToggle\(\s*FarmingPage,\s*"' + re.escape(pause_title) + r'"\s*,', source)
pickup_start = source.find('CreateToggle(FarmingPage, "Auto Pickup Won Items", "AutoPickupWonItems",')
if toggle_start and pickup_start >= 0:
    toggle_end = source.index('\nend)', pickup_start) + len('\nend)')
    toggle_registrations = source[toggle_start.start():toggle_end]
if mode != '--patch' and not toggle_registrations:
    raise ValueError('Could not extract the actual pause, Lost & Found, and pickup toggle callbacks')

harness = r'''
local vectorMeta={}
local function vector(x,y,z) return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},vectorMeta) end
function vectorMeta.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vectorMeta.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vectorMeta.__mul(a,b)
 if type(a)=='number' then a,b=b,a end
 return vector(a.X*b,a.Y*b,a.Z*b)
end
function vectorMeta.__index(a,key)
 if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end
 if key=='Unit' then local length=a.Magnitude;assert(length>0);return vector(a.X/length,a.Y/length,a.Z/length) end
 if key=='Dot' then return function(left,right) return left.X*right.X+left.Y*right.Y+left.Z*right.Z end end
end
local Vector3={new=vector}
local function frame(at,yaw)
 yaw=yaw or 0
 return {Position=at,RightVector=vector(math.cos(yaw),0,-math.sin(yaw)),
  UpVector=vector(0,1,0),LookVector=vector(-math.sin(yaw),0,-math.cos(yaw))}
end
local function rotatedFrame(at,angles)
 local ax,ay,az=angles[1],angles[2],angles[3]
 local function rotate(value)
  local x,y,z=value.X,value.Y,value.Z
  y,z=y*math.cos(ax)-z*math.sin(ax),y*math.sin(ax)+z*math.cos(ax)
  x,z=x*math.cos(ay)+z*math.sin(ay),-x*math.sin(ay)+z*math.cos(ay)
  x,y=x*math.cos(az)-y*math.sin(az),x*math.sin(az)+y*math.cos(az)
  return vector(x,y,z)
 end
 return {Position=at,RightVector=rotate(vector(1,0,0)),UpVector=rotate(vector(0,1,0)),
  LookVector=rotate(vector(0,0,-1))}
end
local CFrame={new=function(at,toward)
 local result=frame(at)
 if toward then
  local direction=(toward-at).Unit
  result.LookVector=direction;result.RightVector=vector(-direction.Z,0,direction.X)
 end
 return result
end}
local function typeof(value) return type(value)=='table' and value.ClassName and 'Instance' or type(value) end
local function close(a,b) return math.abs(a-b)<.00001 end
local function signal()
 local listeners={}
 local result={}
 function result:Connect(callback)
  local connection={Connected=true}
  listeners[connection]=callback
  function connection:Disconnect() self.Connected=false;listeners[self]=nil end
  return connection
 end
 function result:Fire(...)
  local pending={}
  for connection,callback in pairs(listeners) do pending[#pending+1]={connection,callback} end
  for _,entry in ipairs(pending) do if entry[1].Connected then entry[2](...) end end
 end
 function result:Count()
  local count=0;for _ in pairs(listeners) do count+=1 end;return count
 end
 return result
end
local function fixture(options)
 options=options or {}
 local methods={}
 local moves={}
 local nodes={}
 local uiScans,uiLookups=0,0
 local nodeMeta={__index=function(self,key)
  if key=='Position' then return self._cf and self._cf.Position or vector() end
  if key=='CFrame' then return self._cf end
  if key=='Text' then return rawget(self,'_text') end
  return methods[key]
 end,__newindex=function(self,key,value)
  if key=='CFrame' then rawset(self,'_cf',value);if self.trackMoves then table.insert(moves,value.Position) end
  elseif key=='Text' then
   local previous=rawget(self,'_text');rawset(self,'_text',value)
   local changed=self.propertySignals.Text
   if previous~=value and changed then changed:Fire() end
  else rawset(self,key,value) end
 end}
 local function node(name,class,parent)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={},attributes={},propertySignals={},
   DescendantAdded=signal(),DescendantRemoving=signal()},nodeMeta)
  nodes[#nodes+1]=result
  if parent and parent.children then table.insert(parent.children,result) end
  local cursor=parent
  while cursor do cursor.DescendantAdded:Fire(result);cursor=cursor.Parent end
  return result
 end
 local function reparent(object,parent)
  local members={object}
  local function visit(container)
   for _,child in ipairs(container.children) do if child.Parent==container then
    members[#members+1]=child;visit(child)
   end end
  end
  visit(object)
  local cursor=object.Parent
  while cursor do
   for _,member in ipairs(members) do cursor.DescendantRemoving:Fire(member) end
   cursor=cursor.Parent
  end
  object.Parent=parent
  if parent and not table.find(parent.children,object) then table.insert(parent.children,object) end
  cursor=parent
  while cursor do
   for _,member in ipairs(members) do cursor.DescendantAdded:Fire(member) end
   cursor=cursor.Parent
  end
 end
 local function uiConnections()
  local count=0
  for _,object in ipairs(nodes) do
   count+=object.DescendantAdded:Count()+object.DescendantRemoving:Count()
   for _,changed in pairs(object.propertySignals) do count+=changed:Count() end
  end
  return count
 end
 function methods:GetPropertyChangedSignal(property)
  if not self.propertySignals[property] then self.propertySignals[property]=signal() end
  return self.propertySignals[property]
 end
 function methods:IsA(class)
  return self.ClassName==class or class=='BasePart' and self.ClassName=='Part'
   or class=='GuiButton' and (self.ClassName=='TextButton' or self.ClassName=='ImageButton')
   or class=='GuiObject' and (self.ClassName=='Frame' or self.ClassName=='TextLabel'
    or self.ClassName=='TextButton' or self.ClassName=='ImageButton' or self.ClassName=='TextBox')
 end
 function methods:GetAttribute(name) return self.attributes[name] end
 function methods:FindFirstChild(name,recursive)
  if (self.ClassName=='Player' and name=='PlayerGui')
   or (self.ClassName=='PlayerGui' and name=='UIControllerGui') then uiLookups+=1 end
  for _,child in ipairs(self.children) do if child.Parent==self and child.Name==name then return child end end
  if recursive then for _,child in ipairs(self.children) do
   if child.Parent==self then local found=child:FindFirstChild(name,true);if found then return found end end
  end end
 end
 function methods:FindFirstChildWhichIsA(class,recursive)
  for _,child in ipairs(self.children) do if child.Parent==self and child:IsA(class) then return child end end
  if recursive then for _,child in ipairs(self.children) do
   if child.Parent==self then local found=child:FindFirstChildWhichIsA(class,true);if found then return found end end
  end end
 end
 function methods:GetDescendants()
  if self.Name=='UIControllerGui' then uiScans+=1 end
  local result={}
  for _,child in ipairs(self.children) do if child.Parent==self then
   table.insert(result,child);for _,descendant in ipairs(child:GetDescendants()) do table.insert(result,descendant) end
  end end
  return result
 end
 function methods:GetBoundingBox()
  if options.badBounds then error('bounds unavailable') end
  return self.boxFrame,self.boxSize
 end
 local world=node('Workspace','Workspace')
 local garage=node(options.garageName or 'Active auction',options.garageClass or 'Model',world)
 garage.attributes.PerfectBidEnabled=options.perfect==true
 local otherGarage=node('Different auction','Model',world)
 local otherEntry=node('EntrySquare','Part',otherGarage)
 otherEntry.CFrame=frame(vector(500,0,500));otherEntry.Size=vector(12,.2,8)
 local yaw=options.yaw or 0
 local center=options.center or vector(30,0,50)
 garage.boxFrame=frame(center,yaw);garage.boxSize=options.giantBounds and vector(2000,1000,2000) or vector(20,10,40)
 local entryContainer=node('EntrySquare',options.entryContainer or 'Part',garage)
 local entry=entryContainer
 local prompt
 if options.entryContainer then
  prompt=node('PromptPart','Part',entryContainer)
  prompt.Size=options.promptSize or vector(1,.2,1)
  entry=node('ZoneFloor','Part',entryContainer)
 end
 local side=options.mirrored and -1 or 1
 local offset=options.centered and vector() or garage.boxFrame.LookVector*(16*side)
 entry.CFrame=options.rotation and rotatedFrame(center+offset,options.rotation) or frame(center+offset,yaw)
 entry.Size=options.entrySize or vector(12,.2,8)
 if prompt then prompt.CFrame=frame(center+offset,yaw) end
 local auctionZone
 if options.activeZone then
  auctionZone=node('AuctionZone','Part',garage)
  local at=center+garage.boxFrame.LookVector*10
  auctionZone.CFrame=options.zoneRotation and rotatedFrame(at,options.zoneRotation) or frame(at,yaw)
  auctionZone.Size=options.zoneSize or vector(24,.2,28)
  if options.zoneUnavailable then auctionZone.Parent=nil end
 end
 if options.otherZone then
  local otherZone=node('AuctionZone','Part',otherGarage)
  otherZone.CFrame=frame(vector(500,0,500));otherZone.Size=vector(50,.2,50)
 end
 if options.entryRemoved then entryContainer.Parent=nil end
 local root=node('HumanoidRootPart','Part',world)
 root.Size=vector(2,2,1);root.CFrame=frame(entry.Position+vector(0,3,0));root.trackMoves=true
 local currentRoot=root
 local LocalPlayer=node('LocalUser','Player',world);LocalPlayer.UserId=123
 LocalPlayer.attributes.PerfectBidUnlocked=options.perfect==true
 local other=node('OtherUser','Player',world);other.UserId=456
 local playerGui=node('PlayerGui','PlayerGui',LocalPlayer)
 local controller=node('UIControllerGui','ScreenGui',playerGui);controller.Enabled=true
 local bidding=node('AuctionBiddingContainer','Frame',controller);bidding.Visible=true
 local pausePanel=node('PauseSibling','Frame',controller);pausePanel.Visible=options.paused==true
 local pauseLabel=node('PauseHeading','TextLabel',pausePanel);pauseLabel.Visible=true;pauseLabel.Text='AUCTION PAUSED'
 local Players={FindFirstChild=function(_,name)
  if name==LocalPlayer.Name then return LocalPlayer elseif name==other.Name then return other end
 end,GetPlayerByUserId=function(_,id)
  if id==LocalPlayer.UserId then return LocalPlayer elseif id==other.UserId then return other end
 end}
 local State={AutoPickupWonItems=options.enabled~=false,PauseAuction=options.pauseToggle~=false,
  Farming=options.farming~=false,LostFoundUnloader=options.lostFound==true,SelectedArea='Test Area'}
 local RunIds={Farming=1,LostFound=0}
 local HubDestroyed=false
 local ThisHubInstance={IndexAuctionSerial=1,ActiveAuctionAreaOpen=true,ActiveAuctionAreaGarage=garage}
 local FarmingBidGarage=garage
 local FarmingCurrentGarage=garage
 local FarmingWaitingGarage
 local open=true
 local completed=false
 local button=node('BidButton','ImageButton',bidding);button.Visible=true;button.Active=true
 local perfectZone=node('PerfectBidZone','Frame',bidding);perfectZone.Visible=options.perfect==true
 perfectZone.AbsolutePosition=vector(100,100);perfectZone.AbsoluteSize=vector(14.4,20)
 local teleports={}
 local now,jobs=0,{}
 local spawned,resumes,maxQueued,auctionReads=0,0,0,0
 local os={clock=function() return now end}
 local notices={}
 local function Notify(title,message) table.insert(notices,{title=title,message=message}) end
 local task={}
 function task.spawn(fn)
  spawned+=1
  local job={at=now,thread=coroutine.create(fn)}
  if options.eagerSpawn then
   local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
   if coroutine.status(job.thread)=='dead' then return end
   job.at=now+(delay or .01)
  end
  table.insert(jobs,job)
  maxQueued=math.max(maxQueued,#jobs)
 end
 function task.defer(fn,...)
  local args=table.pack(...)
  table.insert(jobs,{at=now,thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)})
 end
 function task.wait(seconds) return coroutine.yield(seconds or .01) end
 local function advance(seconds)
  local untilAt=now+seconds;local steps=0
  while true do
   table.sort(jobs,function(a,b) return a.at<b.at end)
   local job=jobs[1];if not job or job.at>untilAt then break end
   table.remove(jobs,1);now=job.at
   resumes+=1
   local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
   if coroutine.status(job.thread)~='dead' then job.at=now+(delay or .01);table.insert(jobs,job) end
   steps+=1;assert(steps<10000,'pause watcher did not yield')
  end
  now=untilAt
 end
 local PauseWatcherStarted=false
 local bidCount,pauseCount,lostFoundCount=0,0,0
 local bidRecords,requests={},{}
 local perfectProof
 local BidEvent={FireServer=function(_,kind,g,proof)
  assert(kind==nil or kind=='PerfectBid','unexpected auction bid protocol')
  if options.failBid then error('bid transport unavailable') end
  table.insert(requests,'bid')
  bidCount+=1;table.insert(bidRecords,{kind=kind,garage=g,proof=proof,at=now})
 end}
 local ReplicatedStorage=node('ReplicatedStorage','ReplicatedStorage')
 local modules=node('Modules','Folder',ReplicatedStorage)
 local utils=node('Utils','Folder',modules)
 local perfectModule=node('PerfectBidClient','ModuleScript',utils)
 local perfectClient={press=function() return perfectProof end}
 local function require(module)
  assert(module==perfectModule,'unexpected module dependency')
  return perfectClient
 end
 local workspace=world
 function workspace:GetServerTimeNow() return 100+now end
 local frameStep={Wait=function() return task.wait(1/60) end}
 local RunService={Heartbeat=frameStep,RenderStepped=frameStep,PreRender=frameStep}
 local game={GetService=function(_,name)
  if name=='ReplicatedStorage' then return ReplicatedStorage end
  if name=='RunService' then return RunService end
  error('unexpected game service '..tostring(name))
 end}
 local pauseTimes,resumeTimes={},{}
 local RequestAuctionPause={FireServer=function(_,shouldPause)
  -- Neither dispatch guarantees a server acknowledgement. Preserve the
  -- heading when simulating a delayed response to a release request.
  if shouldPause==true then
   if options.failPause then
    options.pauseErrors=(options.pauseErrors or 0)+1
    error('pause transport unavailable')
   end
   pauseCount+=1
   table.insert(requests,'pause')
   table.insert(pauseTimes,now)
   if not options.ignorePause then pausePanel.Visible=true end
  elseif shouldPause==false then
   table.insert(requests,'resume')
   table.insert(resumeTimes,now)
   if not options.ignoreResume then pausePanel.Visible=false end
  else error('expected explicit boolean for RequestAuctionPause') end
 end}
 local function GetRoot() return currentRoot end
 local areas=node('Areas','Folder',world)
 local area=node(options.area or State.SelectedArea,'Folder',areas)
 State.SelectedArea=area.Name
 local box=node('Lost and Found Box','Part',options.nestedBox and node('Buildings','Folder',area) or area)
 box.CFrame=setmetatable(frame(vector(200,0,200)),{__add=function(cf,delta) return frame(cf.Position+delta) end})
 node('LostFoundPrompt','ProximityPrompt',box).MaxActivationDistance=9
 if options.noLostFound then box.Parent=nil end
 local TeleportToSelectedLostFound
 do
  local function build()
'''+(box_teleport or r'''
   local function TeleportToSelectedLostFound(name)
    if not State.LostFoundUnloader or not box.Parent then return false end
    currentRoot.CFrame=box.CFrame+vector(0,3,0)
    ThisHubInstance.LostFoundDestination={area=name,serial=ThisHubInstance.IndexAuctionSerial,
     selectedArea=State.SelectedArea,runId=RunIds.LostFound,root=currentRoot,part=box,box=box,radius=9}
    return true
   end
''')+r'''
   return TeleportToSelectedLostFound
  end
  local teleport=build()
  TeleportToSelectedLostFound=function(...)
   local moved=teleport(...)
   if moved then lostFoundCount+=1 end
   return moved
  end
 end
 local function GetGarageEntry(g) return not options.noEntry and g:FindFirstChild('EntrySquare',true) end
 local function GetGarageDestination(g)
  if options.noDestination then return nil end
  if g==garage then
   if entryContainer.Parent~=garage then return nil end
   return prompt or entry
  end
  return g:FindFirstChild('EntrySquare',true)
 end
 local function AuctionIsOpen() auctionReads+=1;return open end
 local function GetAuctionContainer() return open and bidding.Visible and bidding or nil end
 local function GetBidButton() return open and button.Visible and button.Active and button or nil end
 local function TeleportToGarage(g)
  if options.returnFailure then return false end
  table.insert(teleports,g)
  local destination=GetGarageDestination(g)
  if not destination then return false end
  currentRoot.CFrame=frame(destination.Position+vector(0,3,0))
  return true
 end
 local function TeleportToBidEntrySquare() return TeleportToGarage(FarmingBidGarage) end
 local searches={}
 ThisHubInstance.FindFarmableAuction=function(area,exclude)
  table.insert(searches,{area=area,exclude=exclude})
  return otherGarage.Name,otherGarage
 end
 -- Natural-completion orchestration is exercised in test_minimum_bid.py.
 ThisHubInstance.ObservePostAuctionCompletion=function() end
 ThisHubInstance.ObservePickupBiddingUI=function() end
 ThisHubInstance.HasCompletedAuction=function(g) return completed and (g==nil or g==garage) end
 ThisHubInstance.IndexBidAllowed=function() return not completed end
 local callbacks={}
 local FarmingPage={}
 local function CreateToggle(_,title,key,callback) callbacks[key]=callback end
 local lostFoundStarts,pickupEnables,pickupCancels=0,0,0
 local function StartLostFoundUnloader() lostFoundStarts+=1 end
 ThisHubInstance.EnableWonPickup=function() pickupEnables+=1 end
 ThisHubInstance.CancelWonPickup=function()
  pickupCancels+=1
  if ThisHubInstance.ClearPickupPauseStage then ThisHubInstance.ClearPickupPauseStage() end
 end
'''+visibility+minimum_bid+next_garage+box_checks+pause_api+helpers+'\n'+ensure+'\n'+shared_bid+'\n'+auto_bid+'\n'+watcher+'\n'+toggle_registrations+r'''
 if ThisHubInstance.NoteAuctionBidContext then
  ThisHubInstance.NoteAuctionBidContext(garage,ThisHubInstance.IndexAuctionSerial)
 end
 return {hub=ThisHubInstance,state=State,runIds=RunIds,garage=garage,otherGarage=otherGarage,
  root=root,entry=entry,entryContainer=entryContainer,auctionZone=auctionZone,prompt=prompt,button=button,moves=moves,teleports=teleports,other=other,player=LocalPlayer,options=options,
  area=area,box=box,
  perfectZone=perfectZone,bidRecords=bidRecords,setPerfectProof=function(value) perfectProof=value end,
  pauseTimes=pauseTimes,resumeTimes=resumeTimes,requests=requests,searches=searches,otherEntry=otherEntry,
  stage=function(g,serial) return ThisHubInstance.StagePickupPauseOutside(g or garage,serial or 1) end,
  ensure=function(forBid) return ThisHubInstance.EnsureBidPosition(forBid) end,
  allowed=function() return ThisHubInstance.PickupPauseBidAllowed(GetBidButton()) end,
  bid=function(amount,winner,g,phase)
   local accepted,candidate
   if ThisHubInstance.NoteAuctionBidUpdate then
    accepted,candidate=ThisHubInstance.NoteAuctionBidUpdate(amount,phase or 'Bidding',winner,g or garage)
   end
   ThisHubInstance.ObservePickupPauseBidUpdate(amount,phase or 'Bidding',winner,nil,accepted or g or garage,candidate)
  end,
  destroy=function() HubDestroyed=true end,
  complete=function() completed=true end,
  rootAvailable=function(value) currentRoot=value and root or nil end,
  open=function(value) open=value end,
  advance=advance,startWatcher=StartPauseAuctionWatcher,startAutoBid=StartAutoBidLoop,controller=controller,pausePanel=pausePanel,
  newNode=node,reparent=reparent,playerGui=playerGui,
  pauseLabel=pauseLabel,bidding=bidding,notices=notices,
  counts=function() return bidCount,pauseCount,lostFoundCount end,
  hasToggle=function(key) return callbacks[key]~=nil end,
  toggle=function(key,value)
   assert(callbacks[key],'missing actual toggle callback: '..key)
   State[key]=value;callbacks[key](value)
  end,
  metrics=function() return {scans=uiScans,lookups=uiLookups,spawned=spawned,resumes=resumes,
   queued=#jobs,maxQueued=maxQueued,auctionReads=auctionReads,running=PauseWatcherStarted,
   lostFoundStarts=lostFoundStarts,pickupEnables=pickupEnables,pickupCancels=pickupCancels,
   uiConnections=uiConnections()} end,
 }
end
local count=0
local function test(name,fn) fn();count+=1;print('PASS '..name) end
-- The bid and pause are dispatched together. The server's update arrives later.
local function confirmFirstBid(f,duration)
 f.advance(.03)
 local bids,pauses=f.counts()
 assert(bids==1 and pauses==1 and table.concat(f.requests,',')=='bid,pause',
  'the initial pause did not follow the bid before its first winner update')
 f.bid(5000,f.player)
 f.advance(duration-.03)
end
local function radius(frame,size,direction)
 return math.abs(frame.RightVector:Dot(direction))*size.X*.5
  +math.abs(frame.UpVector:Dot(direction))*size.Y*.5
  +math.abs(frame.LookVector:Dot(direction))*size.Z*.5
end
local function assertOutside(f)
 local point=f.root.Position
 local outward=vector(f.entry.Position.X-f.garage.boxFrame.Position.X,0,f.entry.Position.Z-f.garage.boxFrame.Position.Z)
 if outward.Magnitude<.05 then outward=f.entry.CFrame.LookVector end
 outward=outward.Unit
 local distance=(point-f.entry.Position):Dot(outward)
 local edge=radius(f.entry.CFrame,f.entry.Size,outward)
 assert(distance>edge+2.49,'staging point is inside/touching the auction square')
 assert(distance<edge+2.51,'staging moved farther than the requested step outside the zone')
 assert(close(point.Y,3),'staging changed standing height')
end

-- Independent projected convex hull of all eight world corners. This does
-- not assume that local X/Z, or the helper's selected axes, span the floor.
local function projectedBoundaryDistance(part,point)
 local points={}
 for _,x in ipairs({-1,1}) do for _,y in ipairs({-1,1}) do for _,z in ipairs({-1,1}) do
  local corner=part.Position+part.CFrame.RightVector*(part.Size.X*x*.5)
   +part.CFrame.UpVector*(part.Size.Y*y*.5)+part.CFrame.LookVector*(part.Size.Z*z*.5)
  table.insert(points,{x=corner.X,z=corner.Z})
 end end end
 table.sort(points,function(a,b) if a.x==b.x then return a.z<b.z end;return a.x<b.x end)
 local function cross(a,b,c) return (b.x-a.x)*(c.z-a.z)-(b.z-a.z)*(c.x-a.x) end
 local lower,upper={},{}
 for _,p in ipairs(points) do
  while #lower>=2 and cross(lower[#lower-1],lower[#lower],p)<=.00000001 do table.remove(lower) end
  table.insert(lower,p)
 end
 for i=#points,1,-1 do
  local p=points[i]
  while #upper>=2 and cross(upper[#upper-1],upper[#upper],p)<=.00000001 do table.remove(upper) end
  table.insert(upper,p)
 end
 table.remove(lower);table.remove(upper)
 for _,p in ipairs(upper) do table.insert(lower,p) end
 local inside,minDistance=true,math.huge
 local p={x=point.X,z=point.Z}
 for i,a in ipairs(lower) do
  local b=lower[i%#lower+1]
  if cross(a,b,p)<-.000001 then inside=false end
  local dx,dz=b.x-a.x,b.z-a.z
  local lengthSquared=dx*dx+dz*dz
  local t=lengthSquared>0 and math.clamp(((p.x-a.x)*dx+(p.z-a.z)*dz)/lengthSquared,0,1) or 0
  local ex,ez=p.x-(a.x+t*dx),p.z-(a.z+t*dz)
  minDistance=math.min(minDistance,math.sqrt(ex*ex+ez*ez))
 end
 return inside,minDistance
end
local function assertBeyondProjectedPart(f)
 local point=f.root.Position
 for _,value in ipairs({point.X,point.Y,point.Z}) do assert(value==value and math.abs(value)<1000000,'non-finite destination') end
 local inside,distance=projectedBoundaryDistance(f.entry,point)
 assert(not inside and distance>=2.49,'destination does not clear the actual projected zone boundary')
 assert(close(point.Y,3),'rotated zone changed standing height')
end

local function assertOutsideActualAuctionZone(f)
 local point=f.root.Position
 for _,value in ipairs({point.X,point.Y,point.Z}) do assert(value==value and math.abs(value)<1000000,'non-finite actual-zone destination') end
 local inside,distance=projectedBoundaryDistance(f.auctionZone,point)
 assert(not inside and distance>=2.49,'destination did not clear the actual AuctionZone boundary')
 assert(close(point.Y,3),'actual zone changed standing height')
end

if fixture().hub.TryAuctionBid then
 test('a fresh bid sends pause before returning without scheduling, checking a winner or waiting for perfect timing',function()
  for _,perfect in ipairs({true,false}) do
   local f=fixture({activeZone=true,farming=false,perfect=perfect,ignorePause=true})
   f.state.AutoBid=true;f.startWatcher()
   -- No scheduler turns until after both remote calls have been observed.
   local receipt=f.hub.TryAuctionBid(f.button,false)
   assert(receipt and #f.bidRecords==1 and f.bidRecords[1].kind==nil,
    'normal bid stalled while a perfect hit was unavailable')
   assert(table.concat(f.requests,',')=='bid,pause' and f.bidRecords[1].at==f.pauseTimes[1],
    'pause was missing or deferred until after the bid returned')
   assert(not f.hub.AuctionBidContext.leader and #f.moves==0 and not f.hub.HasPauseDestination())
   local status=f.hub.GetAuctionPauseStatus():lower()
   assert(status:find('pause',1,true) and status:find('sent',1,true)
    and f.hub.AuctionBidContext.pauseAttempts==1,'status did not report the immediate pause request')
   f.startAutoBid();f.advance(.05)
   assert(table.concat(f.requests,',')=='bid,pause' and #f.moves==0,'the two workers duplicated dispatch')
   f.pausePanel.Visible=true;f.advance(.045)
   assert(#f.moves==0,'movement skipped the short pause acknowledgement check')
   f.advance(.32)
   assert(#f.moves==1 and f.hub.GetAuctionPauseStatus():lower():find('confirmed',1,true))
   assertOutsideActualAuctionZone(f)
   f.advance(3)
   assert(table.concat(f.requests,',')=='bid,pause' and #f.moves==1,'an acknowledged request retried')
  end
 end)

 test('the immediate pause excludes disabled, Admin Event, unscoped and failed bids',function()
  for _,kind in ipairs({'disabled','admin','unscoped','failed'}) do
   local f=fixture({activeZone=true,farming=false,pauseToggle=kind~='disabled',failBid=kind=='failed'})
   if kind=='admin' then f.state.SelectedArea='Admin Event' end
   if kind=='unscoped' then
    f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil;f.hub.AuctionBidContext=nil
   end
   f.state.AutoBid=true;f.hub.TryAuctionBid(f.button,false);f.advance(.05)
   assert(#f.pauseTimes==0 and #f.resumeTimes==0 and #f.moves==0,'paused after '..kind..' bid')
   if kind=='failed' or kind=='unscoped' then assert(#f.bidRecords==0)
   else assert(#f.bidRecords==1) end
   if kind=='unscoped' then
    f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage
    f.hub.TryAuctionBid(f.button,false)
    assert(table.concat(f.requests,',')=='bid,pause','manual entry lost the pause when the panel loaded first')
   end
  end
 end)

 test('a prior rival and duplicate updates at the old price cannot cancel the new bid and pause',function()
  local f=fixture({activeZone=true,enabled=false,farming=true,ignorePause=true})
  f.bid(4500,f.other)
  f.state.AutoBid=true;f.startAutoBid();f.startWatcher();f.advance(.01)
  assert(table.concat(f.requests,',')=='bid,pause')
  f.bid(4500,f.other);f.pausePanel.Visible=true;f.advance(.32)
  assert(#f.resumeTimes==0 and #f.bidRecords==1 and #f.pauseTimes==1,
   'a stale rival price caused a release or duplicate bid')
  assert(#f.moves==1 and #f.searches==1,'an old bidder blocked staging after a fresh pause')
  f.bid(5000,f.player);f.advance(.35)
  assert(#f.moves==1 and #f.searches==1 and f.hub.GetPauseDestination().kind=='next')
  assert(table.concat(f.requests,',')=='bid,pause')
 end)

 test('without pickup or the unloader a silent bid retries only pause and reports the final status',function()
  local f=fixture({activeZone=true,farming=false,enabled=false,lostFound=false,ignorePause=true})
  f.state.AutoBid=true;f.startAutoBid();f.startWatcher();f.advance(.48)
  assert(table.concat(f.requests,',')=='bid,pause' and f.hub.GetAuctionPauseStatus():find('1/3',1,true))
  f.advance(.08)
  assert(#f.pauseTimes==2 and f.hub.GetAuctionPauseStatus():find('2/3',1,true))
  f.advance(.89)
  assert(#f.pauseTimes==2,'second retry ran early')
  f.advance(.11)
  assert(#f.pauseTimes==3 and f.hub.GetAuctionPauseStatus():find('3/3',1,true))
  f.advance(6)
  assert(table.concat(f.requests,',')=='bid,pause,pause,pause' and #f.moves==0
   and not f.hub.HasPauseDestination(),'silence caused bidding, unbounded retries or movement')
  assert(f.hub.GetAuctionPauseStatus():lower():find('not confirm',1,true),
   'status still implied confirmation was pending after all retries')
 end)

 local function label(f,parent,name,text)
  local result=f.newNode(name,'TextLabel',parent)
  result.Visible=true;result.Text=text
  return result
 end
 local function bidPanel(f)
  local caption=label(f,f.button,'Caption','BID')
  local current=label(f,f.bidding,'Price','CURRENT $4,500.00')
  return caption,current
 end
 -- The card can sit beside the bidding panel or inside it, with title,
 -- bidder and amount rendered independently, even on different ticks.
 local function highCard(f,nested,owner,amount)
  local panel=f.newNode('Card','Frame',nested and f.bidding or f.controller);panel.Visible=true
  local header,row=panel,panel
  if nested then
   header=f.newNode('Header','Frame',panel);header.Visible=true
   row=f.newNode('Details','Frame',panel);row.Visible=true
  end
  local title=label(f,header,'Title',nested and 'HIGHEST BIDDER' or 'HIGHEST BID')
  return {panel=panel,title=title,owner=label(f,row,'Username',owner),amount=label(f,row,'Amount',amount)}
 end

 local function assertBoxArrival(f,reason,seconds)
  f.advance(seconds or 2)
  local bids,pauses,visits=f.counts()
  local stage=f.hub.GetPauseDestination()
  assert(bids==1 and pauses==1 and #f.resumeTimes==0 and visits==1 and #f.moves==2,reason)
  assert(stage and stage.kind=='lostfound' and not stage.pending and f.hub.AtLostFound(stage.destination),
   'the box visit was not confirmed after the exit')
 end

 local exitModes={'pickup','both','lostfound'}
 local function exitFixture(mode,options)
  options.enabled=mode~='lostfound'
  options.lostFound=mode~='pickup'
  options.activeZone=true
  return fixture(options)
 end
 local function assertPickupExit(f,reason)
  local bids,pauses,visits=f.counts()
  local stage=f.hub.GetPauseDestination()
  assert(bids==1 and pauses==1 and visits==0 and #f.moves==1 and #f.resumeTimes==0 and #f.searches==0,reason)
  assert(stage and stage.kind=='outside' and not f.hub.PauseLostFoundVisit and not f.hub.LostFoundDestination,reason)
  assertOutsideActualAuctionZone(f)
 end

 for _,panel in ipairs({'LEAVE','no caption','closed'}) do
  test('the first unnamed price still reaches Lost and Found within 600 ms with '..panel..' bidding UI',function()
   for _,farming in ipairs({true,false}) do
    for _,cardState in ipairs({'missing','stale','ambiguous'}) do
     local f=fixture({activeZone=true,enabled=false,lostFound=true,farming=farming,ignorePause=true})
     local caption,current=bidPanel(f)
     local card=cardState~='missing' and highCard(f,false,'Greta','$4,500.00')
     f.state.AutoBid=true;f.startWatcher();f.advance(.011)
     assert(table.concat(f.requests,',')=='bid,pause')
     f.button.Active=panel=='LEAVE';caption.Text=panel=='LEAVE' and 'LEAVE' or ''
     current.Text='CURRENT $5,000.00'
     if panel=='closed' then f.open(false);f.bidding.Visible=false;f.bid(5000,nil) end
     if cardState=='ambiguous' then
      card.amount.Text='$5,000.00';label(f,card.panel,'OtherName','Connie')
     end
     f.advance(.025)
     assert(#f.moves==0 and not f.hub.HasPauseDestination(),'left on the quote before a pause heading')
     f.pausePanel.Visible=true;f.advance(.045)
     assert(#f.moves==0,'skipped the safety check after the heading appeared')
     assertBoxArrival(f,'the first quote with '..cardState..' owner information stranded the player',.555)
     assert(f.hub.AuctionBidContext.leader~=f.player,'travel fabricated a winning bidder')
     assert(not projectedBoundaryDistance(f.auctionZone,f.moves[1]),'the first step stayed inside the zone')
     assert(#f.searches==0,'the unloader selected another garage instead of its box')
    end
   end
  end)
 end

 test('the first unnamed amount arriving after the exit cannot strand the player before the box',function()
  for _,farming in ipairs({true,false}) do
   for _,hideHeading in ipairs({true,false}) do
    local f=fixture({activeZone=true,enabled=false,lostFound=true,farming=farming})
    bidPanel(f)
    f.state.AutoBid=true;f.startWatcher();f.advance(.12)
    assert(#f.moves==1 and f.hub.PauseLostFoundVisit.pending)
    assertOutsideActualAuctionZone(f)
    f.button.Active=false;f.open(false);f.bidding.Visible=false
    if hideHeading then f.pausePanel.Visible=false end
    f.bid(5000,nil)
    assertBoxArrival(f,'the pending trip stopped on a delayed first quote',.48)
   end
  end
 end)

 test('a pending rival announcement holds the first unnamed price until matched or expired',function()
  for _,matched in ipairs({true,false}) do
   local f=fixture({activeZone=true,enabled=false,lostFound=true,farming=false})
   local caption,current=bidPanel(f)
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false;caption.Text='LEAVE';current.Text='CURRENT $5,000.00'
   f.hub.ObserveAnnouncedBid(f.newNode('Auctioneer','Model',nil),'$5,500.00 from Greta!','Chat')
   f.advance(.55)
   assert(#f.moves==0 and #f.resumeTimes==0,'left or resumed while the rival announcement was unverified')
   if matched then
    f.bid(5500,nil);f.advance(.55)
    assert(table.concat(f.requests,',')=='bid,pause,resume' and #f.moves==0 and not f.hub.LostFoundDestination,
     'matching the announced rival did not release the pause and cancel the box trip')
   else
    assertBoxArrival(f,'an uncorroborated announcement held the box trip indefinitely',.8)
   end
  end
 end)

 test('a rival identified at the first price during exit cancels the box trip',function()
  local f=fixture({activeZone=true,enabled=false,lostFound=true,farming=false})
  f.state.AutoBid=true;f.startWatcher();f.advance(.011)
  f.button.Active=false;f.bid(5000,nil)
  for _=1,45 do f.advance(.01);if #f.moves>0 then break end end
  assert(#f.moves==1 and f.hub.PauseLostFoundVisit.pending,'first quote prevented the initial exit')
  assertOutsideActualAuctionZone(f)
  f.bid(5000,f.other);f.bid(5000,f.other);f.advance(.8)
  local _,_,visits=f.counts()
  assert(table.concat(f.requests,',')=='bid,pause,resume' and visits==0 and not f.hub.LostFoundDestination,
   'a real rival was ignored during the exit')
  assert(#f.moves==2 and (f.root.Position-f.auctionZone.Position).Magnitude<4,'failed to return once')
 end)

 test('a sent pause starts the selected exit within 200 ms even without a heading or bidder',function()
  for _,mode in ipairs(exitModes) do
   for _,farming in ipairs({true,false}) do
    local f=exitFixture(mode,{farming=farming,ignorePause=true})
    f.state.AutoBid=true;f.startWatcher();f.startAutoBid();f.advance(.11)
    assert(table.concat(f.requests,',')=='bid,pause' and #f.moves==0 and not f.pausePanel.Visible,
     'the exit skipped the brief opportunity to detect an outbid')
    local sent=f.hub.GetAuctionPauseStatus()
    assert(sent:lower():find('sent',1,true) and not sent:find('1/3',1,true),'stuck at waiting for game')
    assert((sent:find('Lost & Found',1,true)~=nil)==(mode=='lostfound'),'wrong destination after dispatch: '..mode)
    f.advance(.09)
    assert(#f.moves==1,'the sent request left the player inside the auction square: '..mode)
    assertOutsideActualAuctionZone(f)
    if mode=='lostfound' then
     assert(f.hub.IsLostFoundPauseHeld() and not f.hub.PickupPauseStage)
     assertBoxArrival(f,'the unloader never reached its box without a pause heading',.28)
    else
     assertPickupExit(f,'pickup did not take the outside position: '..mode)
    end
    f.advance(3)
    if mode=='lostfound' then
     assertBoxArrival(f,'an absent heading triggered more bids, repeated trips, or a blind resume',0)
     assert(#f.searches==0)
    else
     assertPickupExit(f,'an absent heading triggered a duplicate move, bid or release: '..mode)
    end
    local status=f.hub.GetAuctionPauseStatus()
    local expected=mode=='lostfound' and 'Waiting at Lost & Found' or 'Waiting outside'
    assert(status:find(expected,1,true) and not status:find('confirmed',1,true),
     'no-banner travel should show the location without pretending the game confirmed the pause')
   end
  end
 end)

 test('a missed heading cannot strand an accepted bid after the bidding panel and area close',function()
  local f=fixture({activeZone=true,enabled=false,lostFound=true,ignorePause=true})
  f.state.AutoBid=true;f.startWatcher();f.advance(.01)
  f.bid(5000,f.player);f.open(false);f.bidding.Visible=false
  f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
  f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
  assertBoxArrival(f,'the box exit depended on an open bidding panel',.48)
 end)

 test('a brief heading carries the exit through the short outbid check',function()
  local f=fixture({activeZone=true,enabled=false,lostFound=true})
  f.state.AutoBid=true;f.startWatcher();f.advance(.045)
  assert(f.hub.AuctionBidContext.pauseRequest.pauseObservation and #f.moves==0)
  f.pausePanel.Visible=false;f.bidding.Visible=false;f.open(false)
  assertBoxArrival(f,'the first rendered pause was discarded before the exit',.45)
 end)

 test('a failing UI observer cannot skip the Lost and Found movement worker',function()
  for _,method in ipairs({'ObserveAuctionWinUI','ObservePickupBiddingUI','ObservePostAuctionCompletion',
    'ObservePickupPausedUI','ReadAuctionBidderCard'}) do
   local f=fixture({activeZone=true,enabled=false,lostFound=true,ignorePause=true})
   f.hub[method]=function() error('retired UI') end
   f.state.AutoBid=true;f.startWatcher()
   assertBoxArrival(f,'a failed '..method..' prevented movement',.5)
   assert(f.hub.PausePollError,'failed observer missing from pickup diagnostics')
  end
 end)

 test('transparent templates do not hide a fresh scripted pause',function()
  for _,kind in ipairs({'text','canvas'}) do
   local f=fixture({activeZone=true,enabled=false,lostFound=true,ignorePause=true,paused=true})
   local group=f.newNode('PauseFade','CanvasGroup',f.controller)
   f.reparent(f.pausePanel,group)
   if kind=='text' then f.pauseLabel.TextTransparency=1 else group.GroupTransparency=1 end
   f.state.AutoBid=true;f.startWatcher();f.advance(.04)
   assert(not f.hub.IsPickupAuctionPaused(),'a transparent template was read as an old pause')
   group.GroupTransparency=0;f.pauseLabel.TextTransparency=0
   assertBoxArrival(f,'the fade-in did not confirm the pause',.5)
   assert(f.hub.GetAuctionPauseStatus():find('confirmed',1,true))
  end
 end)

 test('pause headings with punctuation or countdowns are detected without matching unrelated text',function()
  local f=fixture({activeZone=true,enabled=false,lostFound=true,paused=true})
  for _,title in ipairs({'Auction Paused!','YOUR AUCTION IS PAUSED','AUCTION PAUSED (15s)','Resume Auction'}) do
   f.pauseLabel.Text=title;assert(f.hub.IsPickupAuctionPaused(),title)
  end
  for _,title in ipairs({'Pause Auction','Auction paused in another area','Auction resuming','Not auction paused'}) do
   f.pauseLabel.Text=title;assert(not f.hub.IsPickupAuctionPaused(),title)
  end
 end)

 test('scripted pauses with both options enabled stay outside even if the heading arrives after departure',function()
  for _,delayed in ipairs({false,true}) do
   local f=exitFixture('both',{farming=true,ignorePause=delayed})
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false;f.bid(5000,nil)
   if delayed then
    f.advance(.18)
    assertPickupExit(f,'both options selected the box before the delayed heading')
    f.pausePanel.Visible=true
   end
   f.advance(delayed and .40 or .58)
   assertPickupExit(f,'the fresh heading gave Lost and Found priority over pickup')
   f.bid(5000,f.player);f.advance(1.5)
   assertPickupExit(f,'a late winner update replaced the outside position with a box trip')
  end
 end)

 for _,mode in ipairs(exitModes) do
  test(mode..' exit requires a successful pause send and stops for a confirmed outbid',function()
   for _,reason in ipairs({'disabled','failed','rival'}) do
    local f=exitFixture(mode,{farming=false,ignorePause=true,pauseToggle=reason~='disabled',failPause=reason=='failed'})
    f.state.AutoBid=true;f.startAutoBid();f.startWatcher();f.advance(.011)
    f.button.Active=false
    if reason=='rival' then f.bid(5000,f.other) end
    f.advance(3.5)
    assert(#f.bidRecords==1 and #f.pauseTimes==(reason=='rival' and 1 or 0)
     and #f.resumeTimes==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
     'the fallback moved or blindly resumed after '..reason)
    if reason=='failed' then assert(f.options.pauseErrors and f.options.pauseErrors<=3) end
   end
  end)
  test(mode..' exit cannot use an old heading or a different garage',function()
   for _,reason in ipairs({'old','different garage'}) do
    local f=exitFixture(mode,{farming=false,ignorePause=true,paused=reason=='old'})
    f.state.AutoBid=true;f.startWatcher();f.advance(.011)
    f.button.Active=false;f.bid(5000,nil)
    if reason=='different garage' then
     f.hub.ActiveAuctionAreaGarage=f.otherGarage;f.hub.IndexAuctionSerial+=1;f.pausePanel.Visible=true
    end
    f.advance(.8)
    assert(#f.moves==0 and #f.resumeTimes==0 and not f.hub.HasPauseDestination(),
      'an unverified heading authorized a move: '..reason)
   end
  end)
 end

 test('a missing zone after a confirmed pause cannot strand the player on the way to the box',function()
  for _,when in ipairs({'before exit','after exit','late stream','cancel'}) do
   local f=fixture({activeZone=true,zoneUnavailable=when~='after exit',entryRemoved=true,
    enabled=false,lostFound=true,farming=false})
   f.state.AutoBid=true;f.startWatcher();f.advance(.13)
   assert(table.concat(f.requests,',')=='bid,pause' and f.hub.PauseLostFoundVisit.pending)
   if when=='after exit' then
    assert(#f.moves==1);f.auctionZone.Parent=nil
   elseif when=='late stream' then
    assert(#f.moves==0);f.auctionZone.Parent=f.garage
   elseif when=='cancel' then
    f.toggle('LostFoundUnloader',false)
   end
   f.advance(1.5)
   local bids,pauses,visits=f.counts()
   assert(bids==1 and pauses==1 and visits==(when=='cancel' and 0 or 1))
   if when=='cancel' then assert(#f.moves==0 and not f.hub.LostFoundDestination)
   else
    assert(#f.moves==(when=='before exit' and 1 or 2) and f.hub.AtLostFound(f.hub.LostFoundDestination))
    assert(f.hub.GetAuctionPauseStatus():find('Waiting at Lost & Found',1,true))
   end
  end
 end)

 test('enabling the destination immediately after the send follows the active preset',function()
  for _,route in ipairs({'box','outside','both'}) do
   for _,eager in ipairs({true,false}) do
    local f=fixture({activeZone=true,enabled=false,lostFound=false,ignorePause=true,farming=false,eagerSpawn=eager})
    f.state.AutoBid=true;f.startWatcher();f.advance(.025)
    assert(table.concat(f.requests,',')=='bid,pause' and #f.moves==0)
    if route~='outside' then f.toggle('LostFoundUnloader',true) end
    if route~='box' then f.toggle('AutoPickupWonItems',true) end
    f.button.Active=false;f.open(false);f.advance(.48)
    local bids,pauses,visits=f.counts()
    assert(bids==1 and pauses==1 and visits==(route=='box' and 1 or 0))
    assert(#f.moves==(route=='box' and 2 or 1))
    if route=='box' then assert(f.hub.AtLostFound(f.hub.LostFoundDestination)) else assertOutsideActualAuctionZone(f) end
   end
  end
 end)

 test('turning on pickup while exiting cancels the pending box hop',function()
  for _,ignore in ipairs({true,false}) do
   local f=fixture({activeZone=true,enabled=false,lostFound=true,farming=false,ignorePause=ignore})
   f.state.AutoBid=true;f.startWatcher();f.advance(.16)
   assert(#f.moves==1 and f.hub.PauseLostFoundVisit.pending)
   f.toggle('AutoPickupWonItems',true);f.advance(.8)
   local bids,pauses,visits=f.counts()
   assert(bids==1 and pauses==1 and visits==0 and f.hub.IsPickupPauseStaged())
   assertOutsideActualAuctionZone(f)
   assert(not f.hub.PauseLostFoundVisit)
  end
 end)

 test('stopping the chosen option before an unacknowledged exit cancels travel',function()
  for _,pickup in ipairs({true,false}) do
   local f=fixture({activeZone=true,enabled=pickup,lostFound=not pickup,farming=false,ignorePause=true})
   f.state.AutoBid=true;f.startWatcher();f.advance(.08)
   f.toggle(pickup and 'AutoPickupWonItems' or 'LostFoundUnloader',false);f.advance(.8)
   assert(#f.moves==0 and not f.hub.HasPauseDestination())
  end
 end)

 test('the actual Christmas box lookup handles a nested box without visiting Advent',function()
  for _,folder in ipairs({'Buildings','Advent','Advent Garage 5'}) do
   local f=fixture({activeZone=true,enabled=false,lostFound=true,area='Christmas',nestedBox=true})
   f.box.Parent.Name=folder
   f.state.AutoBid=true;f.startWatcher()
   if folder=='Buildings' then
    assertBoxArrival(f,'never reached the nested Christmas box')
    assert(f.hub.LostFoundDestination.box==f.box and f.hub.LostFoundDestination.area=='Christmas')
   else
    f.advance(1)
    assert(#f.moves==1 and not f.hub.LostFoundDestination,'Christmas borrowed an Advent box')
   end
  end
 end)

 for _,timing in ipairs({'before exit','between exit and box'}) do
  test('a local portrait '..timing..' resolves the first rise after the bidding panel closes',function()
   local f=fixture({activeZone=true,farming=true,enabled=false,lostFound=true,ignorePause=true})
   bidPanel(f)
   local card=highCard(f,false,'Greta','$4,500.00')
   if timing=='between exit and box' then
    -- The account can be a sibling of the header containing title and price.
    local header=f.newNode('Header','Frame',card.panel);header.Visible=true
    f.reparent(card.title,header);f.reparent(card.amount,header)
   end
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   assert(table.concat(f.requests,',')=='bid,pause')
   f.button.Active=false;f.open(false);f.bidding.Visible=false
   f.pausePanel.Visible=true
   if timing=='between exit and box' then
    f.advance(.12)
    assert(#f.moves==1 and f.hub.GetPauseDestination().pending,'did not catch the exit before teleport')
    assertOutsideActualAuctionZone(f)
   end
   card.owner.Text=f.player.Name;card.amount.Text='$5,000.00'
   assertBoxArrival(f,'the matching local portrait could not clear the hold without a visible WINNING button')
  end)
 end

 for _,timing in ipairs({'before','after'}) do
  test('the first price rise matches a local auctioneer line '..timing..' the bidding panel closes',function()
   local f=fixture({activeZone=true,farming=false,enabled=false,lostFound=true})
   local _,current=bidPanel(f)
   local npc=f.newNode('Auctioneer','Model',nil)
   local function chat(price)
    f.hub.ObserveAnnouncedBid(npc,price..' from '..f.player.Name..'!','Chat')
   end
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false
   if timing=='before' then chat('$5,000.00') end
   current.Text='CURRENT $5,000.00';f.advance(.04)
   f.open(false);f.bidding.Visible=false
   if timing=='after' then
    chat('$5,500.00');f.advance(.15)
    assert(f.hub.AuctionBidContext.leader~=f.player and #f.resumeTimes==0,
     'a mismatched local announcement resolved the quote')
    chat('$5,000.00')
   end
   assertBoxArrival(f,'a matching local price and auctioneer line could not complete the box trip')
  end)
 end

 test('an obsolete lower portrait cannot block the new WINNING amount on a paused box trip',function()
  local f=fixture({activeZone=true,farming=false,enabled=false,lostFound=true})
  local caption,current=bidPanel(f)
  highCard(f,false,'Greta','$4,500.00')
  f.state.AutoBid=true;f.startWatcher();f.advance(.011)
  f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
  assertBoxArrival(f,'the obsolete $4,500 portrait vetoed a new $5,000 WINNING price')
 end)

 test('losing the pause heading during exit retains the pre-bid price but respects a genuine later outbid',function()
  for _,outbid in ipairs({false,true}) do
   local f=fixture({activeZone=true,farming=false,enabled=false,lostFound=true})
   f.bid(100,f.other)
   f.state.AutoBid=true;f.startWatcher();f.advance(.13)
   assert(#f.moves==1 and f.pausePanel.Visible and f.hub.GetPauseDestination().pending)
   assertOutsideActualAuctionZone(f)
   f.button.Active=false;f.pausePanel.Visible=false;f.advance(.025)
   if outbid then
    f.bid(200,f.other);f.advance(2)
    local bids,pauses,visits=f.counts()
    assert(bids==1 and pauses==1 and #f.resumeTimes==0 and visits==0,
     'a newer rival after the heading vanished did not cancel the pending teleport')
   else
    assertBoxArrival(f,'the historical bidder became current again when the heading vanished')
   end
  end
 end)

 test('a split price and name after the exit can finish only the same pending box trip',function()
  for _,source in ipairs({'own name','own card','rival'}) do
   local f=fixture({activeZone=true,farming=false,enabled=false,lostFound=true})
   bidPanel(f)
   local card=highCard(f,false,'Greta','$4,500.00')
   f.state.AutoBid=true;f.startWatcher();f.advance(.13)
   assert(#f.moves==1 and f.hub.PauseLostFoundVisit.pending)
   f.button.Active=false;f.pausePanel.Visible=false;f.bidding.Visible=false;f.open(false)
   f.advance(.025);f.bid(5000,nil);f.advance(.01)
   assert(#f.moves==1,'the second move skipped the exit check')
   if source=='own card' then
    card.amount.Text='$5,000.00';card.owner.Text=f.player.Name
   else
    local name=source=='rival' and 'Greta' or f.player.Name
    f.hub.ObserveAnnouncedBid(f.newNode('Auctioneer','Model',nil),'$5,000.00 from '..name..'!','Chat')
   end
   if source=='rival' then
    f.advance(1)
    assert(#f.moves==1 and not f.hub.LostFoundDestination and #f.resumeTimes==0)
   else
    assertBoxArrival(f,'the confirmed lead was lost with the pause heading')
   end
   assert(not f.hub.AuctionBidContext.pauseRequest,'the retired heading kept an active request')
  end
 end)

 test('an unchanged pre-bid portrait alone is historical but a later higher portrait still releases the pause',function()
  for _,pickup in ipairs({true,false}) do
   local f=fixture({activeZone=true,farming=false,enabled=pickup})
   label(f,f.button,'Caption','BID')
   local card=highCard(f,false,'Connie','$4,500.00')
   -- There is no CURRENT label and no opening or winning-bid event.
   f.state.AutoBid=true;f.startWatcher();f.advance(.01)
   assert(table.concat(f.requests,',')=='bid,pause')
   f.button.Active=false;f.advance(.4)
   assert(#f.resumeTimes==0 and #f.moves==(pickup and 1 or 0),
    'the previous portrait was mistaken for a new outbid')
   card.owner.Text='Greta';card.amount.Text='$5,500.00';f.advance(.45)
   assert(table.concat(f.requests,',')=='bid,pause,resume' and #f.moves==(pickup and 2 or 0),
    'a genuine higher portrait did not release the pause exactly once')
  end
 end)

 test('the previous name can lag the new price without permanently overwriting the accepted bid',function()
  for _,delay in ipairs({.10,.16}) do
   local f=fixture({activeZone=true,farming=false})
   local caption,current=bidPanel(f)
   local card=highCard(f,false,f.other.Name,'$4,500.00')
   f.bid(4500,f.other)
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   assert(#f.bidRecords==1)
   f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
   card.amount.Text='$5,000.00';f.bid(5000,f.player)
   f.advance(delay)
   assert(#f.moves==0 and #f.resumeTimes==0 and #f.bidRecords==1,
    'the unresolved name triggered a departure, blind release or second bid')
   card.owner.Text=f.player.Name;f.advance(.55)
   assert(f.hub.AuctionBidContext.leader==f.player and #f.pauseTimes==1 and #f.resumeTimes==0
    and #f.bidRecords==1 and #f.moves==1,'the prior name permanently displaced the accepted local bid')
   assertOutsideActualAuctionZone(f)
  end
 end)

 -- All of these layouts have been seen by the reader as a conflict even
 -- though none supplies a higher price or a distinct, verified rival.
 local layouts={'display name','spaced display name','extra name','extra price','sibling username','stale BID child'}
 local function renderLayout(f,card,caption,layout)
  card.owner.Text=f.player.Name;card.amount.Text='$5,000.00'
  if layout=='display name' or layout=='spaced display name' then
   f.player.DisplayName=layout=='display name' and 'LocalAlias' or 'Local Alias'
   card.owner.Text=f.player.DisplayName
  elseif layout=='extra name' then
   label(f,card.panel,'Rank','Champion')
  elseif layout=='extra price' then
   label(f,card.panel,'PreviousPrice','$4,500.00')
  elseif layout=='sibling username' then
   local header=f.newNode('Header','Frame',card.panel);header.Visible=true
   f.reparent(card.title,header);f.reparent(card.amount,header)
  elseif layout=='stale BID child' then
   caption.Text='BID';label(f,f.bidding,'WinningCaption','WINNING')
  end
 end
 for _,layout in ipairs(layouts) do
  test('a confirmed server lead survives '..layout,function()
   local f=fixture({activeZone=true,farming=false})
   local caption,current=bidPanel(f)
   local card=highCard(f,false,'Connie','$4,500.00')
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
   renderLayout(f,card,caption,layout)
   f.bid(5000,f.player);f.advance(.65)
   assert(#f.bidRecords==1 and #f.pauseTimes==1 and #f.resumeTimes==0 and #f.moves==1,
    'the verified local lead was vetoed by '..layout)
   assertOutsideActualAuctionZone(f)
  end)
 end

 test('display names or ambiguous labels alone cannot turn an unknown bidder into a local win',function()
  for _,layout in ipairs(layouts) do
   if layout=='stale BID child' then continue end
   local f=fixture({activeZone=true,farming=false})
   local caption,current=bidPanel(f)
   local card=highCard(f,false,'Connie','$4,500.00')
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false;caption.Text='';current.Text='CURRENT $5,000.00'
   renderLayout(f,card,caption,layout)
   f.bid(5000,nil);f.advance(.32)
   assert(f.hub.AuctionBidContext.leader~=f.player and #f.pauseTimes==1 and #f.resumeTimes==0
    and #f.moves==1 and #f.bidRecords==1,'wrong exit or invented a local bidder from '..layout)
   assertOutsideActualAuctionZone(f)
  end
 end)

 test('a same-price or higher server rival overrides a local card and stale local echoes',function()
  for _,amount in ipairs({5000,5500}) do
   local f=fixture({activeZone=true,farming=false})
   local caption,current=bidPanel(f)
   local card=highCard(f,false,'Connie','$4,500.00')
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
   card.amount.Text='$5,000.00'
   f.bid(5000,f.player);f.bid(amount,f.other)
   f.advance(.12);card.owner.Text=f.player.Name;f.bid(amount,f.player);f.advance(.6)
   assert(f.hub.AuctionBidContext.leader==f.other and #f.pauseTimes==1 and #f.resumeTimes==1 and #f.moves==0
    and #f.bidRecords==1,'the changing card masked a real rival update')
   f.options.ignorePause=true;f.button.Active=true;caption.Text='BID';f.advance(.1)
   assert(#f.bidRecords==2 and #f.pauseTimes==2 and #f.resumeTimes==1 and #f.moves==0)
  end
 end)

 test('an unchanged old price with a WINNING caption and local name cannot confirm a new bid',function()
  local f=fixture({activeZone=true,farming=false,ignorePause=true})
  local caption=bidPanel(f)
  local card=highCard(f,false,'Connie','$4,500.00')
  f.state.AutoBid=true;f.startWatcher();f.advance(.011)
  f.button.Active=false;caption.Text='WINNING';card.owner.Text=f.player.Name
  f.advance(.42)
  assert(#f.bidRecords==1 and #f.pauseTimes==1 and f.hub.AuctionBidContext.leader~=f.player and #f.moves==1 and #f.resumeTimes==0,
   'the visible pre-bid amount was mistaken for a new local win')
  assertOutsideActualAuctionZone(f)
 end)

 test('enabling Pause Auction late takes over the confirmed Auto Bid while BID is disabled',function()
  for _,pickup in ipairs({true,false}) do
   local f=fixture({activeZone=true,farming=false,enabled=pickup,pauseToggle=false})
   local caption,current=bidPanel(f)
   f.state.AutoBid=true;f.startAutoBid();f.advance(.055)
   assert(#f.bidRecords==1)
   f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
   f.bid(5000,f.player);f.advance(1.25)
   assert(#f.bidRecords==1 and #f.pauseTimes==0 and #f.moves==0)
   f.toggle('PauseAuction',true);f.advance(.65)
   assert(#f.bidRecords==1 and #f.pauseTimes==1 and #f.resumeTimes==0 and #f.moves==(pickup and 1 or 0),
    'late enable lost a confirmed bid or sent a second one')
   if pickup then assertOutsideActualAuctionZone(f) end
   f.destroy();f.advance(.3)
  end
 end)

 test('late takeover checks the live rival card before its first request even without pickup',function()
  for _,pickup in ipairs({false,true}) do
   local f=fixture({activeZone=true,farming=false,enabled=pickup,pauseToggle=false})
   local caption,current=bidPanel(f)
   local card=highCard(f,false,'Connie','$4,500.00')
   f.state.AutoBid=true;f.startAutoBid();f.advance(.055)
   f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
   f.bid(5000,f.player);f.advance(1.25)
   card.owner.Text='Greta';card.amount.Text='$5,500.00'
   f.toggle('PauseAuction',true);f.advance(.65)
   assert(#f.bidRecords==1 and #f.pauseTimes==0 and #f.resumeTimes==0 and #f.moves==0,
    'late takeover dispatched before checking the higher rival card')
   f.destroy();f.advance(.3)
  end
 end)

 test('Auto Bid starts a missing pause watcher once when Pause Auction is already enabled',function()
  local f=fixture({activeZone=true,farming=false,enabled=false})
  f.state.AutoBid=true;f.startAutoBid();f.advance(.055)
  assert(f.metrics().running and #f.bidRecords==1,'Auto Bid ran without the enabled pause watcher')
  f.startAutoBid();f.startWatcher()
  f.button.Active=false;f.bid(5000,f.player);f.advance(.65)
  assert(#f.bidRecords==1 and #f.pauseTimes==1 and #f.resumeTimes==0 and #f.moves==0)
  assert(f.metrics().queued==2,'the Auto Bid and pause workers multiplied')
  f.destroy();f.advance(.3)
  assert(f.metrics().queued==0 and not f.metrics().running)
 end)

 test('a transient pause error on the watcher with or without a server update recovers on the same bid',function()
  for _,fromEvent in ipairs({true,false}) do
   local f=fixture({activeZone=true,farming=false})
   local caption,current=bidPanel(f)
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   assert(#f.bidRecords==1 and #f.pauseTimes==1)
   f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
   local request,failed=f.hub.TryRequestAuctionPause,false
   f.hub.TryRequestAuctionPause=function(...)
    if not failed then failed=true;error('one transient auction UI read failure') end
    return request(...)
   end
   if fromEvent then f.bid(5000,f.player) end;f.advance(.025)
   assert(failed and #f.pauseTimes==1 and #f.moves==0 and f.metrics().running)
   f.advance(.75)
   assert(#f.bidRecords==1 and #f.pauseTimes==1 and #f.resumeTimes==0 and #f.moves==1,
    'transient pause error lost the worker, repeated the bid or prevented recovery')
   assertOutsideActualAuctionZone(f)
  end
 end)

 test('a caption alone cannot confirm a missing pause or override an outbid even without prices',function()
  for _,kind in ipairs({'clean','announcement','event','flicker','active','replaced','no initial BID','LEAVE'}) do
   local f=fixture({activeZone=true,farming=false,
    ignorePause=kind~='clean' and kind~='announcement' and kind~='event'})
   local caption=label(f,f.button,'Caption',kind=='no initial BID' and '' or kind=='LEAVE' and 'LEAVE' or 'BID')
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   assert(#f.bidRecords==1 and #f.pauseTimes==1)
   f.button.Active=kind=='active'
   if kind=='replaced' then
    f.reparent(f.button,nil)
    local replacement=f.newNode('BidButton','ImageButton',f.bidding)
    replacement.Visible=true;replacement.Active=false
    caption=label(f,replacement,'Caption','')
   end
   caption.Text='WINNING';f.advance(.035)
   assert(#f.pauseTimes==1 and #f.moves==0,'moved on the first WINNING sample')
   if kind=='announcement' then
    f.hub.ObserveAnnouncedBid(f.newNode('Auctioneer','Model',nil),'$5,500.00 from Greta!','Chat')
   elseif kind=='event' then
    f.bid(5500,f.other)
   elseif kind=='flicker' then
    caption.Text='BID'
   end
   f.advance(.45)
   local expected=(kind=='event' or kind=='announcement') and 0 or 1
   assert(#f.bidRecords==1 and #f.pauseTimes==1 and #f.moves==expected and #f.resumeTimes==(kind=='event' and 1 or 0),
    'wrong caption-only outcome for '..kind)
   if expected==1 then
    assertOutsideActualAuctionZone(f)
    if kind~='clean' then assert(not f.hub.GetAuctionPauseStatus():find('confirmed',1,true)) end
   elseif kind=='announcement' then
    f.bid(5500,nil);f.advance(.5)
    assert(#f.pauseTimes==1 and #f.resumeTimes==1 and #f.moves==0,'confirmed rival was ignored after the pending line expired')
   end
  end
 end)

 test('late Pause Auction enable ignores unanswered, superseded and obsolete bids',function()
  for _,reason in ipairs({'unanswered','outbid','serial','run'}) do
   local f=fixture({activeZone=true,farming=false,enabled=false,pauseToggle=false})
   f.state.AutoBid=true;f.startAutoBid();f.advance(.055)
   f.button.Active=false
   if reason~='unanswered' then f.bid(5000,f.player) end
   if reason=='outbid' then f.bid(5000,f.other)
   elseif reason=='serial' then f.hub.IndexAuctionSerial+=1
   elseif reason=='run' then f.runIds.Farming+=1 end
   f.advance(1.25);f.toggle('PauseAuction',true);f.advance(.65)
   assert(#f.bidRecords==1 and #f.pauseTimes==0 and #f.moves==0 and #f.resumeTimes==0,
    'late enable paused on a stale receipt: '..reason)
   f.destroy();f.advance(.3)
  end
 end)

 test('the live highest bidder overrides stale WINNING before departure',function()
  for _,nested in ipairs({true,false}) do
   for _,server in ipairs({true,false}) do
    for _,price in ipairs({'$5,000.00','$5,500.00'}) do
     local f=fixture({activeZone=true,farming=false})
     local caption,current=bidPanel(f)
     local card=highCard(f,nested,'Connie','$4,500.00')
     f.state.AutoBid=true;f.startWatcher();f.advance(.011)
     assert(#f.bidRecords==1)
     if server then f.bid(5000,f.player) end
     f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT '..price
     card.amount.Text=price;card.owner.Text=nested and '@OtherUser' or 'Greta'
     f.advance(.65)
     assert(#f.pauseTimes==1 and #f.resumeTimes<=1 and #f.moves==0 and #f.bidRecords==1,
      'a rival card was ignored in favor of a stale caption or earlier local event')
     f.options.ignorePause=true;caption.Text='BID';f.button.Active=true;f.advance(.1)
     assert(#f.bidRecords==2 and #f.pauseTimes==2 and #f.resumeTimes==1 and #f.moves==0,
      'the rival card did not release the pause and rearm exactly one bid')
    end
   end
  end
 end)

 test('a rival can take the lead before our own confirmation or after unanswered retries',function()
  for _,late in ipairs({false,true}) do
   local f=fixture({activeZone=true,enabled=false,farming=false,ignorePause=true})
   local caption,current=bidPanel(f)
   local card=highCard(f,false,'Connie','$4,500.00')
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   if late then
    caption.Text='WINNING';current.Text='CURRENT $5,000.00'
    card.owner.Text=f.player.Name;card.amount.Text='$5,000.00'
    f.bid(5000,f.player);f.advance(4)
   end
   assert(#f.bidRecords==1 and #f.pauseTimes==(late and 3 or 1))
   caption.Text='BID';current.Text='CURRENT $5,500.00'
   card.amount.Text='$5,500.00';card.owner.Text='Greta';f.advance(.47)
   assert(#f.bidRecords==2 and #f.pauseTimes==(late and 4 or 2) and #f.resumeTimes==0 and #f.moves==0,
    'missed a fresh outbid or retried an old pause after the rival took over')
  end
 end)

 test('split CURRENT and NEXT fields recover a real WINNING transition without the server event',function()
  for _,higher in ipairs({false,true}) do
   local f=fixture({activeZone=true,farming=false})
   local caption=label(f,f.button,'Caption','BID')
   local current=label(f,f.bidding,'CurrentPrice','$4,500.00')
   label(f,f.bidding,'NextPrice','$6,000.00')
   f.player.DisplayName='Alias'
   local card=highCard(f,false,'Connie','$4,500.00')
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false;caption.Text='WINNING'
   current.Text='$5,000.00';card.amount.Text=higher and '$5,500.00' or current.Text
   card.owner.Text=f.player.DisplayName
   f.advance(.45)
   local expected=higher and 0 or 1
   assert(#f.bidRecords==1 and #f.pauseTimes==1 and #f.moves==expected and #f.resumeTimes==0)
   assert((f.hub.AuctionBidContext.leader==f.player)==(not higher),
    'the local lead was inferred from a conflicting CURRENT field and bidder card')
   f.hub.NoteAuctionBidContext(f.otherGarage,2)
   assert(f.hub.LastPauseResult:find('1 requests',1,true) and not f.hub.LastPauseResult:find('Alias'))
  end
 end)

 test('a stale lower card, hidden rivals and unrelated labels do not override a new local event',function()
  local f=fixture({activeZone=true,farming=false})
  local caption,current=bidPanel(f)
  highCard(f,true,'Greta','$4,500.00')
  highCard(f,false,'Greta','$5,000.00').panel.Visible=false
  highCard(f,true,'Greta','$5,500.00').title.Visible=false
  highCard(f,false,'Greta','$6,000.00').title.Text='LAST SALE'
  label(f,f.controller,'Chat','HIGHEST BID was $6,500.00 from OtherUser')
  f.state.AutoBid=true;f.startWatcher();f.advance(.011)
  f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
  f.bid(5000,f.player);f.advance(0)
  assert(#f.pauseTimes==1,'stale or unrelated labels blocked a verified local lead')
  f.advance(.5)
  assert(#f.resumeTimes==0 and #f.moves==1 and #f.bidRecords==1)
  assertOutsideActualAuctionZone(f)
 end)

 test('a higher amount arriving before the bidder blocks a stale local card before movement',function()
  for _,first in ipairs({'current','card','unnamed card'}) do
   local f=fixture({activeZone=true,farming=false})
   local caption,current=bidPanel(f)
   local card=highCard(f,false,'Connie','$4,500.00')
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   assert(#f.bidRecords==1)
   f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
   card.owner.Text=f.player.Name;card.amount.Text='$5,000.00'
   f.bid(5000,f.player)
   if first=='unnamed card' then card.owner.Text='' end
   if first=='current' then current.Text='CURRENT $5,500.00' else card.amount.Text='$5,500.00' end
   f.advance(.12)
   assert(#f.pauseTimes==1 and #f.resumeTimes==0 and #f.moves==0,
    'a higher '..first..' quote used the old name as proof of a new local bid')
   current.Text='CURRENT $5,500.00';card.amount.Text='$5,500.00';card.owner.Text='Greta'
   f.advance(.6)
   assert(#f.pauseTimes==1 and #f.resumeTimes==1 and #f.moves==0 and #f.bidRecords==1)
   f.options.ignorePause=true;caption.Text='BID';f.button.Active=true;f.advance(.1)
   assert(#f.bidRecords==2 and #f.pauseTimes==2 and #f.resumeTimes==1 and #f.moves==0,'the late card name failed to rearm bidding')
  end
 end)

 test('a split rival update stays recorded if the card disappears before the pause heading arrives',function()
  local f=fixture({activeZone=true,farming=false,ignorePause=true,ignoreResume=true})
  local card=highCard(f,false,'Connie','$4,500.00')
  f.state.AutoBid=true;f.startWatcher();f.advance(.011)
  f.button.Active=false;card.owner.Text=f.player.Name;card.amount.Text='$5,000.00'
  f.bid(5000,f.player);f.advance(.05)
  assert(#f.pauseTimes==1 and not f.pausePanel.Visible)
  card.amount.Text='$5,500.00';f.advance(.1)
  assert(#f.resumeTimes==0 and #f.moves==0)
  card.owner.Text='Greta';f.advance(.18)
  assert(#f.resumeTimes==0 and #f.moves==0 and #f.pauseTimes==1,'resumed before any acknowledgement')
  card.panel.Visible=false;f.open(false);f.bidding.Visible=false
  f.pausePanel.Visible=true;f.advance(.65)
  assert(#f.resumeTimes==1 and #f.pauseTimes==1 and #f.moves==0 and #f.bidRecords==1,
   'the late name following a price change was lost when the card closed')
 end)

 test('a rival card during the acknowledged pause prevents any departure or second pause',function()
  for _,nested in ipairs({true,false}) do
   local f=fixture({activeZone=true,enabled=false,lostFound=true,farming=false,ignoreResume=true})
   local caption,current=bidPanel(f)
   local card=highCard(f,nested,'Connie','$4,500.00')
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false;caption.Text='WINNING';current.Text='CURRENT $5,000.00'
   card.owner.Text=f.player.Name;card.amount.Text='$5,000.00'
   f.bid(5000,f.player);f.advance(.035)
   assert(#f.pauseTimes==1 and f.pausePanel.Visible and #f.moves==0)
   current.Text='CURRENT $5,500.00';card.amount.Text='$5,500.00';f.advance(.12)
   assert(#f.moves==0 and #f.resumeTimes==0,'price alone authorized a departure or blind release')
   card.owner.Text='Greta';f.advance(.65)
   assert(#f.resumeTimes==1 and #f.pauseTimes==1 and #f.moves==0 and #f.bidRecords==1,
    'a delayed card name was ignored or the pause was released repeatedly')
   f.options.ignorePause=true;f.pausePanel.Visible=false;caption.Text='BID';f.button.Active=true;f.advance(.1)
   assert(#f.bidRecords==2 and #f.moves==0 and #f.pauseTimes==2 and #f.resumeTimes==1)
  end
 end)

 test('a continuous pause still monitors the card and the bid event after three seconds',function()
  for _,destination in ipairs({'next','lostfound'}) do
   for _,source in ipairs({'card','event'}) do
    local f=fixture({activeZone=true,enabled=false,lostFound=destination=='lostfound',
     farming=destination=='next',ignoreResume=true})
    local card=source=='card' and highCard(f,false,'Connie','$4,500.00')
    f.state.AutoBid=true;f.startWatcher();f.advance(.011)
    f.button.Active=false
    if card then card.owner.Text=f.player.Name;card.amount.Text='$5,000.00' end
    f.bid(5000,f.player);f.advance(3.1)
    local moves=destination=='next' and 1 or 2
    assert(f.hub.GetPauseDestination().kind==destination and #f.moves==moves and f.pausePanel.Visible)
    assert(#f.resumeTimes==0 and #f.pauseTimes==1 and #f.bidRecords==1)
    assert(f.metrics().scans==1,'checking the live pause kept rescanning the entire controller')
    if card then
     card.amount.Text='$5,500.00';f.advance(.12)
     assert(#f.resumeTimes==0 and #f.moves==moves,'a higher quote alone forced a return')
     card.owner.Text='Greta'
    else
     f.bid(5500,f.other);f.bid(5500,f.other)
    end
    f.advance(.25)
    assert(#f.resumeTimes==1 and #f.moves==moves+1 and #f.bidRecords==1,
     source..' outbid did not release once and return from '..destination..' while BID was inactive')
    assert((f.root.Position-f.auctionZone.Position).Magnitude<4,'return missed the original AuctionZone')
    f.advance(.8)
    assert(#f.moves==moves+1 and #f.resumeTimes==1 and #f.pauseTimes==1 and #f.bidRecords==1,
     'a persistent heading repeated the return, pause or bid')
    f.options.ignorePause=true;f.pausePanel.Visible=false;f.button.Active=true;f.advance(destination=='lostfound' and .1 or .45)
    assert(#f.bidRecords==2 and #f.moves==moves+1 and #f.resumeTimes==1 and #f.pauseTimes==2,
     'restoring BID failed to issue one rebid from the original zone')
   end
  end
 end)

 test('a rival on the way out of the zone cancels the pending Lost and Found teleport',function()
  local f=fixture({activeZone=true,enabled=false,lostFound=true,farming=false})
  local card=highCard(f,false,'Connie','$4,500.00')
  f.state.AutoBid=true;f.startWatcher();f.advance(.011)
  f.button.Active=false;card.owner.Text=f.player.Name;card.amount.Text='$5,000.00'
  f.bid(5000,f.player);f.advance(.11)
  assert(#f.moves==1 and f.pausePanel.Visible)
  assertOutsideActualAuctionZone(f)
  card.amount.Text='$5,500.00';f.advance(.22)
  assert(#f.moves==1 and #f.resumeTimes==0,'an unresolved higher price failed to hold the second teleport')
  card.owner.Text='Greta';f.advance(.55)
  local bids,pauses,visits=f.counts()
  assert(bids==1 and pauses==1 and visits==0 and #f.resumeTimes==1 and #f.moves==2,
   'a rival during the exit left a queued visit or repeated the return')
  assert((f.root.Position-f.auctionZone.Position).Magnitude<4)
 end)

 test('a closed panel needs both the NPC announcement and the matching garage amount in either order',function()
  for _,chatFirst in ipairs({true,false}) do
   local f=fixture({activeZone=true,farming=false,enabled=false,ignoreResume=true})
   local npc=f.newNode('Auctioneer','Model',nil)
   local function chat() f.hub.ObserveAnnouncedBid(npc,'$5,500.00 from Greta!','Chat') end
   f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.35)
   f.button.Active=false;f.open(false);f.bidding.Visible=false
   f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
   f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
   if chatFirst then
    chat();f.bid(5500,nil,f.otherGarage);f.hub.NoteAuctionBidUpdate(5500,'Bidding',nil,nil)
   else
    f.bid(5500,nil);f.hub.ObserveAnnouncedBid(npc,'$6,000.00 from Greta!','Chat')
   end
   f.advance(.12)
   assert(#f.resumeTimes==0 and #f.pauseTimes==1 and f.pausePanel.Visible,'unmatched evidence released a pause')
   if chatFirst then f.bid(5500,nil) else chat() end
   f.advance(.6)
   assert(#f.resumeTimes==1 and #f.pauseTimes==1 and #f.bidRecords==1 and #f.moves==0,
    'the matching late announcement and garage update did not release the closed auction once')
  end
 end)

 test('a newly visible manual pause after an acknowledged pause ends cannot be released by an old request',function()
  local f=fixture({activeZone=true,farming=false,enabled=false,ignoreResume=true})
  f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.4)
  assert(f.pausePanel.Visible and #f.pauseTimes==1)
  f.button.Active=false;f.pausePanel.Visible=false;f.advance(.12)
  f.pausePanel.Visible=true;f.advance(.15)
  f.bid(5500,f.other);f.advance(.75)
  assert(f.pausePanel.Visible and #f.resumeTimes==0 and #f.pauseTimes==1 and #f.bidRecords==1,
   'a new manual heading inherited the earlier request')
 end)

 test('a first heading long after the final unanswered request belongs to a manual pause',function()
  local f=fixture({activeZone=true,enabled=false,farming=false,ignorePause=true})
  f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,5)
  assert(#f.pauseTimes==3 and #f.moves==0)
  f.button.Active=false;f.pausePanel.Visible=true;f.advance(.2)
  assert(#f.moves==0 and not f.hub.HasPauseDestination(),'a stale request authorized movement')
  f.bid(5500,f.other);f.advance(.55)
  assert(f.pausePanel.Visible and #f.resumeTimes==0 and #f.pauseTimes==3 and #f.bidRecords==1,
   'a stale request released an unrelated pause')
 end)

 test('duplicate local confirmations cannot repeat the immediate pause and movement waits',function()
  local f=fixture({activeZone=true,farming=false})
  f.state.AutoBid=true;f.startWatcher();f.advance(.011)
  assert(#f.bidRecords==1 and #f.pauseTimes==1)
  f.button.Active=false
  f.bid(5000,f.player);f.bid(5000,f.player)
  assert(#f.pauseTimes==1,'duplicate lead callback repeated the immediate pause')
  f.advance(0)
  assert(#f.pauseTimes==1 and close(f.pauseTimes[1],f.bidRecords[1].at),'pause did not fire on the bid turn')
  f.advance(.045)
  assert(f.pausePanel.Visible and #f.moves==0 and #f.resumeTimes==0,'moved before rechecking the paused leader')
  f.advance(.15)
  assert(#f.moves==1 and #f.pauseTimes==1 and #f.resumeTimes==0 and f.hub.IsPickupPauseStaged())
  assertOutsideActualAuctionZone(f)
 end)

 test('a rival during the fresh heading check releases once even with BID disabled',function()
  for _,destination in ipairs({'pickup','lostfound','next','none'}) do
   local f=fixture({enabled=destination=='pickup',lostFound=destination=='lostfound',activeZone=true,
    farming=destination=='next',ignoreResume=true})
   f.state.AutoBid=true;f.startWatcher();f.advance(.011)
   f.button.Active=false;f.bid(5000,f.player);f.advance(.04)
   assert(#f.pauseTimes==1 and f.pausePanel.Visible and #f.moves==0)
   f.bid(5500,f.other);f.bid(5500,f.other);f.bid(5000,f.player);f.advance(.1)
   assert(#f.resumeTimes==1 and #f.moves==0 and #f.searches==0 and not f.hub.HasPauseDestination(),
    'failed to release the fresh pause on a rival for '..destination)
   f.advance(1.6)
   assert(#f.resumeTimes==1 and #f.pauseTimes==1 and #f.bidRecords==1 and #f.moves==0,
    'the persistent heading repeated the release, request or bid')
   f.options.ignorePause=true;f.pausePanel.Visible=false;f.button.Active=true;f.advance(.1)
   assert(#f.bidRecords==2 and #f.pauseTimes==2 and #f.moves==0,'visible bidding did not rearm after the release')
   f.bid(6000,f.player);f.pausePanel.Visible=true;f.advance(.35)
   assert(#f.pauseTimes==2 and #f.resumeTimes==1 and #f.bidRecords==2,'regained lead reused the wrong request')
   assert(f.hub.HasPauseDestination()==(destination~='none'),'wrong destination after a recovered lead')
  end
 end)

 test('a rival arriving before a delayed pause heading releases only after that heading appears',function()
  local f=fixture({activeZone=true,farming=false,ignorePause=true})
  f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.09)
  f.button.Active=false;f.bid(5500,f.other);f.advance(.7)
  assert(#f.pauseTimes==1 and #f.resumeTimes==0 and #f.moves==0,
   'a rival triggered a blind resume or another pause before acknowledgement')
  f.open(false);f.bidding.Visible=false;f.pausePanel.Visible=true;f.advance(.25)
  assert(#f.resumeTimes==1 and not f.pausePanel.Visible and #f.moves==0 and #f.bidRecords==1,
   'a late crossed pause remained active behind a closed bidding panel')
 end)

 test('only a matching late bidder can release an outstanding pause after the auction area closes',function()
  local f=fixture({activeZone=true,farming=false,ignorePause=true})
  f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.12)
  f.open(false);f.bidding.Visible=false;f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
  f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
  f.bid(6500,f.other,f.otherGarage)
  f.hub.NoteAuctionBidUpdate(6600,'Bidding',f.other,nil)
  assert(f.hub.AuctionBidContext.leader==f.player,'an unscoped or neighboring update changed the closed panel leader')
  f.bid(5500,f.other)
  f.pausePanel.Visible=true;f.advance(.25)
  assert(#f.pauseTimes==1 and #f.resumeTimes==1 and #f.moves==0 and not f.hub.HasPauseDestination(),
   'a late explicit rival update was lost when the area closed')
 end)

 test('a completed auction and a new serial cannot release an old script request',function()
  for _,change in ipairs({
   function(f) f.complete() end,
   function(f) f.hub.IndexAuctionSerial+=1 end,
   function(f) f.runIds.Farming+=1 end,
  }) do
   local f=fixture({activeZone=true,farming=true,ignorePause=true,enabled=false})
   f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.12)
   f.button.Active=false;f.bid(5500,f.other);change(f)
   f.pausePanel.Visible=true;f.advance(.5)
   assert(#f.pauseTimes==1 and #f.resumeTimes==0 and #f.moves==0 and #f.bidRecords==1,
    'an obsolete request released an unrelated pause')
  end
 end)

 test('a higher visible CURRENT price vetoes an old local update even if WINNING lingers',function()
  local f=fixture({activeZone=true,farming=false})
  local caption=f.newNode('Caption','TextLabel',f.button);caption.Visible=true;caption.Text='BID'
  local price=f.newNode('Price','TextLabel',f.bidding);price.Visible=true;price.Text='CURRENT $4,500.00'
  f.state.AutoBid=true;f.startWatcher();f.advance(.01)
  f.bid(5000,f.player)
  caption.Text='WINNING';price.Text='CURRENT $5,500.00';f.advance(.25)
  assert(#f.pauseTimes==1 and #f.moves==0 and #f.resumeTimes==0 and #f.bidRecords==1,
   'an unresolved higher price allowed departure or caused a blind release')
 end)

 test('an existing manual heading is never released on a rival update',function()
  for _,scripted in ipairs({true,false}) do
   local f=fixture({paused=true,activeZone=true,ignorePause=true,pauseToggle=scripted,farming=false})
   f.state.AutoBid=scripted;f.startWatcher()
   if scripted then confirmFirstBid(f,.15) else f.advance(.15) end
   f.button.Active=false;f.bid(5500,f.other);f.advance(1.5)
   assert(#f.resumeTimes==0 and f.pausePanel.Visible,'an unrelated manual heading was released')
   if scripted then assert(#f.pauseTimes==1 and #f.moves==0) end
  end
 end)

 test('a verified rival correcting the same price releases a scripted hold and allows a rebid',function()
  local f=fixture({activeZone=true,farming=false})
  f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.4)
  assert(f.hub.HasPauseDestination() and #f.moves==1 and #f.resumeTimes==0)
  f.button.Active=false
  f.bid(5000,f.other);f.bid(5000,f.player);f.advance(.1)
  assert(#f.resumeTimes==1 and #f.pauseTimes==1 and #f.bidRecords==1,
   'a corrected leader at the paused price was ignored or overwritten by a tied echo')
  f.options.ignorePause=true;f.button.Active=true;f.advance(.1)
  assert(#f.bidRecords==2 and #f.resumeTimes==1 and #f.pauseTimes==2 and not f.hub.HasPauseDestination(),
   'the corrected winner failed to release the bid hold')
  assert((f.root.Position-f.auctionZone.Position).Magnitude<4,'rebid was outside the auction')
 end)

 test('a rising WINNING panel can confirm the bid after a prior rival, then a named NPC can outbid it',function()
  local f=fixture({activeZone=true,farming=false,ignorePause=true})
  local npc=f.newNode('Auctioneer','Model',nil)
  local caption=f.newNode('Caption','TextLabel',f.button);caption.Visible=true;caption.Text='BID'
  local price=f.newNode('Price','TextLabel',f.bidding);price.Visible=true
  price.Text='CURRENT $11,000.00  →  NEXT $12,000.00'
  f.bid(11000,f.other)
  f.state.AutoBid=true;f.startWatcher();f.advance(.05)
  f.button.Active=false;caption.Text='WINNING';f.advance(.04)
  assert(#f.bidRecords==1 and #f.pauseTimes==1 and #f.moves==0 and f.hub.AuctionBidContext.leader~=f.player,
   'a stale price confirmed the new bid')
  price.Text='<b>CURRENT</b> $12,000.00  →  NEXT $13,000.00';f.advance(.11)
  assertPickupExit(f,'a rising price blocked the outside step or triggered duplicate dispatch')
  f.pausePanel.Visible=true;f.advance(.1)
  assertOutsideActualAuctionZone(f);assert(#f.moves==1)
  f.button.Active=true;caption.Text='BID'
  price.Text='CURRENT $13,000.00  →  NEXT $14,000.00'
  f.bid(13000,'Greta')
  f.hub.ObserveAnnouncedBid(npc,'$13,000.00 from Greta!','Chat')
  f.pausePanel.Visible=false;f.advance(.10)
  assert(#f.bidRecords==2 and #f.pauseTimes==2 and #f.moves==2 and not f.hub.HasPauseDestination(),
   'a named NPC outbid failed to rearm a single bid from the paused position')
  assert((f.root.Position-f.auctionZone.Position).Magnitude<4,'rebid failed to return inside the active auction')
  f.button.Active=false;caption.Text='WINNING'
  price.Text='CURRENT $14,000.00  →  NEXT $15,000.00'
  f.hub.ObserveAnnouncedBid(npc,'$14,000.00 from '..f.player.Name..'!','Chat')
  f.advance(.01)
  assert(#f.pauseTimes==2 and #f.moves==2,'announced lead reused the old pause')
  f.pausePanel.Visible=true;f.advance(1.6)
  assert(#f.bidRecords==2 and #f.pauseTimes==2 and #f.moves==3)
  assertOutsideActualAuctionZone(f)
 end)

 test('without pickup or the unloader ignored pause requests retry only the pause twice and never move or repeat a bid',function()
  for _,destination in ipairs({'next','none'}) do
   local f=fixture({enabled=false,lostFound=false,
    farming=destination=='next',activeZone=true,ignorePause=true})
   f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.3)
   assert(#f.pauseTimes==1 and not f.hub.HasPauseDestination() and #f.moves==0,
    'first pause dispatch alone authorized a departure to '..destination)
   f.advance(7)
   local bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==3 and lost==0 and #f.searches==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'an unanswered request repeated the bid, retried indefinitely or moved to '..destination)
   local retry1,retry2=f.pauseTimes[2]-f.pauseTimes[1],f.pauseTimes[3]-f.pauseTimes[1]
   assert(retry1>=.49999 and retry1<.53 and retry2>=1.49999 and retry2<1.55,
    'pause retries were not at +0.5s and +1.5s')
  end
 end)

 test('a pause acknowledgement on retry moves once and stops further requests',function()
  local f=fixture({enabled=false,lostFound=false,farming=true,activeZone=true,ignorePause=true})
  f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.4)
  assert(#f.pauseTimes==1 and #f.moves==0 and not f.hub.HasPauseDestination())
  f.options.ignorePause=false;f.advance(2.5)
  local bids,pauses=f.counts()
  assert(bids==1 and pauses==2 and #f.moves==1 and #f.searches==1 and f.hub.GetPauseDestination().kind=='next',
   'successful retry did not stop pause requests or staged more than once')
  assert(f.teleports[1]==f.otherGarage)
 end)

 test('late acknowledgement can arrive after the bidding panel closes',function()
  for _,pickup in ipairs({true,false}) do
   local f=fixture({enabled=pickup,lostFound=not pickup,activeZone=true,farming=false,ignorePause=true})
   f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.055)
   f.open(false);f.bidding.Visible=false;f.advance(.035)
   assert(#f.pauseTimes==1 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'panel closure alone triggered departure or another pause request')
   f.pausePanel.Visible=true;f.advance(.25)
   local bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and lost==(pickup and 0 or 1) and #f.moves==(pickup and 1 or 2),
    'late acknowledgement was lost when bidding closed')
   if pickup then assertOutsideActualAuctionZone(f) else assert(f.hub.IsLostFoundPauseHeld()) end
  end
 end)

 test('farming prepositions once at the next garage only after a fresh pause and returns for an outbid',function()
  local f=fixture({enabled=false,activeZone=true,ignorePause=true})
  f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.4)
  assert(#f.searches==0 and #f.moves==0 and not f.hub.HasPauseDestination())
  f.pausePanel.Visible=true;f.advance(.4)
  local staged=f.hub.GetPauseDestination()
  assert(staged and staged.kind=='next' and staged.garage==f.garage and staged.serial==1,
   'next-garage staging lost the live auction identity')
  assert(#f.searches==1 and f.searches[1].area==f.state.SelectedArea and f.searches[1].exclude==f.garage,
   'next-garage selection failed to exclude the active auction')
  assert(#f.teleports==1 and f.teleports[1]==f.otherGarage and (f.root.Position-f.otherEntry.Position).Magnitude<4)
  for _=1,5 do assert(f.ensure());f.advance(.3) end
  assert(#f.moves==1 and #f.searches==1 and not f.allowed(),'the next-garage hold was repeated or undone')
  f.pausePanel.Visible=false;f.bid(5500,f.other);f.advance(.2)
  local bids,pauses,lost=f.counts()
  assert(bids==2 and pauses==2 and lost==0 and not f.hub.HasPauseDestination(),
   'outbid failed to retire the next-garage hold and rebid once')
  assert(#f.moves==2 and (f.root.Position-f.auctionZone.Position).Magnitude<4,
   'rebid did not return to the original garage AuctionZone')
  f.bid(6000,f.player);f.advance(.25)
  assert(#f.pauseTimes==2 and #f.searches==1 and #f.moves==2 and not f.hub.HasPauseDestination(),
   'rebid left for the next garage before its own pause was confirmed')
  f.pausePanel.Visible=true;f.advance(1.6)
  bids,pauses,lost=f.counts()
  assert(bids==2 and pauses==2 and lost==0 and #f.moves==3 and #f.searches==2 and f.teleports[2]==f.otherGarage,
   'confirmed rebid did not restage exactly once')
  f.complete();f.advance(.2)
  assert(not f.hub.HasPauseDestination() and #f.moves==3,'completed auction held or repeated its staging')
 end)

 test('one immediate pause stages on a fresh heading with no bidder or price feed',function()
  for _,destination in ipairs({'pickup','lostfound','next','none'}) do
   local f=fixture({enabled=destination=='pickup',lostFound=destination=='lostfound',
    farming=destination=='next',activeZone=true,ignorePause=true})
   f.state.AutoBid=true;f.startWatcher();f.advance(.01)
   assert(table.concat(f.requests,',')=='bid,pause' and #f.moves==0)
   f.button.Active=false;f.advance((destination=='next' or destination=='none') and .3 or .025)
   assert(#f.moves==0 and not f.hub.HasPauseDestination(),'an unconfirmed request authorized movement')
   f.pausePanel.Visible=true;f.advance(.045)
   assert(#f.moves==0,'moved before the fresh heading could be rechecked')
   f.advance(.45)
   local expected=destination=='none' and 0 or destination=='lostfound' and 2 or 1
   assert(#f.moves==expected and f.hub.HasPauseDestination()==(expected>0),
    'the fresh heading did not stage the silent auction at '..destination)
   if destination=='pickup' then assertOutsideActualAuctionZone(f)
   elseif destination=='lostfound' then assert(f.hub.IsLostFoundPauseHeld())
   elseif destination=='next' then assert(#f.searches==1 and f.teleports[1]==f.otherGarage) end
   f.bid(5000,f.player);f.bid(5000,f.player);f.advance(1.5)
   assert(#f.moves==expected and table.concat(f.requests,',')=='bid,pause',
    'a later name repeated the bid, pause or staging')
  end
 end)

 test('both destinations leave on an unresolved first price after a fresh pause',function()
  for _,mode in ipairs(exitModes) do
   local pickup=mode~='lostfound'
   for _,feed in ipairs({'amount only','unknown winner'}) do
    local f=exitFixture(mode,{farming=false})
    f.state.AutoBid=true;f.startWatcher();f.advance(.01)
    f.button.Active=false;f.bid(5000,f.player,f.otherGarage);f.bid(5000,f.player,nil,'Starting')
    if feed=='amount only' then f.bid(5000,nil) else f.bid(5000,'Auctioneer') end
    if pickup then
     f.advance(.19)
     assertPickupExit(f,'pickup stayed inside waiting for '..feed)
    else
     assertBoxArrival(f,'Lost and Found stayed in the auction waiting for '..feed,.59)
    end
    f.bid(5000,f.player);f.advance(.4)
    assert(#f.moves==(pickup and 1 or 2) and f.hub.HasPauseDestination())
    if pickup then assertOutsideActualAuctionZone(f) else assert(f.hub.IsLostFoundPauseHeld()) end
    assert(table.concat(f.requests,',')=='bid,pause','confirming the bidder fired another request')
   end
  end
 end)

 test('a rival in the same turn releases the crossed pause before one fresh bid and pause',function()
  for _,destination in ipairs({'pickup','lostfound','none'}) do
   local pickup,lostFound=destination=='pickup',destination=='lostfound'
   local f=fixture({enabled=pickup,lostFound=lostFound,activeZone=true,farming=false})
   f.state.AutoBid=true;f.startWatcher();f.advance(.035)
   f.bid(5000,f.player)
   -- The independent watcher can wake between two callbacks in one turn.
   f.hub.TryRequestAuctionPause()
   assert(#f.pauseTimes==1,'intervening poll duplicated the original pause')
   f.bid(5500,f.other);f.bid(5000,f.player);f.advance(.15)
   local bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and #f.resumeTimes==1 and lost==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'rival overtook a brief lead but the fresh pause was not released exactly once')
   f.options.ignorePause=true;f.advance(.2)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and #f.resumeTimes==1 and lost==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'rebid did not get its own pause request or moved prematurely')
   f.bid(6000,f.player);f.pausePanel.Visible=true;f.advance(.3)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(lostFound and 1 or 0),'regained lead did not pause exactly once')
   if pickup then assertOutsideActualAuctionZone(f)
   elseif lostFound then assert(f.hub.IsLostFoundPauseHeld())
   else assert(not f.hub.HasPauseDestination()) end
  end
 end)

 test('a visible heading at startup cannot preempt the active bid panel',function()
  local f=fixture({paused=true,activeZone=true,ignorePause=true})
  f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.28)
  assert(#f.bidRecords==1 and #f.pauseTimes==1 and #f.moves==0 and not f.hub.HasPauseDestination())
  f.pausePanel.Visible=false;f.advance(.05)
  f.pausePanel.Visible=true;f.advance(.12)
  assert(#f.moves==1 and f.hub.IsPickupPauseStaged())
 end)

 test('a stale pause label cannot move an unanswered bidder while awaiting a delayed update',function()
  for _,pickup in ipairs({true,false}) do
   local f=fixture({enabled=pickup,lostFound=not pickup,activeZone=true,farming=false,ignorePause=true,paused=true})
   f.state.AutoBid=true;f.startWatcher();f.advance(.03)
   f.advance(.12)
   f.bid(5000,f.player);f.advance(.04)
   local bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and lost==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'stale label moved the player or prevented the immediate pause')
   f.advance(.18)
   bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and lost==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'heading already visible before dispatch was mistaken for an acknowledgement')
   f.pausePanel.Visible=false;f.advance(.05)
   assert(#f.moves==0 and not f.hub.HasPauseDestination(),'hiding the stale heading authorized movement')
   f.pausePanel.Visible=true;f.advance(.25)
   bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and lost==(pickup and 0 or 1) and f.hub.HasPauseDestination(),
    'the fresh heading after a stale one failed to authorize departure')
  end
 end)

 test('a staged bidder can lose and regain the lead from winner names in the second update field',function()
  for _,pickup in ipairs({true,false}) do
   local f=fixture({enabled=pickup,lostFound=not pickup,activeZone=true,farming=false})
   f.state.AutoBid=true;f.startWatcher();f.advance(.01)
   f.bid(5000,nil,nil,f.player.Name);f.advance(.045)
   local bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and #f.moves==0,'named local lead did not pause promptly and defer movement')
   f.advance(.35)
   bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and lost==(pickup and 0 or 1) and f.hub.HasPauseDestination(),
    'local winner name did not stage the first pause')
   f.bid(5500,nil,nil,f.other.Name)
   assert(f.allowed(),'the second update field did not release the staged bid after a rival took the lead')
   f.bid(5500,f.player)
   assert(f.allowed(),'same-price echo cancelled the outbid reported by name')
   f.options.ignorePause=true;f.pausePanel.Visible=false
   f.advance(.1)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 1) and not f.hub.HasPauseDestination(),
    'a rival name did not trigger exactly one rebid or the rebid reused the old lead')
   f.bid(6000,nil,nil,f.player.Name);f.pausePanel.Visible=true;f.advance(.3)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 2) and f.hub.HasPauseDestination(),
    'fresh local winner name did not stage the second pause')
   if pickup then assertOutsideActualAuctionZone(f) else assert(f.hub.IsLostFoundPauseHeld()) end
  end
 end)

 test('pause retries stop when the auction closes, completes or ceases to qualify',function()
  for _,cancel in ipairs({
   function(f) f.open(false) end,
   function(f) f.complete() end,
   function(f) f.state.AutoBid=false end,
   function(f) f.state.PauseAuction=false end,
   function(f) f.state.SelectedArea='Admin Event' end,
  }) do
   local f=fixture({activeZone=true,enabled=false,lostFound=false,farming=false,ignorePause=true})
   f.state.AutoBid=true;f.startWatcher();f.advance(.03)
   f.bid(5000,f.player);cancel(f);f.button.Active=false;f.advance(1.8)
   local bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and lost==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'obsolete bid triggered another request or staged the player')
  end
 end)

 test('an early rival releases the first pause and triggers a new bid and pause',function()
  for _,pickup in ipairs({true,false}) do
   local f=fixture({enabled=pickup,lostFound=not pickup,activeZone=true,farming=false})
   f.state.AutoBid=true;f.startWatcher();f.advance(.03)
   f.bid(5500,f.other);f.bid(5000,f.player);f.advance(.2)
   local bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and #f.resumeTimes==1 and lost==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'failed to release the crossed pause or left while a rival was ahead')
   f.advance(.1)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2,'expected exactly one fresh bid after the rival')
   f.bid(6000,f.player);f.advance(1.5)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 1),'regained lead did not trigger one pause')
   assert(f.hub.HasPauseDestination())
   if pickup then assertOutsideActualAuctionZone(f) else assert(f.hub.IsLostFoundPauseHeld()) end
  end
 end)

 test('after an outbid each pickup or Lost Found pause starts with a fresh bid before the new heading',function()
  for _,pickup in ipairs({true,false}) do
   local f=fixture({enabled=pickup,lostFound=not pickup,activeZone=true,farming=false})
   f.state.AutoBid=true;f.startWatcher();confirmFirstBid(f,.4)
   assert(f.hub.HasPauseDestination())
   f.options.ignorePause=true;f.bid(5500,f.other);f.advance(.03)
   local bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 1),'rebid reused the first confirmation')
   assert(not f.hub.HasPauseDestination(),'the player left the bidding position before regaining the lead')
   assert((f.root.Position-f.auctionZone.Position).Magnitude<4,'rebid did not return to the auction')
   f.pausePanel.Visible=false
   f.button.Active=false
   f.bid(5000,f.player);f.bid(6000,f.player,f.otherGarage);f.advance(.045)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 1),'stale update or neighboring auction triggered a pause')
   f.bid(6000,f.player);f.pausePanel.Visible=true;f.advance(.5)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 2),'regained lead should trigger exactly one new pause')
   if pickup then assertOutsideActualAuctionZone(f) else assert(f.hub.IsLostFoundPauseHeld()) end
  end
 end)

 local function pauseBeforeDeparture(pickup)
  local f=fixture({enabled=pickup,lostFound=not pickup,activeZone=true,farming=false,ignorePause=true})
  f.state.AutoBid=true;f.startWatcher();f.advance(.01)
  f.bid(5000,f.player)
  -- Catch the scheduler tick between requesting a pause and leaving the zone.
  for _=1,20 do
   f.advance(.01)
   local _,paused=f.counts()
   if paused==1 then break end
  end
  local bids,pauses,lost=f.counts()
  assert(bids==1 and pauses==1 and lost==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
   'dispatch without a visible acknowledgement created a destination')
  f.options.ignorePause=false
  f.pausePanel.Visible=true
  return f
 end

 test('a higher price with an unknown bidder holds departure until the rival is identified',function()
  for _,pickup in ipairs({true,false}) do
   local f=pauseBeforeDeparture(pickup)
   f.bid(5500,nil);f.bid(5000,f.player);f.advance(.65)
   local bids,pauses,lost=f.counts()
   assert(bids==1 and pauses==1 and #f.resumeTimes==0 and lost==0 and #f.moves==0,
    'unresolved higher price allowed a departure, speculative bid or release')
   f.options.ignorePause=true;f.bid(5500,f.other);f.advance(.055)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and #f.resumeTimes==1 and lost==0 and not f.hub.HasPauseDestination(),
    'rival at the new price did not trigger a release and one fresh bid')
   assert(#f.moves==0 and projectedBoundaryDistance(f.auctionZone,f.root.Position),
    'bidder left before regaining the lead')
   f.pausePanel.Visible=false;f.advance(.025)
   f.bid(6000,f.player);f.pausePanel.Visible=true;f.advance(.32)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 1),'fresh lead did not rearm the departure')
   if pickup then assertOutsideActualAuctionZone(f) else assert(f.hub.IsLostFoundPauseHeld()) end
  end
 end)

 test('an immediate outbid cancels departure before the first pause can move the character',function()
  for _,pickup in ipairs({true,false}) do
   local f=pauseBeforeDeparture(pickup)
   f.options.ignoreResume=true
   f.bid(5500,f.other);f.advance(.03)
   local bids,pauses,lost=f.counts()
   assert(#f.moves==0 and lost==0 and pauses==1,'moved away after losing the lead')
   f.advance(.35)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and #f.resumeTimes==1 and not f.hub.HasPauseDestination(),
    'old pause label blocked recovery or triggered repeated release')
   f.advance(.1)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==0 and not f.hub.HasPauseDestination(),
    'stale pause label or timeout moved the character during an unanswered rebid')
   f.bid(6000,f.player);f.advance(.08)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==0 and #f.moves==0 and not f.hub.HasPauseDestination(),
    'an acknowledgement held over from before the rebid authorized a move')
   f.pausePanel.Visible=false;f.advance(.05)
   f.pausePanel.Visible=true;f.advance(.25)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 1),'fresh heading did not confirm the rebid pause')
   assert(f.hub.HasPauseDestination())
   local moves=#f.moves
   f.bid(6000,f.player);f.advance(1.5)
   bids,pauses,lost=f.counts()
   assert(bids==2 and pauses==2 and lost==(pickup and 0 or 1) and #f.moves==moves,
    'late rebid acknowledgement repeated the pause or stage')
  end
 end)

 test('an already available perfect hit uses its exact protocol without delaying the pause',function()
  local f=fixture({perfect=true,activeZone=true,entryRemoved=true,farming=false,eagerSpawn=true})
  f.advance(.1)
  local proof=table.freeze({start=99,stamp=100.1})
  f.setPerfectProof(proof);f.state.AutoBid=true;f.startWatcher()
  assert(table.concat(f.requests,',')=='bid,pause' and #f.moves==0 and #f.teleports==0,
   'the ready hit or the pause waited for another worker tick')
  assert(f.bidRecords[1].kind=='PerfectBid' and f.bidRecords[1].garage==f.garage
   and f.bidRecords[1].proof==proof,'pause watcher did not forward the exact perfect-bid protocol')
  f.advance(.2);assertOutsideActualAuctionZone(f);assert(f.hub.IsPickupPauseStaged())
  f.advance(.6);assert(#f.bidRecords==1 and #f.pauseTimes==1,'held pause repeated perfect bids or requests')
 end)
end

test('actual AuctionZone stages the paused player after EntrySquare is removed',function()
 local f=fixture({activeZone=true,entryRemoved=true,farming=false,pauseToggle=false,paused=true})
 f.open(false);f.startWatcher();f.advance(.1)
 assert(#f.moves==1,'existing AuctionZone was ignored after EntrySquare disappeared')
 assert(f.hub.PickupPauseStage.zone==f.auctionZone,'pause used a different part from the verified AuctionZone')
 assertOutsideActualAuctionZone(f)
end)

test('actual scripted-pause watcher queues and exits Thanksgiving Garage 4 AuctionZone without EntrySquare',function()
 for _,farming in ipairs({false,true}) do
  local f=fixture({garageName='Thanksgiving Garage 4',activeZone=true,entryRemoved=true,farming=farming})
  f.state.AutoBid=true
  assert(not f.pausePanel.Visible,'test must exercise the request callback before a visible paused label')
  f.startWatcher();confirmFirstBid(f,.2)
  local bids,pauses,lost=f.counts()
  assert(bids==1 and pauses==1 and lost==0,'scripted pause did not send exactly one bid and one pause')
  assert(f.hub.PickupPauseStage and f.hub.PickupPauseStage.zone==f.auctionZone)
  assertOutsideActualAuctionZone(f)
  local moves=#f.moves;f.advance(.4)
  bids,pauses,lost=f.counts()
  assert(bids==1 and pauses==1 and lost==0 and #f.moves==moves,'pause loop repeated or reversed its destination')
 end
end)

test('actual manual-pause watcher exits the named AuctionZone with Farming and AutoBid off',function()
 local f=fixture({garageName='Thanksgiving Garage 4',activeZone=true,entryRemoved=true,
  farming=false,pauseToggle=false,paused=true,lostFound=true})
 f.state.AutoBid=false;f.open(false);f.bidding.Visible=false
 f.startWatcher();f.advance(.4)
 assertOutsideActualAuctionZone(f)
 assert(f.hub.PickupPauseStage.zone==f.auctionZone and f.hub.PauseLostFoundVisit==nil)
 local bids,pauses,lost=f.counts()
 assert(bids==0 and pauses==0 and lost==0,'manual pause sent auction requests or fought with Lost Found')
 local moves=#f.moves
 for _=1,3 do assert(f.ensure()) end
 f.advance(.2);assert(#f.moves==moves,'manual pause position was undone')
end)

test('larger AuctionZone takes precedence over a retained smaller EntrySquare',function()
 local f=fixture({activeZone=true});assert(f.stage())
 assert(f.hub.PickupPauseStage.zone==f.auctionZone,'small EntrySquare overrode the actual active auction boundary')
 assertOutsideActualAuctionZone(f)
end)

test('pitched rolled and tilted actual AuctionZones keep the exit finite and outside',function()
 local cases={
  {zoneRotation={math.pi/2,0,0},zoneSize=vector(24,28,.2)},
  {zoneRotation={0,0,math.pi/2},zoneSize=vector(.2,24,28)},
  {zoneRotation={.4,.5,.3},zoneSize=vector(24,.2,28)},
 }
 for _,options in ipairs(cases) do
  options.activeZone=true;options.entryRemoved=true
  local f=fixture(options);assert(f.stage());assertOutsideActualAuctionZone(f)
 end
end)

test('confirmed rebid returns to the actual AuctionZone when EntrySquare is absent',function()
 local f=fixture({activeZone=true,entryRemoved=true,farming=false})
 assert(f.stage());assertOutsideActualAuctionZone(f)
 f.bid(6000,f.other);assert(f.allowed());assert(f.ensure(true),'rebid still required the removed entry square')
 assert(not f.hub.IsPickupPauseStaged())
 assert((f.root.Position-f.auctionZone.Position).Magnitude<4,'rebid did not return to the active zone center')
end)

test('Lost Found rebid uses the actual zone without enabling AutoPickup',function()
 local f=fixture({activeZone=true,entryRemoved=true,enabled=false,lostFound=true,farming=false,pauseToggle=false,paused=true})
 f.open(false);f.startWatcher();f.advance(.1);assert(f.hub.IsLostFoundPauseHeld())
 f.open(true);f.bid(6000,f.other);assert(f.allowed());assert(f.ensure(true))
 assert((f.root.Position-f.auctionZone.Position).Magnitude<4 and f.hub.PickupPauseStage==nil)
end)

local function boxTrip(rotation)
 local f=fixture({activeZone=true,entryRemoved=true,enabled=false,lostFound=true,
  farming=false,pauseToggle=false,paused=true,zoneRotation=rotation})
 f.root._cf=frame(f.auctionZone.Position+vector(0,3,0))
 f.open(false);f.startWatcher();f.advance(.03)
 assert(#f.moves==1 and f.hub.PauseLostFoundVisit.pending and not f.hub.LostFoundDestination,
  'long teleport bypassed the exit check')
 assertOutsideActualAuctionZone(f)
 return f
end

test('paused box trip clears a rotated zone on separate ticks before confirming arrival',function()
 local f=boxTrip({math.pi/2,.55,0})
 f.advance(.05)
 assert(#f.moves==1 and f.hub.PauseLostFoundVisit.pending)
 f.advance(.25)
 local stage=f.hub.PauseLostFoundVisit
 assert(#f.moves==2 and not stage.pending and f.hub.AtLostFound(stage.destination))
 assert(f.root.Position.X==200 and f.hub.ActiveAuctionAreaOpen and f.hub.IndexAuctionSerial==1,
  'checking the exit changed server-owned auction state')
 f.advance(2);assert(#f.moves==2)
end)

test('a rebound into the same auction before or just after box arrival retries the exit',function()
 for _,afterBox in ipairs({false,true}) do
  local f=boxTrip()
  if afterBox then f.advance(.2);assert(f.hub.AtLostFound(f.hub.LostFoundDestination)) end
  f.root._cf=frame(f.auctionZone.Position+vector(0,3,0))
  f.advance(.06)
  assert(not f.hub.LostFoundDestination and f.hub.PauseLostFoundVisit.pending)
  assert(#f.moves==(afterBox and 2 or 1),'immediate teleport loop after server correction')
  f.advance(.86)
  local bids,pauses,lost=f.counts()
  assert(bids==0 and pauses==0 and lost==(afterBox and 2 or 1) and f.hub.AtLostFound(f.hub.LostFoundDestination))
  local moves=#f.moves;f.advance(2);assert(#f.moves==moves,'box trip did not settle')
 end
end)

test('one remaining character contact holds the long teleport until the zone clears',function()
 local f=boxTrip()
 f.player.Character={};f.auctionZone.CanTouch=true
 local limb={IsDescendantOf=function(_,object) return object==f.player.Character end}
 f.auctionZone.GetTouchingParts=function() return {limb} end
 f.advance(.25)
 assert(not f.hub.LostFoundDestination and #f.moves==1,'teleported while a limb was still touching the floor')
 f.auctionZone.GetTouchingParts=function() return {} end
 f.advance(.2)
 assert(f.hub.AtLostFound(f.hub.LostFoundDestination) and #f.moves==2)
end)

test('Auto Pickup steps farther out if a limb is still inside, then stops checking',function()
 local f=fixture({activeZone=true,paused=true,pauseToggle=false})
 f.open(false)
 f.player.Character={};f.auctionZone.CanTouch=true
 local checks=0
 local limb={IsDescendantOf=function(_,object) return object==f.player.Character end}
 f.auctionZone.GetTouchingParts=function() checks+=1;return checks==1 and {limb} or {} end
 f.startWatcher();f.advance(1.5)
 assert(#f.moves==2 and checks==2,'the edge touch should trigger one extra step and a single recheck')
 local _,first=projectedBoundaryDistance(f.auctionZone,f.moves[1])
 local _,second=projectedBoundaryDistance(f.auctionZone,f.moves[2])
 assert(second>first+.9 and not f.hub.LostFoundDestination)
end)

test('leaving the box retires only that visit and a lingering heading cannot pull you back',function()
 local f=boxTrip();f.advance(.2)
 local visit=f.hub.LostFoundDestination;assert(f.hub.AtLostFound(visit))
 f.root._cf=frame(vector(243,3,200));f.advance(1)
 assert(not f.hub.LostFoundDestination and f.hub.PauseLostFoundVisit.departed
  and f.hub.PickupPauseStatus=='Left Lost & Found' and #f.moves==2)
 f.open(true);f.bid(6500,f.other);assert(f.allowed() and f.ensure(true))
 assert((f.root.Position-f.auctionZone.Position).Magnitude<4)
 f.advance(.4);assert(#f.moves==3 and not f.hub.LostFoundDestination)
end)

test('outbid, completion, new auction and toggle off cancel a box trip between legs',function()
 for _,cancel in ipairs({
  function(f) f.open(true);f.bid(5500,f.other);assert(f.allowed() and f.ensure(true)) end,
  function(f) f.complete() end,
  function(f) f.hub.IndexAuctionSerial+=1;f.hub.ActiveAuctionAreaGarage=f.otherGarage end,
  function(f) f.toggle('LostFoundUnloader',false) end,
  function(f) f.destroy() end
 }) do
  local f=boxTrip();cancel(f);local moves=#f.moves;f.advance(.9)
  assert(#f.moves==moves and not f.hub.LostFoundDestination,'cancelled pause moved to the box')
 end
end)

test('a neighboring AuctionZone is never used and a newly streamed own zone is retried',function()
 local neighbor=fixture({entryRemoved=true,otherZone=true})
 assert(not neighbor.stage() and #neighbor.moves==0,'used a different garage AuctionZone')
 local delayed=fixture({activeZone=true,zoneUnavailable=true,entryRemoved=true})
 assert(not delayed.stage() and #delayed.moves==0)
 delayed.auctionZone.Parent=delayed.garage
 assert(delayed.hub.RetryPickupPauseStage());assertOutsideActualAuctionZone(delayed)
end)

test('pitched and rolled flat zones with thin local Z or X move outside their real projected boundary',function()
 local cases={
  {rotation={math.pi/2,0,0},entrySize=vector(12,8,.2)},
  {rotation={-math.pi/2,.4,0},entrySize=vector(12,8,.2)},
  {rotation={0,0,math.pi/2},entrySize=vector(.2,12,8)},
  {rotation={0,.6,-math.pi/2},entrySize=vector(.2,12,8)},
  {rotation={.35,.6,.4},entrySize=vector(12,.2,8)},
 }
 for _,options in ipairs(cases) do
  local f=fixture(options)
  assert(f.stage(),'legal rotated entry zone never moved: '..tostring(f.hub.PickupPauseStatus))
  assertBeyondProjectedPart(f);assert(#f.moves==1 and not f.hub.PickupPauseStage.pending)
 end
end)

test('entry-container selection measures projected footprint instead of local X times Z',function()
 for _,shape in ipairs({{rotation={math.pi/2,0,0},entrySize=vector(12,8,.2)},
  {rotation={0,0,math.pi/2},entrySize=vector(.2,12,8)}}) do
  shape.entryContainer='Folder';shape.promptSize=vector(4,.2,4)
  local f=fixture(shape);assert(f.stage())
  assert(f.hub.PickupPauseStage.zone==f.entry,'tiny prompt won selection over a wide rotated floor')
  assertBeyondProjectedPart(f)
 end
end)

test('rotated and mirrored entrances stage just beyond the actual auction rectangle',function()
 for _,yaw in ipairs({0,math.pi/2,math.pi/4,-math.pi/3}) do
  for _,mirrored in ipairs({false,true}) do
   local f=fixture({yaw=yaw,mirrored=mirrored})
   assert(f.stage());assertOutside(f);assert(#f.moves==1)
   assert(f.stage());assert(#f.moves==1,'polling teleported repeatedly')
  end
 end
 local centered=fixture({centered=true,yaw=.7});assert(centered.stage());assertOutside(centered)
end)

test('disabled pickup and disabled pause never stage or teleport',function()
 local f=fixture({enabled=false});assert(not f.stage());assert(#f.moves==0 and not f.hub.IsPickupPauseStaged())
 f=fixture();f.state.PauseAuction=false;assert(not f.stage() and #f.moves==0 and not f.hub.IsPickupPauseStaged())
end)

test('manual auction stages with farming off and generic positioning preserves it',function()
 local f=fixture({farming=false})
 assert(f.stage());assertOutside(f)
 assert(f.ensure());assert(#f.moves==1 and #f.teleports==0)
 assert(f.hub.IsPickupPauseStaged())
 local off=fixture({enabled=false,farming=false})
 assert(not off.ensure(true));assert(#off.moves==0 and #off.teleports==0)
end)

test('active and transient inactive-to-active buttons cannot undo a pause stage',function()
 local f=fixture();assert(f.stage())
 for _=1,5 do assert(not f.allowed());assert(f.ensure());assert(not f.ensure(true)) end
 assert(#f.moves==1 and #f.teleports==0)
 for _=1,3 do
  f.button.Active=false;assert(not f.allowed())
  f.button.Active=true;assert(not f.allowed());assert(not f.ensure(true))
 end
 assert(#f.moves==1 and #f.teleports==0,'pause button transition returned to the auction')
 f.bid(6000,f.other);assert(f.allowed());assert(f.ensure(true))
 assert(#f.teleports==1 and f.teleports[1]==f.garage and not f.hub.IsPickupPauseStaged())
 assert((f.root.Position-f.entry.Position).Magnitude<4)
end)

test('confirmed outbid returns from manual stage while own and stale updates do not',function()
 for _,winnerKind in ipairs({'instance','name','id'}) do
  local f=fixture({farming=false})
  f.bid(5000,f.player);assert(f.stage())
  f.bid(4500,f.other);assert(not f.allowed(),'old amount triggered rebid')
  f.bid(5500,f.player);assert(not f.allowed(),'own bid triggered rebid')
  local winner=winnerKind=='instance' and f.other or winnerKind=='name' and f.other.Name or f.other.UserId
  f.bid(6000,winner);assert(f.allowed());assert(f.ensure(true))
  assert(#f.teleports==1 and not f.hub.IsPickupPauseStaged())
 end
end)

test('unknown, starting and wrong-garage bid messages cannot release staging',function()
 local f=fixture();f.bid(5000,f.player);assert(f.stage())
 f.bid(6000,f.other,f.otherGarage)
 f.bid(6000,f.other,nil,'Starting')
 f.bid(6000,'Auctioneer')
 f.bid(6000,987654321)
 f.bid(6000,nil)
 assert(not f.allowed());assert(f.ensure());assert(#f.moves==1 and #f.teleports==0)
end)

test('failed return keeps stage and blocks an actual bid',function()
 local f=fixture({returnFailure=true});assert(f.stage())
 f.bid(6000,f.other);assert(f.allowed());assert(not f.ensure(true))
 assert(f.hub.IsPickupPauseStaged() and #f.moves==1 and #f.teleports==0)
end)

test('serial, root, option, pause, destruction and completion invalidate stage',function()
 local changes={
  function(f) f.hub.IndexAuctionSerial+=1 end,
  function(f) f.rootAvailable(false) end,
  function(f) f.state.AutoPickupWonItems=false end,
  function(f) f.state.PauseAuction=false end,
  function(f) f.destroy() end,
  function(f) f.complete() end,
  function(f) f.garage.Parent=nil end,
  function(f) f.hub.ActiveAuctionAreaGarage=f.otherGarage end,
  function(f) f.hub.ClearPickupPauseStage() end,
 }
 for _,change in ipairs(changes) do
  local f=fixture();assert(f.stage());change(f)
  assert(not f.hub.IsPickupPauseStaged(),'stale context retained pause stage')
  assert(f.hub.PickupPauseStage==nil and #f.moves==1)
 end
end)

test('mismatched serial cannot stage and closed area retains its captured garage',function()
 local stale=fixture();assert(not stale.stage(nil,2));assert(#stale.moves==0)
 local f=fixture({farming=false});assert(f.stage())
 f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
 assert(f.hub.IsPickupPauseStaged());assert(f.ensure());assert(#f.moves==1)
 f.bid(6000,f.other);assert(f.allowed());assert(f.ensure(true))
 assert(f.teleports[1]==f.garage)
end)

test('released pickup handoffs clear old destinations and cannot requeue from closed context',function()
 for _,outcome in ipairs({'expired','lost','left'}) do
  local f=fixture({farming=false,paused=true,activeZone=true,entryRemoved=true})
  f.open(false);f.startWatcher();f.advance(.1)
  assert(f.hub.IsPickupPauseStaged() and #f.moves==1)
  f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
  f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
  f.hub.PickupHandoff={garage=f.garage,serial=1,outcome=outcome}
  -- Returning inside the old zone must not wake its destination retry.
  f.root.CFrame=frame(f.auctionZone.Position+vector(0,3,0))
  local moves=#f.moves
  f.advance(.5)
  assert(f.hub.PickupPauseStage==nil and not f.hub.HasPauseDestination(),outcome..' retained the old pause')
  assert(#f.moves==moves,outcome..' repositioned at the abandoned garage')
  assert(not f.hub.QueuePickupPauseStage(nil,1,true),outcome..' requeued from ClosedAuctionContext')
  assert(not f.hub.StagePickupPauseOutside(f.garage,1,true),outcome..' directly staged the released auction')
  f.advance(.5);assert(#f.moves==moves and f.hub.PickupPauseStage==nil)
 end
end)

test('released handoffs also retire their Lost Found pause destination',function()
 for _,outcome in ipairs({'expired','lost','left'}) do
  local f=fixture({farming=false,enabled=false,lostFound=true,paused=true})
  f.open(false);f.startWatcher();f.advance(.1)
  assert(f.hub.IsLostFoundPauseHeld())
  f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
  f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
  f.hub.PickupHandoff={garage=f.garage,serial=1,outcome=outcome}
  local moves=#f.moves
  f.advance(.5)
  assert(f.hub.PauseLostFoundVisit==nil and not f.hub.HasPauseDestination())
  assert(not f.hub.QueueLostFoundPauseStage(nil,1,true),'released auction requeued a Lost Found visit')
  assert(#f.moves==moves,'released auction moved back to Lost Found')
 end
end)

test('live paused auctions and unrelated released handoffs preserve the current destination',function()
 local handoffs={
  function(f) return {garage=f.garage,serial=1} end,
  function(f) return {garage=f.otherGarage,serial=1,outcome='expired'} end,
  function(f) return {garage=f.garage,serial=0,outcome='left'} end,
 }
 for _,makeHandoff in ipairs(handoffs) do
  local f=fixture({farming=false,paused=true,activeZone=true})
  f.hub.PickupHandoff=makeHandoff(f)
  f.open(false);f.startWatcher();f.advance(.1)
  assert(f.hub.IsPickupAuctionPaused(),'visible live pause was not detected')
  assert(f.hub.IsPickupPauseStaged());assertOutsideActualAuctionZone(f)
  local moves=#f.moves
  f.state.Farming=true;f.runIds.Farming+=1;f.advance(.4)
  assert(f.hub.IsPickupPauseStaged() and #f.moves==moves,'restart discarded a live pause')
  f.pausePanel.Visible=false
  assert(not f.hub.IsPickupAuctionPaused(),'hidden pause was reported visible')
 end
end)

test('folder garages can stage from their actual entry without model bounds',function()
 for _,yaw in ipairs({0,.7}) do
  local f=fixture({garageClass='Folder',yaw=yaw});assert(f.stage());assertOutside(f)
 end
end)

test('failed model bounds do not block an available auction rectangle',function()
 local f=fixture({badBounds=true,yaw=.6});assert(f.stage());assertOutside(f)
 assert(not f.hub.PickupPauseStage.pending and #f.moves==1)
end)

test('folder and model entries use zone extent instead of tiny prompt anchor',function()
 for _,class in ipairs({'Folder','Model'}) do
  local f=fixture({entryContainer=class,yaw=.4})
  assert(f.prompt and f.prompt.Size.X==1)
  assert(f.stage());assertOutside(f)
  assert((f.root.Position-f.entry.Position).Magnitude>6,'stopped inside the large zone beside tiny prompt')
 end
end)

test('large garage bounds do not send the player far from the entry',function()
 local f=fixture({giantBounds=true});assert(f.stage());assertOutside(f)
 assert((f.root.Position-f.entry.Position).Magnitude<8,'full garage extent selected as destination')
end)

test('missing root remains pending and retries its move without returning to bid',function()
 local f=fixture({farming=false});f.rootAvailable(false)
 assert(not f.stage());assert(f.hub.IsPickupPauseStaged() and f.hub.PickupPauseStage.pending)
 assert(f.ensure() and not f.ensure(true));assert(not f.allowed())
 assert(not f.hub.RetryPickupPauseStage());assert(#f.moves==0)
 f.rootAvailable(true);assert(f.hub.RetryPickupPauseStage());assertOutside(f)
 assert(not f.hub.PickupPauseStage.pending and not f.allowed())
 for _=1,5 do assert(f.hub.RetryPickupPauseStage()) end
 assert(#f.moves==1 and #f.teleports==0,'successful retry moved again')
end)

test('streaming entry geometry is retried while generic and actual bidding stay held',function()
 local f=fixture({noEntry=true,noDestination=true})
 assert(not f.stage());assert(f.hub.IsPickupPauseStaged() and f.hub.PickupPauseStage.pending)
 for _=1,4 do
  assert(not f.hub.RetryPickupPauseStage());assert(f.ensure());assert(not f.ensure(true));assert(not f.allowed())
 end
 assert(#f.moves==0 and #f.teleports==0)
 f.options.noEntry=false;f.options.noDestination=false
 assert(f.hub.RetryPickupPauseStage());assertOutside(f)
 assert(#f.moves==1 and not f.hub.PickupPauseStage.pending)
end)

test('missing garage context waits for this serial and rejects obsolete requests',function()
 local f=fixture()
 f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
 assert(not f.hub.StagePickupPauseOutside(nil,1))
 assert(f.hub.IsPickupPauseStaged() and f.hub.PickupPauseStage.pending)
 assert(not f.hub.RetryPickupPauseStage() and #f.moves==0)
 f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage
 assert(f.hub.RetryPickupPauseStage());assertOutside(f)
 assert(not f.hub.StagePickupPauseOutside(f.otherGarage,2) and #f.moves==1)
 local stale=fixture({noEntry=true,noDestination=true});assert(not stale.stage())
 stale.hub.IndexAuctionSerial=2
 stale.options.noEntry=false;stale.options.noDestination=false
 assert(not stale.hub.RetryPickupPauseStage() and #stale.moves==0 and stale.hub.PickupPauseStage==nil)
end)

test('a newer own winning bid cancels an outbid while stale own acknowledgement does not',function()
 local f=fixture();f.bid(5000,f.player);assert(f.stage())
 f.bid(6000,f.other);assert(f.allowed())
 f.bid(5500,f.player);assert(f.allowed(),'old acknowledgement masked a newer rival bid')
 f.bid(6000,f.player);assert(f.allowed(),'same-price local echo masked a confirmed rival')
 f.bid(6500,f.player);assert(not f.allowed(),'current own winning bid did not hold the stage')
 assert(not f.ensure(true) and #f.moves==1)
 f.bid(6000,f.other);assert(not f.allowed(),'stale rival bid released the stage again')
end)

test('completion and explicit cancellation clear pending retries without later movement',function()
 for _,finish in ipairs({function(f) f.complete() end,function(f) f.hub.ClearPickupPauseStage() end,
  function(f) f.state.AutoPickupWonItems=false end}) do
  local f=fixture({noEntry=true,noDestination=true});assert(not f.stage())
  finish(f);f.options.noEntry=false;f.options.noDestination=false
  assert(not f.hub.RetryPickupPauseStage() and #f.moves==0 and f.hub.PickupPauseStage==nil)
 end
end)

if fixture().startWatcher then
 test('actual pause watcher retries only the pending move and never resends bid or pause',function()
  local f=fixture({farming=false,noEntry=true,noDestination=true});f.state.AutoBid=true
  f.startWatcher();confirmFirstBid(f,.18)
  local bids,pauses,lost=f.counts()
  assert(bids==1 and pauses==1 and lost==0,'watcher did not issue exactly one initial bid/pause')
  assert(f.hub.IsPickupPauseStaged() and f.hub.PickupPauseStage.pending and #f.moves==0)
  f.button.Active=false;f.advance(.04);f.button.Active=true;f.advance(.04)
  f.options.noEntry=false;f.options.noDestination=false;f.advance(.08)
  assertOutside(f);assert(#f.moves==1 and not f.hub.PickupPauseStage.pending)
  f.advance(.4);bids,pauses,lost=f.counts()
  assert(bids==1 and pauses==1 and lost==0 and #f.moves==1,'retry rebid, repaused or undid staging')
 end)

 test('actual watcher clears pending on win and retains the disabled-option Lost Found path',function()
  local waiting=fixture({farming=false,noEntry=true,noDestination=true});waiting.state.AutoBid=true
  waiting.startWatcher();confirmFirstBid(waiting,.18);assert(waiting.hub.PickupPauseStage.pending)
  waiting.complete();waiting.options.noEntry=false;waiting.options.noDestination=false;waiting.advance(.1)
  assert(waiting.hub.PickupPauseStage==nil and #waiting.moves==0,'completed auction retried an obsolete move')
  local off=fixture({enabled=false,lostFound=true});off.state.AutoBid=true
  off.startWatcher();confirmFirstBid(off,.3)
  local bids,pauses,lost=off.counts()
  assert(bids==1 and pauses==1 and lost==1 and off.hub.PickupPauseStage==nil,'disabled option changed pause behavior')
 end)
end

if fixture().startWatcher and fixture().hub.ObservePickupPausedUI then
 test('visible paused sibling stages manual auction with Farming AutoBid and Pause toggle off',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  f.bidding.Visible=false;f.startWatcher();f.advance(.1)
  assertOutside(f);assert(f.hub.IsPickupPauseStaged() and f.hub.PickupPauseStage.observedPaused)
  local bids,pauses,lost=f.counts();assert(bids==0 and pauses==0 and lost==0)
  assert(f.ensure() and #f.moves==1)
 end)

 test('late pickup enable observes an already paused auction without another bid',function()
  local f=fixture({enabled=false,farming=false,pauseToggle=false,paused=true})
  f.open(false);f.startWatcher();f.advance(.1);assert(#f.moves==0)
  if f.hasToggle('AutoPickupWonItems') then f.toggle('AutoPickupWonItems',true)
  else f.state.AutoPickupWonItems=true;f.startWatcher() end
  f.advance(.1)
  assertOutside(f);local bids,pauses=f.counts();assert(bids==0 and pauses==0)
 end)

 test('late pickup enable after the watcher already paused is independently armed by visible UI',function()
  local f=fixture({enabled=false,farming=false});f.state.AutoBid=true
  f.startWatcher();confirmFirstBid(f,.18)
  local bids,pauses,lost=f.counts();assert(bids==1 and pauses==1 and lost==0 and #f.moves==0)
  f.pausePanel.Visible=true
  if f.hasToggle('AutoPickupWonItems') then f.toggle('AutoPickupWonItems',true)
  else f.state.AutoPickupWonItems=true;f.startWatcher() end
  f.advance(.3)
  assertOutside(f);bids,pauses,lost=f.counts();assert(bids==1 and pauses==1 and lost==0)
 end)

 test('stale visible pause cannot bind a new auction serial',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  f.startWatcher();f.advance(.1);assert(#f.moves==1)
  f.hub.IndexAuctionSerial=2;f.hub.ActiveAuctionAreaGarage=f.otherGarage;f.advance(.2)
  assert(#f.moves==1 and not f.hub.IsPickupPauseStaged(),'old visible pause moved at a new auction')
  f.pausePanel.Visible=false;f.advance(.05);f.pausePanel.Visible=true;f.advance(.3)
  assert(f.hub.PickupPauseObservation.serial==2 and f.hub.PickupPauseStage.garage==f.otherGarage)
 end)

 test('hidden pause ancestry and disabled controller do not authorize a move',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.controller.Enabled=false
  f.open(false);f.startWatcher();f.advance(.3);assert(#f.moves==0)
  f.controller.Enabled=true;f.pausePanel.Visible=false;f.advance(.3);assert(#f.moves==0)
  f.pausePanel.Visible=true;f.advance(.3);assertOutside(f)
 end)

 test('offscreen pause text cannot stage or keep holding a naturally finished auction',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  f.controller.AbsolutePosition={X=0,Y=36};f.controller.AbsoluteSize={X=1024,Y=700}
  f.pauseLabel.AbsolutePosition={X=100,Y=736};f.pauseLabel.AbsoluteSize={X=500,Y=50}
  f.startWatcher();f.advance(.3)
  assert(#f.moves==0 and not f.hub.IsPickupPauseStaged(),'offscreen paused text authorized movement')
  f.pauseLabel.AbsolutePosition.Y=400;f.advance(.3);assertOutside(f)
  assert(f.hub.IsPickupPauseStaged(),'onscreen paused text was not observed')
  f.pauseLabel.AbsolutePosition.Y=736;f.advance(.3)
  assert(f.pauseLabel.Visible and not f.hub.HasPauseDestination(),'offscreen paused text retained destination hold')
 end)

 test('manual unpause clears observed authorization without a script Pause toggle',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  f.startWatcher();f.advance(.1);assert(f.hub.IsPickupPauseStaged())
  f.pausePanel.Visible=false;f.advance(.04)
  assert(not f.hub.HasPauseDestination(),'manual unpause retained a stale bid hold')
 end)

 test('a reset position is retried with bounded cadence and attempts',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  f.startWatcher();f.advance(.1);assert(f.hub.PickupPauseStage.moveAttempts==1)
  f.root.CFrame=frame(f.entry.Position+vector(0,3,0));f.advance(.1)
  assert(f.hub.PickupPauseStage.moveAttempts==1,'rebound retry did not respect its interval')
  f.advance(.3);assertOutside(f);assert(f.hub.PickupPauseStage.moveAttempts==2)
  for _=1,8 do
   f.root.CFrame=frame(f.entry.Position+vector(0,3,0));f.advance(.4)
  end
  assert(f.hub.PickupPauseStage.moveAttempts==5,'rebound retries were not bounded')
  f.advance(3);assert(#f.notices==1 and f.hub.PickupPauseStatus:find('resetting',1,true))
 end)

 test('unload ownership holds and later resumes a current paused destination',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  local held=true;f.hub.IsWonPickupMovementHeld=function() return held end
  f.startWatcher();f.advance(.4);assert(#f.moves==0 and f.hub.IsPickupPauseStaged())
  held=false;f.advance(.1);assertOutside(f)
  f.hub.UnloadBusy=true;f.root.CFrame=frame(vector(200,3,200));f.advance(.1)
  local moves=#f.moves;assert(not f.allowed())
  f.hub.UnloadBusy=false;f.advance(.1);assertOutside(f);assert(#f.moves==moves+1)
 end)

 test('farming state and run changes leave a current manual pause stage intact',function()
  local f=fixture({paused=true});f.state.AutoBid=false
  f.startWatcher();f.advance(.1);assertOutside(f)
  f.state.Farming=false;f.runIds.Farming+=1;f.advance(.1)
  assert(f.hub.IsPickupPauseStaged() and #f.moves==1 and f.ensure())
 end)

 test('Lost Found alone holds its box independently of Farming and AutoBid',function()
  local f=fixture({enabled=false,lostFound=true,farming=false,pauseToggle=false,paused=true})
  f.open(false);f.startWatcher();f.advance(.2)
  local bids,pauses,lost=f.counts();assert(lost==1 and bids==0 and pauses==0)
  assert(f.root.Position.X==200 and f.hub.IsLostFoundPauseHeld() and f.hub.PickupPauseStage==nil)
  assert(f.ensure());f.open(true);assert(not f.allowed() and not f.ensure(true))
  assert(f.root.Position.X==200,'generic bid positioning undid Lost Found pause destination')
  f.hub.ClearPickupPauseStage();assert(f.hub.IsLostFoundPauseHeld(),'pickup cancellation cleared the LF hold')
  f.pausePanel.Visible=false;f.advance(.04);assert(not f.hub.HasPauseDestination())
 end)

 test('both enabled choose outside during a manual pause and never fight over Lost Found',function()
  local f=fixture({lostFound=true,farming=false,pauseToggle=false,paused=true});f.open(false)
  f.startWatcher();f.advance(.4);assertOutside(f)
  local _,_,lost=f.counts();assert(lost==0 and f.hub.PauseLostFoundVisit==nil)
 end)

 test('switching a Lost Found hold to pickup creates its own outside record',function()
  local f=fixture({enabled=false,lostFound=true,farming=false,paused=true})
  f.startWatcher();f.advance(.1);local previous=f.hub.PauseLostFoundVisit;assert(previous and previous.kind=='lostfound')
  f.state.AutoPickupWonItems=true
  local outside=f.hub.QueuePickupPauseStage(f.garage,1,true)
  assert(outside and outside~=previous and outside.kind=='outside','pickup borrowed the LF record')
  f.advance(.1);assertOutside(f);assert(f.hub.PauseLostFoundVisit==nil)
 end)

 test('missing paused-auction context reports its reason once and recovers when available',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  f.hub.ActiveAuctionAreaOpen=false;f.hub.ActiveAuctionAreaGarage=nil
  f.startWatcher();f.advance(5.4)
  assert(#f.moves==0 and #f.notices==1 and f.hub.PickupPauseStatus:find('location',1,true))
  f.advance(1);assert(#f.notices==1)
  f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage;f.advance(.1)
  assertOutside(f)
 end)

 test('observed old pause does not rearm during a confirmed rebid before own acknowledgement',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  f.startWatcher();f.advance(.1);assertOutside(f)
  f.open(true);f.bid(6000,f.other);assert(f.allowed());assert(f.ensure(true))
  local moves=#f.moves;assert(not f.hub.HasPauseDestination())
  f.advance(.1)
  assert(#f.moves==moves and not f.hub.HasPauseDestination(),'stale pause label rearmed before the rebid registered')
  f.bid(6500,f.player);f.advance(.1)
  assertOutside(f);assert(#f.moves==moves+1 and f.hub.IsPickupPauseStaged())
 end)

 test('recoverable observer errors do not kill the watcher',function()
  local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
  local observe=f.hub.ObservePickupPausedUI;local failed=false
  f.hub.ObservePickupPausedUI=function()
   if not failed then failed=true;error('temporary UI read failure') end
   return observe()
  end
  f.startWatcher();f.advance(.1);assert(failed);assertOutside(f)
 end)
end

if fixture().hasToggle('AutoPickupWonItems') then
 test('all-off startup launches no pause worker and performs no game UI reads',function()
  local f=fixture({enabled=false,farming=false,pauseToggle=false,paused=true})
  for _=1,25 do f.startWatcher();f.advance(2) end
  local m=f.metrics()
  assert(m.spawned==0 and m.queued==0 and m.resumes==0 and not m.running,
   'disabled startup created a background pause worker')
  assert(m.scans==0 and m.lookups==0 and m.auctionReads==0,
   'disabled startup inspected the game interface')
  assert(#f.moves==0)
 end)

 test('disabled direct pause observers do not scan and retire stale authorization',function()
  local f=fixture({enabled=false,farming=false,pauseToggle=false,paused=true})
  f.hub.PickupPauseObservation={visible=true,serial=1,garage=f.garage}
  f.hub.PickupPauseRebidSuppression={serial=1,garage=f.garage}
  f.hub.PickupPauseStage={serial=1,garage=f.garage}
  f.hub.PauseLostFoundVisit={serial=1,garage=f.garage}
  for _=1,40 do
   assert(not f.hub.ObservePickupPausedUI())
   assert(not f.hub.IsPickupAuctionPaused())
   f.advance(.3)
  end
  local m=f.metrics()
  assert(m.scans==0 and m.lookups==0 and m.spawned==0,'disabled observer inspected UI')
  assert(not f.hub.PickupPauseObservation and not f.hub.PickupPauseRebidSuppression
   and not f.hub.PickupPauseStage and not f.hub.PauseLostFoundVisit,
   'disabled observer retained stale pause authorization')
 end)

 test('Pause Auction alone indexes the heading only when Auto Bid has a scoped receipt',function()
  for _,autoBid in ipairs({false,true}) do
   local f=fixture({enabled=false,farming=false,pauseToggle=false})
   f.state.AutoBid=autoBid;f.startWatcher()
   f.button.Active=false
   f.toggle('PauseAuction',true)
   f.advance(.3)
   assert(f.metrics().scans==0 and f.metrics().lookups==0,'idle pause watcher read the game controller')
   f.button.Active=true
   if autoBid then confirmFirstBid(f,.6) else f.advance(.6) end
   local m=f.metrics();local bids,pauses,lost=f.counts()
   assert(m.spawned==1 and m.queued==1 and m.running,'pause callback did not start exactly one worker')
   assert(m.scans==(autoBid and 1 or 0),'pause-only observer did not index exactly once per active session')
   assert(bids==(autoBid and 1 or 0) and pauses==(autoBid and 1 or 0) and lost==0,
    'the pause-only idle gate changed active bid/pause behavior')
   f.toggle('PauseAuction',false);f.advance(.1);m=f.metrics()
   assert(m.queued==0 and not m.running and m.uiConnections==0 and m.scans==(autoBid and 1 or 0),
    'pause-only worker kept scanning or retained listeners after stopping')
  end
 end)

 test('actual late-enable callbacks start manual pickup and Lost Found independently of Farming',function()
  for _,key in ipairs({'AutoPickupWonItems','LostFoundUnloader'}) do
   local f=fixture({enabled=false,farming=false,pauseToggle=false,paused=true})
   f.open(false);f.bidding.Visible=false;f.startWatcher();f.advance(1)
   assert(f.metrics().spawned==0)
   f.toggle(key,true);f.advance(.2)
   local m=f.metrics();local bids,pauses,lost=f.counts()
   assert(m.spawned==1 and m.queued==1 and m.scans>0,'late enable did not wake pause detection')
   assert(bids==0 and pauses==0 and not f.state.Farming and not f.state.AutoBid)
   if key=='AutoPickupWonItems' then
    assertOutside(f);assert(f.hub.IsPickupPauseStaged() and m.pickupEnables==1 and lost==0)
   else
    assert(f.root.Position.X==200 and f.hub.IsLostFoundPauseHeld() and m.lostFoundStarts==1 and lost==1)
   end
  end
 end)

 test('disabling all related toggles stops the worker and clears captured pause state',function()
  local f=fixture({enabled=false,farming=false,pauseToggle=false,paused=true})
  f.open(false)
  for _,key in ipairs({'PauseAuction','LostFoundUnloader','AutoPickupWonItems'}) do f.toggle(key,true) end
  f.advance(.1);assert(f.hub.PickupPauseObservation and f.hub.IsPickupPauseStaged())
  f.hub.PickupPauseRebidSuppression={serial=1,garage=f.garage}
  for _,key in ipairs({'AutoPickupWonItems','LostFoundUnloader','PauseAuction'}) do f.toggle(key,false) end
  local before=f.metrics();f.advance(.1);local stopped=f.metrics()
  assert(stopped.spawned==1 and stopped.queued==0 and not stopped.running,'last disabled feature kept the worker alive')
  assert(stopped.scans==before.scans and stopped.lookups==before.lookups,'worker scanned during retirement')
  assert(not f.hub.PickupPauseObservation and not f.hub.PickupPauseRebidSuppression
   and not f.hub.PickupPauseStage and not f.hub.PauseLostFoundVisit,'worker left stale pause state')
  f.advance(30);local after=f.metrics()
  assert(after.resumes==stopped.resumes and after.scans==stopped.scans and after.auctionReads==stopped.auctionReads,
   'retired worker kept polling')
 end)

 test('rapid toggle cycles reuse one live worker and restart once after retirement',function()
  for _,key in ipairs({'PauseAuction','AutoPickupWonItems','LostFoundUnloader'}) do
   local f=fixture({enabled=false,farming=false,pauseToggle=false,paused=false})
   f.open(false);f.toggle(key,true);f.advance(.01)
   for _=1,20 do
    f.toggle(key,false);f.toggle(key,true);f.startWatcher();f.advance(.001)
   end
   local m=f.metrics()
   assert(m.spawned==1 and m.queued==1 and m.maxQueued==1 and m.running,
    'rapid off/on stacked pause workers for '..key)
   f.toggle(key,false);f.advance(.1);assert(f.metrics().queued==0 and not f.metrics().running)
   f.toggle(key,true);f.advance(.1);m=f.metrics()
   assert(m.spawned==2 and m.queued==1 and m.maxQueued==1 and m.running,
    'retired worker could not restart cleanly for '..key)
   f.toggle(key,false);f.advance(.1);assert(f.metrics().queued==0)
  end
 end)

 test('destroyed hubs stop scanning and cannot restart through any real callback',function()
  local f=fixture({enabled=false,farming=false,pauseToggle=false,paused=true})
  f.open(false);f.toggle('AutoPickupWonItems',true);f.advance(.1)
  assert(f.hub.PickupPauseObservation and f.hub.PickupPauseStage)
  f.destroy();local before=f.metrics();f.advance(.1)
  for _,key in ipairs({'PauseAuction','AutoPickupWonItems','LostFoundUnloader'}) do f.toggle(key,true) end
  for _=1,20 do
   f.startWatcher();assert(not f.hub.ObservePickupPausedUI());assert(not f.hub.IsPickupAuctionPaused());f.advance(.3)
  end
  local m=f.metrics()
  assert(m.spawned==before.spawned and m.queued==0 and not m.running,'destroyed hub restarted its pause worker')
  assert(m.scans==before.scans and m.lookups==before.lookups,'destroyed hub continued inspecting UI')
  assert(not f.hub.PickupPauseObservation and not f.hub.PickupPauseStage and not f.hub.PauseLostFoundVisit)
 end)
end

test('a cached hidden pause heading eliminates repeated full GUI scans',function()
 local f=fixture({farming=false,pauseToggle=false,paused=false});f.open(false)
 for index=1,1000 do
  local label=f.newNode('Unrelated'..index,'TextLabel',f.controller)
  label.Text='Coins: '..index;label.Visible=true
 end
 f.startWatcher();f.advance(.1)
 local first=f.metrics()
 assert(first.scans==1 and first.uiConnections==1003,'initial pause index did not bind exactly once')
 f.advance(8)
 local later=f.metrics()
 assert(later.scans==1,'hidden pause heading caused repeated GUI enumeration')
 assert(later.uiConnections==first.uiConnections,'idle observer accumulated listeners')
 assert(#f.moves==0 and not f.hub.IsPickupAuctionPaused())
 f.pausePanel.Visible=true;f.advance(.04)
 assertOutside(f);assert(f.hub.IsPickupPauseStaged())
 assert(f.metrics().scans==1,'revealing a cached heading caused another full scan')
end)

test('text events detect a manual pause in an existing heading without rescanning',function()
 local f=fixture({farming=false,pauseToggle=false,paused=true});f.open(false)
 f.pauseLabel.Text='Waiting for auction'
 f.startWatcher();f.advance(.1)
 assert(f.metrics().scans==1 and #f.moves==0)
 f.pauseLabel.Text='<b>  Auction   Paused </b>';f.advance(.04)
 assertOutside(f);assert(f.hub.IsPickupPauseStaged())
 f.pauseLabel.Text='Auction resuming';f.advance(.04)
 assert(not f.hub.HasPauseDestination() and not f.hub.IsPickupAuctionPaused())
 assert(f.metrics().scans==1,'changing heading text re-enumerated the GUI')
end)

test('late parented text and reparented subtrees update the pause index immediately',function()
 local f=fixture({farming=false,pauseToggle=false,paused=false});f.open(false)
 f.reparent(f.pausePanel,nil);f.startWatcher();f.advance(.1)
 assert(f.metrics().scans==1 and f.metrics().uiConnections==2)
 local panel=f.newNode('LaterPause','Frame',f.controller);panel.Visible=true
 local label=f.newNode('LateTitle','TextButton',panel);label.Visible=true
 -- A real UI can assign Text after Parent, after DescendantAdded has fired.
 label.Text='AUCTION PAUSED';f.advance(.04)
 assertOutside(f);assert(f.hub.HasPauseDestination() and f.metrics().scans==1)
 f.reparent(panel,nil);f.advance(.04)
 assert(not f.hub.HasPauseDestination() and f.metrics().uiConnections==2)
 assert(label:GetPropertyChangedSignal('Text'):Count()==0,'removed subtree retained a text connection')
 f.reparent(panel,f.controller);f.advance(.04)
 assert(f.hub.HasPauseDestination() and f.metrics().scans==1)
 assert(f.metrics().uiConnections==3,'reparenting duplicated a text connection')
end)

test('replacement game controllers retire old listeners and index the new GUI once',function()
 local f=fixture({farming=false,pauseToggle=false,paused=false});f.open(false)
 f.startWatcher();f.advance(.1);assert(f.metrics().scans==1)
 local old=f.controller
 f.reparent(old,nil)
 local controller=f.newNode('UIControllerGui','ScreenGui',f.playerGui);controller.Enabled=true
 local panel=f.newNode('NewPauseSibling','Frame',controller);panel.Visible=true
 local label=f.newNode('NewHeading','TextBox',panel);label.Visible=true;label.Text='AUCTION PAUSED'
 f.advance(.04)
 assertOutside(f);assert(f.hub.HasPauseDestination() and f.metrics().scans==2)
 assert(old.DescendantAdded:Count()==0 and old.DescendantRemoving:Count()==0)
 assert(f.pauseLabel:GetPropertyChangedSignal('Text'):Count()==0,'old controller still owns a text listener')
 assert(f.metrics().uiConnections==3,'replacement left listeners attached to the old GUI')
 controller.Enabled=false;f.advance(.04)
 assert(not f.hub.HasPauseDestination() and f.metrics().scans==2)
 controller.Enabled=true;f.advance(.04);assert(f.hub.HasPauseDestination())
end)

test('missing game GUI and disabled consumers leave no pause index listeners',function()
 local f=fixture({farming=false,pauseToggle=false,paused=false});f.open(false)
 f.startWatcher();f.advance(.1);assert(f.metrics().uiConnections==3)
 f.reparent(f.controller,nil);f.advance(.04)
 assert(f.metrics().uiConnections==0 and f.metrics().scans==1)
 f.reparent(f.controller,f.playerGui);f.advance(.04)
 assert(f.metrics().uiConnections==3 and f.metrics().scans==2)
 f.toggle('AutoPickupWonItems',false);f.advance(.04)
 assert(f.metrics().uiConnections==0 and f.metrics().scans==2)
 for _=1,5 do
  f.toggle('AutoPickupWonItems',true);f.advance(.04)
  assert(f.metrics().uiConnections==3,'reenabling stacked pause listeners')
  f.toggle('AutoPickupWonItems',false);f.advance(.04)
  assert(f.metrics().uiConnections==0,'disabled pause observer retained listeners')
 end
 f.toggle('AutoPickupWonItems',true);f.advance(.04)
 f.destroy();f.advance(.04)
 assert(f.metrics().uiConnections==0,'destroyed pause observer retained listeners')
end)

test('explicit pause observer teardown releases listeners without waiting for a worker',function()
 local f=fixture({farming=false,pauseToggle=false,paused=false})
 assert(not f.hub.IsPickupAuctionPaused() and f.metrics().uiConnections==3)
 f.hub.StopPickupPauseObserver()
 assert(f.metrics().uiConnections==0)
 f.hub.StopPickupPauseObserver()
 assert(f.metrics().uiConnections==0,'repeated teardown must be idempotent')
end)

print('PASS '..count..' pickup pause runtime tests')
'''

with tempfile.NamedTemporaryFile('w', suffix='.luau', delete=False) as handle:
    handle.write(harness)
    path = Path(handle.name)
try:
    result = subprocess.run([luau, str(path)], text=True, capture_output=True)
    print(result.stdout, end='')
    if result.returncode:
        print(result.stderr, end='', file=sys.stderr)
        raise SystemExit(result.returncode)
finally:
    path.unlink()

