"""Compile the protected build and exercise area isolation and bowling timing.
Run: python tests/test_storagehunters_release.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/source.lua to validate an unpackaged candidate.
Decoded source stays in a temporary directory. Compilation covers optimization
levels 0/1/2 and debug levels 1/2, including the actual version-prefixed backend.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
wrapper = (ROOT / 'StorageHunters').read_text()
raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
key = b'SYNDICATE40'
source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i, b in enumerate(raw)).decode()
if len(sys.argv) > 3:
    assert sys.argv[3] == '--decoded' and len(sys.argv) == 5
    source = Path(sys.argv[4]).read_text()


def block(start, end):
    return source[source.index(start):source.index(end, source.index(start))]


areas = block('local AreaAuctions = {', 'ThisHubInstance.KnownAuctionRequirements =')
refresh = block('local function RefreshAuctionDropdown()', 'ThisHubInstance.AutoCompleteIndexToggle =')
api = block('ThisHubInstance.GetFarmAreas = function()', '\n                                                                \n                  ',)
# The API block ends immediately after SetFarmAuction; no following UI code.
api = api[:api.index('\nend', api.index('ThisHubInstance.SetFarmAuction')) + 4]
area_test = r'''
local workspace=setmetatable({}, {__index=function() error('Area lists must not inspect arbitrary world indices') end})
local ThisHubInstance={AuctionSelections={},ScanFarmAuctions=function() end}
local HubDestroyed=false
local State={}
local FarmingPreferredAuction
local AreaDropdown
local AuctionDropdown={SetOptions=function() end,Set=function() end}
'''+areas+block('local AreaNames = {','\n                                                                \n               ')+refresh+api+'\n'+block('local fallbackAreas=', '\nlocal areas=')+r'''
local expected={
 ['Admin Event']={},
 ['Christmas']={'Christmas Garage 1','Christmas Garage 2','Christmas Garage 3','Christmas Garage 4'},
 ['Advent']={},
 ['Military Base']={'Enforced Barrack','Barrack','Military Tent','Camo Airdrop','Bunker Garage'},
 ['The Mines']={'Mine Bunker','Ore Hopper Depot',"Prospector's Shack",'Twin Drill Rig'},
 ['Back Alley']={'Camo Shop Front','Shop Front'},
 ['Business Bay']={'High End Apartment','Luxury Hotel','The Pointer'},
 ['Farmyard']={'Stable Garage','Barn Garage'},
 ['Junk Yard']={'Scrap Garage 2','Scrap Garage 3'},
 ['Lucky Beach']={'Beach Hut Garage','Surf Shack Garage','Boat House Garage'},
 ['Power Plant']={'Power Plant Tier 1 Garage','Power Plant Tier 2 Garage','Power Plant Tier 3 Garage','Power Plant Tier 4 Garage'},
 ['Shipyard']={'Small Container Garage','Warehouse Garage','Large Container Garage'},
 ['Cargo Ship']={'Cargo Container','Luxury Cargo Container','Steel Cargo Container','Wooden Cargo Container'},
 ['Cargo Train']={'Train Container 1','Train Container 2','Train Container 3','Train Container 4'},
}
for unit=1,10 do expected['Admin Event'][unit]='Admin Storage Unit '..unit end
for day=1,25 do expected.Advent[day]='Advent Garage '..day end
local expectedOrder={'Admin Event','Christmas','Advent','Military Base','The Mines','Back Alley','Business Bay','Farmyard','Junk Yard','Lucky Beach','Power Plant','Shipyard','Cargo Ship','Cargo Train'}
local actualAreas=ThisHubInstance.GetFarmAreas()
assert(#actualAreas==#expectedOrder and #fallbackAreas==#expectedOrder)
for i,name in ipairs(expectedOrder) do
 assert(actualAreas[i]==name and fallbackAreas[i]==name,'backend/UI area order: '..name)
end
actualAreas[1]='Foreign area'
assert(ThisHubInstance.GetFarmAreas()[1]=='Admin Event','area options must be copied')
local count=0
for from, fromList in pairs(expected) do
 for to, toList in pairs(expected) do
  assert(ThisHubInstance.SetFarmArea(from))
  assert(ThisHubInstance.SetFarmAuction(fromList[1]))
  assert(ThisHubInstance.SetFarmArea(to))
  local actual=ThisHubInstance.GetFarmAuctions(to)
  assert(#actual==#toList,to)
  for i,name in ipairs(toList) do assert(actual[i]==name,to..':'..name) end
  assert(table.find(toList,State.SelectedAuction))
  assert(FarmingPreferredAuction==State.SelectedAuction)
  if from~=to then assert(not ThisHubInstance.SetFarmAuction(fromList[1])) end
  actual[#actual+1]='Foreign garage'
  assert(#ThisHubInstance.GetFarmAuctions(to)==#toList)
  count+=1
 end
end
assert(ThisHubInstance.SetFarmArea('Military Base'))
assert(ThisHubInstance.SetFarmAuction('Bunker Garage'))
assert(ThisHubInstance.SetFarmArea('The Mines'))
assert(ThisHubInstance.SetFarmArea('Military Base'))
assert(State.SelectedAuction=='Bunker Garage')
assert(ThisHubInstance.SetFarmArea('Advent'))
for day=1,25 do
 assert(ThisHubInstance.SetFarmAuction('Advent Garage '..day))
 assert(State.SelectedAuction=='Advent Garage '..day and FarmingPreferredAuction==State.SelectedAuction)
end
for _,name in ipairs({'Advent Garage 0','Advent Garage 26','Advent Garage 09','Thanksgiving Garage 1','Bunker Garage'}) do
 assert(not ThisHubInstance.SetFarmAuction(name),'foreign/nonexistent Advent garage: '..name)
end
assert(ThisHubInstance.SetFarmAuction('Advent Garage 9'))
assert(ThisHubInstance.SetFarmArea('Military Base'))
assert(ThisHubInstance.SetFarmArea('Advent'))
assert(State.SelectedAuction=='Advent Garage 9','Advent selection must survive area changes')
assert(not ThisHubInstance.SetFarmArea('Thanksgiving'))
assert(State.SelectedArea=='Advent' and State.SelectedAuction=='Advent Garage 9','retired area changed the saved selection')
assert(#ThisHubInstance.GetFarmAuctions('Thanksgiving')==0,'retired area still has auction options')
local retired={"Gobbler's Drop",'Thanksgiving Garage 1','Thanksgiving Garage 2','Thanksgiving Garage 3','Thanksgiving Garage 4'}
for _,area in ipairs(expectedOrder) do
 assert(ThisHubInstance.SetFarmArea(area))
 local selected=State.SelectedAuction
 for _,name in ipairs(retired) do
  assert(not ThisHubInstance.SetFarmAuction(name),'retired auction selectable in '..area..': '..name)
  assert(State.SelectedAuction==selected,'invalid auction changed the saved selection')
 end
end
assert(not ThisHubInstance.SetFarmArea('Unknown'))
print('PASS area transitions: '..count..'; 4 exact Christmas and 25 exact Advent garages, backend/UI order, saved selections, copied options and retired-area rejection')
'''

christmas_routing_test = r'''
local now=10
local os={clock=function() return now end}
local task={wait=function() end}
local ThisHubInstance={IndexSkipUntil={},MinimumBidSkipUntil={}}
local State={SelectedArea='Advent',SelectedAuction='Advent Garage 9',Farming=true,AutoCompleteIndex=false,MinimumBidEnabled=false}
local ninth={Name='Advent Garage 9',available=true,price=9}
local last={Name='Advent Garage 25',available=true,price=25}
local foreign={Name='Thanksgiving Garage 4',available=true,price=999999}
local invalid={Name='Advent Garage 26',available=true,price=999999}
local garageFolder={GetChildren=function() return {foreign,last,invalid,ninth} end}
local christmas={GetDescendants=function() return {ninth,last,foreign,invalid} end}
local worldAreas={FindFirstChild=function(_,name) if name=='Christmas' then return christmas end end}
local workspace={FindFirstChild=function(_,name) if name=='Areas' then return worldAreas end end}
local function GetGaragesFolder() return garageFolder end
local function GetPlayerMoney() return 1000000 end
local function GetGaragePrice(garage) return garage.price,'cash' end
local function WasNetWorthRejected() return false end
ThisHubInstance.GetPlayerAuctionNetWorth=function() return 1000000 end
ThisHubInstance.IsOwnAuctionDrop=function() return true end
ThisHubInstance.IsFarmGarageAvailable=function(garage) return garage.available end
ThisHubInstance.GetGarageAuctionNetWorth=function() return nil end
ThisHubInstance.CheckAuctionFunds=function(price,kind,cash) return price<=cash end
'''+block('local AreaAuctions = {', '\n                                                                                      \nThisHubInstance.GetAllowedAreaAuctions')+block('ThisHubInstance.GetAuctionDropName = function(', '\nlocal function GetGarageByNameForArea(')+block('ThisHubInstance.AuctionPriceHistory = {}', '\nThisHubInstance.FormatAuctionOption = function(')+r'''
local snapshot=ThisHubInstance.ScanFarmAuctions('Advent',true)
assert(#snapshot.entries==2,'legacy Advent scan must ignore foreign names and deduplicate instances')
for day=1,25 do assert(snapshot.byName['Advent Garage '..day],'missing Advent day '..day) end
assert(not snapshot.byName[foreign.Name] and not snapshot.byName[invalid.Name])
local name,garage=ThisHubInstance.FindFarmableAuction('Advent')
assert(name=='Advent Garage 9' and garage==ninth,'selected Advent garage must outrank higher-priced alternatives')
State.SelectedAuction='Advent Garage 25'
name,garage=ThisHubInstance.FindFarmableAuction('Advent')
assert(name=='Advent Garage 25' and garage==last,'changing Advent priority must select its actual instance')
last.available=false
assert(ThisHubInstance.FindFarmableAuction('Advent')==nil,'missing selected garage must respect fallback grace')
now+=.81
name,garage=ThisHubInstance.FindFarmableAuction('Advent')
assert(name=='Advent Garage 9' and garage==ninth,'fallback must stay within Advent')
State.AutoCompleteIndex=true
ThisHubInstance.IndexSkipUntil[ninth]=now+5
assert(ThisHubInstance.FindFarmableAuction('Advent')==nil,'index skip must apply to Advent garages')
State.AutoCompleteIndex=false
State.MinimumBidEnabled=true
ThisHubInstance.MinimumBidSkipUntil[ninth]=now+5
assert(ThisHubInstance.FindFarmableAuction('Advent')==nil,'minimum-bid skip must apply to Advent garages')
print('PASS legacy Advent scan isolation, all 25 names, selected priority, fallback and existing filter skips')
'''

admin_routing_test = r'''
local now,cash=10,1000000
local os={clock=function() return now end}
local task={wait=function() end}
local ThisHubInstance={IndexSkipUntil={},MinimumBidSkipUntil={}}
local State={SelectedArea='Admin Event',SelectedAuction='Admin Storage Unit 1',Farming=true,AutoCompleteIndex=false,MinimumBidEnabled=false}
local units,debrisUnits,areaUnits={},{},{}
for i=1,10 do
 units[i]={Name='Admin Storage Unit '..i,available=true,price=500}
 if i<=5 then table.insert(debrisUnits,units[i]) end
 if i>=5 then table.insert(areaUnits,units[i]) end
end
local invalidNames={'Admin Storage Unit','Admin Storage Unit 0','Admin Storage Unit 11','Admin Storage Unit 01','Admin Storage Collection Podium','Advent Garage 1'}
for _,name in ipairs(invalidNames) do
 local object={Name=name,available=true,price=999999}
 table.insert(debrisUnits,object);table.insert(areaUnits,object)
end
local garageFolder={GetChildren=function() return debrisUnits end}
local debris={FindFirstChild=function(_,name) if name=='Garages' then return garageFolder end end}
local admin={GetDescendants=function() return areaUnits end}
local worldAreas={FindFirstChild=function(_,name) if name=='Admin Event' then return admin end end}
local workspace={FindFirstChild=function(_,name)
 if name=='_Debris' then return debris elseif name=='Areas' then return worldAreas end
end}
local function GetPlayerMoney() return cash end
local function GetGaragePrice(garage) return garage.price,'cash' end
local function WasNetWorthRejected() return false end
ThisHubInstance.GetPlayerAuctionNetWorth=function() return 1000000 end
ThisHubInstance.IsOwnAuctionDrop=function() return true end
ThisHubInstance.IsFarmGarageAvailable=function(garage) return garage.available end
ThisHubInstance.GetGarageAuctionNetWorth=function() return nil end
ThisHubInstance.CheckAuctionFunds=function(price,kind,funds) return price<=funds end
'''+block('local AreaAuctions = {', '\n                                                                                      \nThisHubInstance.GetAllowedAreaAuctions')+block('local function GetGaragesFolder()', '\nlocal function GetGarageEntry(')+block('ThisHubInstance.AuctionPriceHistory = {}', '\nThisHubInstance.FormatAuctionOption = function(')+r'''
local snapshot=ThisHubInstance.ScanFarmAuctions('Admin Event',true)
assert(#snapshot.entries==10,'Admin scan must find ten real units and deduplicate shared instances')
for _,name in ipairs(invalidNames) do assert(not snapshot.byName[name],'invalid Admin auction: '..name) end
for i=1,10 do
 local wanted='Admin Storage Unit '..i
 assert(snapshot.byName[wanted] and snapshot.byName[wanted].spawned==1,'missing or duplicated numbered unit: '..wanted)
 assert(GetGarageByNameForArea('Admin Event',wanted)==units[i],'garage lookup must use real debris/area path: '..wanted)
 State.SelectedAuction=wanted
 local name,garage=ThisHubInstance.FindFarmableAuction('Admin Event')
 assert(name==wanted and garage==units[i],'priority must select the numbered garage instance: '..wanted)
end
State.SelectedAuction='Admin Storage Unit 1'
assert(ThisHubInstance.FindFarmableAuction('Admin Event',units[1])==nil,'excluded selected unit must respect fallback grace')
now+=.81
local name,garage=ThisHubInstance.FindFarmableAuction('Admin Event',units[1])
assert(name=='Admin Storage Unit 10' and garage==units[10],'fallback must stay within Admin Event')
units[10].available=false
name,garage=ThisHubInstance.FindFarmableAuction('Admin Event',units[1])
assert(garage==units[9],'unavailable Admin unit must be skipped')
State.AutoCompleteIndex=true;ThisHubInstance.IndexSkipUntil[units[9]]=now+5
name,garage=ThisHubInstance.FindFarmableAuction('Admin Event',units[1])
assert(garage==units[8],'index skip must apply to Admin units')
State.MinimumBidEnabled=true;ThisHubInstance.MinimumBidSkipUntil[units[8]]=now+5
name,garage=ThisHubInstance.FindFarmableAuction('Admin Event',units[1])
assert(garage==units[7],'minimum-bid skip must apply to Admin units')
cash=0
assert(ThisHubInstance.FindFarmableAuction('Admin Event')==nil,'unaffordable Admin units must not start')
print('PASS Admin Event: ten numbered units, real debris/area paths, deduplication, exact names, selected priority, exclusion/fallback and existing filters')
'''

bowling = block('local bowlingCorrection', 'local function captureBowlingPacket')
bowling_test = r'''
local autoBowling=true
local bowlingToken=1
local gui={Parent=true}
local config={AimDelay=.8,AimPressAfter=.5,PowerDelay=.45,AimSpeed=2.4,PowerSpeed=1.3,PowerZoneWidth=.23}
local function sweep(time,speed,phase)
 local p=(time*speed+phase)%2
 return p<=1 and p or 2-p
end
function config.AimAt(t,phase) return sweep(t-config.AimDelay,config.AimSpeed,phase) end
function config.PowerAt(aim,t,phase) return sweep(t-aim-config.PowerDelay,config.PowerSpeed,phase) end
local BowlingConfig=config
local environment={}
local getgenv=function() return environment end
local game={}
local method='InvokeServer'
local getnamecallmethod=function() return method end
local installs=0
local originalCalls=0
local remote={IsA=function(_,kind) return kind=='RemoteFunction' end}
local other={}
local intercepted
local hookmetamethod=function(_,name,fn)
 assert(name=='__namecall')
 installs+=1
 intercepted=fn
 return function(self,...)
  originalCalls+=1
  return self,table.pack(...)
 end
end
'''+bowling+r'''
local count=0
for a=0,19 do
 for p=0,19 do
  for lag=0,9 do
   local packet={Id=12,Roll=2,AimPhase=a*.1,PowerPhase=p*.1,ZoneStart=(lag/9)*.77}
   local target=.05+(.9*a/19)
   local aimTime=2.14+lag*.137
   local powerTime=aimTime+2.1+lag*.099
   local aim,power=bowlingCorrectTimes(packet,target,aimTime,powerTime)
   assert(aim and power,'missing solution')
   assert(aim>=1.3 and aim<=aimTime)
   assert(power>aim+.45 and power<=powerTime)
   assert(math.abs(config.AimAt(aim,packet.AimPhase)-target)<.00001)
   assert(math.abs(config.PowerAt(aim,power,packet.PowerPhase)-(packet.ZoneStart+.115))<.00001)
   count+=1
  end
 end
end
assert(not bowlingCenterTime(function(t) return t end,.5,1,0,1))
assert(not bowlingCenterTime(function(t) return t end,.5,0,1,0))
assert(not bowlingCenterTime(function(t) return t end,0/0,0,1,1))
assert(not bowlingCorrectTimes({},.5,2,4))
assert(not bowlingCorrectTimes({AimPhase=0,PowerPhase=0,ZoneStart=.2},.5,0,1))
assert(bowlingEnableCorrection(remote))
assert(bowlingEnableCorrection(remote) and installs==1,'repeat execution stacks hooks')
local packet={Id=12,Roll=2,AimPhase=.2,PowerPhase=.7,ZoneStart=.3}
local function arm() bowlingCorrection={packet=packet,target=.5,token=1} end
local function unchanged(self,id,roll)
 local got,args=intercepted(self,id,roll,3,6,'extra')
 assert(got==self and args[1]==id and args[2]==roll and args[3]==3 and args[4]==6 and args[5]=='extra')
end
arm();unchanged(other,12,2);assert(bowlingCorrection)
unchanged(remote,999,2);assert(bowlingCorrection)
unchanged(remote,12,3);assert(bowlingCorrection)
method='FireServer';unchanged(remote,12,2);assert(bowlingCorrection);method='InvokeServer'
autoBowling=false;unchanged(remote,12,2);autoBowling=true
bowlingToken=2;unchanged(remote,12,2);bowlingToken=1
gui.Parent=nil;unchanged(remote,12,2);gui.Parent=true
local got,args=intercepted(remote,12,2,3,6,'extra')
assert(got==remote and args.n==5 and args[5]=='extra')
assert(math.abs(config.AimAt(args[3],packet.AimPhase)-.5)<.00001)
assert(math.abs(config.PowerAt(args[3],args[4],packet.PowerPhase)-.415)<.00001)
assert(not bowlingCorrection)
unchanged(remote,12,2) -- Only the armed automatic shot is changed.
arm();config.AimAt=function() error('changed game API') end
unchanged(remote,12,2) -- An unsupported game API fails open to the original call.
hookmetamethod=nil
assert(not bowlingEnableCorrection(remote))
print('PASS timing cases: '..count..'; hook scope, cancellation, repeat execution and fallback')
'''

sampler_test = r'''
local autoBowling=true
local bowlingToken=1
local gui={Parent=true}
local bowlingExactTiming=true
local now=0
local os={clock=function() return now end}
local values={.2,.3,.4,.62,.8}
local sample=1
local task={wait=function() now+=.08;sample=math.min(sample+1,#values) end}
local fired=0
local firesignal=function() fired+=1 end
local tap={Parent=true,MouseButton1Down={}}
'''+block('local function bowlingWaitUntil(', 'local function bowlingPlay(')+r'''
assert(bowlingPressAtCenter(function() return values[sample] end,.5,1.3,0,2,1,tap))
assert(fired==1 and sample==4,'missed render frame must still complete the corrected shot')
autoBowling=false
assert(not bowlingPressAtCenter(function() return .5 end,.5,1.3,0,2,1,tap))
assert(fired==1,'disabled automation pressed')
autoBowling=true;bowlingToken=2
assert(not bowlingPressAtCenter(function() return .5 end,.5,1.3,0,2,1,tap))
assert(fired==1,'stale worker pressed')
print('PASS skipped center frame, disabled toggle and stale worker')
'''

with tempfile.TemporaryDirectory() as temp:
    temp = Path(temp)
    scripts = {'protected.luau': wrapper, 'source.luau': source}
    for name, content in re.findall(r'local (__SYNDICATE_\w+_SOURCE)=\[====\[\n([\s\S]*?)\]====\]', source):
        scripts[name+'.luau'] = content
    version = re.search(r"local HUB_VERSION='([0-9.]+)'", source).group(1)
    backend_prefix = "local source='local HUB_VERSION = '..string.format('%q',HUB_VERSION)..'\\n'..__SYNDICATE_BACKEND_SOURCE"
    assert backend_prefix in source, 'update the backend compilation fixture when its runtime prefix changes'
    scripts['backend-runtime.luau'] = 'local HUB_VERSION = "'+version+'"\n'+scripts['__SYNDICATE_BACKEND_SOURCE.luau']
    for name, content in scripts.items():
        (temp/name).write_text(content)
    # A default optimized compile can hide the local/register overflow that
    # executor loadstring encounters at O0. Debug locals can change it too.
    for optimization in (0, 1, 2):
        for debug in (1, 2):
            for name in scripts:
                try:
                    subprocess.run([sys.argv[2], '--null', '-O'+str(optimization), '-g'+str(debug), str(temp/name)],
                                   check=True, stdout=subprocess.DEVNULL)
                except subprocess.CalledProcessError:
                    raise SystemExit('FAIL compile '+name+' at -O'+str(optimization)+' -g'+str(debug))
            print('PASS compiled protected wrapper, UI, key gate, backend and version-prefixed backend at -O'
                  +str(optimization)+' -g'+str(debug), flush=True)
    for name, content in [('areas.luau', area_test), ('christmas-routing.luau', christmas_routing_test), ('admin-routing.luau', admin_routing_test), ('bowling.luau', bowling_test), ('sampler.luau', sampler_test)]:
        path = temp/name
        path.write_text(content)
        subprocess.run([sys.argv[1], str(path)], check=True)
