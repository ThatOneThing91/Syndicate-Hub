"""Run the actual piano engine in Luau against deterministic Roblox stand-ins.

Usage: python tests/test_piano_player.py /path/to/luau
       python tests/test_piano_player.py /path/to/luau --decoded /path/to/source.lua
       python tests/test_piano_player.py /path/to/luau --engine /path/to/engine.lua
       Append --ui /path/to/ui.lua and --music /path/to/music.lua before integration.

This checks observable seat, transport, sound and remote behavior. It does not
claim live Roblox/server verification or reproduce the implementation in Python.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile


assert len(sys.argv) == 2 or (len(sys.argv) >= 4 and len(sys.argv) % 2 == 0
                            and sys.argv[2] in ("--decoded", "--engine")), __doc__
if len(sys.argv) == 2:
    wrapper = (Path(__file__).resolve().parents[1] / "StorageHunters").read_text()
    raw = base64.b64decode("".join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b"SYNDICATE40"
    source = bytes((byte - key[i % len(key)] - (i + 1) % 251) % 256
                   for i, byte in enumerate(raw)).decode()
else:
    source = Path(sys.argv[3]).read_text()
ui_source = source
music_source = source
for index in range(4, len(sys.argv), 2):
    flag, path = sys.argv[index:index + 2]
    assert flag in ("--ui", "--music"), __doc__
    if flag == "--ui":
        ui_source = Path(path).read_text()
    else:
        music_source = Path(path).read_text()
begin = "-- SYNDICATE_PIANO_ENGINE_BEGIN"
end = "-- SYNDICATE_PIANO_ENGINE_END"
assert begin in source and end in source, "Piano engine markers missing"
engine = source.split(begin, 1)[1].split(end, 1)[0]

MOCKS = r'''
local cases = 0
local function check(name, fn)
 fn()
 cases += 1
 print('PASS '..name)
end
local function equal(actual, wanted, message)
 assert(actual == wanted, (message or 'value')..': got '..tostring(actual)..', wanted '..tostring(wanted))
end
local function signal()
 local listeners = {}
 local self = {}
 function self:Connect(fn)
  local connection = {Connected=true}
  function connection:Disconnect() self.Connected=false end
  listeners[#listeners+1] = {connection=connection, fn=fn}
  return connection
 end
 function self:Fire(...)
  for _, item in ipairs(table.clone(listeners)) do
   if item.connection.Connected then item.fn(...) end
  end
 end
 function self:Count()
  local count=0
  for _, item in ipairs(listeners) do if item.connection.Connected then count+=1 end end
  return count
 end
 function self:DisconnectAll()
  for _, item in ipairs(listeners) do item.connection:Disconnect() end
 end
 return self
end
local nodeMethods={}
local function node(class, name, parent)
 local props={ClassName=class,Name=name or class,Health=100,Visible=true,Enabled=true,children={},attributes={}}
 local events={Destroying=signal(),AncestryChanged=signal(),ChildAdded=signal(),ChildRemoved=signal(),
  DescendantAdded=signal(),DescendantRemoving=signal(),Ended=signal(),Loaded=signal(),Died=signal(),
  CharacterAdded=signal(),CharacterRemoving=signal(),Activated=signal()}
 local changes={}
 local self=setmetatable({__props=props,__events=events,__changes=changes,__instance=true}, {
  __index=function(_,key) return nodeMethods[key] or events[key] or props[key] end,
  __newindex=function(object,key,value)
   local previous=props[key]
   if previous==value then return end
   props[key]=value
   if key=='Parent' then
    if value and type(value)=='table' and value.children then
     value.children[#value.children+1]=object
     value.ChildAdded:Fire(object)
    end
    if previous and type(previous)=='table' and previous.ChildRemoved then previous.ChildRemoved:Fire(object) end
    events.AncestryChanged:Fire(object,value)
   end
   if changes[key] then changes[key]:Fire() end
  end,
 })
 self.Parent=parent
 return self
end
function nodeMethods:IsA(kind)
 if self.ClassName==kind then return true end
 if kind=='BasePart' then return self.ClassName=='Seat' or self.ClassName=='Part' or self.ClassName=='VehicleSeat' end
 return kind=='Instance'
end
function nodeMethods:GetPropertyChangedSignal(key)
 if not self.__changes[key] then self.__changes[key]=signal() end
 return self.__changes[key]
end
function nodeMethods:GetAttributeChangedSignal(key) return self:GetPropertyChangedSignal('attr:'..key) end
function nodeMethods:GetAttribute(key) return self.attributes[key] end
function nodeMethods:SetAttribute(key,value)
 self.attributes[key]=value
 self:GetAttributeChangedSignal(key):Fire()
end
function nodeMethods:GetChildren()
 local result,seen={},{}
 for _,child in ipairs(self.children) do
  if child.Parent==self and not seen[child] then result[#result+1]=child;seen[child]=true end
 end
 return result
end
function nodeMethods:GetDescendants()
 local result={}
 for _,child in ipairs(self:GetChildren()) do
  result[#result+1]=child
  for _,nested in ipairs(child:GetDescendants()) do result[#result+1]=nested end
 end
 return result
end
function nodeMethods:FindFirstChild(name,recursive)
 for _,child in ipairs(recursive and self:GetDescendants() or self:GetChildren()) do if child.Name==name then return child end end
end
function nodeMethods:WaitForChild(name) return self:FindFirstChild(name) end
function nodeMethods:FindFirstChildOfClass(kind)
 for _,child in ipairs(self:GetChildren()) do if child.ClassName==kind then return child end end
end
function nodeMethods:FindFirstChildWhichIsA(kind,recursive)
 for _,child in ipairs(recursive and self:GetDescendants() or self:GetChildren()) do if child:IsA(kind) then return child end end
end
function nodeMethods:IsDescendantOf(other)
 local current=self.Parent
 while current do if current==other then return true end;current=type(current)=='table' and current.Parent or nil end
 return false
end
function nodeMethods:Play()
 assert(not self.destroyed,'Playing destroyed instance')
 self.IsPlaying=true
 self.playCount=(self.playCount or 0)+1
 if self.onPlay then self.onPlay(self) end
end
function nodeMethods:Stop() self.IsPlaying=false;self.stopCount=(self.stopCount or 0)+1 end
function nodeMethods:Destroy()
 if self.destroyed then return end
 self.destroyed=true
 self.Destroying:Fire()
 self.IsPlaying=false
 self.Parent=nil
 for _,event in pairs(self.__events) do event:DisconnectAll() end
 for _,event in pairs(self.__changes) do event:DisconnectAll() end
 for _,child in ipairs(self:GetChildren()) do child:Destroy() end
end
local typeof=function(value)
 return type(value)=='table' and value.__instance and 'Instance' or type(value)
end
local currentFixture
local task={}
function task.defer(fn,...)
 local args=table.pack(...)
 local work={at=currentFixture.now,fn=function() fn(table.unpack(args,1,args.n)) end}
 currentFixture.queue[#currentFixture.queue+1]=work
 return work
end
function task.spawn(fn,...) return task.defer(fn,...) end
function task.delay(seconds,fn,...)
 local args=table.pack(...)
 local work={at=currentFixture.now+seconds,fn=function() fn(table.unpack(args,1,args.n)) end}
 currentFixture.queue[#currentFixture.queue+1]=work
 return work
end
function task.cancel(work) work.cancelled=true end
local os={clock=function() return currentFixture and currentFixture.now or 0 end}
local game={GetService=function() error('Unexpected global service lookup; inject test services') end}
local Instance={new=function() error('Unexpected global instance construction; inject newInstance') end}
local Color3={fromRGB=function(r,g,b) return {R=r/255,G=g/255,B=b/255} end}
local TweenInfo={new=function(...) return {...} end}
local Enum={EasingStyle={Quad='Quad'},EasingDirection={Out='Out'}}
'''

FIXTURE = r'''
local song={id='one',title='First arrangement',subtitle='Test',bpm=120,duration=2,
 events={{time=0,notes={0,4,7}},{time=.5,notes={12}},{time=1,notes={-12,36}}}}
local second={id='two',title='Second arrangement',subtitle='Test',bpm=90,duration=3,
 events={{time=0,notes={2}},{time=1,notes={9,14}},{time=2,notes={7}}}}
local function fixture(options)
 options=options or {}
 local f={now=0,queue={},remoteCalls={},localSounds={},messages={},created={},tweens=0}
 currentFixture=f
 f.world=node('Workspace','Workspace',{})
 f.player=node('Player','Player',{})
 f.player.UserId=1234
 f.playerGui=node('PlayerGui','PlayerGui',f.player)
 f.character=node('Model','Character',f.world)
 f.h=node('Humanoid','Humanoid',f.character)
 f.player.Character=f.character
 f.seat=node('Seat','PianoSeat',f.world)
 f.host=node('Part','Piano2',f.world)
 f.rep=node('ReplicatedStorage','ReplicatedStorage',{})
 f.events=node('Folder','Events',f.rep)
 f.misc=node('Folder','Misc',f.events)
 f.remote=node('RemoteEvent','PianoNote',f.misc)
 function f.remote:FireServer(pitch)
  if f.remoteError then error('remote unavailable') end
  f.remoteCalls[#f.remoteCalls+1]={time=f.now,pitch=pitch,seat=f.h.SeatPart}
  if f.onRemote then f.onRemote(pitch) end
 end
 f.heartbeat=signal()
 f.services={Players={LocalPlayer=f.player},ReplicatedStorage=f.rep,RunService={Heartbeat=f.heartbeat},
  Debris={AddItem=function(_,sound,lifetime)
   f.queue[#f.queue+1]={at=f.now+lifetime,fn=function() sound:Destroy() end}
  end},
  TweenService={Create=function(_,object,info,properties)
   f.tweens+=1
   return {Play=function() for key,value in pairs(properties) do object[key]=value end end,Cancel=function() end}
  end},ContentProvider={PreloadAsync=function(_,assets)
   f.preloadCalls=(f.preloadCalls or 0)+1
   if f.preloadError then error('asset failed') end
   if f.onPreload then f.onPreload(assets) end
  end}}
 function f:newInstance(class)
  local result=node(class,class,nil)
  self.created[#self.created+1]=result
  if class=='Sound' then
   result.IsLoaded=options.soundLoaded~=false
   result.TimeLength=2
   result.onPlay=function(sound) self.localSounds[#self.localSounds+1]=sound end
  end
  return result
 end
 function f:flush()
  local count=0
  while true do
   local found
   for i,event in ipairs(self.queue) do if event.at<=self.now then found=i;break end end
   if not found then break end
   local event=table.remove(self.queue,found)
   if not event.cancelled then event.fn() end
   count+=1
   assert(count<10000,'Deferred work failed to settle')
  end
 end
 function f:advance(seconds)
  currentFixture=self
  self.now+=seconds
  self:flush()
  self.heartbeat:Fire(seconds)
  self:flush()
 end
 function f:frames(seconds,step)
  local target=self.now+seconds
  step=step or .025
  while self.now<target-1e-9 do self:advance(math.min(step,target-self.now)) end
 end
 function f:sit(seat)
  currentFixture=self
  self.h.SeatPart=seat
  self:flush()
 end
 function f:liveSounds()
  local count=0
  for _,sound in ipairs(self.localSounds) do if not sound.destroyed then count+=1 end end
  return count
 end
 if options.seated then f.h.SeatPart=f.seat end
 if options.missingRemote then f.remote.Parent=nil end
 local config={songs=options.songs or {song,second},player=f.player,services=f.services,clock=function() return f.now end,
  preload=options.preload==true,task=task,
  newInstance=function(class) return f:newInstance(class) end,flashKeys=options.flashKeys==true,
  shouldFlash=function() return f.allowFlash~=false end,findHost=function(seat)
   if f.onFindHost then f.onFindHost(seat) end
   return f.host
  end,
  onStatus=function(status) f.messages[#f.messages+1]=status end}
 f.controller=SHCreatePianoPlayer(config)
 f:flush()
 return f
end
'''

TESTS = r'''
check('Idle player sends nothing and owns no Heartbeat',function()
 local f=fixture()
 equal(f.controller.GetState().state,'idle')
 equal(f.heartbeat:Count(),0)
 f:advance(100)
 equal(#f.remoteCalls,0);equal(#f.localSounds,0)
 f.controller.Destroy()
end)
check('Already seated starts selected music with exact local and remote chord onsets',function()
 local f=fixture({seated=true})
 assert(f.controller.Play())
 equal(f.controller.GetState().state,'playing')
 equal(f.heartbeat:Count(),1);equal(#f.remoteCalls,0)
 f:advance(.05)
 equal(#f.remoteCalls,3);equal(#f.localSounds,3)
 for i,pitch in ipairs({0,4,7}) do
  equal(f.remoteCalls[i].pitch,pitch)
  local sound=f.localSounds[i]
  equal(sound.SoundId,'rbxassetid://110361867833787')
  equal(sound.Volume,.6);equal(sound.Parent,f.host)
  assert(math.abs(sound.PlaybackSpeed-2^((pitch-12)/12))<1e-10)
 end
 f:advance(.5);equal(#f.remoteCalls,4);equal(f.remoteCalls[4].pitch,12)
 f:advance(.5);equal(#f.remoteCalls,6);equal(#f.localSounds,6)
 equal(f.remoteCalls[5].pitch,-12);equal(f.remoteCalls[6].pitch,36)
 f:frames(1.05)
 equal(f.controller.GetState().state,'completed')
 equal(f.controller.GetState().elapsed,2)
 equal(f.heartbeat:Count(),0);equal(f:liveSounds(),0)
 f:advance(100);equal(#f.remoteCalls,6)
 f.controller.Destroy()
end)
check('Play waits for a true PianoSeat, not vehicles or similarly named parts',function()
 local f=fixture()
 assert(f.controller.Play())
 equal(f.controller.GetState().state,'waiting');equal(f.heartbeat:Count(),0)
 f:advance(30);equal(#f.remoteCalls,0)
 f:sit(node('VehicleSeat','PianoSeat',f.world))
 equal(f.controller.GetState().state,'waiting')
 f:sit(node('Seat','TruckSeat',f.world))
 equal(f.controller.GetState().state,'waiting')
 f:sit(node('Part','PianoSeat',f.world))
 equal(f.controller.GetState().state,'waiting')
 f:sit(f.seat);equal(f.controller.GetState().state,'playing')
 f:advance(.05);equal(#f.remoteCalls,3)
 f.controller.Destroy()
end)
check('Stop cancels queued play and sitting again cannot restart it',function()
 local f=fixture()
 f.controller.Play();f.controller.Stop()
 equal(f.controller.GetState().state,'idle')
 f:sit(f.seat);f:advance(2)
 equal(#f.remoteCalls,0);equal(f.heartbeat:Count(),0)
 assert(f.controller.Play());f:advance(.05);equal(#f.remoteCalls,3)
 f.controller.Destroy()
end)
check('Leaving a piano immediately disconnects playback and clears owned sounds',function()
 local f=fixture({seated=true})
 f.controller.Play();f:advance(.05)
 equal(f:liveSounds(),3)
 f:sit(nil)
 equal(f.controller.GetState().state,'idle')
 equal(f:liveSounds(),0);equal(f.heartbeat:Count(),0)
 f:sit(f.seat);f:frames(2)
 equal(#f.remoteCalls,3)
 f.controller.Destroy()
end)
check('Standing during startup lead plays no note',function()
 local f=fixture({seated=true})
 f.controller.Play();f:sit(nil);f:advance(.05)
 equal(#f.remoteCalls,0);equal(#f.localSounds,0)
 equal(f.heartbeat:Count(),0)
 f.controller.Destroy()
end)
check('Repeated Play replaces the prior run without stacked clocks or voices',function()
 local f=fixture({seated=true})
 f.controller.Play();f:advance(.05);f:advance(.25)
 f.controller.Play()
 equal(f.heartbeat:Count(),1);equal(f:liveSounds(),0)
 equal(f.controller.GetState().elapsed,0)
 f:advance(.05)
 equal(#f.remoteCalls,6);equal(f:liveSounds(),3)
 f.controller.Stop();f:advance(10)
 equal(#f.remoteCalls,6);equal(f.heartbeat:Count(),0)
 f.controller.Destroy()
end)
check('Selecting a queued song retains waiting; selecting during music stops it',function()
 local f=fixture()
 f.controller.Play();assert(f.controller.Select('two'))
 equal(f.controller.GetState().state,'waiting')
 f:sit(f.seat);f:advance(.05)
 equal(#f.remoteCalls,1);equal(f.remoteCalls[1].pitch,2)
 assert(f.controller.Select('one'))
 equal(f.controller.GetState().state,'idle');equal(f.heartbeat:Count(),0)
 f:advance(10);equal(#f.remoteCalls,1)
 assert(not f.controller.Select('missing'))
 equal(f.controller.GetState().songId,'one')
 f.controller.Destroy()
end)
check('A stalled frame skips stale notes instead of replaying the backlog',function()
 local f=fixture({seated=true})
 f.controller.Play();f:advance(.05)
 f:advance(1.4)
 equal(#f.remoteCalls,3,'stale notes must be skipped')
 f:advance(.65)
 equal(f.controller.GetState().state,'completed')
 equal(f.heartbeat:Count(),0)
 f.controller.Destroy()
end)
check('Small scheduling lateness preserves onsets and absolute song timing',function()
 local f=fixture({seated=true})
 f.controller.Play();f:advance(.05)
 f:advance(.60)
 equal(#f.remoteCalls,4);equal(f.remoteCalls[4].pitch,12)
 f:advance(.45)
 equal(#f.remoteCalls,6)
 f:advance(.96)
 equal(f.controller.GetState().state,'completed')
 f.controller.Destroy()
end)
check('Missing remote is reported, creates no notes and permits an explicit retry',function()
 local f=fixture({seated=true,missingRemote=true})
 assert(not f.controller.Play())
 equal(f.controller.GetState().state,'error');equal(f.heartbeat:Count(),0)
 equal(#f.localSounds,0);equal(#f.remoteCalls,0)
 f.remote.Parent=f.misc
 assert(f.controller.Play());f:advance(.05);equal(#f.remoteCalls,3)
 f.controller.Destroy()
end)
check('Remote error terminates the run rather than continuing a broken stream',function()
 local f=fixture({seated=true})
 f.remoteError=true
 f.controller.Play();f:advance(.05)
 equal(f.controller.GetState().state,'error')
 equal(f.heartbeat:Count(),0);equal(#f.localSounds,0)
 assert(f.controller.GetState().error)
 f:advance(10);equal(#f.remoteCalls,0)
 f.controller.Destroy()
end)
check('Death cancels queued and active songs without auto-resume',function()
 for _,seated in ipairs({false,true}) do
  local f=fixture({seated=seated})
  f.controller.Play()
  if seated then f:advance(.05) end
  local sent=#f.remoteCalls
  f.h.Health=0;f.h.Died:Fire()
  equal(f.controller.GetState().state,'idle');equal(f.heartbeat:Count(),0)
  equal(f:liveSounds(),0)
  f.h.Health=100;f:sit(f.seat);f:advance(2)
  equal(#f.remoteCalls,sent)
  f.controller.Destroy()
 end
end)
check('Character replacement disconnects old seat listeners and binds the new character',function()
 local f=fixture({seated=true})
 f.controller.Play();f:advance(.05)
 local previous=f.character;local oldHumanoid=f.h
 f.player.CharacterRemoving:Fire(previous);f.player.Character=nil
 equal(f.controller.GetState().state,'idle');equal(f.heartbeat:Count(),0)
 equal(oldHumanoid:GetPropertyChangedSignal('SeatPart'):Count(),0)
 local fresh=node('Model','NewCharacter',f.world)
 f.character=fresh;f.player.Character=fresh;f.player.CharacterAdded:Fire(fresh)
 f.controller.Play();equal(f.controller.GetState().state,'waiting')
 f.h=node('Humanoid','Humanoid',fresh)
 f:sit(f.seat);f:advance(.05)
 equal(#f.remoteCalls,6)
 oldHumanoid.SeatPart=nil
 equal(f.controller.GetState().state,'playing')
 f.controller.Destroy()
end)
check('Removing the active piano stops all notes',function()
 local f=fixture({seated=true})
 f.controller.Play();f:advance(.05)
 f.seat.Parent=nil
 equal(f.controller.GetState().state,'idle');equal(f.heartbeat:Count(),0)
 equal(f:liveSounds(),0)
 f:advance(2);equal(#f.remoteCalls,3)
 f.controller.Destroy()
end)
check('Destroy cleans listeners in idle, queued and playing states',function()
 for _,mode in ipairs({'idle','waiting','playing'}) do
  local f=fixture({seated=mode=='playing'})
  if mode~='idle' then f.controller.Play() end
  if mode=='playing' then f:advance(.05) end
  local sent=#f.remoteCalls
  f.controller.Destroy();f.controller.Destroy()
  equal(f.controller.GetState().state,'destroyed')
  equal(f.heartbeat:Count(),0);equal(f:liveSounds(),0)
  equal(f.player.CharacterAdded:Count(),0);equal(f.player.CharacterRemoving:Count(),0)
  equal(f.h:GetPropertyChangedSignal('SeatPart'):Count(),0);equal(f.h.Died:Count(),0)
  equal(f.character.ChildAdded:Count(),0)
  assert(not f.controller.Play());assert(not f.controller.Select('two'))
  f:sit(f.seat);f:advance(100);equal(#f.remoteCalls,sent)
 end
end)
check('Malformed songs fail before any local sound or network note',function()
 local bad={
  {duration=1,events={}},
  {duration=0,events={{time=0,notes={0}}}},
  {duration=1,events={{time=-1,notes={0}}}},
  {duration=1,events={{time=2,notes={0}}}},
  {duration=1,events={{time=.5,notes={0}},{time=.1,notes={0}}}},
  {duration=1,events={{time=0,notes={37}}}},
  {duration=1,events={{time=0,notes={-13}}}},
  {duration=1,events={{time=0,notes={1.5}}}},
  {duration=1,events={{time=0/0,notes={0}}}},
  {duration=1,events={{time=0,notes={0/0}}}},
 }
 for i,entry in ipairs(bad) do
  entry.id='bad'..i;entry.title='Bad test'
  local f=fixture({seated=true,songs={entry}})
  assert(not f.controller.Play(),'invalid song accepted: '..i)
  equal(f.controller.GetState().state,'error')
  equal(#f.localSounds,0);equal(#f.remoteCalls,0);equal(f.heartbeat:Count(),0)
  f.controller.Destroy()
 end
end)
check('Duplicate notes in a chord produce one onset per pitch',function()
 local f=fixture({seated=true,songs={{id='dupes',title='Duplicates',duration=1,
  events={{time=0,notes={0,0,4,4,7,7}}}}}})
 f.controller.Play();f:advance(.05)
 equal(#f.remoteCalls,3);equal(#f.localSounds,3)
 f.controller.Destroy()
end)
check('Ended sounds are released and dense playback has a bounded voice count',function()
 local dense={id='dense',title='Dense test',duration=4,events={}}
 for i=0,99 do dense.events[#dense.events+1]={time=i*.025,notes={0,4,7}} end
 local f=fixture({seated=true,songs={dense}})
 f.controller.Play();f:advance(.05)
 f.localSounds[1].Ended:Fire()
 assert(f.localSounds[1].destroyed);equal(f:liveSounds(),2)
 f:frames(2.5)
 assert(f:liveSounds()<=48,'piano voice cap exceeded')
 equal(#f.remoteCalls,#f.localSounds)
 f.controller.Stop();equal(f:liveSounds(),0);equal(f.heartbeat:Count(),0)
 f.controller.Destroy()
end)
check('Status updates are throttled independently from render frequency',function()
 local f=fixture({seated=true})
 f.controller.Play();f:frames(1,.005)
 assert(#f.messages<=9,'status callback ran at render frequency')
 assert(#f.messages>=4,'progress callback did not update')
 f.controller.Destroy()
end)
check('Cancellation during yielding host setup cannot install a stale playback clock',function()
 for _,mode in ipairs({'stop','select','stand','destroy'}) do
  local f=fixture({seated=true})
  f.onFindHost=function()
   f.onFindHost=nil
   if mode=='stop' then f.controller.Stop()
   elseif mode=='select' then f.controller.Select('two')
   elseif mode=='stand' then f:sit(nil)
   else f.controller.Destroy() end
  end
  assert(not f.controller.Play(),mode..' should invalidate setup')
  equal(f.heartbeat:Count(),0);equal(#f.localSounds,0)
  equal(f.controller.GetState().state,mode=='destroy' and 'destroyed' or 'idle')
  f:advance(20);equal(#f.remoteCalls,0)
  f.controller.Destroy()
 end
end)
check('New Play during host setup owns the only surviving run',function()
 local f=fixture({seated=true})
 f.onFindHost=function()
  f.onFindHost=nil
  assert(f.controller.Play('two'))
 end
 assert(not f.controller.Play('one'))
 equal(f.controller.GetState().songId,'two');equal(f.heartbeat:Count(),1)
 f:advance(.05);equal(#f.remoteCalls,1);equal(f.remoteCalls[1].pitch,2)
 f.controller.Destroy()
end)
check('Audio loading uses one-shot readiness and starts only after the sample is ready',function()
 local f=fixture({seated=true,preload=true,soundLoaded=false})
 assert(f.controller.Play())
 equal(f.controller.GetState().state,'loading');equal(f.heartbeat:Count(),0)
 local probe=f.created[1]
 equal(probe.Name,'SyndicatePianoPreload');equal(probe.Volume,0)
 f:advance(1)
 equal(f.preloadCalls,1);equal(#f.remoteCalls,0);equal(#f.localSounds,0)
 probe.Loaded:Fire();equal(f.heartbeat:Count(),0,'false readiness event')
 probe.IsLoaded=true;probe.Loaded:Fire()
 equal(f.controller.GetState().state,'playing');equal(f.heartbeat:Count(),1)
 assert(probe.destroyed);equal(probe.Loaded:Count(),0)
 f:advance(.05);equal(#f.remoteCalls,3)
 f:frames(2.1);equal(f.controller.GetState().state,'completed')
 f:advance(10);equal(f.controller.GetState().state,'completed','stale load timeout')
 f.controller.Destroy()
end)
check('Stop, stand, death, removed seat and Destroy cancel pending sample loading',function()
 for _,mode in ipairs({'stop','stand','death','removed','destroy'}) do
  local f=fixture({seated=true,preload=true,soundLoaded=false})
  f.controller.Play()
  local probe=f.created[1]
  if mode=='stop' then f.controller.Stop()
  elseif mode=='stand' then f:sit(nil)
  elseif mode=='death' then f.h.Health=0;f.h.Died:Fire()
  elseif mode=='removed' then f.seat.Parent=nil
  else f.controller.Destroy() end
  assert(probe.destroyed);equal(probe.Loaded:Count(),0)
  probe.IsLoaded=true;probe.Loaded:Fire();f:advance(20)
  equal(#f.remoteCalls,0);equal(#f.localSounds,0);equal(f.heartbeat:Count(),0)
  equal(f.controller.GetState().state,mode=='destroy' and 'destroyed' or 'idle')
  f.controller.Destroy()
 end
end)
check('Repeated Play while loading ignores the old readiness and timeout callbacks',function()
 local f=fixture({seated=true,preload=true,soundLoaded=false})
 f.controller.Play('one');local old=f.created[1]
 f.controller.Play('two');local fresh=f.created[2]
 assert(old.destroyed)
 old.IsLoaded=true;old.Loaded:Fire()
 equal(f.controller.GetState().state,'loading');equal(f.heartbeat:Count(),0)
 fresh.IsLoaded=true;fresh.Loaded:Fire();f:advance(.05)
 equal(#f.remoteCalls,1);equal(f.remoteCalls[1].pitch,2)
 equal(f.heartbeat:Count(),1)
 f.controller.Destroy()
end)
check('Failed or timed-out sample loading reports an error with no note traffic',function()
 for _,mode in ipairs({'failure','timeout'}) do
  local f=fixture({seated=true,preload=true,soundLoaded=false})
  f.preloadError=mode=='failure'
  f.controller.Play();f:flush()
  if mode=='timeout' then f:advance(8.1) end
  equal(f.controller.GetState().state,'error')
  equal(f.heartbeat:Count(),0);equal(#f.remoteCalls,0);equal(#f.localSounds,0)
  assert(f.created[1].destroyed)
  f.controller.Destroy()
 end
end)
check('Native key flashes respect visible octave and Performance Mode without changing the music',function()
 local notes={{time=0,notes={-12,-11,0,12,13,36}},{time=.5,notes={-12,-11,0,12,13,36}}}
 local f=fixture({seated=true,flashKeys=true,songs={{id='range',title='Range',duration=1,events=notes}}})
 local gui=node('ScreenGui','PianoKeysGui',f.playerGui)
 local panel=node('Frame','Panel',gui)
 local octave=node('Frame','Octave',panel)
 local range=node('TextLabel','Range',octave);range.Text='C2-C4'
 local keys=node('Frame','Keys',panel)
 local whites={}
 for _,pitch in ipairs({0,12,24}) do
  local key=node('TextButton','White'..pitch,keys)
  key.BackgroundColor3={R=.4,G=.2,B=.8} -- A native tap might still be highlighted.
  whites[#whites+1]=key
 end
 local black=node('TextButton','Black1',keys);black.BackgroundColor3={R=.4,G=.2,B=.8}
 f.allowFlash=false;f.controller.Play();f:advance(.05)
 equal(f.tweens,0);equal(#f.remoteCalls,6)
 f.allowFlash=true;f:advance(.5)
 equal(f.tweens,4,'only the four visible pitches should flash')
 equal(#f.remoteCalls,12);equal(#f.localSounds,12)
 for _,key in ipairs(whites) do
  equal(key.BackgroundColor3.R,242/255);equal(key.BackgroundColor3.G,240/255)
 end
 equal(black.BackgroundColor3.R,24/255);equal(black.BackgroundColor3.B,26/255)
 equal(range.Text,'C2-C4','native octave selection must remain unchanged')
 f.controller.Destroy()
end)
print('PASS piano engine behavior: '..cases..' scenarios')
'''

UI_SETUP = r'''
local f=fixture()
f.controller.Destroy() -- UI creates the sole live engine below.
game.GetService=function(_,name)
 assert(f.services[name],'Missing UI fixture service: '..name)
 return f.services[name]
end
Instance.new=function(class) return f:newInstance(class) end
local UDim={new=function(scale,offset) return {Scale=scale,Offset=offset} end}
local UDim2={new=function(xs,xo,ys,yo) return {X=UDim.new(xs,xo),Y=UDim.new(ys,yo)} end}
function UDim2.fromOffset(x,y) return UDim2.new(0,x,0,y) end
function UDim2.fromScale(x,y) return UDim2.new(x,0,y,0) end
local Color3={fromRGB=function(r,g,b) return {R=r/255,G=g/255,B=b/255} end}
local Enum=setmetatable({}, {__index=function(self,key)
 local values=setmetatable({}, {__index=function(_,value) return value end})
 rawset(self,key,values);return values
end})
local player=f.player
local backendEnv={__SyndicatePianoSong='two'}
local performanceMode=false
local muted={}
local gui=node('ScreenGui','SyndicateHub',f.playerGui)
local misc=node('ScrollingFrame','Misc.',gui)
local rowSpecs={}
local resizeHooks={}
local QuestTravelBlockers={}
local cleanupPiano
local shared={}
gui.Destroying:Connect(function()
 for _,connection in ipairs(shared) do connection:Disconnect() end
end)
local function connect(event,fn)
 local connection=event:Connect(fn);shared[#shared+1]=connection;return connection
end
local function make(class,props,parent)
 local result=node(class,class,parent)
 for key,value in pairs(props or {}) do result[key]=value end
 return result
end
local function frame(parent,props) return make('Frame',props,parent) end
local function label(parent,text,props)
 local result=make('TextLabel',props,parent);result.Text=text;return result
end
local controls={}
local function button(parent,text,props)
 local result=make('TextButton',props,parent);result.Text=text;controls[text]=result;return result
end
local function tint(object,property) object[property]={};return object end
local headings={}
local function section(parent,text) headings[#headings+1]={parent=parent,text=text} end
local rowRecords={}
local function row(parent,title,description,height)
 local result=frame(parent,{Size=UDim2.new(1,0,0,height or 66)})
 rowSpecs[result]={heading=label(result,title,{}),description=label(result,description,{})}
 rowRecords[title]=result
 return result
end
local picker
local function dropdown(parent,name,description,options,callback,initial)
 picker={parent=parent,name=name,options=options,callback=callback,initial=initial}
end
local notices={}
local function notify(message) notices[#notices+1]=message end
local Backend={CancelQuestTravel=function()
 f.travelCancels=(f.travelCancels or 0)+1
 assert(QuestTravelBlockers.piano(),'Piano must claim intent before cancelling travel')
 if f.travelCancelError then error('travel still settling') end
end}
local pianoSongs={song,second}
'''

UI_TESTS = r'''
check('Piano UI restores song choice without auto-starting or blocking NPC quests',function()
 equal(headings[1].parent,misc);equal(headings[1].text,'PIANO')
 equal(picker.parent,misc);equal(picker.name,'Piano song')
 equal(#picker.options,2);equal(picker.initial,second.title)
 equal(f.heartbeat:Count(),0);equal(#f.remoteCalls,0)
 assert(not QuestTravelBlockers.piano())
 assert(controls.PLAY.NextSelectionRight==controls.STOP and controls.STOP.NextSelectionLeft==controls.PLAY)
end)
check('Piano card reflow retains readable text and touch controls at narrow widths',function()
 local card=rowRecords['Piano player'];local spec=rowSpecs[card]
 for _,width in ipairs({280,340,520,850}) do
  card.Size=UDim2.new(1,0,0,66) -- Existing general row reflow runs first.
  spec.description.Size=UDim2.fromOffset(80,80)
  for _,hook in ipairs(resizeHooks) do hook(width) end
  equal(card.Size.Y.Offset,208);equal(spec.description.Size.Y.Offset,40)
  equal(spec.description.Size.X.Scale,1);equal(spec.description.Size.X.Offset,-28)
  equal(controls.PLAY.Size.Y.Offset,34);equal(controls.STOP.Size.Y.Offset,34)
  equal(controls.PLAY.Size.X.Scale,.5);equal(controls.STOP.Size.X.Scale,.5)
  assert(controls.PLAY.Position.Y.Offset+controls.PLAY.Size.Y.Offset<=card.Size.Y.Offset)
 end
end)
check('Play UI queues music and blocks NPC travel until it is stopped',function()
 controls.PLAY.Activated:Fire()
 equal(f.travelCancels,1);equal(controls.PLAY.Text,'QUEUED')
 assert(QuestTravelBlockers.piano());equal(f.heartbeat:Count(),0)
 controls.STOP.Activated:Fire()
 assert(not QuestTravelBlockers.piano());equal(controls.PLAY.Text,'PLAY')
 f:sit(f.seat);f:advance(1);equal(#f.remoteCalls,0)
end)
check('Play UI runs selected song, changing song stops it and remembers new selection',function()
 controls.PLAY.Activated:Fire()
 equal(controls.PLAY.Text,'RESTART');equal(f.heartbeat:Count(),1)
 f:advance(.05);equal(f.remoteCalls[#f.remoteCalls].pitch,2)
 assert(QuestTravelBlockers.piano())
 picker.callback(song.title)
 equal(backendEnv.__SyndicatePianoSong,'one')
 equal(f.heartbeat:Count(),0);assert(not QuestTravelBlockers.piano())
 equal(controls.PLAY.Text,'PLAY');equal(f:liveSounds(),0)
end)
check('Song completion and standing release the NPC travel blocker',function()
 controls.PLAY.Activated:Fire();f:frames(2.1)
 equal(controls.PLAY.Text,'PLAY');assert(not QuestTravelBlockers.piano())
 local spec=rowSpecs[rowRecords['Piano player']]
 assert(spec.description.Text:find('Finished:',1,true))
 controls.PLAY.Activated:Fire();f:advance(.05);f:sit(nil)
 assert(not QuestTravelBlockers.piano());equal(f.heartbeat:Count(),0)
end)
check('An unsettled old NPC trip produces a stopped UI instead of starting music',function()
 f.travelCancelError=true
 controls.PLAY.Activated:Fire()
 equal(f.heartbeat:Count(),0);assert(not QuestTravelBlockers.piano())
 assert(rowSpecs[rowRecords['Piano player']].description.Text:find('NPC visit',1,true))
 f.travelCancelError=false
end)
check('Hub destruction stops music even after the shared connection list disconnects',function()
 f:sit(f.seat);controls.PLAY.Activated:Fire();f:advance(.05)
 local before=#f.remoteCalls
 equal(f.heartbeat:Count(),1)
 gui:Destroy()
 equal(f.heartbeat:Count(),0);equal(f:liveSounds(),0)
 assert(QuestTravelBlockers.piano==nil)
 equal(f.player.CharacterAdded:Count(),0);equal(f.player.CharacterRemoving:Count(),0)
 equal(f.h:GetPropertyChangedSignal('SeatPart'):Count(),0)
 f:advance(10);equal(#f.remoteCalls,before)
 cleanupPiano()
end)
print('PASS piano UI integration: '..cases..' scenarios')
'''

CATALOG_TESTS = r'''
check('All ten catalog entries decode to substantial valid piano arrangements',function()
 equal(#pianoSongs,10,'catalog song count')
 local ids,titles={},{}
 for _,song in ipairs(pianoSongs) do
  assert(type(song.id)=='string' and #song.id>0 and not ids[song.id],'duplicate or missing id')
  assert(type(song.title)=='string' and #song.title>0 and not titles[song.title],'duplicate or missing title')
  ids[song.id]=true;titles[song.title]=true
  assert(type(song.duration)=='number' and song.duration>=30 and song.duration<3600,'invalid selection duration')
  assert(type(song.bpm)=='number' and song.bpm>0 and song.bpm<400,'invalid tempo')
  assert(type(song.events)=='table' and #song.events>=32,'selection contains too few musical onsets')
  local previous=-1
  local chordFound=false
  for _,event in ipairs(song.events) do
   assert(type(event.time)=='number' and event.time>=0 and event.time>previous and event.time<song.duration,
    'unsorted, duplicate, nonfinite or out-of-duration onset: '..song.title)
   previous=event.time
   assert(type(event.notes)=='table' and #event.notes>0 and #event.notes<=6,'invalid or oversized chord')
   local pitches={}
   if #event.notes>1 then chordFound=true end
   for _,pitch in ipairs(event.notes) do
    assert(type(pitch)=='number' and pitch==math.floor(pitch) and pitch>=-12 and pitch<=36,'out-of-range pitch')
    assert(not pitches[pitch],'duplicate pitch at an onset')
    pitches[pitch]=true
   end
  end
  assert(chordFound,'catalog selection has no layered harmony: '..song.title)
 end
end)
check('Complete catalog playback at60fps sends every authored note once with bounded timing error',function()
 local totalNotes,totalEvents,totalSeconds=0,0,0
 for _,song in ipairs(pianoSongs) do
  local f=fixture({seated=true,songs={song}})
  assert(f.controller.Play())
  f:frames(song.duration+.1,1/60)
  local cursor=0
  for _,event in ipairs(song.events) do
   for _,pitch in ipairs(event.notes) do
    cursor+=1
    local sent=f.remoteCalls[cursor]
    assert(sent,'missing note #'..cursor..' in '..song.title)
    equal(sent.pitch,pitch,'authored pitch/order in '..song.title)
    local lateness=sent.time-.05-event.time
    assert(lateness>=-.001001 and lateness<=1/60+.001001,
     'timing drift in '..song.title..': '..lateness)
   end
  end
  equal(#f.remoteCalls,cursor,'unexpected extra remote notes')
  equal(#f.localSounds,cursor,'local/remote note parity')
  equal(f.controller.GetState().state,'completed')
  equal(f.heartbeat:Count(),0);equal(f:liveSounds(),0)
  totalNotes+=cursor;totalEvents+=#song.events;totalSeconds+=song.duration
  f.controller.Destroy()
  print(string.format('PASS catalog playback: %s (%d notes, %.2fs)',song.title,cursor,song.duration))
 end
 print(string.format('PASS catalog totals: %d notes, %d onsets, %.2f seconds',totalNotes,totalEvents,totalSeconds))
end)
print('PASS catalog integrity and complete playback: '..cases..' scenarios')
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "piano-player.luau"
    path.write_text(MOCKS + engine + FIXTURE + TESTS)
    subprocess.run([sys.argv[1], str(path)], check=True)
    begin = "-- SYNDICATE_PIANO_UI_BEGIN"
    end = "-- SYNDICATE_PIANO_UI_END"
    if begin in ui_source and end in ui_source:
        ui = ui_source.split(begin, 1)[1].split(end, 1)[0]
        ui_path = Path(directory) / "piano-ui.luau"
        ui_path.write_text(MOCKS + engine + FIXTURE + UI_SETUP + ui + UI_TESTS)
        subprocess.run([sys.argv[1], str(ui_path)], check=True)
    begin = "-- SYNDICATE_PIANO_SONGS_BEGIN"
    end = "-- SYNDICATE_PIANO_SONGS_END"
    if begin in music_source and end in music_source:
        music = music_source.split(begin, 1)[1].rsplit(end, 1)[0]
        music_path = Path(directory) / "piano-catalog.luau"
        music_path.write_text(MOCKS + engine + FIXTURE + music + CATALOG_TESTS)
        subprocess.run([sys.argv[1], str(music_path)], check=True)
