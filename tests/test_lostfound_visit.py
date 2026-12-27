"""Exercise actual Lost & Found area routing and stale responses after manual auctions.

python tests/test_lostfound_visit.py /path/to/luau [protected-build]
python tests/test_lostfound_visit.py /path/to/luau --decoded /path/to/source.lua
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau = sys.argv[1]
if len(sys.argv) > 2 and sys.argv[2] == '--decoded':
    source = Path(sys.argv[3]).read_text()
else:
    path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / 'StorageHunters'
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', path.read_text(), re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte-key[i % len(key)]-(i+1) % 251) % 256 for i, byte in enumerate(raw)).decode()
start = source.index('local function TeleportToSelectedLostFound(')
end = source.index('local function FireAuctionPause(', start)
helpers = source[start:end]
start = source.index('local function LostFoundLooksLikeUUID(')
end = source.index('local function StartLostFoundUnloader(', start)
checker = source[start:end]

harness = r'''
local vm={}
local function vector(x,y,z) return setmetatable({X=x,Y=y,Z=z},vm) end
function vm.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vm.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vm.__index(a,key) if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end end
local fm={}
function fm.__add(a,b) return setmetatable({Position=a.Position+b},fm) end
local function frame(x) return setmetatable({Position=vector(x,0,0)},fm) end
local Vector3={new=vector}
local GUID='11111111-1111-1111-1111-111111111111'
local function fixture(options)
 options=options or {}
 local now,jobs=0,{}
 local os={clock=function() return now end}
 local task={}
 function task.wait(seconds) return coroutine.yield(seconds or .01) end
 function task.spawn(fn,...)
  local args=table.pack(...)
  local job={at=now,thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)}
  table.insert(jobs,job);return job
 end
 local function advance(seconds)
  local untilAt=now+seconds;local steps=0
  while true do
   table.sort(jobs,function(a,b) return a.at<b.at end)
   local job=jobs[1];if not job or job.at>untilAt then break end
   table.remove(jobs,1);now=job.at
   local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
   if coroutine.status(job.thread)~='dead' then job.at=now+math.max(.001,delay or .01);table.insert(jobs,job) end
   steps+=1;assert(steps<10000,'scheduler did not settle')
  end
  now=untilAt
 end
 local methods={}
 local function node(name,class,parent)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={}}, {__index=methods})
  if parent then table.insert(parent.children,result) end
  return result
 end
 function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
 function methods:IsDescendantOf(ancestor)
  local parent=self.Parent
  while parent do
   if parent==ancestor then return true end
   parent=parent.Parent
  end
  return false
 end
 function methods:GetChildren() return self.children end
 function methods:FindFirstChild(name,recursive)
  for _,child in ipairs(self.children) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChild(name,true);if found then return found end end end
 end
 function methods:FindFirstChildWhichIsA(class,recursive)
  for _,child in ipairs(self.children) do if child:IsA(class) then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChildWhichIsA(class,true);if found then return found end end end
 end
 local workspace=node('Workspace','Workspace')
 local areas=node('Areas','Folder',workspace)
 local function addBox(area,at)
  local box=node('Lost and Found Box','Part',area)
  box.CFrame=at;box.Position=at.Position
  local prompt=node('LostFoundPrompt','ProximityPrompt',box)
  prompt.MaxActivationDistance=10
  return box
 end
 for i,name in ipairs({'Selected Area','Manual Auction Area','Changed Area','Admin Event'}) do
  addBox(node(name,'Folder',areas),frame(i*100))
 end
 local debris=node('_Debris','Folder',workspace)
 local garages=node('Garages','Folder',debris)
 local garage=node('Admin Storage Unit 1','Model',garages)
 local AreaAuctions={['Admin Event']={'Admin Storage Unit 1'}}
 local moves={}
 local root=setmetatable({_cf=frame(0),Parent=node('Character','Model',workspace)}, {
  __index=function(self,key) return key=='Position' and self._cf.Position or key=='CFrame' and self._cf end,
  __newindex=function(self,key,value) if key=='CFrame' then rawset(self,'_cf',value);table.insert(moves,value.Position) else rawset(self,key,value) end end,
 })
 local State={Farming=options.farming==true,AutoPickupWonItems=options.pickup~=false,
  LostFoundUnloader=options.enabled~=false,SelectedArea='Selected Area'}
 local RunIds={LostFound=1,Farming=1}
 local HubDestroyed=false
 local ownsItems,pickupBusy,paused,unloadHeld=false,false,false,false
 local panel={Visible=false}
 local function GetAuctionContainer() return panel end
 local function warn() end
 local ThisHubInstance={IndexAuctionSerial=1,PickupOwnsItems=function() return ownsItems end,
  PickupBusy=function() return pickupBusy end,IsLostFoundPauseHeld=function() return paused end,
  IsWonPickupMovementHeld=function() return unloadHeld end,
  GetAuctionNameForArea=function(_,name) return name end}
 local function GetRoot() return root end
 local queries,claims,notices={},{},{}
 local delay,claimDelay=0,0
 local empty=false
 local returnedItems={GUID}
 local visitFinished=false
 local failClaims,claimAttempts=0,0
 local GetLostItems={InvokeServer=function(_,area)
  table.insert(queries,area)
  if options.expectedStorage then assert(area==options.expectedStorage,'wrong query storage key: '..tostring(area)) end
  if delay>0 then task.wait(delay) end
  return empty and {} or returnedItems
 end}
 local ClaimLostItem={InvokeServer=function(_,area,id)
  claimAttempts+=1
  if options.expectedStorage then assert(area==options.expectedStorage,'wrong claim storage key: '..tostring(area)) end
  if failClaims>0 then failClaims-=1;error('temporary transport failure') end
  local waitFor=type(claimDelay)=='function' and claimDelay(id) or claimDelay
  if waitFor>0 then task.wait(waitFor) end
  table.insert(claims,{area=area,id=id});return true
 end}
 local function Notify(...) table.insert(notices,table.pack(...)) end
 __HELPERS__
 __CHECKER__
 return {state=State,runIds=RunIds,hub=ThisHubInstance,queries=queries,claims=claims,moves=moves,
  teleport=TeleportToSelectedLostFound,check=function() task.spawn(CheckLostAndFound,RunIds.LostFound) end,
  root=root,
  walk=function(dx,dy,dz)
   -- Simulate physics on the same character, separate from scripted teleports.
   root._cf=root.CFrame+vector(dx,dy or 0,dz or 0)
  end,
  removeBox=function(areaName,replace)
   local area=areas:FindFirstChild(areaName)
   local box=area:FindFirstChild('Lost and Found Box')
   table.remove(area.children,table.find(area.children,box));box.Parent=nil
   if replace then return addBox(area,box.CFrame) end
  end,
  advance=advance,setDelay=function(value) delay=value end,setOwns=function(value) ownsItems=value end,
  setPickupBusy=function(value) pickupBusy=value end,setPaused=function(value) paused=value end,
  setClaimDelay=function(value) claimDelay=value end,setEmpty=function(value) empty=value end,
  setItems=function(value) returnedItems=value end,isVisitFinished=function() return visitFinished end,
  failClaims=function(value) failClaims=value end,claimAttempts=function() return claimAttempts end,
  startPickupVisit=function()
   pickupBusy=true;local serial=ThisHubInstance.IndexAuctionSerial
   task.spawn(function()
    ThisHubInstance.VisitPickupLostFound(garage,'Admin Event',function()
     return not HubDestroyed and State.AutoPickupWonItems and ThisHubInstance.IndexAuctionSerial==serial
    end)
    pickupBusy=false;visitFinished=true
   end)
  end,
  setUnloadHeld=function(value) unloadHeld=value end,panel=panel,garage=garage,areas=areas,
  complete=function() ThisHubInstance.AuctionCompletion={garage=garage,serial=ThisHubInstance.IndexAuctionSerial} end,
  destroy=function() HubDestroyed=true end}
end
local count=0
local function test(name,callback) callback();count+=1;print('PASS '..name) end

test('manual auction box visit uses captured area with Farming off',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true))
 f.check();f.advance(.1)
 assert(#f.moves==1 and f.moves[1].X==200)
 assert(f.queries[1]=='Manual Auction Area' and f.claims[1].area=='Manual Auction Area')
 assert(f.state.SelectedArea=='Selected Area' and not f.state.Farming)
end)
test('no explicit visit preserves selected-area checks without movement',function()
 local f=fixture();f.check();f.advance(.1)
 assert(f.queries[1]=='Selected Area' and #f.claims==1 and #f.moves==0)
end)
test('selected Admin area queries and claims Admin Storage without renaming the selection',function()
 local f=fixture({expectedStorage='Admin Storage'});f.state.SelectedArea='Admin Event'
 f.check();f.advance(.1)
 assert(f.queries[1]=='Admin Storage' and #f.claims==1 and f.claims[1].area=='Admin Storage')
 assert(f.state.SelectedArea=='Admin Event' and #f.moves==0)
end)
test('manual Admin visit preserves world routing and claims each returned storage item ID',function()
 local f=fixture({expectedStorage='Admin Storage'})
 local second='22222222-2222-2222-2222-222222222222'
 f.setItems({{Id=GUID},{Id=second},GUID})
 assert(f.teleport('Admin Event',true));f.check();f.advance(.1)
 assert(f.state.SelectedArea=='Selected Area' and not f.state.Farming)
 assert(#f.moves==1 and f.moves[1].X==400 and f.hub.LostFoundDestination.area=='Admin Event')
 assert(f.queries[1]=='Admin Storage' and #f.claims==2)
 local ids={}
 for _,claim in ipairs(f.claims) do assert(claim.area=='Admin Storage');ids[claim.id]=true end
 assert(ids[GUID] and ids[second] and f.hub.LostFoundDestination.claimPassFinished)
end)
test('cancelled Admin storage query cannot claim after toggle off or auction change',function()
 for _,cancel in ipairs({function(f) f.state.LostFoundUnloader=false end,
     function(f) f.runIds.LostFound+=1 end, function(f) f.hub.IndexAuctionSerial+=1 end,
     function(f) f.state.SelectedArea='Changed Area' end}) do
  local f=fixture({expectedStorage='Admin Storage'});assert(f.teleport('Admin Event',true))
  local destination=f.hub.LostFoundDestination
  f.setDelay(.5);f.check();f.advance(.1)
  assert(f.queries[1]=='Admin Storage');cancel(f);f.advance(.6)
  assert(#f.claims==0 and not destination.claimPassFinished)
 end
end)
test('failed box visit cannot change the target area',function()
 local f=fixture();assert(not f.teleport('Unavailable Area',true));f.check();f.advance(.1)
 assert(f.queries[1]=='Selected Area' and #f.moves==0 and not f.hub.LostFoundDestination)
end)
test('Lost Found off cannot teleport or claim',function()
 local f=fixture({enabled=false});assert(not f.teleport('Manual Auction Area',true))
 f.check();f.advance(.1);assert(#f.queries==0 and #f.claims==0 and #f.moves==0)
end)
test('pickup toggle is not required for an explicit manual Lost Found visit',function()
 local f=fixture({pickup=false});assert(f.teleport('Manual Auction Area',true))
 f.check();f.advance(.1);assert(f.claims[1].area=='Manual Auction Area')
end)
test('selection change expires a captured visit',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.state.SelectedArea='Changed Area'
 f.check();f.advance(.1);assert(f.queries[1]=='Changed Area' and not f.hub.LostFoundDestination)
end)
test('new auction expires a captured visit',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.hub.IndexAuctionSerial=2
 f.check();f.advance(.1);assert(f.queries[1]=='Selected Area' and not f.hub.LostFoundDestination)
end)
test('Lost Found toggle restart expires a captured visit',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.runIds.LostFound=2
 f.check();f.advance(.1);assert(f.queries[1]=='Selected Area' and not f.hub.LostFoundDestination)
end)
test('slow visit query still claims correct area after collection has settled',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.setDelay(1)
 f.check();f.advance(.6);assert(#f.claims==0)
 f.advance(.5);assert(#f.claims==1 and f.claims[1].area=='Manual Auction Area')
end)
test('changed selection while query yields prevents stale claims',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.setDelay(.5)
 f.check();f.advance(.1);f.state.SelectedArea='Changed Area';f.advance(.5)
 assert(#f.queries==1 and #f.claims==0)
end)
test('new captured destination prevents old selected-area query from claiming',function()
 local f=fixture();f.setDelay(.5);f.check();f.advance(.1)
 assert(f.teleport('Manual Auction Area',true));f.advance(.5);assert(#f.claims==0)
 f.check();f.advance(.6);assert(#f.claims==1 and f.claims[1].area=='Manual Auction Area')
end)
test('pickup ownership prevents fetching and also cancels in-flight claim eligibility',function()
 local f=fixture();f.setOwns(true);f.check();f.advance(.1);assert(#f.queries==0)
 f.setOwns(false);f.setDelay(.5);f.check();f.advance(.1);f.setOwns(true);f.advance(.5)
 assert(#f.queries==1 and #f.claims==0)
end)
test('unload trip holds Lost Found teleport',function()
 local f=fixture();f.hub.UnloadBusy=true
 assert(not f.teleport('Manual Auction Area',true) and #f.moves==0)
 f.hub.UnloadBusy=false;assert(f.teleport('Manual Auction Area',true))
end)
test('natural completion visits the captured Admin area once with manual or automatic farming',function()
 for _,farming in ipairs({false,true}) do
  local f=fixture({pickup=false,farming=farming});f.complete()
  f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage
  assert(f.hub.BeginPostAuctionLostFound(f.garage,1))
  assert(f.hub.PostAuctionLostFoundBusy() and not f.hub.CanClaimLostFound(),'pending travel must reserve movement and defer claims')
  assert(f.hub.BeginPostAuctionLostFound(f.garage,1),'duplicate queue must reuse current visit')
  f.advance(.1)
  assert(#f.moves==1 and f.moves[1].X==400 and f.state.SelectedArea=='Selected Area')
  assert(f.hub.PostAuctionLostFoundBusy() and f.hub.CanClaimLostFound(),'settling at the box must allow its claim loop')
  f.check();f.advance(.1);assert(f.queries[1]=='Admin Storage' and f.claims[1].area=='Admin Storage')
  f.advance(.6)
  assert(not f.hub.PostAuctionLostFoundBusy() and f.hub.AuctionCompletion.lostFoundVisited)
  assert(not f.hub.BeginPostAuctionLostFound(f.garage,1) and #f.moves==1)
 end
end)
test('unconfirmed auction and visible bidding cannot queue a completion visit or claim items',function()
 local f=fixture({pickup=false})
 f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage;f.panel.Visible=true
 assert(not f.hub.BeginPostAuctionLostFound(f.garage,1))
 f.check();f.advance(.1);assert(#f.queries==0 and #f.moves==0)
 f.panel.Visible=false;f.hub.ActiveAuctionAreaOpen=false
 f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
 f.check();f.advance(.1);assert(#f.queries==0,'hidden panel alone must not authorize claims')
 f.complete();f.panel.Visible=true
 assert(not f.hub.BeginPostAuctionLostFound(f.garage,1))
 f.check();f.advance(.1);assert(#f.queries==0 and #f.moves==0)
end)
test('standalone visit waits through unload movement ownership',function()
 for _,hold in ipairs({'busy','seat'}) do
  local f=fixture({pickup=false});f.complete()
  if hold=='busy' then f.hub.UnloadBusy=true else f.setUnloadHeld(true) end
  assert(f.hub.BeginPostAuctionLostFound(f.garage,1))
  f.check();f.advance(3)
  assert(f.hub.PostAuctionLostFoundBusy() and #f.moves==0 and #f.queries==0)
  f.hub.UnloadBusy=false;f.setUnloadHeld(false);f.advance(.2)
  assert(#f.moves==1 and f.moves[1].X==400)
  f.advance(.7);assert(not f.hub.PostAuctionLostFoundBusy())
 end
end)
test('cancelled standalone visit cannot move or rearm after state changes',function()
 local changes={
  function(f) f.state.LostFoundUnloader=false end,
  function(f) f.state.AutoPickupWonItems=true end,
  function(f) f.runIds.LostFound+=1 end,
  function(f) f.state.SelectedArea='Changed Area' end,
  function(f) f.hub.IndexAuctionSerial+=1 end,
  function(f) f.panel.Visible=true end,
  function(f) f.destroy() end,
 }
 for _,change in ipairs(changes) do
  local f=fixture({pickup=false});f.complete();f.hub.UnloadBusy=true
  assert(f.hub.BeginPostAuctionLostFound(f.garage,1));f.advance(.1);change(f)
  assert(not f.hub.PostAuctionLostFoundBusy());f.hub.UnloadBusy=false;f.advance(3)
  assert(#f.moves==0 and not f.hub.PostAuctionLostFoundBusy())
  f.state.LostFoundUnloader=true;f.state.AutoPickupWonItems=false;f.panel.Visible=false
  assert(not f.hub.BeginPostAuctionLostFound(f.garage,1),'cancelled completion must not rearm from the watcher')
 end
end)
test('missing Lost Found box releases the visit after bounded retries',function()
 local f=fixture({pickup=false});f.complete();table.remove(f.areas.children,4)
 assert(f.hub.BeginPostAuctionLostFound(f.garage,1));f.advance(2.4)
 assert(#f.moves==0 and not f.hub.PostAuctionLostFoundBusy())
 assert(f.hub.AuctionCompletion.lostFoundVisited and not f.hub.BeginPostAuctionLostFound(f.garage,1))
end)
test('new visible bidding cancels a same-area query before it can claim',function()
 local f=fixture({pickup=false});f.state.SelectedArea='Admin Event';f.complete()
 assert(f.teleport('Admin Event',true));f.setDelay(.5);f.check();f.advance(.1)
 f.panel.Visible=true;f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage
 f.advance(.6);assert(#f.queries==1 and #f.claims==0)
end)
test('confirmed paused box remains claimable but a pending pause destination does not',function()
 local f=fixture({pickup=false});f.panel.Visible=true
 f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage
 f.setPaused(true);f.hub.PauseLostFoundVisit={pending=true}
 f.check();f.advance(.1);assert(#f.queries==0)
 assert(f.teleport('Admin Event',true));f.hub.PauseLostFoundVisit.pending=false
 f.check();f.advance(.1);assert(f.queries[1]=='Admin Storage' and f.claims[1].area=='Admin Storage')
 f.setDelay(.5);f.check();f.advance(.1);f.setPaused(false);f.advance(.6)
 assert(#f.queries==2 and #f.claims==1,'resumed bidding must cancel an outstanding paused-box query')
end)
local function pausedVisit(f)
 f.panel.Visible=true
 f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage
 f.setPaused(true)
 assert(f.teleport('Manual Auction Area',true))
 local destination=f.hub.LostFoundDestination
 f.hub.PauseLostFoundVisit={kind='lostfound',garage=f.garage,serial=f.hub.IndexAuctionSerial,
  root=f.root,pending=false,observedPaused=true,destination=destination}
 assert(f.hub.CanClaimLostFound(),'a newly reached paused box was not claimable')
 return destination
end
test('small movements at the paused box are allowed but leaving it stops further queries',function()
 local f=fixture({pickup=false})
 local visit=pausedVisit(f)
 f.walk(3)
 assert(f.hub.CanClaimLostFound(),'nearby movement lost the box visit')
 f.check();f.advance(.1)
 assert(#f.queries==1 and #f.claims==1 and visit.claimPassFinished)
 f.walk(50)
 assert(not f.hub.CanClaimLostFound(),'the same character was still considered at a distant box')
 assert(f.hub.GetLostFoundArea()==f.state.SelectedArea and not f.hub.LostFoundDestination,
  'the distant visit still routed claims to the old auction area')
 f.check();f.advance(.6)
 assert(#f.queries==1 and #f.claims==1 and #f.moves==1,'a stale paused visit queried, claimed or teleported again')
end)
test('walking away during a paused query prevents its late response from claiming anything',function()
 local f=fixture({pickup=false})
 local visit=pausedVisit(f)
 f.setDelay(.5);f.check();f.advance(.1)
 assert(#f.queries==1 and #f.claims==0)
 f.walk(0,0,50);f.advance(.6)
 assert(f.claimAttempts()==0 and not visit.claimPassFinished and not f.hub.LostFoundClaimPass,
  'an old response claimed items or completed a visit after leaving the box')
 assert(not f.hub.CanClaimLostFound(),'a visible pause label overrode the actual location')
end)
test('removing or replacing a paused box at identical coordinates invalidates its pending query',function()
 for _,replace in ipairs({false,true}) do
  local f=fixture({pickup=false})
  local visit=pausedVisit(f)
  f.setDelay(.5);f.check();f.advance(.1)
  assert(#f.queries==1)
  f.removeBox('Manual Auction Area',replace)
  f.advance(.6)
  assert(not f.hub.CanClaimLostFound() and f.claimAttempts()==0 and not visit.claimPassFinished,
   'a missing or replaced box inherited the old visit')
  if replace then
   local fresh=pausedVisit(f)
   assert(fresh~=visit)
   f.setDelay(0);f.check();f.advance(.1)
   assert(fresh.claimPassFinished and #f.claims==1,'a new visit could not use the replacement box')
  end
 end
end)
test('an old paused query cannot finish or clear a newer visit to the same box',function()
 local f=fixture({pickup=false})
 local old=pausedVisit(f)
 f.setDelay(.5);f.check();f.advance(.1)
 f.walk(50)
 assert(not f.hub.CanClaimLostFound())
 local fresh=pausedVisit(f)
 assert(old~=fresh)
 f.setDelay(1);f.check();f.advance(.1)
 assert(#f.queries==2 and f.hub.LostFoundClaimPass)
 local latestPass=f.hub.LostFoundClaimPass
 f.hub.RetireLostFoundVisit(old)
 assert(not f.hub.AtLostFound(old) and f.hub.AtLostFound(fresh) and f.hub.LostFoundClaimPass==latestPass,
  'retiring an obsolete visit cleared the active visit to the same box')
 f.advance(.4)
 assert(#f.claims==0 and not old.claimPassFinished and not fresh.claimPassFinished
  and f.hub.LostFoundDestination==fresh and f.hub.LostFoundClaimPass==latestPass,
  'the old response overwrote or completed the new visit')
 f.advance(.6)
 assert(#f.claims==1 and fresh.claimPassFinished and not old.claimPassFinished and not f.hub.LostFoundClaimPass)
end)
test('pickup collection and pending box travel gate claims until arrival',function()
 local f=fixture();f.complete();f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
 f.setOwns(true);f.setPickupBusy(true);assert(not f.hub.CanClaimLostFound())
 f.setOwns(false);assert(not f.hub.CanClaimLostFound(),'collected items do not prove box arrival')
 assert(f.teleport('Admin Event',true));assert(f.hub.CanClaimLostFound())
 assert(not f.hub.BeginPostAuctionLostFound(f.garage,1),'pickup owns its own post-collection visit')
 f.state.AutoPickupWonItems=false;f.setPickupBusy(false);f.hub.AuctionCompletion.lostFoundVisited=true
 assert(not f.hub.BeginPostAuctionLostFound(f.garage,1),'completed pickup visit must not be duplicated')
end)
test('confirmed loss or leave resumes idle claims after the auction closes',function()
 for _,outcome in ipairs({'lost','left'}) do
  local f=fixture({pickup=false})
  f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
  f.hub.PickupHandoff={garage=f.garage,serial=1,outcome=outcome}
  f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage
  assert(not f.hub.CanClaimLostFound(),'open auction area must keep claims gated')
  f.hub.ActiveAuctionAreaOpen=false;f.panel.Visible=true
  assert(not f.hub.CanClaimLostFound(),'visible bidding must keep claims gated')
  f.panel.Visible=false;f.check();f.advance(.1)
  assert(#f.queries==1 and #f.claims==1 and #f.moves==0)
  assert(f.claims[1].area=='Selected Area' and not f.hub.AuctionCompletion)
 end
end)
test('unresolved or stale auction outcomes cannot release idle claims',function()
 for _,outcome in ipairs({'unknown','expired','won','lost'}) do
  local f=fixture({pickup=false})
  f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
  f.hub.PickupHandoff={garage=f.garage,serial=outcome=='lost' and 0 or 1,outcome=outcome}
  f.check();f.advance(.1);assert(#f.queries==0 and #f.claims==0 and #f.moves==0)
 end
 local f=fixture({pickup=false})
 f.hub.ClosedAuctionContext={garage=f.garage,serial=1}
 f.hub.PickupHandoff={garage={},serial=1,outcome='left'}
 f.check();f.advance(.1);assert(#f.queries==0,'foreign garage outcome must not release this auction')
end)
test('natural visit holds farming through a slow query and coalesces concurrent polls',function()
 local f=fixture({pickup=false});f.complete();f.setDelay(1)
 assert(f.hub.BeginPostAuctionLostFound(f.garage,1));f.advance(.7)
 assert(f.hub.PostAuctionLostFoundBusy() and #f.queries==1 and #f.claims==0)
 for _=1,5 do f.check() end
 f.advance(.1);assert(#f.queries==1,'in-flight destination must not spawn duplicate queries')
 f.advance(.4)
 assert(#f.claims==1 and not f.hub.PostAuctionLostFoundBusy())
 assert(f.hub.LostFoundDestination.claimPassFinished and not f.hub.LostFoundClaimPass)
end)
test('visit waits for every slow item claim before releasing farming',function()
 local f=fixture({pickup=false});f.complete()
 local second='22222222-2222-2222-2222-222222222222'
 f.setItems({GUID,second});f.setClaimDelay(function(id) return id==GUID and .3 or 1.1 end)
 assert(f.hub.BeginPostAuctionLostFound(f.garage,1));f.advance(.7)
 assert(#f.claims==1 and f.hub.PostAuctionLostFoundBusy() and not f.hub.LostFoundDestination.claimPassFinished)
 f.check();f.advance(.1);assert(#f.queries==1,'slow claims must retain the shared pass')
 f.advance(.5);assert(#f.claims==2 and not f.hub.PostAuctionLostFoundBusy())
 assert(f.hub.LostFoundDestination.claimPassFinished)
end)
test('pickup-core visit shares the same slow-claim completion hold',function()
 local f=fixture();f.complete();f.setDelay(.5);f.setClaimDelay(.7)
 f.startPickupVisit();f.advance(.8)
 assert(not f.isVisitFinished() and f.hub.PickupBusy() and #f.claims==0)
 f.advance(.6)
 assert(f.isVisitFinished() and not f.hub.PickupBusy() and #f.claims==1)
end)
test('empty query signals completion but keeps the arrival settling interval',function()
 local f=fixture({pickup=false});f.complete();f.setEmpty(true)
 assert(f.hub.BeginPostAuctionLostFound(f.garage,1));f.advance(.1)
 assert(f.hub.LostFoundDestination.claimPassFinished and f.hub.PostAuctionLostFoundBusy())
 f.advance(.6);assert(not f.hub.PostAuctionLostFoundBusy() and #f.claims==0)
end)
test('unresponsive claim pass has a bounded visit and cannot claim into a new auction',function()
 local f=fixture({pickup=false});f.complete();f.setDelay(20)
 assert(f.hub.BeginPostAuctionLostFound(f.garage,1));f.advance(7.9)
 assert(f.hub.PostAuctionLostFoundBusy() and #f.queries==1)
 f.advance(.3);assert(not f.hub.PostAuctionLostFoundBusy() and not f.hub.LostFoundDestination.claimPassFinished)
 f.hub.IndexAuctionSerial=2;f.hub.ActiveAuctionAreaOpen=true;f.hub.ActiveAuctionAreaGarage=f.garage;f.panel.Visible=true
 f.advance(12.1);assert(#f.claims==0 and not f.hub.LostFoundClaimPass)
end)
test('toggling Lost Found off cancels the visit and its delayed claim pass',function()
 local f=fixture({pickup=false});f.complete();f.setDelay(1)
 assert(f.hub.BeginPostAuctionLostFound(f.garage,1));f.advance(.1)
 local destination=f.hub.LostFoundDestination;f.state.LostFoundUnloader=false
 f.advance(1.1)
 assert(not f.hub.PostAuctionLostFoundBusy() and #f.claims==0 and not destination.claimPassFinished)
end)
test('failed claim transport keeps the visit held for the next polling retry',function()
 local f=fixture({pickup=false});f.complete();f.failClaims(1)
 assert(f.hub.BeginPostAuctionLostFound(f.garage,1));f.advance(.6)
 assert(f.claimAttempts()==1 and #f.claims==0 and f.hub.PostAuctionLostFoundBusy())
 assert(not f.hub.LostFoundDestination.claimPassFinished and not f.hub.LostFoundClaimPass)
 f.check();f.advance(.2)
 assert(f.claimAttempts()==2 and #f.claims==1 and f.hub.LostFoundDestination.claimPassFinished)
 assert(not f.hub.PostAuctionLostFoundBusy())
end)
print('PASS '..count..' Lost & Found visit groups')
'''.replace('__HELPERS__', helpers).replace('__CHECKER__', checker)
with tempfile.TemporaryDirectory(prefix='syndicate-lostfound-') as directory:
    path = Path(directory) / 'lostfound.lua'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
