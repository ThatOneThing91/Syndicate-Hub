"""Exercise the actual FishTrack controller with mocked GUI and inertial reel plants.
Usage: python tests/test_fishing_tuning.py LUAU [PROTECTED_BUILD]
For decoded development source: python tests/test_fishing_tuning.py LUAU --decoded SOURCE
The simulator does not reproduce or claim to verify Roblox server physics.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau = sys.argv[1]
root = Path(__file__).resolve().parents[1]
if len(sys.argv) > 2 and sys.argv[2] == '--decoded':
    candidate = Path(sys.argv[3]).read_text()
else:
    build = Path(sys.argv[2]) if len(sys.argv) > 2 else root/'StorageHunters'
    wrapper = build.read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    assert raw, 'Protected build payload missing'
    key = b'SYNDICATE40'
    candidate = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i, b in enumerate(raw)).decode()

# v6.26 reeling-only baseline, retained to compare behavior without git/network access.
# It is a test fixture, never injected into the release build.
baseline = r'''
local function FishSetMouse(down, now)



    if down == FishMouseHeld then return end
    if now - FishLastSwitch < 0.035 then return end
    if FishInput(down) then
        FishMouseHeld = down
        FishLastSwitch = now
    end
end

local function FishResetTracking()
local FishControlLastMotion = 0
local FishControlLastPulse = 0
local FishControlLastPosition = nil

local function FishTrack()
    local now = os.clock()
    if now < FishNextStep then return end
    FishNextStep = now + 0.016
    local bar, fish, zone = FishGetReelGui()
    if not bar then


        if now - FishLastGuiSeen > 0.4 then
            FishRelease()
            FishGuiObjects = nil
            FishLastSample = nil
            FishControlLastPosition = nil
        end
        return
    end
    FishLastGuiSeen = now
    if not FishGuiObjects or FishGuiObjects.fish ~= fish or FishGuiObjects.zone ~= zone then
        FishLastX, FishLastZoneX, FishLastSample = nil, nil, nil
        FishVelocity, FishZoneVelocity = 0, 0
        FishControlLastPosition = nil
        FishControlLastMotion = now
        FishGuiObjects = {fish = fish, zone = zone}
    end
    local width = math.max(bar.AbsoluteSize.X, 1)
    local origin = bar.AbsolutePosition.X
    local x = (fish.AbsolutePosition.X + fish.AbsoluteSize.X * 0.5 - origin) / width
    local z = (zone.AbsolutePosition.X + zone.AbsoluteSize.X * 0.5 - origin) / width
    local dt = FishLastSample and math.clamp(now - FishLastSample, 0.016, 0.12) or 0.04
    if FishLastX then
        local v = math.clamp((x - FishLastX) / dt, -2, 2)
        FishVelocity = FishVelocity * 0.55 + v * 0.45
    end
    if FishLastZoneX then
        local v = math.clamp((z - FishLastZoneX) / dt, -2, 2)
        FishZoneVelocity = FishZoneVelocity * 0.55 + v * 0.45
    end
    FishLastX, FishLastZoneX, FishLastSample = x, z, now


    local target = math.clamp(x + FishVelocity * 0.055, 0, 1)
    local control = target - z - FishZoneVelocity * 0.022
    local desired = FishMouseHeld and control > -0.014 or control > 0.014



    if FishControlLastPosition == nil or math.abs(z - FishControlLastPosition) > 0.002 then
        FishControlLastMotion = now
        FishControlLastPosition = z
    elseif FishMouseHeld and control > 0.045
        and now - FishControlLastMotion > 0.65
        and now - FishControlLastPulse > 0.85 then
        FishInput(false)
        FishMouseHeld = false
        FishLastSwitch = 0
        FishControlLastPulse = now
        FishControlLastMotion = now
    end
    FishSetMouse(desired, now)
end

local function FishCancelCast()
'''

def block(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]

def factory(source, name):
    return 'local function '+name+'()\n'+r'''
local now=0
local os={clock=function() return now end}
local FishMouseHeld=false
local FishLastSwitch=0
local FishNextStep=0
local FishLastX,FishLastZoneX,FishLastSample
local FishVelocity,FishZoneVelocity=0,0
local FishGuiObjects=nil
local FishLastGuiSeen=0
local visible=true
local switches={}
local bar={AbsoluteSize={X=1000},AbsolutePosition={X=0}}
local fish={AbsoluteSize={X=20},AbsolutePosition={X=490}}
local zone={AbsoluteSize={X=160},AbsolutePosition={X=420}}
local function FishInput(down)
    table.insert(switches,{at=now,down=down})
    return true
end
local function FishRelease()
    if FishMouseHeld then FishMouseHeld=false; FishInput(false) end
end
local function FishGetReelGui()
    if visible then return bar,fish,zone end
end
'''+block(source,'local function FishSetMouse(down, now)','local function FishResetTracking()')+block(source,'local FishControlLastMotion = 0','local function FishCancelCast()')+r'''
return {
 step=function(t,x,z,show)
    now=t; visible=show~=false
    fish.AbsolutePosition.X=x*1000-10
    zone.AbsolutePosition.X=z*1000-80
    FishTrack()
    return FishMouseHeld,FishVelocity,FishZoneVelocity
 end,
 switches=switches,
}
end
'''

harness = factory(baseline,'oldController')+factory(candidate,'newController')+r'''
local function approx(actual,expected,tolerance,message)
 assert(math.abs(actual-expected)<=tolerance,message..': '..actual..' vs '..expected)
end
-- The measured speed must use the whole 200 ms interval, not a 120 ms clamp.
local c=newController()
c.step(.1,.2,.2)
local _,fv,zv=c.step(.3,.24,.22)
approx(fv,.2,.006,'Velocity inflated after frame stall')
approx(zv,.1,.003,'Zone velocity inflated after frame stall')
local _,resetFV,resetZV=c.step(.8,.7,.4)
assert(resetFV==0 and resetZV==0,'Stale sample must not steer the next session')
-- Smoothing follows elapsed time at 30/60/120 FPS (updates are still rate limited).
local speeds={}
for _,fps in ipairs({30,60,120}) do
 local ctl=newController()
 local sampled=0
 for i=1,fps do
  local _,v=ctl.step(i/fps,.2+.3*i/fps,.2+.2*i/fps)
  sampled=v
 end
 table.insert(speeds,sampled)
 approx(sampled,.3,.001,'Frame-rate-dependent velocity')
end
-- Reachable edge targets must not produce repeated stuck-input recovery pulses.
local edge=newController()
for i=1,150 do edge.step(i/60,.99,.92) end
local repeatedDown=0
for _,event in ipairs(edge.switches) do if event.down then repeatedDown+=1 end end
assert(repeatedDown<=1,'Unreachable edge target retriggered held input')
-- A dropped hold needs a real release before retrying, even at a high frame rate.
for _,fps in ipairs({30,60,120}) do
 local stalled=newController()
 for i=1,fps*2 do stalled.step(i/fps,.8,.2) end
 local releasedAt,retries=nil,0
 for _,event in ipairs(stalled.switches) do
  if not event.down then
   releasedAt=event.at
  elseif releasedAt then
   local interval=event.at-releasedAt
   assert(interval>=.035-1e-8,'Stuck-input recovery repressed before the release debounce')
   assert(interval<=.1,'Stuck-input recovery stopped following the target')
   releasedAt=nil
   retries+=1
  end
 end
 assert(retries>=1,'Stuck hold was never released and retried')
end
-- Preserve input release when the reel disappears.
local lost=newController()
local held=lost.step(.1,.8,.2)
assert(held)
assert(lost.step(.3,.8,.2,false))
assert(not lost.step(.6,.8,.2,false),'Missing GUI did not release input')

local function target(kind,t,frame)
 if kind=='steady' then return .5 end
 if kind=='noise' then return .5+.004*math.sin(frame*2.1) end
 if kind=='reverse' then
  local p=(t*.5)%2
  return .15+.7*(p<1 and p or 2-p)
 end
 return .5+.27*math.sin(t*1.3)
end
local function simulate(factory,kind,fps,acceleration,drag)
 local ctl=factory()
 local t,z,velocity,held,frame=0,.3,0,false,0
 local sumError,peakError,offZone,samples=0,0,0,0
 while t<20 do
  frame+=1
  local dt=(1/fps)*(1+.08*math.sin(frame*1.73))
  if kind=='lag' and frame%47==0 then dt=.2 end
  -- Physics continues while the controller cannot run during a slow frame.
  local steps=math.ceil(dt/.004)
  for _=1,steps do
   local sub=dt/steps
   velocity+=((held and acceleration or -acceleration)-drag*velocity)*sub
   z+=velocity*sub
   if z<.08 then z=.08; velocity=math.max(0,velocity) end
   if z>.92 then z=.92; velocity=math.min(0,velocity) end
  end
  t+=dt
  local x=target(kind,t,frame)
  held=ctl.step(t,x,z)
  assert(z==z and z>=.08 and z<=.92,'Invalid controller/plant state')
  if t>2 then
   local err=math.abs(x-z)
   sumError+=err; peakError=math.max(peakError,err)
   if err>.08 then offZone+=1 end
   samples+=1
  end
 end
 -- The original input debounce must remain intact.
 local previous
 for _,event in ipairs(ctl.switches) do
  if previous then assert(event.at-previous>=.035-1e-8,'Input chatter bypassed debounce') end
  previous=event.at
 end
 return {mae=sumError/samples,peak=peakError,off=offZone/samples,switches=#ctl.switches}
end
local totalOld,totalNew,allCases=0,0,0
local globalOldPeak,globalNewPeak=0,0
local improvedCases,worstRatio=0,0
local kinds={'steady','noise','reverse','sine','lag'}
for _,kind in ipairs(kinds) do
 local oldMAE,newMAE,oldPeak,newPeak,oldOff,newOff=0,0,0,0,0,0
 local cases=0
 for _,fps in ipairs({30,60,120}) do
  for _,plant in ipairs({{2,3},{4,5},{8,6},{12,8},{.8,4},{4,12}}) do
   local old=simulate(oldController,kind,fps,plant[1],plant[2])
   local new=simulate(newController,kind,fps,plant[1],plant[2])
   if new.mae<old.mae then improvedCases+=1 end
   worstRatio=math.max(worstRatio,new.mae/old.mae)
   oldMAE+=old.mae; newMAE+=new.mae
   oldPeak=math.max(oldPeak,old.peak); newPeak=math.max(newPeak,new.peak)
   oldOff+=old.off; newOff+=new.off
   totalOld+=old.mae; totalNew+=new.mae; allCases+=1; cases+=1
  end
 end
 globalOldPeak=math.max(globalOldPeak,oldPeak)
 globalNewPeak=math.max(globalNewPeak,newPeak)
 print(string.format('%s: mean error %.5f -> %.5f; worst error %.5f -> %.5f; outside zone %.2f%% -> %.2f%%',
  kind,oldMAE/cases,newMAE/cases,oldPeak,newPeak,oldOff/cases*100,newOff/cases*100))
 assert(newMAE<oldMAE,kind..' aggregate tracking accuracy regressed')
end
assert(totalNew<totalOld*.9,'Insufficient overall improvement in the simulated plants')
print(string.format('PASS %d reel simulations; overall mean error %.5f -> %.5f (%.1f%% lower).',
 allCases,totalOld/allCases,totalNew/allCases,(1-totalNew/totalOld)*100))
print(string.format('Improved %d/%d individual cases; worst individual mean-error ratio %.3f.',improvedCases,allCases,worstRatio))
print('PASS elapsed-time velocity, stale sample reset, 3 frame rates, edge recovery, stuck-hold retry, missing GUI release, debounce.')
print('LIMIT: inertial plant simulations; Roblox live physics and network timing remain unverified.')
'''
with tempfile.TemporaryDirectory() as tmp:
    script = Path(tmp)/'fishing_tuning.luau'
    script.write_text(harness)
    subprocess.run([luau,str(script)],check=True)
