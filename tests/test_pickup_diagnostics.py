"""Exercise read-only scoped pickup diagnostics and clipboard fallbacks.

python tests/test_pickup_diagnostics.py /path/to/luau [--decoded /path/to/source.lua]
python tests/test_pickup_diagnostics.py /path/to/luau --snippet /path/to/snippet.lua
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) > 2 and sys.argv[2] in ('--decoded', '--snippet'):
    source = Path(sys.argv[3]).read_text()
else:
    wrapper = (Path(__file__).resolve().parents[1] / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((v-key[i % len(key)]-(i+1) % 251) % 256 for i, v in enumerate(raw)).decode()
start = source.index('-- Pickup diagnostics:')
code = source[start:source.index('-- End pickup diagnostics.', start)]

harness = r'''
local function fixture(options)
 options=options or {}
 local methods={}
 local scans={}
 local function node(name,class,parent)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={},attributes={}}, {__index=methods})
  if parent then table.insert(parent.children,result) end
  return result
 end
 function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
 function methods:GetAttribute(key) return self.attributes[key] end
 function methods:FindFirstChild(name,recursive)
  for _,child in ipairs(self.children) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChild(name,true);if found then return found end end end
 end
 function methods:FindFirstChildWhichIsA(class,recursive)
  for _,child in ipairs(self.children) do if child:IsA(class) then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChildWhichIsA(class,true);if found then return found end end end
 end
 function methods:GetFullName()
  local names={self.Name};local at=self.Parent
  while at do table.insert(names,1,at.Name);at=at.Parent end
  return table.concat(names,'.')
 end
 function methods:GetDescendants()
  scans[self]=(scans[self] or 0)+1
  assert(self.Name=='Admin Storage Unit 1','diagnostic scanned unrelated tree')
  local result={}
  local function visit(at) for _,child in ipairs(at.children) do table.insert(result,child);visit(child) end end
  visit(self);return result
 end
 local workspace=node('Workspace','Workspace')
 local debris=node('_Debris','Folder',workspace)
 local garages=node('Garages','Folder',debris)
 local garage=node('Admin Storage Unit 1','Model',garages)
 local floorParent=options.nested and node('Contents','Folder',garage) or garage
 local floor=not options.noFloor and node('Floorspace','Folder',floorParent)
 for i=1,(floor and 12 or 0) do
  local item=node('Item'..i,'Model',floor);local base=node('Base','Part',item)
  if i==1 then item.attributes.OwnerUserId=12345
  elseif i==2 then item.attributes.Owner='PRIVATE-OTHER-OWNER' end
  local prompt=node('CollectPrompt'..i,'ProximityPrompt',base);prompt.ActionText='Collect';prompt.Enabled=i~=3
 end
 local areas=node('Areas','Folder',workspace)
 local admin=node('Admin Event','Folder',areas)
 local box=not options.missingBox and node('Lost and Found Box','Model',admin)
 local destination=box and node('Destination','Part',box)
 if box then box.PrimaryPart=destination end
 local prompt=box and node('LostFoundPrompt','ProximityPrompt',destination)
 if prompt then prompt.Enabled=true end
 local LocalPlayer=node('PRIVATE-PLAYER-NAME','Player');LocalPlayer.UserId=12345
 local playerGui=node('PlayerGui','PlayerGui',LocalPlayer)
 local controller=not options.missingGui and node('UIControllerGui','ScreenGui',playerGui)
 if controller then controller.Enabled=false end
 local container=node('AuctionBiddingContainer','Frame',controller);container.Visible=true
 local function GetAuctionContainer() error('diagnostic must read raw container, not effective lookup') end
 local State={Farming=true,AutoPickupWonItems=true,LostFoundUnloader=true,PauseAuction=false,
  SelectedArea='Admin Event',SelectedAuction='Admin Storage Unit 1',SecretKey='PRIVATE-KEY-VALUE'}
 local HUB_VERSION='6.68'
 local FarmingCurrentGarage=garage
 local function forbidden() error('diagnostic called mutating/game helper') end
 local ThisHubInstance={IndexAuctionSerial=7,ActiveAuctionAreaGarage=garage,ActiveAuctionAreaOpen=false,
  ClosedAuctionContext={garage=garage,serial=7},AuctionCompletion=nil,
  PendingAuctionCompletion={garage=garage,serial=7},PickupHandoff={garage=garage,serial=7,outcome='won'},
  WonPickupStatus='Waiting for won garage contents',PickupPauseStatus=nil,
  HasCompletedAuction=forbidden,PickupBusy=forbidden,PickupOwnsItems=forbidden,
  SecretToken='PRIVATE-TOKEN-VALUE'}
 ThisHubInstance.AuctionGuiVisible=function(object,ancestor)
  assert(ancestor==playerGui,'effective visibility needs the PlayerGui boundary')
  return false
 end
 local remotes=setmetatable({}, {__index=forbidden})
 local key='PRIVATE-UNRELATED-GLOBAL'
 local notices,printed,copied={},{},{}
 local function Notify(title,message) table.insert(notices,{title,message}) end
 local function print(value) table.insert(printed,value) end
 local setclipboard=not options.noClipboard and function(value)
  if options.failClipboard then error('clipboard failed') end
  table.insert(copied,value)
 end
 local toclipboard=options.secondClipboard and function(value) table.insert(copied,value) end
'''+code+r'''
 return {hub=ThisHubInstance,state=State,garage=garage,floor=floor,container=container,scans=scans,
  notices=notices,printed=printed,copied=copied,box=box,destination=destination}
end
local f=fixture()
local pending,handoff=f.hub.PendingAuctionCompletion,f.hub.PickupHandoff
local report=f.hub.GetPickupDiagnostics()
assert(report:find('v6.68',1,true) and report:find('Auction serial=7',1,true))
assert(report:find('Workspace._Debris.Garages.Admin Storage Unit 1',1,true))
assert(report:find('Admin box=Workspace.Areas.Admin Event.Lost and Found Box',1,true))
assert(report:find('Admin box destination=Workspace.Areas.Admin Event.Lost and Found Box.Destination',1,true))
assert(report:find('rawVisible=true effectiveVisible=false',1,true))
assert(report:find('owner=local',1,true) and report:find('owner=other',1,true) and report:find('owner=unset',1,true))
assert(not report:find('PRIVATE',1,true),'diagnostic exposed private unrelated state or ownership values')
assert(f.hub.PendingAuctionCompletion==pending and f.hub.PickupHandoff==handoff and f.state.Farming and f.container.Visible)
assert(#f.notices==0 and #f.printed==0 and #f.copied==0 and f.scans[f.garage]==1,'snapshot performed side effects')
local _,count=report:gsub('\nPrompt=','\nPrompt=');assert(count==8 and report:find('prompts=12',1,true))
assert(not report:find('CollectPrompt9',1,true),'prompt details exceeded the limit')
print('PASS scoped snapshot reports auction, effective UI, exact Admin box and bounded prompts without mutating helpers or private fields')
local active=fixture()
active.hub.ActiveAuctionAreaOpen=true
local bid={serial=7,garage=active.garage,latestAmount=400,leaderSource='unknown'}
active.hub.AuctionBidContext=bid
assert(active.hub.GetPickupDiagnostics():find('Bid leader=unknown | source=unknown | amount=400 | last pause amount=none',1,true))
bid.leader={Name='PRIVATE-BIDDER'};bid.leaderSource='username';bid.pauseAmount=350
bid.pauseAttempts=2;bid.pauseStatus='unconfirmed, waiting for result'
local rival=active.hub.GetPickupDiagnostics()
assert(rival:find('Pause requests=2 | status=unconfirmed, waiting for result',1,true))
assert(rival:find('Bid leader=other | source=username | amount=400 | last pause amount=350',1,true))
assert(not rival:find('PRIVATE',1,true))
bid.serial=6
assert(not active.hub.GetPickupDiagnostics():find('Bid leader=',1,true))
print('PASS bidder diagnostics report only the active auction and omit player names')
local nested=fixture({nested=true})
local n=nested.hub.GetPickupDiagnostics()
assert(n:find('Floorspace direct=none nested=Workspace._Debris.Garages.Admin Storage Unit 1.Contents.Floorspace',1,true))
local noFloor=fixture({noFloor=true})
assert(noFloor.hub.GetPickupDiagnostics():find('Floorspace direct=none nested=none',1,true))
local missing=fixture({missingBox=true,missingGui=true})
local m=missing.hub.GetPickupDiagnostics()
assert(m:find('Admin box=none',1,true) and m:find('Bidding UI=none',1,true))
print('PASS nested/missing Floorspace, absent box and absent bidding UI remain readable')
local copied=f.hub.CopyPickupDiagnostics()
assert(copied==report and #f.copied==1 and f.copied[1]==report and #f.printed==0 and #f.notices==1)
for _,options in ipairs({{noClipboard=true},{failClipboard=true}}) do
 local fallback=fixture(options);local value=fallback.hub.CopyPickupDiagnostics()
 assert(#fallback.copied==0 and fallback.printed[1]==value and #fallback.notices==1)
end
local alternate=fixture({noClipboard=true,secondClipboard=true})
alternate.hub.CopyPickupDiagnostics();assert(#alternate.copied==1 and #alternate.printed==0)
print('PASS clipboard success, unavailable, failed and alternate handlers are guarded')
'''
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / 'pickup-diagnostics.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
