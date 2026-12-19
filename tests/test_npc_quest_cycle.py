"""Run the recorded NPC reward/next-quest cycle through actual production wiring.

Only Roblox services, UI instances, scheduling and native game handlers are mocked.
The controller, directory, dialogue, popup, travel and event wiring are extracted
from the shipped source without replacing their dependencies.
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

frontend = source[source.index('-- SYNDICATE HUB / STORAGE HUNTERS UI'):]
def extract(begin, end):
    a = frontend.index(begin)
    return frontend[a:frontend.index(end, a) + len(end)]
def extract_factory(begin, return_prefix):
    a = frontend.index(begin)
    ret = frontend.index(return_prefix, a)
    b = frontend.index('\nend', ret) + len('\nend')
    return frontend[a:b]
helpers = '\n'.join([
    extract('local function questRoot()', '\nend'),
    extract_factory('local function createMimePopupCloser(playerGui, hubGui)', '\n return {Arm=arm'),
    extract('local function createNpcQuestController(deps)', '\n return self\nend'),
    extract('local function createNpcQuestDirectory(', '\n return {Find=find,Seed=seed,Destroy=destroy}\nend'),
    extract_factory('local function createNpcQuestDialogue(deps)', '\n return {Run=run'),
    extract('local function createNpcQuestVisitAdapter(deps)', '\n return {CanTravel=canTravel,Prompt=prompt,Cancel=cancel,Busy=function() return busy end}\nend'),
])
a = frontend.index(" section(misc,'NPC QUESTS')")
b = frontend.index('\nend\n\n\n-- Testing tab:', a)
wiring = frontend[a:b]

harness = r'''
local cases=0
local function check(name,fn) fn();cases+=1;print('PASS '..name) end
local function fixture(options)
 options=options or {}
 local clock,serial=0,0
 local queue={}
 local f={moves={},events={},reports={},nativeTalks=0,thanks=0,continues=0,accepts=0,
  idle=true,stage=options.startOffer and 'offer' or 'reward',held=nil,releases=0,errors={}}
 local task={}
 local function schedule(at,thread)
  serial+=1;queue[#queue+1]={at=at,thread=thread,serial=serial}
 end
 function task.spawn(callback) schedule(clock,coroutine.create(callback)) end
 function task.delay(seconds,callback) schedule(clock+seconds,coroutine.create(callback)) end
 function task.defer(callback) task.delay(0,callback) end
 function task.wait(seconds) return coroutine.yield(seconds or .03) end
 function f.advance(seconds)
  local target=clock+seconds
  local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.serial<b.serial end)
   local item=queue[1]
   if not item or item.at>target then break end
   table.remove(queue,1);clock=item.at
   local ok,delay=coroutine.resume(item.thread)
   assert(ok,delay)
   if coroutine.status(item.thread)~='dead' then schedule(clock+(delay or .03),item.thread) end
   steps+=1;assert(steps<30000,'quest cycle did not yield')
  end
  clock=target
 end
 f.delay=task.delay;f.now=function() return clock end
 local os={clock=function() return clock end}
 local allSignals={}
 local function signal()
  local s={connections={}};allSignals[#allSignals+1]=s
  function s:Connect(callback)
   local c={Enabled=true,Function=callback}
   function c:Disconnect() self.Enabled=false end
   function c:Fire(...) if self.Enabled then return self.Function(...) end end
   self.connections[#self.connections+1]=c;return c
  end
  function s:Fire(...)
   for _,c in ipairs(table.clone(self.connections)) do c:Fire(...) end
  end
  return s
 end
 local getconnections=function(sig)
  local result={}
  for _,c in ipairs(sig.connections) do if c.Enabled then result[#result+1]=c end end
  return result
 end
 local firesignal=function(sig,...) return sig:Fire(...) end
 local vectorMeta={}
 local function vec(x) return setmetatable({x=x,Magnitude=math.abs(x)},vectorMeta) end
 vectorMeta.__add=function(a,b) return vec(a.x+b.x) end
 vectorMeta.__sub=function(a,b) return vec(a.x-b.x) end
 vectorMeta.__mul=function(a,b) return vec(a.x*b) end
 local function cf(x) return {Position=vec(x),LookVector=vec(1)} end
 local Vector3={zero=vec(0)}
 local CFrame={lookAt=function(position) return cf(position.x) end}
 local UDim2={new=function(...) return {...} end}
 local guiClasses={Frame=true,CanvasGroup=true,TextLabel=true,TextButton=true,ImageButton=true,ImageLabel=true}
 local methods={}
 function methods:IsA(kind)
  return kind==self.ClassName or kind=='GuiObject' and guiClasses[self.ClassName]
   or kind=='GuiButton' and (self.ClassName=='TextButton' or self.ClassName=='ImageButton')
   or kind=='BasePart' and self.ClassName=='Part'
 end
 function methods:IsDescendantOf(ancestor)
  local n=self.Parent
  while n do if n==ancestor then return true end;n=n.Parent end
  return false
 end
 function methods:GetChildren() return table.clone(self.children) end
 function methods:GetDescendants()
  local result={}
  local function visit(n) for _,child in ipairs(n.children) do result[#result+1]=child;visit(child) end end
  visit(self);return result
 end
 function methods:FindFirstChild(name,recursive)
  for _,child in ipairs(self.children) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self:GetDescendants()) do if child.Name==name then return child end end end
 end
 function methods:FindFirstChildOfClass(kind)
  for _,child in ipairs(self.children) do if child:IsA(kind) then return child end end
 end
 function methods:FindFirstChildWhichIsA(kind,recursive)
  for _,child in ipairs(recursive and self:GetDescendants() or self.children) do if child:IsA(kind) then return child end end
 end
 function methods:GetPropertyChangedSignal(name)
  if not self.signals[name] then self.signals[name]=signal() end
  return self.signals[name]
 end
 local function node(class,name,parent,props)
  local self={children={},signals={},props={ClassName=class,Name=name,Visible=true,Enabled=true,Active=true,Text=''}}
  for _,name in ipairs({'DescendantAdded','DescendantRemoving','ChildAdded','Destroying'}) do self.props[name]=signal() end
  if class=='TextButton' or class=='ImageButton' then self.props.MouseButton1Click=signal();self.props.Activated=signal() end
  if class=='ProximityPrompt' then self.props.Triggered=signal() end
  if class=='RemoteEvent' then self.props.OnClientEvent=signal() end
  setmetatable(self,{
   __index=function(n,key)
    if key=='Position' and n.props.CFrame then return n.props.CFrame.Position end
    return methods[key] or n.props[key]
   end,
   __newindex=function(n,key,value)
    local old=n.props[key];if old==value then return end
    if key=='Parent' and old then
     local a=old;while a do a.DescendantRemoving:Fire(n);a=a.Parent end
     local i=table.find(old.children,n);if i then table.remove(old.children,i) end
    end
    n.props[key]=value
    if key=='Parent' and value then
     value.children[#value.children+1]=n
     value.ChildAdded:Fire(n)
     local a=value;while a do a.DescendantAdded:Fire(n);a=a.Parent end
    end
    if key=='CFrame' and f.root==n then
     f.moves[#f.moves+1]={at=clock,x=value.Position.x,accepted=f.acceptedAt~=nil,held=f.held~=nil}
    end
    if n.signals[key] then n.signals[key]:Fire() end
   end,
  })
  for k,v in pairs(props or {}) do self[k]=v end
  self.Parent=parent;return self
 end
 f.node=node
 local world=node('Folder','World')
 local workspace=node('Workspace','Workspace',world)
 local parent=node('PlayerGui','PlayerGui',world)
 local gui=node('ScreenGui','SyndicateHub',parent)
 local player={Character=node('Model','Player',workspace)}
 local function newRoot(x)
  local character=node('Model','Player',workspace)
  local root=node('Part','HumanoidRootPart',character,{CFrame=cf(x)})
  return character,root
 end
 player.Character,f.root=newRoot(0)
 f.player=player;f.gui=gui;f.pg=parent;f.newRoot=newRoot
 local areas=node('Folder','Areas',workspace)
 local beach=node('Folder','Lucky Beach',areas)
 local npc=node('Model','Sam',beach)
 node('Humanoid','Humanoid',npc)
 node('Part','HumanoidRootPart',npc,{CFrame=cf(100)})
 local talk=node('ProximityPrompt','NPCQuestPrompt',npc,{ActionText='Talk'})
 local mark=node('BillboardGui','QuestMarker',npc)
 local markLabel=node('TextLabel','Exclamation',mark,{Text='!'})
 local replicated=node('Folder','ReplicatedStorage',world)
 local events=node('Folder','Events',replicated)
 local questEvents=node('Folder','Quest',events)
 local remotes={}
 for _,name in ipairs({'QuestStateSync','ExclamationMarkUpdate','NewQuestAccepted','QuestCompleted'}) do
  remotes[name]=node('RemoteEvent',name,questEvents)
 end
 local game={GetService=function(_,name) assert(name=='ReplicatedStorage');return replicated end}
 local Backend={
  TryAcquireQuestTravel=function(owner)
   if f.blocked then return false end
   assert(not f.held or f.held==owner,'overlapping quest owner');f.held=owner;return true
  end,
  ReleaseQuestTravel=function(owner)
   if f.held==owner then f.held=nil;f.releases+=1;f.releasedAt=clock end
  end,
 }
 f.backend=Backend
 local MimeQuests={Busy=function() return false end}
 for _,name in ipairs({'OnStateSync','OnMark','OnAccepted','OnCompleted','Destroy'}) do MimeQuests[name]=function() end end
 local closer={Destroy=function() end}
 local QuestTravelBlockers={test=function() return not f.idle end}
 local misc=node('Frame','Misc',gui)
 local rowSpecs={}
 local function section() end
 local function row(parent,name,description)
  local r=node('Frame',name,parent)
  local label=node('TextLabel','Description',r,{Text=description})
  rowSpecs[r]={description=label};return r
 end
 local function connect(sig,fn) return sig:Connect(fn) end
 local toggleSetters={}
 local function toggle(_,name,_,_,callback) toggleSetters[name]=callback end
 local function emit(name,...)
  f.events[#f.events+1]={at=clock,name=name}
  return remotes[name].OnClientEvent:Fire(...)
 end
 f.emit=emit
 local function setMark(value)
  mark.Enabled=value;emit('ExclamationMarkUpdate','Sam',value)
 end
 local questDialog,choice,rewardPopup
 local function makeDialogue(text)
  if questDialog then questDialog.Visible=false end
  questDialog=node('Frame','QuestDialog',parent)
  node('TextLabel','Body',questDialog,{Text='The job: '..(text=='Thanks!' and 'As promised, your reward.' or 'Win auctions for the next quest.')})
  choice=node('TextButton','Choice',questDialog,{Text=text})
  node('TextButton','Reject',questDialog,{Text='Maybe later.'})
  f.dialog=questDialog;return choice
 end
 local function showReward()
  rewardPopup=node('Frame','RewardPopup',parent)
  node('TextLabel','Title',rewardPopup,{Text='Sam gave you your reward'})
  local cont=node('TextButton','Continue',rewardPopup,{Text='Continue'})
  f.rewardPopup=rewardPopup
  cont.MouseButton1Click:Connect(function()
   if not f.held then f.popupWithoutLease=true end
   f.continues+=1;f.continueClickAt=clock
   local function finishPopup()
    f.continueAt=clock;rewardPopup.Visible=false
    f.stage=options.noNext and 'none' or 'offer'
    setMark(not options.noNext)
   end
   if options.popupCloseDelay then task.delay(options.popupCloseDelay,finishPopup) else finishPopup() end
  end)
 end
 talk.Triggered:Connect(function()
  f.talkAttempts=(f.talkAttempts or 0)+1
  assert(f.held and f.root.Position.x>90,'native Talk must happen at the NPC with a movement lease')
  assert(not rewardPopup or not rewardPopup.Visible,'next Talk started before reward popup was dismissed')
  assert(not questDialog or not questDialog.Visible,'next Talk started before the prior dialogue closed')
  f.nativeTalks+=1
  if f.stage=='reward' then
   local thanks=makeDialogue('Thanks!')
   thanks.MouseButton1Click:Connect(function()
    f.thanks+=1;f.rewardAt=clock;f.stage='popup'
    local completedDialogue=questDialog
    if options.dialogueHideDelay then task.delay(options.dialogueHideDelay,function() completedDialogue.Visible=false end)
    else completedDialogue.Visible=false end
    if options.markBeforeComplete then setMark(false) end
    local function finishReward()
     emit('QuestCompleted','Sam',1,'Sam Reward')
     if not options.markBeforeComplete then setMark(false) end
     if options.otherCompletion then
      task.delay(.05,function()
       emit('QuestCompleted','Bob',1,'Bob Reward')
       local popup=node('Frame','RewardPopup',parent)
       node('TextLabel','Title',popup,{Text='Bob gave you your reward'})
       local cont=node('TextButton','Continue',popup,{Text='Continue'})
       cont.MouseButton1Click:Connect(function()
        f.otherContinues=(f.otherContinues or 0)+1;popup.Visible=false
       end)
      end)
     end
     task.delay(options.popupDelay or .1,showReward)
    end
    if options.completionDelay then task.delay(options.completionDelay,finishReward) else finishReward() end
   end)
  elseif f.stage=='offer' then
   local accept=makeDialogue('For sure.')
   if options.lateOldFalse then task.delay(.05,function() f.oldFalseAt=clock;setMark(false) end) end
   accept.MouseButton1Click:Connect(function()
    f.accepts+=1;f.acceptClickAt=clock;questDialog.Visible=false;f.stage='accepted'
    task.delay(options.acceptDelay or .1,function()
     f.acceptedAt=clock
     local sync={Sam={QuestIndex=2,QuestName='Pillar of the Bay',RequiredTasks={{Key='wins',Target=15}},TaskProgress={wins=0}}}
     if options.syncFirst then emit('QuestStateSync',sync);emit('NewQuestAccepted','Pillar of the Bay');setMark(false)
     else emit('NewQuestAccepted','Pillar of the Bay');setMark(false);emit('QuestStateSync',sync) end
    end)
   end)
  elseif f.stage=='none' then
   setMark(false)
  else
   error('Talk occurred in unfinished quest stage '..f.stage)
  end
 end)
 local fireproximityprompt=function(prompt) assert(prompt==talk);return prompt.Triggered:Fire() end
-- ACTUAL_HELPERS
-- ACTUAL_WIRING
 f.controller=MimeQuests.All;f.adapter=adapter;f.status=npcStatus
 function f.enable(value) toggleSetters['Auto NPC Quests'](value) end
 function f.shutdown() gui.Destroying:Fire();gui.Parent=nil end
 f.enable(true)
 if options.initialCompletion then
  f.blocked=true;f.stage='popup';setMark(false)
  emit('QuestCompleted','Sam',1,'Sam Reward')
  showReward()
 end
 return f
end
local function complete(f)
 f.advance(30)
 assert(f.thanks==1 and f.continues==1 and f.accepts==1,'cycle did not collect and accept automatically: Thanks='..f.thanks..' Continue='..f.continues..' Accept='..f.accepts..' status='..f.status.Text)
 assert(f.nativeTalks==2 and f.talkAttempts==2,'cycle made extra or premature Talk attempts')
 assert(f.acceptedAt and #f.moves==2,'cycle must use one outward teleport and one final return; moves='..#f.moves)
 assert(f.moves[1].x>90 and f.moves[2].x==0 and f.moves[2].at>=f.acceptedAt,'returned before next quest acceptance')
 assert(not f.popupWithoutLease,'reward popup was handled after prematurely releasing the visit lease')
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy,'cycle did not restore and release')
end
check('recorded reward and next quest finish in one uninterrupted production-wired visit',function()
 complete(fixture())
end)
check('late popup replication and slow acceptance retain the visit until the full cycle finishes',function()
 complete(fixture({popupDelay=2,acceptDelay=1.5}))
end)
check('a delayed old marker false cannot end the next phase before acceptance',function()
 local f=fixture({lateOldFalse=true,acceptDelay=1.5})
 complete(f)
 assert(f.oldFalseAt<f.acceptedAt and f.moves[2].at>=f.acceptedAt)
end)
check('another NPC completion cannot replace the active NPC reward gate',function()
 local f=fixture({otherCompletion=true,popupDelay=1})
 complete(f)
 assert(f.otherContinues==1,'other confirmed reward popup was not independently handled')
end)
check('next Talk waits for the old reward dialogue fade to finish',function()
 complete(fixture({dialogueHideDelay=1.5}))
end)
check('marker and state event permutations preserve the full visit',function()
 complete(fixture({markBeforeComplete=true,syncFirst=true}))
end)
check('completion arriving after marker confirmation still continues before returning',function()
 complete(fixture({markBeforeComplete=true,completionDelay=.2}))
end)
check('a completion queued during other activity waits for its popup before the first Talk',function()
 local f=fixture({initialCompletion=true,popupCloseDelay=2})
 f.advance(.3)
 assert(f.continues==1 and f.rewardPopup.Visible and f.nativeTalks==0)
 f.blocked=false;f.advance(.7)
 assert(f.rewardPopup.Visible and (f.talkAttempts or 0)==0,'first Talk ignored the pending reward close')
 f.advance(12)
 assert(f.thanks==0 and f.continues==1 and f.accepts==1 and f.nativeTalks==1)
 assert(f.acceptClickAt>=f.continueAt and f.moves[2].at>=f.acceptedAt)
 assert(#f.moves==2 and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('a reward that closes after its gate timeout recovers on the automatic retry',function()
 local f=fixture({popupCloseDelay=9});f.advance(35)
 assert(f.thanks==1 and f.continues==1 and f.accepts==1 and f.acceptedAt~=nil)
 assert(f.nativeTalks==2 and f.talkAttempts==2,'timed-out gate sent extra or premature Talk prompts')
 assert(f.acceptClickAt>=f.continueAt and f.moves[#f.moves].at>=f.acceptedAt)
 assert(#f.moves<=4 and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('an available quest without a reward needs one Talk and one return',function()
 local f=fixture({startOffer=true});f.advance(15)
 assert(f.thanks==0 and f.continues==0 and f.accepts==1 and f.nativeTalks==1)
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held)
end)
check('OFF during pending reward stops UI actions and returns once',function()
 local f=fixture({popupDelay=2});f.advance(.8);f.enable(false);f.advance(15)
 assert(f.thanks==1 and f.continues==0 and f.accepts==0 and f.nativeTalks==1)
 assert(#f.moves==2 and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('respawn during pending reward never moves the replacement character',function()
 local f=fixture({popupDelay=2});f.advance(.8)
 local old=f.root;f.player.Character,f.root=f.newRoot(900);f.advance(2)
 assert(f.root.Position.x==900 and #f.moves==1 and old.Position.x>90)
 assert(not f.held and not f.controller.busy)
end)
check('busy gameplay defers the entire visit until idle',function()
 local f=fixture();f.blocked=true;f.advance(3)
 assert(f.nativeTalks==0 and #f.moves==0)
 f.blocked=false;complete(f)
end)
check('an unconfirmed next quest returns safely without inventing acceptance or endless retries',function()
 local f=fixture({noNext=true});f.advance(60)
 assert(f.thanks==1 and f.continues==1 and f.accepts==0 and f.acceptedAt==nil)
 assert(f.nativeTalks>=2 and f.nativeTalks<=4,'unconfirmed next quest exceeded its bounded retry budget')
 assert(f.moves[#f.moves].at>=f.continueAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
 assert(not f.controller.records.sam.acceptedSinceCompletion,'marker false invented next-quest acceptance')
 local calls,moves=f.nativeTalks,#f.moves;f.advance(30)
 assert(f.nativeTalks==calls and #f.moves==moves,'exhausted unconfirmed quest continued polling')
end)
print('PASS full production NPC quest cycle cases: '..cases)
'''.replace('-- ACTUAL_HELPERS', helpers).replace('-- ACTUAL_WIRING', wiring)
with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'npc_quest_cycle.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)
