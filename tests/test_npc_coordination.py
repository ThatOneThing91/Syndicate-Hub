"""Exercise NPC/charm/brewing movement coordination from the actual adapters.
Run: python tests/test_npc_coordination.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/candidate.lua.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if len(sys.argv) == 5:
    assert sys.argv[3] == '--decoded'
    source = Path(sys.argv[4]).read_text()
else:
    assert len(sys.argv) == 3
    wrapper = (ROOT / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i,b in enumerate(raw)).decode()

def block(start,end):
    a=source.index(start)
    return source[a:source.index(end,a)]

idle = block(' local function otherIdle()',' adapter=createNpcQuestVisitAdapter({')
resolve = block(' local function resolveTarget()',' local function detail(result,fallback)')
brew = block('local function brewSelectedCrystal()','\naction(shop,\'Brew selected crystal\'')
charm_probe = re.search(r' if Backend then Backend\.QuestCharmBusy=function\(\) return controller\.active~=nil end end',source)
brew_probe = re.search(r'if Backend then Backend\.QuestCrystalBrewBusy=function\(\) return crystalBrewBusy end end',source)
assert charm_probe and brew_probe
harness = r'''
local cases=0
local function check(name,fn) fn();cases+=1;print('PASS '..name) end
local Backend={}
local MimeQuests={Busy=function() return false end}
local QuestTravelBlockers={}
local controller={active=nil,enabled=true}
local crystalBrewBusy=false
''' + charm_probe.group() + '\n' + brew_probe.group() + '\n' + idle + r'''
check('hourly charm enabled but idle does not block NPC trips',function()
 assert(controller.enabled and otherIdle())
 controller.active={}
 assert(not otherIdle(),'active charm request allowed NPC travel')
 controller.active=nil
 assert(otherIdle())
end)
check('brewing and active mini-games block until their current work ends',function()
 crystalBrewBusy=true;assert(not otherIdle());crystalBrewBusy=false
 QuestTravelBlockers.game=function() return true end;assert(not otherIdle())
 QuestTravelBlockers.game=function() return false end;assert(otherIdle())
 QuestTravelBlockers.game=nil
end)
check('unknown movement status fails closed and Mime request remains exclusive',function()
 Backend.QuestCharmBusy=function() error('unavailable') end;assert(not otherIdle())
 Backend.QuestCharmBusy=function() return false end
 MimeQuests.Busy=function() return true end;assert(not otherIdle())
 MimeQuests.Busy=function() return false end;assert(otherIdle())
end)
local ledger={}
local statusText=''
local remoteCalls,targetCalls=0,0
local function remote() remoteCalls+=1;return {} end
local charmTarget={guid='verified-guid',ids={'verified-guid'}}
local function strongestTarget() targetCalls+=1;return charmTarget end
''' + resolve + r'''
check('quest lease prevents a new charm attempt before status reads or discovery',function()
 Backend.QuestTravelBusy=function() return true end
 assert(resolveTarget()==nil and remoteCalls==0 and targetCalls==0)
 Backend.QuestTravelBusy=function() return false end
 local target,id=resolveTarget();assert(target==charmTarget and id=='verified-guid')
 assert(remoteCalls==1 and targetCalls==1)
end)
local sent=0
local root={Parent=true,CFrame=80,Position=80}
local cauldron={Position=100,Size={Y=2}}
function cauldron:IsA(kind) return kind=='BasePart' end
local mines={FindFirstChild=function(_,name) return name=='Mixing Cauldron' and cauldron end}
local areas={FindFirstChild=function(_,name) return name=='The Mines' and mines end}
local workspace={FindFirstChild=function(_,name) return name=='Areas' and areas end}
local character={FindFirstChild=function(_,name) return name=='HumanoidRootPart' and root end}
local Players={LocalPlayer={Character=character}}
local selectedCrystalOption='Ruby'
local crystalBrewByOption={Ruby={name='Ruby',count=5}}
local messages={}
local function notify(text) messages[#messages+1]=text end
local Vector3={zero=0,new=function(_,y) return y end}
local CFrame={new=function(value) return value end}
local spawned={}
local task={wait=function(seconds) return coroutine.yield(seconds) end,
 spawn=function(fn) spawned[#spawned+1]=coroutine.create(fn) end}
local remoteOK=true
local brewRemote={IsA=function(_,kind) return kind=='RemoteFunction' end,
 InvokeServer=function(_,id)
  sent+=1;assert(id==123 and crystalBrewBusy and not otherIdle())
  if not remoteOK then error('server error') end
  return {ok=true}
 end}
local folder={FindFirstChild=function(_,name) return name=='Brew' and brewRemote end}
local function getCrystalBrewData() return {ItemId=123,Have=5,Cost=5},{},folder end
local cancels=0
Backend.CancelQuestTravel=function() cancels+=1;root.CFrame=12 end
''' + brew + r'''
local function finish(thread)
 while coroutine.status(thread)~='dead' do local ok,message=coroutine.resume(thread);assert(ok,message) end
end
check('manual brew cancels quest trip before capturing its return position',function()
 brewSelectedCrystal()
 assert(cancels==1 and root.CFrame==12 and crystalBrewBusy and not otherIdle())
 assert(#spawned==1 and sent==0)
 finish(spawned[1])
 assert(sent==1 and not crystalBrewBusy and otherIdle() and root.CFrame==12)
end)
check('brew remote error restores home and releases NPC block',function()
 remoteOK=false;root.CFrame=90
 brewSelectedCrystal();assert(crystalBrewBusy and #spawned==2)
 finish(spawned[2]);assert(root.CFrame==12 and not crystalBrewBusy and otherIdle())
end)
check('a second brew click while movement is active cannot spawn another trip',function()
 remoteOK=true;brewSelectedCrystal();local count=#spawned
 brewSelectedCrystal();assert(#spawned==count)
 finish(spawned[count]);assert(not crystalBrewBusy)
end)
print('PASS NPC movement coordination cases: '..cases)
'''
with tempfile.TemporaryDirectory() as temp:
    script=Path(temp)/'npc_coordination.luau'
    script.write_text(harness)
    subprocess.run([sys.argv[2],str(script)],check=True,stdout=subprocess.DEVNULL)
    subprocess.run([sys.argv[1],str(script)],check=True)
