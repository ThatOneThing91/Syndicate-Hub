"""Exercise the release's actual bait helper and cast gate, with mocked server events.
Run: python tests/test_bait_switch.py /path/to/luau [protected-build]
For local development: add --decoded /path/to/source.lua instead of a protected build.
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
    source=bytes((b-key[i%len(key)]-(i+1)%251)%256 for i,b in enumerate(raw)).decode()
def block(start,end):
    begin=source.index(start)
    return source[begin:source.index(end,begin)]
helper=block('-- Bait selection follows the game', 'local function FishInput(down)')
state_variables=block('local FishPhase = ', 'local FishDefinitions = {}')
step=block('local function FishStep(runId)', 'local function FishStart(runId)')
stop=block('local function FishStop()', 'TrackConnection(FishStateEvent.OnClientEvent')
remember_done=block('local function FishRememberDone(', 'local function FishStop()')
reel_visibility=block('local function FishGuiVisible(', 'local function FishGetReelGui()')
assert 'FishBait.Reset()' in stop
start=source.index('CreateToggle(MainPage,',source.index('local function FishStart(runId)'))
assert 'FishBait.Reset()' in source[start:source.index('ThisHubInstance.StopFishing',start)]
respawn_start=source.index('TrackConnection(LocalPlayer.CharacterAdded:Connect(', start)
respawn=source[respawn_start:source.index('    ThisHubInstance.StopFishing',respawn_start)]

harness=r'''
local function signal()
 local listeners={}
 return {
  Connect=function(_,fn)
   local c={active=true}
   function c:Disconnect() self.active=false end
   table.insert(listeners,{c=c,fn=fn})
   return c
  end,
  fire=function(_,data)
   for _,v in ipairs(listeners) do if v.c.active then v.fn(data) end end
  end,
 }
end
local function snapshot(selected,worm,minnow,shrimp,squid)
 return {Selected=selected,Stock={Worm=worm or 0,Minnow=minnow or 0,Shrimp=shrimp or 0,Squid=squid or 0},Locked={},Shop={Worm={Left=999}}}
end
local function make()
 local now=0
 local os={clock=function() return now end}
 local jobs={}
 local task={spawn=function(fn) table.insert(jobs,coroutine.create(fn)) end,
  defer=function(fn) table.insert(jobs,coroutine.create(fn)) end}
 local function pump(dt)
  now+=dt or .1
  local batch=jobs; jobs={}
  for _,co in ipairs(batch) do
   local ok,err=coroutine.resume(co); assert(ok,err)
   if coroutine.status(co)~='dead' then table.insert(jobs,co) end
  end
 end
 local warnings={}
 local function warn(message) table.insert(warnings,message) end
 local HubDestroyed=false
 local State={AutoFishing=true}
 local RunIds={Fishing=1}
 local LocalPlayer={CharacterAdded=signal()}
 local function FishActive(run) return not HubDestroyed and State.AutoFishing and RunIds.Fishing==run end
 local function TrackConnection(c) return c end
 local changedSignal=signal()
 local remoteCalls={select={},state=0,inflight=0,peak=0,
  active={select=0,state=0},peaks={select=0,state=0}}
 local getResult=nil
 local selectResult=true
 local selectDelay,getDelay=0,0
 local changedDuringGet=nil
 local autoConfirm=false
 local throwSelect=false
 local changed={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=changedSignal}
 local selectRemote={IsA=function(_,kind) return kind=='RemoteFunction' end}
 local stateRemote={IsA=function(_,kind) return kind=='RemoteFunction' end}
 local function enter(kind)
  remoteCalls.inflight+=1
  remoteCalls.peak=math.max(remoteCalls.peak,remoteCalls.inflight)
  remoteCalls.active[kind]+=1
  remoteCalls.peaks[kind]=math.max(remoteCalls.peaks[kind],remoteCalls.active[kind])
  assert(remoteCalls.active[kind]==1,'Overlapping bait '..kind..' requests')
  assert(remoteCalls.inflight<=2,'More than one read and one selection overlapped')
 end
 local function leave(kind) remoteCalls.inflight-=1;remoteCalls.active[kind]-=1 end
 function selectRemote:InvokeServer(name)
  assert(type(name)=='string')
  enter('select'); table.insert(remoteCalls.select,name)
  for _=1,selectDelay do coroutine.yield() end
  if autoConfirm then
   local data=snapshot(name,0,8,3,3)
   changedSignal:fire(data)
  end
  leave('select')
  if throwSelect then error('temporary selection error') end
  return selectResult
 end
 function stateRemote:InvokeServer()
  enter('state'); remoteCalls.state+=1
  local result=getResult
  for _=1,getDelay do coroutine.yield() end
  if changedDuringGet then changedSignal:fire(changedDuringGet);changedDuringGet=nil end
  leave('state')
  return result
 end
 local children={Changed=changed,Select=selectRemote,GetState=stateRemote}
 local folder={FindFirstChild=function(_,name) return children[name] end}
 local folderPresent=true
 local FishEvents={FindFirstChild=function(_,name) assert(name=='FishingBait');return folderPresent and folder or nil end}
'''+state_variables+r'''
 local reel=false
 local playerGui={}
 local screen={Parent=playerGui,Enabled=true,IsA=function(_,kind) return kind=='ScreenGui' end}
 local reelFrame={Parent=screen,Visible=true,IsA=function(_,kind) return kind=='GuiObject' end}
 function LocalPlayer:FindFirstChild(name) if name=='PlayerGui' then return playerGui end end
 function playerGui:FindFirstChild(name) if name=='FishingReelGui' then return screen end end
 function screen:FindFirstChild(name) if name=='ReelMinigame' and reel then return reelFrame end end
 local castCalls,equipCalls,releaseCalls,cancelCalls=0,0,0,0
 local equipHook=nil
'''+reel_visibility+r'''
 local function FishSetPhase(phase) FishPhase=phase;FishPhaseAt=now end
 local function FishEnsureRod(run)
  equipCalls+=1
  if equipHook then equipHook() end
  return true
 end
 local function FishFindWater() return {},{} end
 local FishCast={FireServer=function() castCalls+=1 end}
 local FishCancel={FireServer=function() cancelCalls+=1 end}
 local function FishRelease() releaseCalls+=1 end
 local function FishResetTracking() FishRelease() end
'''+helper+step+remember_done+stop+r'''
 -- The full worker has a separate lifecycle suite; keep this helper fixture
 -- focused while executing its real respawn invalidation callback.
 local restarts=0
 local function FishStart() restarts+=1 end
'''+respawn+r'''
 return {
  update=function(data) changedSignal:fire(data) end,
  ready=function() return FishBait.Ready(RunIds.Fishing) end,
  step=function() FishStep(RunIds.Fishing) end,
  pump=pump,
  setTime=function(t) now=t end,
  stateResult=function(data) getResult=data end,
  selectResult=function(data) selectResult=data end,
  selectDelay=function(n) selectDelay=n end,
  getDelay=function(n) getDelay=n end,
  changedDuringGet=function(data) changedDuringGet=data end,
  autoConfirm=function(value) autoConfirm=value end,
  throwSelect=function(value) throwSelect=value end,
  disable=function() State.AutoFishing=false;FishStop() end,
  enable=function() State.AutoFishing=true;RunIds.Fishing+=1;FishBait.Reset();FishPhase='idle';FishSessionLocked=false end,
  respawn=function() LocalPlayer.CharacterAdded:fire({}) end,
  remove=function(name) children[name]=nil end,
  restore=function(name) children[name]=name=='Select' and selectRemote or name=='GetState' and stateRemote or changed end,
  folder=function(value) folderPresent=value end,
  active=function(value) FishSessionLocked=value;reel=value end,
  equipHook=function(fn) equipHook=fn end,
  counts=function() return castCalls,equipCalls,cancelCalls,releaseCalls end,
  phase=function() return FishPhase end,
  data=function() return FishBait.snapshot end,
  calls=remoteCalls,warnings=warnings,
 }
end
local tests=0
local function test(name,fn)
 fn();tests+=1;print('PASS '..name)
end

test('keeps current owned bait, ignoring larger alternative and shop stock',function()
 local e=make();e.update(snapshot('Worm',1,8,3,3));e.step()
 local cast,equip=e.counts();assert(cast==1 and equip==1 and #e.calls.select==0)
end)
test('selected event bait remains equipped while owned stock is positive',function()
 local e=make();local d=snapshot('Neon Worm',5,8,3,3);d.Stock['Neon Worm']=1;e.update(d);e.step()
 local cast,equip=e.counts();assert(cast==1 and equip==1 and #e.calls.select==0)
end)
test('depleted bait can switch to an owned additional bait name',function()
 local e=make();local d=snapshot('Worm');d.Stock['Neon Worm']=3;e.update(d);e.step();e.pump()
 assert(e.calls.select[1]=='Neon Worm' and e.counts()==0)
 d.Selected='Neon Worm';e.update(d);e.step();assert(e.counts()==1)
end)
test('malformed extra bait entry does not erase the last valid snapshot',function()
 local e=make();e.remove('GetState');e.update(snapshot('Worm'))
 local d=snapshot('Worm',99);d.Stock['Neon Worm']='not a count';e.update(d)
 e.setTime(20);assert(not e.ready() and e.data().stock.Worm==0)
 d.Stock['Neon Worm']=0/0;e.update(d);assert(not e.ready() and e.data().stock.Worm==0)
end)
test('depleted bait switches once, waits for authoritative confirmation',function()
 local e=make();e.update(snapshot('Worm',0,8,3,3));e.step();e.pump()
 assert(e.calls.select[1]=='Minnow')
 e.selectResult({ok=true,Selected='Minnow'})
 for _=1,8 do e.step();e.pump() end
 assert(#e.calls.select==1 and e.counts()==0)
 e.update(snapshot('Minnow',0,8,3,3));e.step();assert(e.counts()==1)
end)
test('manual switch while selection is queued is preserved',function()
 local e=make();e.update(snapshot('Worm',0,8,3,3));e.step()
 e.update(snapshot('Squid',0,8,3,3));e.pump();assert(#e.calls.select==0)
 e.step();assert(e.counts()==1 and e.data().selected=='Squid')
end)
test('candidate depleted while queued is replaced before any request',function()
 local e=make();e.update(snapshot('Worm',0,8,3,0));e.step()
 e.update(snapshot('Worm',0,0,3,0));e.pump();assert(#e.calls.select==0)
 e.step();e.pump();assert(#e.calls.select==1 and e.calls.select[1]=='Shrimp' and e.counts()==0)
end)
test('tie ordering and locked alternatives',function()
 local e=make();local d=snapshot('Worm',0,3,3,3);d.Locked.Minnow=true;e.update(d);e.ready();e.pump()
 assert(e.calls.select[1]=='Shrimp')
end)
test('all owned bait empty waits and resumes after owned stock update',function()
 local e=make();e.remove('GetState');e.update(snapshot('Worm'));e.step();e.setTime(20);e.step()
 assert(e.counts()==0 and #e.calls.select==0)
 e.update(snapshot('Worm',0,0,0,2));e.step();e.pump();assert(e.calls.select[1]=='Squid')
end)
test('malformed and partial snapshots cannot erase known depleted state',function()
 local e=make();e.remove('GetState');e.update(snapshot('Worm'))
 e.update({Stock={}});e.update({Stock={Worm=99},Selected='Worm'})
 local d=snapshot('Worm',99);d.Stock.Squid=0/0;e.update(d)
 e.setTime(20);assert(not e.ready());assert(e.data().stock.Worm==0)
end)
test('successful select response alone never authorizes cast',function()
 local e=make();e.remove('GetState');e.selectResult(snapshot('Minnow',0,8));e.update(snapshot('Worm',0,8));e.step();e.pump()
 assert(not e.ready() and e.data().selected=='Worm' and e.counts()==0)
end)
test('newer Changed beats a delayed GetState snapshot',function()
 local e=make();e.stateResult(snapshot('Worm',5));e.getDelay(1);assert(not e.ready());e.pump()
 e.changedDuringGet(snapshot('Squid',0,0,0,3));e.pump();assert(e.data().selected=='Squid' and e.ready())
end)
test('depleted Changed selects replacement during a pending read without interrupting reel',function()
 local e=make();e.stateResult(snapshot('Worm',5));e.getDelay(4);assert(not e.ready());e.pump()
 assert(e.calls.active.state==1)
 e.active(true);e.step();e.update(snapshot('Worm',0,8))
 e.pump();e.pump()
 assert(#e.calls.select==1 and e.calls.select[1]=='Minnow' and e.calls.active.state==1,
  'a yielding GetState blocked replacement bait selection')
 assert(e.calls.peak==2 and e.calls.peaks.state==1 and e.calls.peaks.select==1)
 e.update(snapshot('Minnow',0,8));e.pump();e.pump()
 assert(e.calls.active.state==0 and e.data().selected=='Minnow' and e.data().stock.Worm==0,
  'older GetState overwrote the confirmed replacement')
 local cast,equip,cancel=e.counts();assert(cast==0 and equip==0 and cancel==0 and e.phase()=='reeling')
end)
test('queuing Select invalidates an older pending read even without another Changed',function()
 local e=make();e.update(snapshot('Worm',0,8));e.ready();e.pump()
 assert(#e.calls.select==1)
 e.stateResult(snapshot('Worm',5));e.getDelay(4);e.setTime(1.1);e.ready();e.pump()
 assert(e.calls.active.state==1)
 e.setTime(2.2);e.ready();e.pump()
 assert(#e.calls.select==2 and e.calls.active.state==1 and e.calls.peak==2)
 e.pump();e.pump();e.pump()
 assert(e.calls.active.state==0 and e.data().selected=='Worm' and e.data().stock.Worm==0,
  'a pre-selection GetState response resurrected depleted bait')
 assert(e.calls.peaks.select==1 and e.calls.peaks.state==1 and not e.ready())
end)
test('valid GetState initializes state when Changed has not arrived',function()
 local e=make();e.stateResult(snapshot('Shrimp',0,0,2));assert(not e.ready());e.pump();assert(e.ready())
end)
test('unknown state falls back after bounded wait without inventing stock',function()
 local e=make();e.remove('GetState');assert(not e.ready());e.setTime(2.1);assert(e.ready());assert(#e.warnings==1)
 assert(e.ready() and #e.warnings==1)
 e.update(snapshot('Worm'));assert(not e.ready())
end)
test('late folder and Select remote are retried without permanent disable',function()
 local e=make();e.folder(false);e.setTime(.6);assert(not e.ready());e.setTime(3);assert(e.ready())
 e.folder(true);e.remove('Select');e.setTime(3.6);e.ready();e.update(snapshot('Worm',0,0,3));assert(not e.ready())
 e.restore('Select');e.pump();e.ready();e.pump();assert(e.calls.select[1]=='Shrimp')
end)
test('transient rejection backs off and retries without overlap',function()
 local e=make();e.remove('GetState');e.selectResult(false);e.update(snapshot('Worm',0,8));e.ready();e.pump()
 e.setTime(1);assert(not e.ready() and #e.calls.select==1)
 e.setTime(2.2);e.autoConfirm(true);e.selectResult(true);e.ready();e.pump();assert(e.ready() and #e.calls.select==2 and e.calls.peak==1)
end)
test('selection exceptions recover after backoff',function()
 local e=make();e.remove('GetState');e.throwSelect(true);e.update(snapshot('Worm',0,8));e.ready();e.pump()
 e.setTime(2.2);e.throwSelect(false);e.autoConfirm(true);e.ready();e.pump();assert(e.ready() and #e.calls.select==2)
end)
test('cancellation prevents queued selection and casting',function()
 local e=make();e.update(snapshot('Worm',0,8));e.ready();e.disable();e.pump()
 assert(#e.calls.select==0 and not e.ready() and e.counts()==0)
end)
test('toggle retains physical RPC lock and ignores old request completion',function()
 local e=make();e.remove('GetState');e.update(snapshot('Worm',0,8));e.selectDelay(2);e.ready();e.pump()
 e.disable();e.enable();assert(not e.ready());e.pump();assert(not e.ready());e.pump();e.ready();e.pump()
 assert(e.calls.peak==1 and #e.calls.select==2)
end)
test('respawn invalidates pending request state without overlapping calls',function()
 local e=make();e.stateResult(snapshot('Worm',5));e.getDelay(1);e.ready();e.pump();e.respawn();e.pump()
 assert(e.data()==nil and e.calls.peak==1)
 e.update(snapshot('Minnow',0,8));assert(e.ready())
end)
test('depleted bait switches during an active reel without casting or canceling it',function()
 local e=make();e.active(true);e.step();e.update(snapshot('Worm',0,8))
 e.pump();e.pump()
 local cast,equip,cancel=e.counts()
 assert(#e.calls.select==1 and e.calls.select[1]=='Minnow','active reel did not service the Changed bait update')
 assert(cast==0 and equip==0 and cancel==0 and e.phase()=='reeling','bait replacement interrupted the reel')
 e.update(snapshot('Minnow',0,8));e.pump();e.step()
 cast,equip,cancel=e.counts()
 assert(cast==0 and equip==0 and cancel==0 and e.phase()=='reeling','confirmed replacement started another cast')
end)
test('active reel keeps its owned bait and waits safely when all owned stock is empty',function()
 local e=make();e.remove('GetState');e.active(true);e.step()
 e.update(snapshot('Worm',1,8));e.pump();e.pump();assert(#e.calls.select==0)
 e.update(snapshot('Worm'));e.pump();e.pump()
 local cast,equip,cancel=e.counts()
 assert(#e.calls.select==0 and cast==0 and equip==0 and cancel==0 and e.phase()=='reeling')
end)
test('depletion while equip yields is rechecked before cast',function()
 local e=make();e.update(snapshot('Worm',1,8));e.equipHook(function() e.update(snapshot('Worm',0,8)) end);e.step()
 assert(e.counts()==0,'depletion during equip allowed a cast')
 e.pump();e.pump()
 local cast,equip=e.counts();assert(cast==0 and equip==1 and e.calls.select[1]=='Minnow' and e.phase()=='idle')
end)
test('cancellation while equip yields prevents cast and selection',function()
 local e=make();e.update(snapshot('Worm',1,8));e.equipHook(function() e.disable() end);e.step();e.pump()
 assert(e.counts()==0 and #e.calls.select==0)
end)
print('PASS '..tests..' bait-switch helper and cast-gate scenarios. No GUI dismissal behavior is assumed or tested.')
'''
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/'bait_switch.luau'
    path.write_text(harness)
    subprocess.run([luau,str(path)],check=True)
