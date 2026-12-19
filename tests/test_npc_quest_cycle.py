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
    extract_factory('local function createNpcQuestButtonDriver(deps)', '\n return {Press=press'),
    extract_factory('local function createMimePopupCloser(', '\n return {Arm=arm'),
    extract('local function createNpcQuestController(deps)', '\n return self\nend'),
    extract_factory('local function createNpcQuestDirectory(', '\n return {Find=find'),
    extract_factory('local function createNpcQuestDialogue(deps)', '\n return {Run=run'),
    *( [extract_factory('local function createNpcQuestTravelPreparation(deps)', '\n return {Prepare=')] if 'local function createNpcQuestTravelPreparation(deps)' in frontend else [] ),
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
  idle=true,stage=options.initiallyInactive and 'none' or options.startOffer and 'offer' or 'reward',held=nil,releases=0,errors={}}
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
 local Enum={ScreenInsets={None='None'},UserInputType={MouseButton1='MouseButton1'},UserInputState={Begin='Begin',End='End'}}
 local uiNodes={}
 local buttonSerial=0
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
 function methods:GetGuiObjectsAtPosition(x,y)
  local result={}
  for _,button in ipairs(uiNodes) do
   if button:IsA('GuiButton') and button.Parent and button:IsDescendantOf(self) then
    local current=button;local shown=true
    while current and current~=self do
     if current.Visible==false or current.Enabled==false then shown=false;break end
     current=current.Parent
    end
    local p,s=button.AbsolutePosition,button.AbsoluteSize
    if shown and p and s and x>=p.X and x<=p.X+s.X and y>=p.Y and y<=p.Y+s.Y then result[#result+1]=button end
   end
  end
  return result
 end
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
  if class=='TextButton' or class=='ImageButton' then
   self.props.MouseButton1Click=signal();self.props.Activated=signal()
   buttonSerial+=1
   self.props.AbsolutePosition={X=50+((buttonSerial-1)%15)*100,Y=50+math.floor((buttonSerial-1)/15)*40}
   self.props.AbsoluteSize={X=80,Y=30}
  end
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
     assert(not f.mountActive,'quest movement started while still mounted')
     f.moves[#f.moves+1]={at=clock,x=value.Position.x,accepted=f.acceptedAt~=nil,held=f.held~=nil}
    end
    if n.signals[key] then n.signals[key]:Fire() end
   end,
  })
  for k,v in pairs(props or {}) do self[k]=v end
  self.Parent=parent;uiNodes[#uiNodes+1]=self;return self
 end
 f.node=node
 local world=node('Folder','World')
 local workspace=node('Workspace','Workspace',world)
 workspace.CurrentCamera={ViewportSize={X=1920,Y=1080}}
 local parent=node('PlayerGui','PlayerGui',world)
 local gui=node('ScreenGui','SyndicateHub',parent)
 local player={Character=node('Model','Player',workspace)}
 local Players={GetPlayerFromCharacter=function(_,model) if model==player.Character then return player end end}
 local function newRoot(x)
  local character=node('Model','Player',workspace)
  node('Humanoid','Humanoid',character,{Health=100,Sit=false})
  local root=node('Part','HumanoidRootPart',character,{CFrame=cf(x)})
  return character,root
 end
 player.Character,f.root=newRoot(0)
 f.player=player;f.gui=gui;f.pg=parent;f.newRoot=newRoot;f.workspace=workspace
 local humanoid=player.Character:FindFirstChildOfClass('Humanoid')
 if options.mounted then
  f.mountActive=true;f.dismounts=0
  if options.mounted=='seat' then humanoid.SeatPart={};humanoid.Sit=true end
  local mountUi=node('ScreenGui','MountUI',parent)
  local dismount=node('TextButton','Dismount',mountUi,{Text='DISMOUNT'})
  dismount.MouseButton1Click:Connect(function()
   assert(f.held,'dismount must hold the quest movement lease')
   f.dismounts+=1;f.dismountClickAt=clock
   task.delay(options.dismountDelay or .2,function()
    f.mountActive=false;dismount.Visible=false;humanoid.SeatPart=nil;humanoid.Sit=false;f.dismountedAt=clock
   end)
  end)
  f.dismountButton=dismount
 end
 local areas=node('Folder','Areas',workspace)
 local beach=node('Folder','Lucky Beach',areas)
 local npcParent=beach
 if options.location=='nested' then
  npcParent=node('Folder','EventRoom',node('Model','Festival',node('Folder','Map',workspace)))
 elseif options.location=='npcfolder' then
  npcParent=node('Folder','NPCs',node('Model','MovingShip',workspace))
 elseif options.location=='world' then npcParent=workspace end
 local npcName=options.npcName or 'Sam'
 local npc=node('Model',npcName,npcParent)
 f.npc=npc
 node('Humanoid','Humanoid',npc)
 node('Part','HumanoidRootPart',npc,{CFrame=cf(100)})
 local talk=node('ProximityPrompt',options.promptName or 'NPCQuestPrompt',npc,{ActionText='Talk'})
 f.talk=talk;f.npcParent=npcParent
 local mark
 if not options.noMarker then
  mark=node('BillboardGui','QuestMarker',npc,{Enabled=not options.initialReady and not options.hiddenMarker})
  node('TextLabel','Exclamation',mark,{Text='!'})
 end
 local replicated=node('Folder','ReplicatedStorage',world)
 local events=node('Folder','Events',replicated)
 local questEvents=node('Folder','Quest',events)
 local remotes={}
 for _,name in ipairs({'QuestStateSync','ExclamationMarkUpdate','NewQuestAccepted','QuestCompleted'}) do
  remotes[name]=node('RemoteEvent',name,questEvents)
 end
 local pressedButton
 local VirtualInputManager={}
 function VirtualInputManager:SendMouseButtonEvent(x,y,button,down)
  assert(button==0,'quest replies must use primary mouse input')
  f.engineInputs=(f.engineInputs or 0)+1
  if down then
   pressedButton=parent:GetGuiObjectsAtPosition(x,y)[1]
  else
   local target=pressedButton;pressedButton=nil
   if not target or not target.Parent then return end
   f.engineClicks=(f.engineClicks or 0)+1
   local input={UserInputType=Enum.UserInputType.MouseButton1,UserInputState=Enum.UserInputState.End,Position={X=x,Y=y}}
   task.spawn(function() target.MouseButton1Click:Fire() end)
   task.spawn(function() target.Activated:Fire(input,1) end)
  end
 end
 local GuiService={MenuIsOpen=false,GetInsetArea=function() return {Min={X=0,Y=0},Max={X=1920,Y=1080}} end,
  GetGuiInset=function() return {X=0,Y=0},{X=0,Y=0} end}
 local UserInputService={GetFocusedTextBox=function() return nil end,IsMouseButtonPressed=function() return false end}
 local game={GetService=function(_,name)
  if name=='ReplicatedStorage' then return replicated end
  if name=='VirtualInputManager' then return VirtualInputManager end
  if name=='GuiService' then return GuiService end
  if name=='UserInputService' then return UserInputService end
  if name=='Workspace' then return workspace end
  error('unexpected service '..tostring(name))
 end}
 local Backend={
  TryAcquireQuestTravel=function(owner,allowSeated)
   if f.blocked or (humanoid.SeatPart and not allowSeated) then return false end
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
 local function dropdown(_,name,_,values,callback,initial,multi)
  assert(not multi,'NPC target must use a single selection')
  local control={name=name,options=table.clone(values or {}),current=initial}
  if control.current==nil or not table.find(control.options,control.current) then control.current=control.options[1] end
  function control:Get() return self.current end
  function control:Set(value,fire)
   if not table.find(self.options,value) then return false end
   self.current=value
   if fire and callback then callback(value) end
   return true
  end
  function control:SetOptions(values,selected)
   self.options=table.clone(values or {})
   if selected~=nil and table.find(self.options,selected) then self.current=selected
   elseif not table.find(self.options,self.current) then self.current=self.options[1] end
  end
  f.targetControl=control;return control
 end
 local function emit(name,...)
  f.events[#f.events+1]={at=clock,name=name}
  return remotes[name].OnClientEvent:Fire(...)
 end
 f.emit=emit
 local function setMark(value)
  if mark then mark.Enabled=value end
  emit('ExclamationMarkUpdate',npcName,value)
 end
 f.setMark=setMark
 local questDialog,choice,rewardPopup
 local bindAcceptance
 local function hideDialogue(dialog)
  dialog.Visible=false;dialog.Enabled=false
 end
 local function dialogueOpen()
  return questDialog and questDialog.Visible~=false and questDialog.Enabled~=false
 end
 local function makeDialogue(text)
  if questDialog then hideDialogue(questDialog) end
  if options.worldDialogue then
   -- Interactive world-space UI is PlayerGui-owned and points at the NPC.
   questDialog=node('BillboardGui','Dialogue',options.workspaceBillboard and npc or parent,{Adornee=npc:FindFirstChild('HumanoidRootPart')})
  else questDialog=node('Frame',options.genericDialogue and 'Dialogue' or 'QuestDialog',parent) end
  if options.identifyDialogue then node('TextLabel','NPCName',questDialog,{Text=npcName}) end
  local body=options.mimeOffer and 'Welcome to the carnival! I have a job for you.'
   or ('The job: '..(text=='Thanks!' and 'As promised, your reward.' or 'Win auctions for the next quest.'))
  local bodyLabel=node('TextLabel','Body',questDialog,{Text=body})
  if options.typingDuration then
   bodyLabel.MaxVisibleGraphemes=0;f.typingDoneAt=clock+options.typingDuration
   for tick=1,math.ceil(options.typingDuration*10) do
    task.delay(tick*.1,function() bodyLabel.MaxVisibleGraphemes=tick end)
   end
  end
  if options.continueBeforeOffer and text~='Thanks!' then
   local advance=node('TextButton','Continue',questDialog,{Text='Continue'})
   advance.MouseButton1Click:Connect(function() f.dialogContinues=(f.dialogContinues or 0)+1 end)
  end
  choice=node('TextButton','Choice',questDialog,{Text=text})
  node('TextButton','Reject',questDialog,{Text='Maybe later.'})
  if options.mimeOffer then
   for _,text in ipairs({'How do I get Carnival Tokens?','What can I play here?'}) do
    local help=node('TextButton','Help',questDialog,{Text=text})
    help.MouseButton1Click:Connect(function() f.helpClicks=(f.helpClicks or 0)+1 end)
   end
  end
  f.dialog=questDialog;return choice
 end
 local function showInlineOffer()
  choice.Parent=nil
  choice=node('TextButton','Choice',questDialog,{Text="I'll do it."})
  f.stage='offer';bindAcceptance(choice);setMark(true)
 end
 local function showReward()
  rewardPopup=node('Frame',options.rewardDialogOkay and 'QuestDialog' or 'RewardPopup',parent)
  node('TextLabel','Title',rewardPopup,{Text=options.rewardOkay and 'You finished the quest!' or npcName..' gave you your reward'})
  if options.rewardOkay then node('TextLabel','NPCName',rewardPopup,{Text=npcName}) end
  local cont=node('TextButton',options.rewardOkay and 'OK' or 'Continue',rewardPopup,{Text=options.rewardOkay and 'OK' or 'Continue'})
  f.rewardPopup=rewardPopup
  cont.MouseButton1Click:Connect(function()
   if not f.held then f.popupWithoutLease=true end
   f.continues+=1;f.continueClickAt=clock
   local function finishPopup()
    f.continueAt=clock;rewardPopup.Visible=false
    f.stage=options.noNext and 'none' or 'offer'
    if options.inlineNextOffer and not options.noNext then
     showInlineOffer()
    end
    setMark(not options.noNext)
   end
   if options.popupCloseDelay then task.delay(options.popupCloseDelay,finishPopup) else finishPopup() end
  end)
 end
 bindAcceptance=function(accept)
   f.choiceAt=clock
   if options.offerDelay then
    accept.Visible=false;f.choiceAt=nil;task.delay(options.offerDelay,function() accept.Visible=true;f.choiceAt=clock end)
   end
   if options.lateOldFalse then task.delay(.05,function() f.oldFalseAt=clock;setMark(false) end) end
   accept.MouseButton1Click:Connect(function()
    f.accepts+=1;f.acceptClickAt=clock
    if options.acceptCallbackDelay then task.wait(options.acceptCallbackDelay) end
    hideDialogue(questDialog);f.stage='accepted'
    task.delay(options.acceptDelay or .1,function()
     f.acceptedAt=clock
     local name=options.repeatQuest and 'Sam Reward' or 'Pillar of the Bay'
     local sync={[npcName]={QuestIndex=options.repeatQuest and 1 or 2,QuestName=name,
      RequiredTasks={{Key='wins',Target=options.repeatQuest and 1 or 15}},TaskProgress={wins=0}}}
     if options.syncFirst then emit('QuestStateSync',sync);emit('NewQuestAccepted',name);setMark(false)
     else emit('NewQuestAccepted',name);setMark(false);emit('QuestStateSync',sync) end
    end)
    if options.acceptPostConfirmDelay then task.wait(options.acceptPostConfirmDelay) end
   end)
 end
 talk.Triggered:Connect(function()
  f.talkAttempts=(f.talkAttempts or 0)+1
  assert(f.held and f.root.Position.x>90,'native Talk must happen at the NPC with a movement lease')
  assert(not rewardPopup or not rewardPopup.Visible,'next Talk started before reward popup was dismissed')
  assert(not dialogueOpen(),'next Talk started before the prior dialogue closed')
  f.nativeTalks+=1
  if options.disablePromptOnTalk then talk.Enabled=false end
  if options.syncOnTalk then
   local state=type(options.syncOnTalk)=='table' and options.syncOnTalk
    or {QuestIndex=1,QuestName='Sam Reward',RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=1}}
   if options.syncOnTalkDelay then task.delay(options.syncOnTalkDelay,function() emit('QuestStateSync',{[npcName]=state}) end)
   else emit('QuestStateSync',{[npcName]=state}) end
  end
  local function showNativeReply()
  if f.stage=='reward' then
   if options.rewardOkay then
    f.rewardAt=clock;f.stage='popup'
    if not options.completionPredatesHub then emit('QuestCompleted',npcName,1,'Sam Reward') end
    setMark(false)
    task.delay(options.popupDelay or .1,showReward)
    return
   end
   local thanks=makeDialogue('Thanks!')
   thanks.MouseButton1Click:Connect(function()
    f.thanks+=1;f.rewardAt=clock;f.stage='popup'
    local completedDialogue=questDialog
    if options.inlineNextOffer then
     -- Native dialogue reuses this panel for the next offer after reward Continue.
    elseif options.dialogueHideDelay then task.delay(options.dialogueHideDelay,function() hideDialogue(completedDialogue) end)
    else hideDialogue(completedDialogue) end
    if options.markBeforeComplete then setMark(false) end
    if options.progressResetBeforeComplete then
     emit('QuestStateSync',{[npcName]={QuestIndex=1,QuestName='Sam Reward',RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=0}}})
    end
    local function finishReward()
     emit('QuestCompleted',npcName,1,'Sam Reward')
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
     if options.noRewardPopup then showInlineOffer()
     else task.delay(options.popupDelay or .1,showReward) end
    end
    if options.completionDelay then task.delay(options.completionDelay,finishReward) else finishReward() end
   end)
  elseif f.stage=='offer' then
   local accept=makeDialogue(options.mimeOffer and "I'll do it." or 'For sure.')
   bindAcceptance(accept)
  elseif f.stage=='none' then
   setMark(false)
   if options.explicitNoNext then
    local close=makeDialogue('Close')
    questDialog:FindFirstChild('Body').Text='There are no new quests available.'
    close.MouseButton1Click:Connect(function()
     f.closedUnavailable=(f.closedUnavailable or 0)+1;f.unavailableClosedAt=clock
     hideDialogue(questDialog)
    end)
   end
  else
   error('Talk occurred in unfinished quest stage '..f.stage)
  end
  end
  if options.replyDelay then task.delay(options.replyDelay,showNativeReply) else showNativeReply() end
 end)
 local function addExtraNpc()
  local extraParent=node('Folder','NPCs',node('Model','Remote Island',workspace))
  local extra=node('Model','Miner',extraParent)
  f.extraNpc=extra
  node('Humanoid','Humanoid',extra)
  node('Part','HumanoidRootPart',extra,{CFrame=cf(200)})
  local extraPrompt=node('ProximityPrompt','NPCQuestPrompt',extra,{ActionText='Talk'})
  local extraMark=node('BillboardGui','QuestMarker',extra)
  node('TextLabel','Exclamation',extraMark,{Text='!'})
  extraPrompt.Triggered:Connect(function()
   assert(f.held and f.root.Position.x>190,'second quest NPC was not reached')
   f.extraTalks=(f.extraTalks or 0)+1
   local dialog=node('Frame','QuestDialog',parent)
   node('TextLabel','NPCName',dialog,{Text='Miner'})
   node('TextLabel','Body',dialog,{Text='I have a job for you.'})
   local accept=node('TextButton','Choice',dialog,{Text="I'll do it."})
   accept.MouseButton1Click:Connect(function()
    f.extraAccepts=(f.extraAccepts or 0)+1;dialog.Visible=false;extraMark.Enabled=false
    emit('NewQuestAccepted','Dig Deeper')
    emit('ExclamationMarkUpdate','Miner',false)
    emit('QuestStateSync',{Miner={QuestName='Dig Deeper',RequiredTasks={{Key='ore',Target=10}},TaskProgress={ore=0}}})
   end)
  end)
 end
 f.addExtraNpc=addExtraNpc
 if options.extraNpc then addExtraNpc() end
 local fireproximityprompt=function(prompt)
  local ok,result=pcall(function() return prompt.Triggered:Fire() end)
  if not ok then f.errors[#f.errors+1]=tostring(result);error(result,0) end
  return result
 end
-- ACTUAL_HELPERS
-- ACTUAL_WIRING
 f.controller=MimeQuests.All;f.adapter=adapter;f.status=npcStatus
 function f.enable(value) toggleSetters['Auto NPC Quests'](value) end
 function f.select(value)
  assert(f.targetControl,'NPC target dropdown is missing from production wiring')
  return f.targetControl:Set(value,true)
 end
 function f.finishRepeatedQuest()
  assert(options.repeatQuest and f.stage=='accepted','repeat cycle must start after acceptance')
  f.stage='reward';f.acceptedAt=nil
  emit('QuestStateSync',{[npcName]={QuestIndex=1,QuestName='Sam Reward',
   RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=1}}})
 end
 function f.shutdown() gui.Destroying:Fire();gui.Parent=nil end
 if options.initialReady or options.initialReadyState then
  emit('QuestStateSync',{[npcName]={QuestIndex=1,QuestName='Sam Reward',ReadyToClaim=options.initialReadyFlag,
   RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=1}}})
 end
 if options.initialState then emit('QuestStateSync',{[npcName]=options.initialState}) end
 if options.initialRewardPopup then f.stage='popup';f.rewardAt=clock;showReward() end
 f.advance(0)
 if not options.noSelection then f.select(options.selectedNpc or npcName) end
 f.enable(true)
 if options.initialCompletion then
  f.blocked=true;f.stage='popup';setMark(false)
  emit('QuestCompleted',npcName,1,'Sam Reward')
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
check('an unselected NPC completion cannot replace the active NPC reward gate or dismiss its popup',function()
 local f=fixture({otherCompletion=true,popupDelay=1})
 complete(f)
 assert(not f.otherContinues,'unselected NPC reward popup was handled by the selected-NPC toggle')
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
check('a slow reward popup closes without a return and revisit',function()
 local f=fixture({popupCloseDelay=18});f.advance(14)
 assert(#f.moves==1 and f.root.Position.x>90 and f.held and f.controller.busy,'reward popup timeout returned before closure')
 assert(f.accepts==0 and f.continues==1 and f.nativeTalks==1)
 f.advance(20)
 assert(f.thanks==1 and f.continues==1 and f.accepts==1 and f.acceptedAt~=nil)
 assert(f.nativeTalks==2 and f.talkAttempts==2,'timed-out gate sent extra or premature Talk prompts')
 assert(f.acceptClickAt>=f.continueAt and f.moves[#f.moves].at>=f.acceptedAt)
 assert(#f.moves==2 and f.root.Position.x==0 and not f.held and not f.controller.busy)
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
check('an unconfirmed next quest stays at its NPC without inventing acceptance until OFF',function()
 local f=fixture({noNext=true});f.advance(150)
 assert(f.thanks==1 and f.continues==1 and f.accepts==0 and f.acceptedAt==nil)
 assert(f.nativeTalks==2,'unconfirmed next quest repeated Talk')
 assert(#f.moves==1 and f.root.Position.x>90 and f.held and f.controller.busy,'unconfirmed quest returned without cancellation')
 assert(not f.controller.records.sam.acceptedSinceCompletion,'marker false invented next-quest acceptance')
 local calls,moves=f.nativeTalks,#f.moves;f.advance(30)
 assert(f.nativeTalks==calls and #f.moves==moves,'unconfirmed quest replayed native actions')
 f.enable(false);f.advance(1)
 assert(#f.moves==2 and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('map-wide toggle discovers quest NPCs outside Areas and returns after accepting',function()
 for _,location in ipairs({'nested','npcfolder','world'}) do
  local f=fixture({startOffer=true,location=location,npcName='Mime'});f.advance(15)
  assert(f.accepts==1 and f.nativeTalks==1 and #f.moves==2,location..' NPC was not visited')
  assert(f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held,location)
 end
end)
check('recorded Mime acceptance waits through twenty seconds of dialogue without clicking help',function()
 local f=fixture({startOffer=true,mimeOffer=true,genericDialogue=true,offerDelay=20,npcName='Mime',location='nested'})
 f.advance(12)
 assert(f.nativeTalks==1 and f.accepts==0 and f.held and #f.moves==1,'Talk or timeout finished before the offer')
 assert(f.controller.busy and f.root.Position.x>90,'visit did not retain its place through dialogue')
 f.advance(20)
 assert(f.accepts==1 and f.acceptClickAt>=f.choiceAt and not f.helpClicks)
 assert(f.nativeTalks==1 and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('visited NPC world dialogue accepts the observed choice and leaves unrelated UI alone',function()
 local f=fixture({startOffer=true,mimeOffer=true,worldDialogue=true,offerDelay=2,npcName='Mime',location='world'})
 f.advance(12)
 assert(f.accepts==1 and f.nativeTalks==1 and not f.helpClicks,'NPC BillboardGui offer did not accept')
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and not f.held)
end)
check('native dismount finishes before map-wide quest travel and acceptance',function()
 for _,mounted in ipairs({'custom','seat'}) do
  local f=fixture({startOffer=true,mimeOffer=true,mounted=mounted,location='nested'});f.advance(15)
  assert(f.dismounts==1 and f.dismountedAt and f.moves[1].at>=f.dismountedAt,mounted..' mount not cleared before teleport')
  assert(f.accepts==1 and f.nativeTalks==1 and #f.moves==2 and f.root.Position.x==0)
  assert(not f.mountActive and not f.held and not f.controller.busy)
 end
end)
check('busy gameplay keeps the native mount untouched until a quest visit can reserve movement',function()
 local f=fixture({startOffer=true,mimeOffer=true,mounted='custom'});f.blocked=true;f.advance(4)
 assert(f.dismounts==0 and f.mountActive and #f.moves==0 and f.nativeTalks==0)
 f.blocked=false;f.advance(15)
 assert(f.dismounts==1 and f.accepts==1 and #f.moves==2 and not f.held)
end)
check('OFF during late offer typing returns without accepting a later choice',function()
 local f=fixture({startOffer=true,mimeOffer=true,offerDelay=20});f.advance(8);f.enable(false);f.advance(30)
 assert(f.nativeTalks==1 and f.accepts==0 and not f.acceptedAt)
 assert(#f.moves==2 and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('an offer appearing after thirty-five seconds keeps the same uninterrupted visit',function()
 local f=fixture({startOffer=true,mimeOffer=true,offerDelay=45,npcName='Mime',location='nested'});f.advance(40)
 assert(f.nativeTalks==1 and f.accepts==0 and f.root.Position.x>90 and f.held,'dialogue timeout returned before the choice was available')
 assert(#f.moves==1 and f.controller.busy,'slow dialogue lost its physical visit')
 f.advance(12)
 assert(f.accepts==1 and f.nativeTalks==1 and f.talkAttempts==1,'waiting reopened Talk instead of continuing owned offer')
 assert(f.acceptClickAt>=f.choiceAt and f.acceptedAt and f.moves[2].at>=f.acceptedAt)
 assert(#f.moves==2 and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('changing the selected NPC accepts a distant world NPC without overlapping visits',function()
 local f=fixture({startOffer=true,extraNpc=true});f.advance(10)
 assert(f.accepts==1 and not f.extraTalks,'unselected NPC was visited')
 assert(f.select('Miner'));f.advance(10)
 assert(f.accepts==1 and f.extraAccepts==1 and f.nativeTalks==1 and f.extraTalks==1)
 assert(#f.moves==4 and f.root.Position.x==0 and not f.held and not f.controller.busy)
 assert(f.controller.records.sam.acceptedSinceCompletion and f.controller.records.miner.acceptedSinceCompletion)
end)
check('initial Talk marker hiding cannot confirm acceptance before the actual choice',function()
 local f=fixture({startOffer=true,mimeOffer=true,offerDelay=3,lateOldFalse=true})
 f.advance(1)
 assert(f.oldFalseAt and f.accepts==0 and #f.moves==1 and f.held and f.controller.busy,'marker hiding finished initial acceptance early')
 f.advance(10)
 assert(f.accepts==1 and f.acceptClickAt>=f.choiceAt and f.acceptedAt)
 assert(f.nativeTalks==1 and #f.moves==2 and f.moves[2].at>=f.acceptedAt and not f.held)
end)
check('a hidden marker cannot erase a next quest queued while other gameplay is busy',function()
 local f=fixture({initialCompletion=true,popupCloseDelay=.1});f.advance(1)
 assert(f.continues==1 and f.stage=='offer' and f.nativeTalks==0 and f.controller.records.sam.need)
 f.emit('ExclamationMarkUpdate','Sam',false);f.advance(.2)
 assert(f.controller.records.sam.need,'marker false erased queued next acceptance')
 f.blocked=false;f.advance(12)
 assert(f.accepts==1 and f.nativeTalks==1 and f.thanks==0 and f.moves[2].at>=f.acceptedAt)
 assert(#f.moves==2 and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('a ready positive choice accepts while the NPC text is still typing',function()
 local f=fixture({startOffer=true,mimeOffer=true,genericDialogue=true,typingDuration=25,offerDelay=.2})
 f.advance(2)
 assert(f.accepts==1 and f.acceptedAt and not f.helpClicks,'ready acceptance choice was not selected')
 assert(f.acceptClickAt-f.choiceAt<=.2,'ready choice waited for typing or an unnecessary delay')
 assert(f.acceptClickAt<f.typingDoneAt and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(f.nativeTalks==1 and not f.held and not f.controller.busy)
end)
check('a slow server acceptance reply retains the visit without resubmitting',function()
 local f=fixture({startOffer=true,mimeOffer=true,acceptDelay=45})
 f.advance(40)
 assert(f.accepts==1 and not f.acceptedAt and f.nativeTalks==1,'pending acceptance was resubmitted or Talk was reopened')
 assert(#f.moves==1 and f.root.Position.x>90 and f.held and f.controller.busy,'visit returned before server acceptance')
 f.advance(12)
 assert(f.acceptedAt and f.accepts==1 and f.nativeTalks==1 and #f.moves==2)
 assert(f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('a yielding native acceptance handler keeps its lease until the result arrives',function()
 local f=fixture({startOffer=true,mimeOffer=true,acceptCallbackDelay=45})
 f.advance(40)
 assert(f.accepts==1 and not f.acceptedAt and #f.moves==1 and f.held and f.controller.busy,'native handler timeout returned early')
 f.advance(12)
 assert(f.acceptedAt and f.accepts==1 and f.nativeTalks==1 and #f.moves==2)
 assert(f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('OFF during a long pending server acceptance returns once without more actions',function()
 local f=fixture({startOffer=true,mimeOffer=true,acceptDelay=80})
 f.advance(40)
 assert(f.accepts==1 and #f.moves==1 and f.held,'pending server reply did not retain the trip')
 f.enable(false);f.advance(50)
 assert(f.accepts==1 and f.nativeTalks==1 and #f.moves==2 and f.root.Position.x==0)
 assert(not f.held and not f.controller.busy,'OFF did not release the waiting visit')
end)
check('respawn during a long pending choice never returns the replacement character',function()
 local f=fixture({startOffer=true,mimeOffer=true,offerDelay=70});f.advance(40)
 assert(f.nativeTalks==1 and f.accepts==0 and #f.moves==1 and f.held)
 local old=f.root;f.player.Character,f.root=f.newRoot(900);f.advance(1)
 assert(f.root.Position.x==900 and #f.moves==1 and old.Position.x>90 and f.accepts==0)
 assert(not f.held and not f.controller.busy,'respawn did not release the waiting visit')
 -- Cancel new visits before the controller's separate respawn retry; the old
 -- dialogue becoming ready later must never act on the replacement character.
 f.enable(false);f.advance(40)
 assert(f.root.Position.x==900 and #f.moves==1 and f.accepts==0)
end)
check('the next offer in the same native dialogue accepts without reopening Talk',function()
 local f=fixture({inlineNextOffer=true});f.advance(10)
 assert(f.thanks==1 and f.continues==1 and f.accepts==1 and f.acceptedAt,'same-panel next offer did not finish')
 assert(f.nativeTalks==1 and f.talkAttempts==1,'same-panel offer unnecessarily reopened Talk')
 assert(f.acceptClickAt>=f.continueAt and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('ready acceptance takes priority over a lingering Continue while body text is typing',function()
 local f=fixture({startOffer=true,mimeOffer=true,typingDuration=25,continueBeforeOffer=true})
 f.advance(2)
 assert(f.accepts==1 and f.acceptedAt and not f.dialogContinues,'ready choice lost priority to an unnecessary Continue')
 assert(f.acceptClickAt-f.choiceAt<=.2 and f.acceptClickAt<f.typingDoneAt)
 assert(f.nativeTalks==1 and #f.moves==2 and not f.held and not f.controller.busy)
end)
check('a ready next offer does not wait for an optional absent reward popup',function()
 local f=fixture({inlineNextOffer=true,noRewardPopup=true});f.advance(3)
 assert(f.thanks==1 and f.continues==0 and f.accepts==1 and f.acceptedAt,'owned next offer waited for an absent popup')
 assert(f.acceptClickAt-f.rewardAt<1,'ready next offer waited through a fixed popup timeout')
 assert(f.nativeTalks==1 and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('a turn-in progress reset waits for delayed completion and next acceptance before returning',function()
 local f=fixture({initialReady=true,progressResetBeforeComplete=true,completionDelay=2})
 f.advance(1.5)
 assert(f.thanks==1 and f.accepts==0 and f.nativeTalks==1 and #f.moves==1 and f.held,'progress reset returned before reward confirmation')
 f.advance(15)
 assert(f.thanks==1 and f.continues==1 and f.accepts==1 and f.acceptedAt)
 assert(f.nativeTalks==2 and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('confirmed acceptance returns promptly while its native animation handler is still running',function()
 local f=fixture({startOffer=true,mimeOffer=true,acceptPostConfirmDelay=45});f.advance(2)
 assert(f.accepts==1 and f.acceptedAt and #f.moves==2,'confirmed acceptance waited for the remaining native animation')
 assert(f.moves[2].at-f.acceptedAt<=.25 and f.root.Position.x==0 and not f.held and not f.controller.busy)
 f.advance(50)
 assert(f.accepts==1 and f.nativeTalks==1 and #f.moves==2,'late animation completion replayed the quest or movement')
end)
check('a hidden marker at startup is inspected through the explicit quest prompt without a manual interaction',function()
 complete(fixture({hiddenMarker=true}))
end)
check('a quest NPC with no marker first publishes completion progress after automatic Talk',function()
 local f=fixture({noMarker=true,syncOnTalk=true})
 complete(f)
 assert(f.events[1].name=='QuestStateSync','the fixture must first expose quest state through Talk')
end)
check('ordinary Talk NPCs without quest evidence are not visited speculatively',function()
 local f=fixture({noMarker=true,promptName='Talk'})
 f.advance(60)
 assert(f.nativeTalks==0 and f.thanks==0 and #f.moves==0 and not f.held,'ordinary Talk was mistaken for quest availability')
end)
check('completed task counters trigger turn-in despite a stale false ready flag',function()
 complete(fixture({initialReady=true,initialReadyFlag=false,noMarker=true,promptName='Talk'}))
end)
check('a late completed-progress sync starts a cycle while its marker remains hidden',function()
 local f=fixture({noMarker=true,promptName='Talk'})
 f.advance(5)
 assert(f.nativeTalks==0 and #f.moves==0,'fixture must wait for scoped state before starting')
 f.emit('QuestStateSync',{Sam={QuestIndex=1,QuestName='Sam Reward',RequiredTasks={
  {Key='wins',Target=3},{Key='tickets_any',Target=150}},TaskProgress={wins=3,tickets_any=200}}})
 f.advance(0)
 assert(f.select('Sam'),'known quest state should make its interactable NPC selectable')
 complete(f)
end)
check('marker withdrawal cannot erase a complete-progress turn-in queued before travel',function()
 local f=fixture({initialReadyState=true})
 f.setMark(false)
 complete(f)
end)
check('explicitly selecting Sam refreshes stale unfinished progress through one NPC interaction',function()
 local state={QuestIndex=1,QuestName='Sam Reward',RequiredTasks={{Key='wins',Target=3},{Key='tickets_any',Target=150}},
  TaskProgress={wins=3,tickets_any=149}}
 local f=fixture({noMarker=true,initialState=state})
 complete(f)
end)
check('an initial discovery with no quest action releases movement so another NPC can finish',function()
 local f=fixture({hiddenMarker=true,initiallyInactive=true,extraNpc=true})
 f.advance(45)
 assert(f.nativeTalks==1 and f.thanks==0 and f.accepts==0,'inactive discovery repeated or fabricated a quest action')
 assert(not f.extraTalks,'inactive discovery changed to an unselected NPC')
 assert(f.select('Miner'));f.advance(45)
 assert(f.extraTalks==1 and f.extraAccepts==1,'inactive discovery stranded the next NPC')
 assert(#f.moves==4 and f.root.Position.x==0 and not f.held and not f.controller.busy,'inactive discovery stranded travel')
 assert(not f.controller.records.sam.acceptedSinceCompletion,'inactive discovery invented acceptance')
 f.advance(90)
 assert(f.nativeTalks==1 and #f.moves==4,'inactive discovery must remain idle until new evidence')
end)
check('discovery can learn an unfinished quest without claiming that it accepted anything',function()
 local f=fixture({noMarker=true,initiallyInactive=true,syncOnTalk={QuestIndex=1,QuestName='Sam Reward',
  RequiredTasks={{Key='wins',Target=3}},TaskProgress={wins=2}}})
 f.advance(90)
 assert(f.nativeTalks==1 and f.thanks==0 and f.accepts==0 and #f.moves==2)
 assert(not f.controller.records.sam.acceptedSinceCompletion and not f.controller.records.sam.need)
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('the same repeatable quest can complete another full cycle without a new marker or toggle',function()
 local f=fixture({initialReady=true,repeatQuest=true})
 complete(f)
 f.finishRepeatedQuest();f.advance(30)
 assert(f.thanks==2 and f.continues==2 and f.accepts==2 and f.nativeTalks==4,'repeat identity was mistaken for an old completion')
 assert(f.acceptedAt and #f.moves==4 and f.moves[4].at>=f.acceptedAt,'repeat cycle returned before its own acceptance')
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('a late scoped discovery offer resumes on a new marker without a second Talk',function()
 local f=fixture({startOffer=true,hiddenMarker=true,replyDelay=12,identifyDialogue=true})
 f.advance(10)
 assert(f.nativeTalks==1 and f.accepts==0 and #f.moves==2 and not f.held,'silent discovery did not release its first visit')
 f.addExtraNpc();f.advance(.1);assert(f.select('Miner'));f.advance(1.4)
 assert(f.extraAccepts==1 and f.extraTalks==1 and #f.moves==4 and not f.held,'intervening NPC did not complete before late discovery retry')
 f.advance(1.5);assert(f.select('Sam'));f.setMark(true);f.advance(15)
 assert(f.nativeTalks==1 and f.talkAttempts==1 and f.accepts==1 and f.acceptedAt,'late owned UI was treated as foreign or Talk repeated')
 assert(#f.moves==6 and f.moves[6].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('OFF and ON after deferred discovery can resume its late scoped offer without replaying Talk',function()
 local f=fixture({startOffer=true,hiddenMarker=true,replyDelay=12,identifyDialogue=true})
 f.advance(10);f.enable(false);f.advance(3)
 assert(f.accepts==0 and f.nativeTalks==1 and #f.moves==2,'OFF acted on the late discovery offer')
 f.enable(true);f.advance(15)
 assert(f.accepts==1 and f.acceptedAt and f.nativeTalks==1 and f.talkAttempts==1,'re-enabled discovery lost its owned late offer')
 assert(#f.moves==4 and f.moves[4].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('an explicit no-next reply ends its completed cycle and lets the second NPC proceed',function()
 local f=fixture({noNext=true,explicitNoNext=true,extraNpc=true})
 f.advance(15)
 assert(not f.extraTalks,'terminal no-next reply automatically chose a different NPC')
 assert(f.select('Miner'));f.advance(15)
 assert(f.thanks==1 and f.continues==1 and f.accepts==0 and f.nativeTalks==2,'terminal next-quest reply repeated the completed cycle')
 assert(f.closedUnavailable==1 and f.extraTalks==1 and f.extraAccepts==1,'terminal no-next reply blocked another NPC')
 assert(not f.controller.records.sam.acceptedSinceCompletion and not f.controller.records.sam.need,'no-next reply invented acceptance')
 assert(#f.moves==4 and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('a marker visit cannot mistake its first delayed unfinished-state snapshot for acceptance',function()
 local f=fixture({startOffer=true,offerDelay=3,syncOnTalkDelay=.3,
  syncOnTalk={QuestIndex=1,QuestName='Existing Quest',RequiredTasks={{Key='wins',Target=15}},TaskProgress={wins=2}}})
 f.advance(2)
 assert(f.nativeTalks==1 and f.accepts==0 and #f.moves==1 and f.held and f.controller.busy,'initial task snapshot ended the marker visit before its choice')
 f.advance(10)
 assert(f.accepts==1 and f.acceptedAt and f.nativeTalks==1 and #f.moves==2,'visit did not finish after genuine next-quest acceptance')
 assert(f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('Auto NPC Quests waits for an explicit dropdown selection before moving',function()
 local f=fixture({noSelection=true,extraNpc=true,startOffer=true})
 f.advance(30)
 assert(f.targetControl:Get()=='Choose NPC','picker must start with no NPC selected')
 assert(f.nativeTalks==0 and not f.extraTalks and #f.moves==0 and not f.held)
 assert(f.select('Sam'));f.advance(10)
 assert(f.accepts==1 and not f.extraTalks and #f.moves==2 and not f.held)
end)
check('selected Sam alone runs while another available NPC stays listed and untouched',function()
 local f=fixture({extraNpc=true})
 complete(f)
 assert(table.find(f.targetControl.options,'Sam') and table.find(f.targetControl.options,'Miner'),'interactable quest NPCs missing from picker')
 assert(f.targetControl:Get()=='Sam' and not f.extraTalks and not f.extraAccepts,'single target silently rotated to another NPC')
end)
check('changing target cancels a pending reply without replaying it or confusing the new NPC',function()
 local f=fixture({extraNpc=true,startOffer=true,acceptDelay=8})
 f.advance(2)
 assert(f.accepts==1 and not f.acceptedAt and #f.moves==1 and f.held,'old target must have a submitted pending reply')
 assert(f.select('Miner'));f.advance(3)
 assert(f.extraAccepts==1 and f.extraTalks==1 and f.accepts==1 and #f.moves==4,'target switch overlapped, stalled, or replayed an NPC action')
 local moves=#f.moves;f.advance(15)
 assert(f.accepts==1 and f.nativeTalks==1 and #f.moves==moves,'late old confirmation restarted the previous target')
 assert(f.targetControl:Get()=='Miner' and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('removing the selected NPC clears selection without choosing a remaining quest NPC',function()
 local f=fixture({extraNpc=true,startOffer=true})
 f.npc.Parent=nil;f.advance(20)
 assert(not table.find(f.targetControl.options,'Sam') and table.find(f.targetControl.options,'Miner'),'removed NPC remained in the live picker')
 assert(f.targetControl:Get()=='Choose NPC' and f.nativeTalks==0 and not f.extraTalks and #f.moves==0,'removed target caused an automatic fallback')
 f.npc.Parent=f.npcParent;f.advance(5)
 assert(table.find(f.targetControl.options,'Sam') and f.targetControl:Get()=='Choose NPC','streamed target should return as an option without being reselected')
 assert(f.nativeTalks==0 and not f.extraTalks)
 assert(f.select('Sam'));f.advance(10)
 assert(f.accepts==1 and not f.extraTalks and #f.moves==2)
end)
check('an NPC temporarily disabling its own Talk prompt does not cancel the pending selected visit',function()
 local f=fixture({startOffer=true,acceptDelay=3,disablePromptOnTalk=true,extraNpc=true})
 f.advance(2)
 assert(f.accepts==1 and not f.acceptedAt and #f.moves==1 and f.held and f.controller.busy,'native prompt disable canceled its current interaction')
 assert(not table.find(f.targetControl.options,'Sam'),'disabled Talk should be absent from interactable options')
 f.advance(5)
 assert(f.acceptedAt and #f.moves==2 and f.moves[2].at>=f.acceptedAt and not f.extraTalks)
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy)
 f.talk.Enabled=true;f.advance(.2)
 assert(f.targetControl:Get()=='Sam' and table.find(f.targetControl.options,'Sam'),'temporary prompt disable lost the explicit selection')
end)
check('Sam reward OK closes then talks again and accepts the next quest before returning',function()
 local f=fixture({rewardOkay=true,initialReady=true,acceptDelay=1})
 f.advance(20)
 assert(f.thanks==0 and f.continues==1 and f.accepts==1 and f.acceptedAt,
  'Sam completion OK did not advance: OK='..f.continues..' accept='..f.accepts..' talk='..f.nativeTalks..' status='..f.status.Text..' errors='..table.concat(f.errors,' | '))
 assert(f.nativeTalks==2 and f.talkAttempts==2 and f.acceptClickAt>=f.continueAt,'Sam did not finish OK before the next Talk')
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('Sam completion dialogue from before hub launch acknowledges OK and accepts without a new completion packet',function()
 local f=fixture({rewardOkay=true,rewardDialogOkay=true,completionPredatesHub=true,hiddenMarker=true,
  initialState={QuestIndex=1,QuestName='Sam Reward',RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=0}}})
 f.advance(20)
 assert(f.thanks==0 and f.continues==1 and f.accepts==1 and f.acceptedAt,
  'predated completion did not advance: OK='..f.continues..' accept='..f.accepts..' talk='..f.nativeTalks..' status='..f.status.Text)
 for _,event in ipairs(f.events) do assert(event.name~='QuestCompleted','fixture must not supply a new completion packet') end
 assert(f.nativeTalks==2 and f.talkAttempts==2 and f.acceptClickAt>=f.continueAt)
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('reenabling selected Sam Talk wakes completed work queued while the live picker was unavailable',function()
 local f=fixture({noSelection=true,hiddenMarker=true,extraNpc=true,
  initialState={QuestIndex=1,QuestName='Sam Reward',RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=0}}})
 assert(f.select('Sam'))
 f.talk.Enabled=false;f.advance(0)
 f.emit('QuestStateSync',{Sam={QuestIndex=1,QuestName='Sam Reward',RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=1}}})
 f.advance(5)
 assert(f.controller:GetTarget()=='Sam' and not table.find(f.targetControl.options,'Sam'),'temporary unavailable target was not retained correctly')
 assert(f.controller.records.sam.need and f.nativeTalks==0 and not f.extraTalks and #f.moves==0 and not f.held,
  'unavailable selected NPC moved or lost its queued turn-in')
 f.talk.Enabled=true
 complete(f)
 assert(f.targetControl:Get()=='Sam' and not f.extraTalks,'availability recovery switched to another NPC')
end)
check('Sam ordinary reward popup acknowledges OK when its completion event predates the hub',function()
 local f=fixture({rewardOkay=true,completionPredatesHub=true,hiddenMarker=true,
  initialState={QuestIndex=1,QuestName='Sam Reward',RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=0}}})
 f.advance(20)
 assert(f.continues==1 and f.accepts==1 and f.acceptedAt,
  'missed-event ordinary popup stalled: OK='..f.continues..' accept='..f.accepts..' talk='..f.nativeTalks..' status='..f.status.Text)
 for _,event in ipairs(f.events) do assert(event.name~='QuestCompleted','fixture must not supply a new completion packet') end
 assert(f.nativeTalks==2 and f.talkAttempts==2 and f.acceptClickAt>=f.continueAt)
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
check('Sam reward popup already visible before enabling is acknowledged before the first new Talk',function()
 local f=fixture({rewardOkay=true,completionPredatesHub=true,initialRewardPopup=true,hiddenMarker=true,
  initialState={QuestIndex=1,QuestName='Sam Reward',RequiredTasks={{Key='wins',Target=1}},TaskProgress={wins=0}}})
 f.advance(20)
 assert(f.continues==1 and f.accepts==1 and f.acceptedAt,
  'preexisting scoped popup stalled: OK='..f.continues..' accept='..f.accepts..' talk='..f.nativeTalks..' status='..f.status.Text)
 for _,event in ipairs(f.events) do assert(event.name~='QuestCompleted','fixture must not supply a new completion packet') end
 assert(f.nativeTalks==1 and f.talkAttempts==1 and f.acceptClickAt>=f.continueAt,'Talk restarted before acknowledging the preexisting popup')
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and f.root.Position.x==0 and not f.held and not f.controller.busy)
end)
print('PASS full production NPC quest cycle cases: '..cases)
'''.replace('-- ACTUAL_HELPERS', helpers).replace('-- ACTUAL_WIRING', wiring)
with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'npc_quest_cycle.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)

