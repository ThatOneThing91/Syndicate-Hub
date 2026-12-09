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
        and node.targets[0].id in ('HELPERS', 'ENSURE')
    }
    source = fragments['HELPERS'] + '\n' + fragments['ENSURE'] + 'local function TeleportToBidEntrySquare()\n'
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
start = source.index('ThisHubInstance.EnsureBidPosition = function(')
end = source.index('local function TeleportToBidEntrySquare()', start)
ensure = source[start:end]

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
local function fixture(options)
 options=options or {}
 local methods={}
 local moves={}
 local nodeMeta={__index=function(self,key)
  if key=='Position' then return self._cf and self._cf.Position or vector() end
  if key=='CFrame' then return self._cf end
  return methods[key]
 end,__newindex=function(self,key,value)
  if key=='CFrame' then rawset(self,'_cf',value);if self.trackMoves then table.insert(moves,value.Position) end
  else rawset(self,key,value) end
 end}
 local function node(name,class,parent)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={}},nodeMeta)
  if parent and parent.children then table.insert(parent.children,result) end
  return result
 end
 function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
 function methods:FindFirstChild(name,recursive)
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
 function methods:GetBoundingBox()
  if options.badBounds then error('bounds unavailable') end
  return self.boxFrame,self.boxSize
 end
 local world=node('Workspace','Workspace')
 local garage=node('Active auction','Model',world)
 local otherGarage=node('Different auction','Model',world)
 local yaw=options.yaw or 0
 local center=options.center or vector(30,0,50)
 garage.boxFrame=frame(center,yaw);garage.boxSize=vector(20,10,40)
 local entry=node('EntrySquare','Part',garage)
 local side=options.mirrored and -1 or 1
 local offset=options.centered and vector() or garage.boxFrame.LookVector*(16*side)
 entry.CFrame=frame(center+offset,yaw);entry.Size=vector(12,.2,8)
 local root=node('HumanoidRootPart','Part',world)
 root.Size=vector(2,2,1);root.CFrame=frame(entry.Position+vector(0,3,0));root.trackMoves=true
 local currentRoot=root
 local LocalPlayer=node('LocalUser','Player',world);LocalPlayer.UserId=123
 local other=node('OtherUser','Player',world);other.UserId=456
 local Players={FindFirstChild=function(_,name)
  if name==LocalPlayer.Name then return LocalPlayer elseif name==other.Name then return other end
 end,GetPlayerByUserId=function(_,id)
  if id==LocalPlayer.UserId then return LocalPlayer elseif id==other.UserId then return other end
 end}
 local State={AutoPickupWonItems=options.enabled~=false,PauseAuction=true,Farming=options.farming~=false}
 local RunIds={Farming=1}
 local HubDestroyed=false
 local ThisHubInstance={IndexAuctionSerial=1,ActiveAuctionAreaOpen=true,ActiveAuctionAreaGarage=garage}
 local FarmingBidGarage=garage
 local FarmingCurrentGarage=garage
 local open=true
 local completed=false
 local button={Visible=true,Active=true}
 local teleports={}
 local function GetRoot() return currentRoot end
 local function GetGarageEntry(g) return not options.noEntry and g:FindFirstChild('EntrySquare',true) end
 local function GetGarageDestination(g) return not options.noDestination and g:FindFirstChild('EntrySquare',true) end
 local function AuctionIsOpen() return open end
 local function GetBidButton() return open and button.Visible and button.Active and button or nil end
 local function TeleportToGarage(g)
  if options.returnFailure then return false end
  table.insert(teleports,g)
  local destination=GetGarageDestination(g)
  if not destination then return false end
  currentRoot.CFrame=frame(destination.Position+vector(0,3,0))
  return true
 end
 ThisHubInstance.HasCompletedAuction=function(g) return completed and (g==nil or g==garage) end
'''+helpers+'\n'+ensure+r'''
 return {hub=ThisHubInstance,state=State,runIds=RunIds,garage=garage,otherGarage=otherGarage,
  root=root,entry=entry,button=button,moves=moves,teleports=teleports,other=other,player=LocalPlayer,
  stage=function(g,serial) return ThisHubInstance.StagePickupPauseOutside(g or garage,serial or 1) end,
  ensure=function(forBid) return ThisHubInstance.EnsureBidPosition(forBid) end,
  allowed=function() return ThisHubInstance.PickupPauseBidAllowed(GetBidButton()) end,
  bid=function(amount,winner,g,phase)
   ThisHubInstance.ObservePickupPauseBidUpdate(amount,phase or 'Bidding',winner,nil,g or garage)
  end,
  destroy=function() HubDestroyed=true end,
  complete=function() completed=true end,
  rootAvailable=function(value) currentRoot=value and root or nil end,
  open=function(value) open=value end,
 }
end
local count=0
local function test(name,fn) fn();count+=1;print('PASS '..name) end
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
 assert((point-f.garage.boxFrame.Position):Dot(outward)>radius(f.garage.boxFrame,f.garage.boxSize,outward)+2.9,
  'staging point is inside/touching the garage bounds')
 assert((point-f.entry.Position):Dot(outward)>radius(f.entry.CFrame,f.entry.Size,outward)+2.9,
  'staging point is inside/touching the auction square')
 assert(close(point.Y,3),'staging changed standing height')
end

test('rotated and mirrored entrances stage beyond auction and garage bounds',function()
 for _,yaw in ipairs({0,math.pi/2,math.pi/4,-math.pi/3}) do
  for _,mirrored in ipairs({false,true}) do
   local f=fixture({yaw=yaw,mirrored=mirrored})
   assert(f.stage());assertOutside(f);assert(#f.moves==1)
   assert(f.stage());assert(#f.moves==1,'polling teleported repeatedly')
  end
 end
 local centered=fixture({centered=true,yaw=.7});assert(centered.stage());assertOutside(centered)
end)

test('disabled option and unavailable geometry do not teleport',function()
 for _,options in ipairs({{enabled=false},{noEntry=true,noDestination=true},{badBounds=true}}) do
  local f=fixture(options);assert(not f.stage());assert(#f.moves==0 and not f.hub.IsPickupPauseStaged())
 end
 local f=fixture();f.rootAvailable(false);assert(not f.stage() and #f.moves==0)
 f=fixture();f.state.PauseAuction=false;assert(not f.stage() and #f.moves==0)
end)

test('manual auction stages with farming off and generic positioning preserves it',function()
 local f=fixture({farming=false})
 assert(f.stage());assertOutside(f)
 assert(f.ensure());assert(#f.moves==1 and #f.teleports==0)
 assert(f.hub.IsPickupPauseStaged())
 local off=fixture({enabled=false,farming=false})
 assert(not off.ensure(true));assert(#off.moves==0 and #off.teleports==0)
end)

test('stale active button is held until a new inactive-to-active opportunity',function()
 local f=fixture();assert(f.stage())
 for _=1,5 do assert(not f.allowed());assert(f.ensure());assert(not f.ensure(true)) end
 assert(#f.moves==1 and #f.teleports==0)
 f.button.Active=false;assert(not f.allowed())
 f.button.Active=true;assert(f.allowed());assert(f.ensure(true))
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

test('serial, run, root, option, pause, destruction and completion invalidate stage',function()
 local changes={
  function(f) f.hub.IndexAuctionSerial+=1 end,
  function(f) f.runIds.Farming+=1 end,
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
