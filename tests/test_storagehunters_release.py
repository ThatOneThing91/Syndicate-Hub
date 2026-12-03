"""Compile the protected build and exercise area isolation and bowling timing.
Run: python tests/test_storagehunters_release.py /path/to/luau /path/to/luau-compile
Decoded source stays in a temporary directory.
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
'''+areas+block('local AreaNames = {','\n                                                                \n               ')+refresh+api+r'''
local expected={
 ['Thanksgiving']={"Gobbler's Drop",'Thanksgiving Garage 1','Thanksgiving Garage 2','Thanksgiving Garage 3','Thanksgiving Garage 4'},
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
assert(ThisHubInstance.SetFarmArea('Thanksgiving'))
assert(ThisHubInstance.SetFarmArea('Military Base'))
assert(State.SelectedAuction=='Bunker Garage')
assert(not ThisHubInstance.SetFarmArea('Unknown'))
print('PASS area transitions: '..count..'; saved selections and copied options')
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
    for name, content in re.findall(r'local (__SYNDICATE_\w+_SOURCE)=\[====\[\n([\s\S]*?)\n\]====\]', source):
        scripts[name+'.luau'] = content
    for name, content in scripts.items():
        path = temp/name
        path.write_text(content)
        subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    print('PASS compiled protected wrapper, UI, key gate and backend', flush=True)
    for name, content in [('areas.luau', area_test), ('bowling.luau', bowling_test), ('sampler.luau', sampler_test)]:
        path = temp/name
        path.write_text(content)
        subprocess.run([sys.argv[1], str(path)], check=True)
