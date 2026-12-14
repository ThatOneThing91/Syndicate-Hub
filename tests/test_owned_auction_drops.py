"""Run actual drop routing, discovery, entry guards, snapshots and retry logic.

python tests/test_owned_auction_drops.py /path/to/luau [protected-build]
python tests/test_owned_auction_drops.py /path/to/luau --decoded /path/to/source.lua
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
def block(start,end):
    begin=source.index(start)
    return source[begin:source.index(end,begin)]
areas=block('local AreaAuctions = {','local function Notify(')
world=block('local function GetGaragesFolder()','local MoneyNames = {')
ownership=block('ThisHubInstance.IsOwnAuctionDrop = function(', 'ThisHubInstance.CheckAuctionFunds = function(')
scan=block('ThisHubInstance.AuctionPriceHistory = {}','ThisHubInstance.FindFarmableAuction = function(')
refresh=block('local function RefreshAuctionDropdown()','ThisHubInstance.AutoCompleteIndexToggle =')
api=block('ThisHubInstance.GetFarmAreas = function()','\n                                                                \n                  ')
api=api[:api.index('\nend',api.index('ThisHubInstance.SetFarmAuction'))+4]
farm=block('local function FarmGarage(', 'local function StartFarming(')

harness=r'''
local vectorMeta={}
local function vector(x,y,z) return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},vectorMeta) end
function vectorMeta.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vectorMeta.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vectorMeta.__mul(a,b) return vector(a.X*b,a.Y*b,a.Z*b) end
function vectorMeta.__div(a,b) return vector(a.X/b,a.Y/b,a.Z/b) end
function vectorMeta.__index(a,key)
 if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end
 if key=='Unit' then return a/a.Magnitude end
end
local Vector3={new=vector,zero=vector()}
local cfMeta={}
local function cf(x,y,z) return setmetatable({Position=type(x)=='table' and x or vector(x,y,z)},cfMeta) end
function cfMeta.__index(_,key) if key=='LookVector' then return vector(0,0,-1) end end
function cfMeta.__add(a,b) return cf(a.Position+b) end
local CFrame={new=cf}
local typeof=type
local function make()
 local now=0
 local waitHook,fireHook,affordHook
 local presses,moves,affordChecks=0,0,0
 local auctionOpen=false
 local os={clock=function() return now end}
 local task={wait=function(seconds)
  now+=seconds or .016
  assert(now<20,'farm retry did not terminate')
  if waitHook then waitHook(seconds or .016,now) end
 end}
 local methods={}
 local meta={__index=function(self,key)
  if key=='Position' then return self.CFrame.Position end
  if key=='CFrame' then return rawget(self,'_cf') end
  return methods[key]
 end,__newindex=function(self,key,value)
  if key=='CFrame' then rawset(self,'_cf',value);if self.trackMoves then moves+=1 end
  else rawset(self,key,value) end
 end}
 local function node(name,class,parent,attributes)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={},attributes=attributes or {}},meta)
  if parent then table.insert(parent.children,result) end
  return result
 end
 function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
 function methods:GetChildren() return table.clone(self.children) end
 function methods:GetDescendants()
  local result={}
  for _,child in ipairs(self.children) do table.insert(result,child);for _,descendant in ipairs(child:GetDescendants()) do table.insert(result,descendant) end end
  return result
 end
 function methods:FindFirstChild(name,recursive)
  for _,child in ipairs(self.children) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChild(name,true);if found then return found end end end
 end
 function methods:FindFirstChildWhichIsA(class,recursive)
  for _,child in ipairs(self.children) do if child:IsA(class) then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChildWhichIsA(class,true);if found then return found end end end
 end
 function methods:GetAttribute(name) return self.attributes[name] end
 function methods:IsDescendantOf(parent) local p=self.Parent;while p do if p==parent then return true end;p=p.Parent end;return false end
 function methods:GetPivot() return self.PrimaryPart.CFrame end
 local workspace=node('Workspace','Workspace')
 local debris=node('_Debris','Folder',workspace)
 local garages=node('Garages','Folder',debris)
 local areaFolder=node('Areas','Folder',workspace)
 local thanksgiving=node('Thanksgiving','Model',areaFolder)
 local military=node('Military Base','Model',areaFolder)
 local root=node('HumanoidRootPart','Part',workspace);root.CFrame=cf(0,0,0);root.trackMoves=true
 local LocalPlayer={Name='ThatOneThing91',UserId=12345}
 local ThisHubInstance={AuctionSelections={}}
 local HubDestroyed=false
 local FarmingCompletedGarage
 local AuctionWonSerial=0
 local FarmingPreferredAuction
 local FarmingCurrentGarage,FarmingWaitingGarage,FarmingBidGarage,FarmingBidRunId,PendingGarageEntry
 local RunIds={Farming=1}
 local State={Farming=true,SelectedArea='Military Base',SelectedAuction='Camo Airdrop',AutoCompleteIndex=false,AutoBid=false}
 local AuctionDropdown={SetOptions=function() end,Set=function() end}
 local function GetRoot() return root end
 local function GetPlayerMoney() return 1000000000 end
 local function GetGaragePrice(garage) return garage:GetAttribute('Price') or 0,'cash' end
 local function WasNetWorthRejected() return false end
 local function CanAffordGarage(garage) affordChecks+=1;if affordHook then affordHook(garage,affordChecks) end;return true end
 local function AuctionIsOpen() return auctionOpen end
 local function WaitForAuctionFinished() return true end
 local function TeleportToBidEntrySquare() end
 local fireproximityprompt=function(prompt)
  assert(prompt.Enabled~=false,'fired disabled auction prompt')
  presses+=1;if fireHook then fireHook(prompt,presses) end
 end
'''+areas+world+ownership+r'''
 ThisHubInstance.GetPlayerAuctionNetWorth=function() return 1000000000 end
 ThisHubInstance.GetGarageAuctionNetWorth=function() return nil end
 ThisHubInstance.CheckAuctionFunds=function(price,_,money) return price==nil or money>=price end
 ThisHubInstance.EnsureBidPosition=function() end
 ThisHubInstance.FindFarmableAuction=function() return nil end
 -- These independent controllers are disabled in the owned-drop fixture.
 ThisHubInstance.PickupTransitionBlocked=function() return false end
 ThisHubInstance.HasCompletedAuction=function() return false end
 ThisHubInstance.BeginMinimumBidAuction=function() end
 ThisHubInstance.CheckAuctionFilters=function() return 'disabled' end
'''+scan+refresh+api+'\n'+farm+r'''
 local function add(name,ownerId,parent,state,ownerName,alternate)
  local model=node(name,'Model',parent or garages,{AirdropOwnerUserId=ownerId,AirdropOwnerName=ownerName,AirdropState=state})
  local body=node('Container','Part',model);body.CFrame=cf(100,0,0);body.Size=vector(6,6,6);model.PrimaryPart=body
  local entry=alternate and model or node('EntrySquare','Folder',model)
  local anchor=node('PromptPart','Part',entry);anchor.CFrame=cf(104,0,0);anchor.Size=vector(2,2,2)
  local parent=alternate and node('PromptAttachment','Attachment',anchor) or anchor
  local prompt=node(alternate and 'StartButton' or 'EnterAuction','ProximityPrompt',parent)
  prompt.Enabled=true;prompt.HoldDuration=0;prompt.MaxActivationDistance=12
  prompt.ActionText='Start Auction';prompt.ObjectText=name
  return model,prompt,anchor
 end
 return {
  hub=ThisHubInstance,state=State,add=add,garages=garages,thanksgiving=thanksgiving,military=military,
  discover=GetGarageByNameForArea,teleport=TeleportToGarage,fire=FireGaragePrompt,
  prompt=GetGaragePrompt,destination=GetGarageDestination,
  counts=function() return presses,moves end,
  waitHook=function(fn) waitHook=fn end,fireHook=function(fn) fireHook=fn end,affordHook=function(fn) affordHook=fn end,
  open=function() auctionOpen=true end,
  run=function(garage,area,name)
   area=area or 'Military Base';name=name or 'Camo Airdrop'
   State.SelectedArea=area;State.SelectedAuction=name
   return FarmGarage(name,area,1,garage)
  end,
  pending=function() return PendingGarageEntry,FarmingBidGarage end,
  current=function() return FarmingCurrentGarage end,
 }
end
local tests=0
local function test(name,fn) fn();tests+=1;print('PASS '..name) end

test('canonical Camo aliases retain area boundaries and Gobbler aliases are retired',function()
 local e=make();local h=e.hub
 for _,name in ipairs({"Gobbler's Drop",'GOBBLER DROP - owner','Gobbler Holiday Drop'}) do
  assert(h.GetAuctionDropName(name)==nil,'retired Gobbler alias is still recognized')
 end
 for _,name in ipairs({'Camo Airdrop','CAMO SUPPLY DROP','Camo Drop - owner'}) do
  local canonical,area=h.GetAuctionDropName(name)
  assert(canonical=='Camo Airdrop' and area=='Military Base')
  assert(h.GetAuctionNameForArea('Military Base',name)==canonical)
  assert(h.GetAuctionNameForArea('Back Alley',name)==nil)
  assert(h.GetAuctionNameForArea('Thanksgiving',name)==nil)
 end
 assert(h.GetAuctionDropName(nil)==nil and h.GetAuctionDropName('Camo Shop Front')==nil)
 assert(h.GetAuctionNameForArea('Back Alley','Camo Shop Front')=='Camo Shop Front')
end)
test('ID ownership is authoritative; names only fill an absent ID',function()
 for _,name in ipairs({'Camo Airdrop','Camo Drop'}) do
  local e=make();local h=e.hub
  local own=e.add(name,12345,nil,'landed','SomeoneElse')
  assert(h.IsOwnAuctionDrop(own) and h.IsOwnCamoAirdrop(own))
  own.attributes.AirdropOwnerUserId='12345';assert(h.IsOwnAuctionDrop(own))
  own.attributes.AirdropOwnerUserId=999;own.attributes.AirdropOwnerName='ThatOneThing91'
  assert(not h.IsOwnAuctionDrop(own),'owner name overrode another player ID')
  own.attributes.AirdropOwnerUserId='invalid';assert(not h.IsOwnAuctionDrop(own),'invalid present ID fell back to name')
  own.attributes.AirdropOwnerUserId=nil;own.attributes.AirdropOwnerName='thatonething91';assert(h.IsOwnAuctionDrop(own))
  own.attributes.AirdropOwnerName=nil;assert(not h.IsOwnAuctionDrop(own),'unidentified drop accepted')
  own.Parent=nil;assert(not h.IsOwnAuctionDrop(own))
 end
 local e=make();assert(e.hub.IsOwnAuctionDrop(e.add('Barn Garage',999)))
end)
test('entry requires landed or absent state; detached and unowned drops are blocked',function()
 local e=make();local drop=e.add('Camo Drop',12345)
 for _,state in ipairs({'landed','LANDED'}) do drop.attributes.AirdropState=state;assert(e.hub.CanEnterOwnedAuctionDrop(drop)) end
 drop.attributes.AirdropState=nil;assert(e.hub.CanEnterOwnedAuctionDrop(drop))
 for _,state in ipairs({'falling','landing','',true,1}) do
  drop.attributes.AirdropState=state;assert(not e.hub.CanEnterOwnedAuctionDrop(drop))
  assert(not e.hub.IsFarmGarageAvailable(drop));assert(not e.teleport(drop));assert(not e.fire(drop))
 end
 drop.attributes.AirdropState='landed';drop.attributes.AirdropOwnerUserId=999
 assert(not e.teleport(drop) and not e.fire(drop))
 drop.Parent=nil;assert(not e.hub.CanEnterOwnedAuctionDrop(drop))
 local pressed,moved=e.counts();assert(pressed==0 and moved==0)
end)
test('global discovery skips foreign owners and maps only the matching area',function()
 local e=make();e.add('Camo Drop - someone',999)
 e.add('Gobbler Holiday Drop',12345,nil,'landed')
 local camo=e.add('CAMO SUPPLY DROP',12345,nil,'landed')
 assert(e.discover('Military Base','Camo Airdrop')==camo)
 assert(e.discover('Back Alley','Camo Airdrop')==nil)
 assert(e.discover('Thanksgiving','Camo Airdrop')==nil)
end)
test('area descendants support drop aliases and alternate auction prompts',function()
 local e=make()
 local own,prompt,anchor=e.add('CAMO SUPPLY DROP',12345,e.military,'landed',nil,true)
 assert(e.discover('Military Base','Camo Airdrop')==own)
 assert(e.prompt(own)==prompt and e.destination(own)==anchor)
 assert(e.teleport(own) and e.fire(own))
 local pressed,moved=e.counts();assert(pressed==1 and moved==1)
end)
test('Camo keeps its existing enabled-prompt fallback',function()
 local e=make()
 local camo,camoPrompt=e.add('Camo Drop',12345,nil,'landed',nil,true)
 camoPrompt.Name='Talk';camoPrompt.ActionText='Talk';camoPrompt.ObjectText='Supply Crate'
 assert(e.prompt(camo)==camoPrompt and e.fire(camo))
end)
test('scan snapshots keep owned Camo drops and exclude all retired Thanksgiving auctions',function()
 local e=make()
 local own=e.add('Camo Drop',12345,nil,'landed')
 local areaOwn=e.add('Camo Special Drop',nil,e.military,'landed','ThatOneThing91')
 local airborne=e.add('Camo Drop Falling',12345,nil,'falling')
 local foreign=e.add('Camo Airdrop',999,nil,'landed','ThatOneThing91')
 local unknown=e.add('Camo Unknown Drop',nil,nil,'landed')
 for _,name in ipairs({"Gobbler's Drop",'Thanksgiving Garage 1','Thanksgiving Garage 2','Thanksgiving Garage 3','Thanksgiving Garage 4'}) do
  e.add(name,12345,nil,'landed')
  e.add(name,12345,e.thanksgiving,'landed')
 end
 local snapshot=e.hub.ScanFarmAuctions('Military Base',true)
 assert(snapshot.byName['Camo Airdrop'] and not snapshot.byName["Gobbler's Drop"])
 local available,seen=0,{}
 for _,entry in ipairs(snapshot.entries) do
  assert(entry.name=='Camo Airdrop' and entry.garage~=foreign and entry.garage~=unknown)
  assert(not seen[entry.garage]);seen[entry.garage]=true
  if entry.available then available+=1;assert(entry.garage==own or entry.garage==areaOwn) end
  if entry.garage==airborne then assert(not entry.available) end
 end
 assert(available==2 and #snapshot.entries==3 and snapshot.byName['Camo Airdrop'].enterable)
 local retired=e.hub.ScanFarmAuctions('Thanksgiving',true)
 assert(#retired.entries==0 and next(retired.byName)==nil,'retired area still produces auction entries')
end)
test('retired auctions are unselectable while Camo selection and Military defaults survive',function()
 local e=make();local h=e.hub
 assert(h.SetFarmArea('Military Base'));assert(e.state.SelectedAuction=='Bunker Garage')
 local names=h.GetFarmAuctions('Military Base')
 assert(#names==5 and names[4]=='Camo Airdrop' and names[5]=='Bunker Garage')
 assert(not table.find(h.GetFarmAreas(),'Thanksgiving'))
 assert(#h.GetFarmAuctions('Thanksgiving')==0 and not h.SetFarmArea('Thanksgiving'))
 assert(e.state.SelectedArea=='Military Base' and e.state.SelectedAuction=='Bunker Garage')
 local retired={"Gobbler's Drop",'Thanksgiving Garage 1','Thanksgiving Garage 2','Thanksgiving Garage 3','Thanksgiving Garage 4'}
 for _,area in ipairs(h.GetFarmAreas()) do
  local auctions=h.GetFarmAuctions(area)
  assert((table.find(auctions,'Camo Airdrop')~=nil)==(area=='Military Base'))
  assert(h.SetFarmArea(area))
  for _,name in ipairs(retired) do
   assert(not table.find(auctions,name) and not h.SetFarmAuction(name),'retired option accepted in '..area)
  end
 end
 assert(h.SetFarmArea('Military Base') and h.SetFarmAuction('Camo Airdrop'))
 assert(h.SetFarmArea('Christmas') and not h.SetFarmAuction('Camo Airdrop'))
 assert(h.SetFarmArea('Military Base') and e.state.SelectedAuction=='Camo Airdrop')
end)
test('ownership changing during arrival prevents the first prompt',function()
 local e=make();local drop=e.add('Camo Drop',12345,nil,'landed')
 e.state.AutoCompleteIndex=true
 e.hub.IndexScanPending=true;e.hub.IndexReturnCFrame=cf(0,0,0)
 e.waitHook(function(seconds) if seconds>=.35 then drop.attributes.AirdropOwnerUserId=999 end end)
 assert(e.run(drop)=='unavailable')
 local pressed,moved=e.counts();assert(pressed==0 and moved==1)
 assert(e.current()==nil and e.hub.IndexScanPending==false and e.hub.IndexReturnCFrame==nil)
end)
test('committed prompt retries release the garage immediately after owner change',function()
 local e=make();local drop=e.add('Camo Drop',12345,nil,'landed')
 e.fireHook(function() drop.attributes.AirdropOwnerUserId=999 end)
 assert(e.run(drop)=='unavailable')
 assert(e.counts()==1,'retried another player drop')
 local pending,bidding=e.pending();assert(pending==nil and bidding==nil)
end)
test('FireGaragePrompt rechecks ownership after the last affordability check',function()
 local e=make();local drop=e.add('Camo Drop',12345,nil,'landed')
 e.affordHook(function(_,count) if count>=2 then drop.attributes.AirdropOwnerUserId=999 end end)
 assert(e.run(drop)=='unavailable')
 assert(e.counts()==0,'prompt fired after last-moment ownership change')
end)
test('stable owned drops retry and start normally without disrupting existing flow',function()
 for _,name in ipairs({'Camo Airdrop','Camo Supply Drop'}) do
  local e=make();local drop=e.add(name,12345,nil,'landed')
  e.fireHook(function(_,count) if count==2 then e.open() end end)
  assert(e.run(drop)=='finished')
  assert(e.counts()==2,'stable drop did not retry normally')
 end
end)
print('PASS '..tests..' actual owned-auction-drop routing, ownership, discovery, snapshots and retry scenarios')
'''
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory)/'owned_auction_drops.luau'
    path.write_text(harness)
    subprocess.run([luau,str(path)],check=True)
