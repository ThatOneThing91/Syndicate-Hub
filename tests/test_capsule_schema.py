"""Verify the captured repeating-cycle capsule schema and collection behavior.
Run: python tests/test_capsule_schema.py /path/to/luau [optional decoded source]
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv)>2:
    source=Path(sys.argv[2]).read_text()
else:
    wrapper=(Path(__file__).resolve().parents[1]/'StorageHunters').read_text()
    raw=base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"',wrapper,re.M)))
    key=b'SYNDICATE40'
    source=bytes((b-key[i%len(key)]-(i+1)%251)%256 for i,b in enumerate(raw)).decode()
def block(start,end):
    return source[source.index(start):source.index(end,source.index(start))]

test=r'''
local capsuleUnlockedCount
'''+block(' local function normalizeCapsuleSlot(', ' local function updateCapsuleStatus(')+r'''
-- Exact observed field shape, with inventory GUID sanitized.
local captured={
 unlockedCount=1,hourglassSlot=false,
 slots={['1']={CycleProgress=34.546433398019872,TotalSeconds=34.546433398019872,CyclesCompleted=0,
  ItemGUID='fixture-item-guid',ItemData={ItemId='376',Grade='TwoStar',IsTrophy=true,
   Mutators={{luck=1.36,name='Hologram'}}},NetWorthValueAtPlacement=908.847}}
}
local occupied=captured.slots['1']
local state,text,item=capsuleState(occupied,100)
assert(state=='occupied' and item==occupied.ItemData)
assert(text:find('Available to collect',1,true) and text:find('0 mutation cycles completed',1,true))
assert(text:find('Cycle progress: 0:34',1,true) and text:find('Stored: 0:34',1,true))
assert(not text:find('remaining',1,true) and not text:find('readiness not confirmed',1,true))
local nextCycle=table.clone(occupied)
nextCycle.CyclesCompleted=2;nextCycle.CycleProgress=12.4;nextCycle.TotalSeconds=612.4
state,text=capsuleState(nextCycle,99999)
assert(state=='occupied' and text:find('2 mutation cycles completed',1,true))
assert(text:find('Cycle progress: 0:12',1,true) and text:find('Stored: 10:12',1,true))
assert(capsuleState({CycleProgress=0,TotalSeconds=0,CyclesCompleted=0},100)=='empty')
assert(capsuleState({ItemData={},EndsAt=99},100)=='unknown','legacy timer alone became claimable')
assert(normalizeCapsuleSlot(nil)==nil,'missing metadata invented an empty slot')
capsuleUnlockedCount=1;assert(capsuleState(normalizeCapsuleSlot(nil),100)=='empty')
capsuleUnlockedCount=0;assert(capsuleState(normalizeCapsuleSlot(occupied),100)=='locked')
capsuleUnlockedCount=1;assert(normalizeCapsuleSlot(occupied)==occupied)

local gui={Parent=true}
local HubDestroyed=false
local now=100
local os={clock=function() return now end}
local workspace={GetServerTimeNow=function() return now end}
local task={wait=function(seconds) now+=seconds end}
local capsuleReadBusy=false
local capsuleActionBusy=false
local capsuleReadAt=0
local capsuleReadAttemptAt=0
local capsuleStatusDirty=true
local capsuleRevision=0
local capsuleSlot
local capsuleStatus={Text=''}
local response=captured
local remote={IsA=function() return true end,InvokeServer=function() return response end}
local actionCalls=0
local actionRemote={IsA=function() return true end,InvokeServer=function(_,slot)
 assert(slot==1);actionCalls+=1;response={unlockedCount=1,hourglassSlot=false,slots={}};return {ok=true}
end}
local function capsuleFolder()
 return {FindFirstChild=function(_,name) return name=='GetSlotStates' and remote or actionRemote end}
end
local function updateCapsuleStatus() local _,message=capsuleState(capsuleSlot,now);capsuleStatus.Text=message end
'''+block(' local function refreshCapsuleStatus(', ' local selectedCapsuleOption')+r'''
assert(refreshCapsuleStatus(false) and capsuleUnlockedCount==1)
assert(capsuleState(capsuleSlot,now)=='occupied')
response={unlockedCount=1,hourglassSlot=false,slots={}}
assert(refreshCapsuleStatus(false) and capsuleState(capsuleSlot,now)=='empty')
response={unlockedCount=0,hourglassSlot=false,slots={}}
assert(refreshCapsuleStatus(false) and capsuleState(capsuleSlot,now)=='locked')
response={slots={}}
assert(refreshCapsuleStatus(false) and capsuleUnlockedCount==0,'partial read discarded unlock metadata')
response=captured;assert(refreshCapsuleStatus(false))
local function refreshCapsuleItems() return true end
local capsuleItemsByOption={fixture='fixture-item-guid'}
local capsuleEligibleGuids={['fixture-item-guid']=true}
local function invalidateCapsule() capsuleStatusDirty=true;capsuleRevision+=1 end
local notices={}
local function notify(message) table.insert(notices,message) end
local function warn() end
'''+block(' local function capsuleAction(', " action(testing,'Collect Capsule Slot 1'")+r'''
capsuleAction('PlaceItem','fixture-item-guid')
assert(actionCalls==0,'occupied cycle slot allowed another placement')
capsuleAction('CollectItem')
assert(actionCalls==1 and not capsuleActionBusy,'zero completed cycles blocked collection')
assert(capsuleState(capsuleSlot,now)=='empty','successful collection did not refresh empty slot')
assert(notices[#notices]=='Capsule item collected.')
print('PASS captured capsule schema: collectable occupied slot, zero cycles, progress display, unlock metadata, empty slot and collection')
'''
with tempfile.TemporaryDirectory() as temp:
    path=Path(temp)/'capsule-schema.luau'
    path.write_text(test)
    subprocess.run([sys.argv[1],str(path)],check=True)
