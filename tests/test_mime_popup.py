"""Exercise completion-popup matching, native close actions, and cleanup.
Run: python tests/test_mime_popup.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/candidate.lua (or the isolated helper).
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
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i, b in enumerate(raw)).decode()

start = source.index('local function createMimePopupCloser(')
ending = '\n return {Arm=arm,Cancel=cancel,Destroy=destroy,Wait=waitForPopup}\nend'
helper = source[start:source.index(ending, start)+len(ending)]

harness = r'''
local tasks={}
local now=0
local os={clock=function() return now end}
local serial=0
local task={}
function task.delay(delay,callback)
 serial=serial+1
 tasks[#tasks+1]={at=now+delay,callback=callback,id=serial}
end
function task.defer(callback) task.delay(0,callback) end
local function advance(to)
 local limit=10000
 while true do
  table.sort(tasks,function(a,b) return a.at==b.at and a.id<b.id or a.at<b.at end)
  local nextTask=tasks[1]
  if not nextTask or nextTask.at>to then break end
  table.remove(tasks,1)
  now=nextTask.at
  local thread=nextTask.thread or coroutine.create(nextTask.callback)
  local ok,delay=coroutine.resume(thread)
  assert(ok,delay)
  if coroutine.status(thread)~='dead' then
   serial=serial+1
   tasks[#tasks+1]={at=now+(delay or 0),thread=thread,id=serial}
  end
  limit=limit-1
  assert(limit>0,'event loop did not quiesce')
 end
 now=math.max(now,to)
end
function task.wait(seconds) advance(now+seconds) end
local allSignals={}
local function signal()
 local value={connections={}}
 allSignals[#allSignals+1]=value
 function value:Connect(callback)
  local connection={Enabled=true,Function=callback}
  function connection:Disconnect() self.Enabled=false end
  function connection:Fire(...) if self.Enabled then self.Function(...) end end
  self.connections[#self.connections+1]=connection
  return connection
 end
 function value:Fire(...)
  local copy=table.clone(self.connections)
  for _,connection in ipairs(copy) do connection:Fire(...) end
 end
 return value
end
local function activeConnections()
 local count=0
 for _,sig in ipairs(allSignals) do
  for _,connection in ipairs(sig.connections) do if connection.Enabled then count=count+1 end end
 end
 return count
end
local getconnections=function(sig)
 local output={}
 for _,connection in ipairs(sig.connections) do
  if connection.Enabled then output[#output+1]=connection end
 end
 return output
end
local firesignal=function(sig) sig:Fire() end
local guiClasses={Frame=true,CanvasGroup=true,TextLabel=true,TextButton=true,ImageButton=true}
local methods={}
function methods:IsA(class)
 return self.ClassName==class or (class=='GuiObject' and guiClasses[self.ClassName])
  or (class=='GuiButton' and (self.ClassName=='TextButton' or self.ClassName=='ImageButton'))
end
function methods:IsDescendantOf(other)
 local current=self.Parent
 while current do if current==other then return true end;current=current.Parent end
 return false
end
function methods:GetDescendants()
 local result={}
 local function visit(node)
  for _,child in ipairs(node.children) do result[#result+1]=child;visit(child) end
 end
 visit(self)
 return result
end
function methods:GetPropertyChangedSignal(property)
 if not self.changed[property] then self.changed[property]=signal() end
 return self.changed[property]
end
local function node(class,name,parent,properties)
 local value={children={},changed={},props={ClassName=class,Name=name,Visible=true,Enabled=true,Active=true,Text=''}}
 value.props.DescendantAdded=signal()
 value.props.Destroying=signal()
 if class=='TextButton' or class=='ImageButton' then
  value.props.MouseButton1Click=signal();value.props.Activated=signal()
 end
 setmetatable(value,{
  __index=function(self,key) return methods[key] or self.props[key] end,
  __newindex=function(self,key,new)
   local old=self.props[key]
   if old==new then return end
   self.props[key]=new
   if key=='Parent' then
    if old then local i=table.find(old.children,self);if i then table.remove(old.children,i) end end
    if new then
     new.children[#new.children+1]=self
     local current=new
     while current do current.DescendantAdded:Fire(self);current=current.Parent end
    end
   end
   if self.changed[key] then self.changed[key]:Fire() end
  end
 })
 for key,v in pairs(properties or {}) do value[key]=v end
 value.Parent=parent
 return value
end

-- MIME_POPUP_HELPER

-- Existing ownership tests inject their recorded native UI callbacks explicitly.
-- Production has no manual-signal fallback; the separate driver suite tests that.
local productionPopupCloser=createMimePopupCloser
createMimePopupCloser=function(pg,hg,settings)
 local options={};for k,v in pairs(settings or {}) do options[k]=v end
 local waiting=false
 local function shown(button)
  local at=button
  while at and at~=pg do
   if at:IsA('GuiObject') and not at.Visible or at:IsA('ScreenGui') and not at.Enabled then return false end
   at=at.Parent
  end
  return at==pg
 end
 if not options.press then
  options.press=function(button,current)
   if not current() then return false,{state='notSent',pending=false} end
   for _,sig in ipairs({button.MouseButton1Click,button.Activated}) do
    if type(getconnections)=='function' then
     local ok,list=pcall(getconnections,sig)
     if ok then
      local fired=false
      for _,c in ipairs(list) do
       if c.Enabled~=false then
        if type(c.Fire)=='function' then fired=pcall(function() c:Fire() end) or fired
        elseif type(c.Function)=='function' then fired=pcall(c.Function) or fired end
       end
      end
      if fired then return true,{state='sent',pending=false} end
     end
    end
   end
   if type(firesignal)=='function' then
    local fired=pcall(firesignal,button.MouseButton1Click)
    if fired then
     task.delay(.2,function()
      if not waiting and current() and shown(button) then pcall(firesignal,button.Activated) end
     end)
     return true,{state='sent',pending=false}
    end
   end
   return true,{state='uncertain',pending=false}
  end
 end
 local value=productionPopupCloser(pg,hg,options)
 local arm,wait=value.Arm,value.Wait
 value.Arm=function(name,npc,native) waiting=native==true;return arm(name,npc,native) end
 value.Wait=function(...) waiting=true;return wait(...) end
 return value
end

local world=node('Folder','World')
local playerGui=node('PlayerGui','PlayerGui',world)
local hub=node('ScreenGui','SyndicateHub',playerGui)
local closer=createMimePopupCloser(playerGui,hub)
local known=node('ScreenGui','QuestCompletedGui',playerGui)
local panel=node('Frame','QuestCompleteFrame',known)
node('TextLabel','Title',panel,{Text='Quest Completed!'})
local close=node('TextButton','CloseButton',panel,{Text='Close'})
local clicks=0
close.MouseButton1Click:Connect(function() clicks=clicks+1 end) -- keep visible during animation
close.Activated:Connect(function() clicks=clicks+1 end)
closer.Arm('Encore')
advance(.5)
assert(clicks==1,'both close signals or nested completion containers fired')
assert(not known.Enabled or not panel.Visible,'known completion must close')
closer.Cancel()
print('PASS known completion closes with one native action')

known.Enabled=false
local hud=node('ScreenGui','GameHUD',playerGui)
local unrelated=node('Frame','Dialog',hud)
node('TextLabel','Title',unrelated,{Text='Quest Complete'})
node('TextLabel','Details',unrelated,{Text='Other NPC: Encore adventure is not this quest'})
local otherClose=node('TextButton','CloseButton',unrelated,{Text='Close'})
local otherClicks=0
otherClose.MouseButton1Click:Connect(function() otherClicks=otherClicks+1 end)
local misleading=node('Frame','DialogTwo',hud)
node('TextLabel','Title',misleading,{Text='A note saying quest complete should not close this'})
node('TextLabel','Npc',misleading,{Text='Mime'})
node('TextButton','CloseButton',misleading,{Text='Close'}).MouseButton1Click:Connect(function() otherClicks=otherClicks+1 end)
closer.Arm('Encore')
advance(now+.5)
assert(otherClicks==0 and unrelated.Visible and misleading.Visible,'unrelated or substring dialog was touched')
closer.Cancel()
print('PASS unrelated dialogs and arbitrary title/identity substrings are untouched')

local generic=node('Frame','Popup',hud)
node('TextLabel','Title',generic,{Text='Quest completed'})
node('TextLabel','QuestName',generic,{Text='Encore'})
closer.Arm('Encore')
advance(now+.1)
local genericClose=node('TextButton','Continue',generic,{Text='Continue'})
local genericClicks=0
genericClose.Activated:Connect(function() genericClicks=genericClicks+1;generic.Visible=false end)
advance(now+.4)
assert(genericClicks==1 and not generic.Visible,'delayed child/native Activated was missed')
closer.Cancel()
print('PASS delayed button and exact quest identity')

local savedGetConnections=getconnections
getconnections=nil
generic.Visible=true
closer.Arm('Encore')
advance(now+.5)
assert(genericClicks==2 and not generic.Visible,'Activated-only fallback without introspection was missed')
closer.Cancel()
getconnections=savedGetConnections
print('PASS Activated-only fallback without connection introspection')

local foreign=node('ScreenGui','QuestCompletedGui',playerGui)
local foreignPanel=node('Frame','Contents',foreign)
node('TextLabel','NpcName',foreignPanel,{Text='Bob'})
node('TextLabel','QuestName',foreignPanel,{Text='Different Quest'})
local foreignClose=node('TextButton','CloseButton',foreignPanel,{Text='Close'})
local foreignClicks=0
foreignClose.MouseButton1Click:Connect(function() foreignClicks=foreignClicks+1 end)
closer.Arm('Encore')
advance(now+.5)
assert(foreignClicks==0 and foreign.Enabled,'known completion for another quest was closed')
closer.Cancel()
foreign.Enabled=false
print('PASS explicit other NPC/quest identification blocks closing')

local surfer=node('ScreenGui','QuestCompletedGui',playerGui)
local surferPanel=node('Frame','Contents',surfer)
node('TextLabel','NpcName',surferPanel,{Text='Surfer'})
node('TextLabel','QuestName',surferPanel,{Text='Beach Captain'})
local surferClose=node('TextButton','CloseButton',surferPanel,{Text='Close'})
local surferClicks=0
surferClose.MouseButton1Click:Connect(function() surferClicks+=1;surfer.Enabled=false end)
local mimeOther=node('ScreenGui','QuestCompletedGui',playerGui)
local mimePanel=node('Frame','Contents',mimeOther)
node('TextLabel','NpcName',mimePanel,{Text='Mime'})
node('TextLabel','QuestName',mimePanel,{Text='Beach Captain'})
local mimeClose=node('TextButton','CloseButton',mimePanel,{Text='Close'})
local mimeOtherClicks=0
mimeClose.MouseButton1Click:Connect(function() mimeOtherClicks+=1 end)
closer.Arm('Beach Captain','Surfer')
advance(now+.5)
assert(surferClicks==1 and not surfer.Enabled,'scoped Surfer completion did not close')
assert(mimeOtherClicks==0 and mimeOther.Enabled,'same-title Mime completion closed for Surfer')
closer.Cancel();mimeOther.Enabled=false
print('PASS non-Mime completion closes only the explicitly scoped NPC')

local surferGeneric=node('Frame','Popup',hud)
node('TextLabel','Title',surferGeneric,{Text='Surfer Quest Completed'})
node('TextLabel','NpcName',surferGeneric,{Text='Surfer'})
local surferGenericClose=node('TextButton','Continue',surferGeneric,{Text='Continue'})
local surferGenericClicks=0
surferGenericClose.MouseButton1Click:Connect(function() surferGenericClicks+=1;surferGeneric.Visible=false end)
closer.Arm('Beach Captain','Surfer')
advance(now+.5)
assert(surferGenericClicks==1 and not surferGeneric.Visible,'generic scoped NPC completion title was missed')
closer.Cancel()
-- Omitting the NPC must restore the original Mime semantics.
surfer.Enabled=true
closer.Arm('Beach Captain')
advance(now+.5)
assert(surferClicks==1 and surfer.Enabled,'default Mime arming leaked the previous NPC identity')
closer.Cancel();surfer.Enabled=false
print('PASS generic scoped title and default Mime identity restoration')

local reusable=node('ScreenGui','QuestCompleteGui',playerGui,{Enabled=false})
local reusablePanel=node('Frame','Contents',reusable)
local reusableClose=node('TextButton','CloseButton',reusablePanel,{Text='Close'})
local reuseClicks=0
reusableClose.MouseButton1Click:Connect(function() reuseClicks=reuseClicks+1;reusable.Enabled=false end)
closer.Arm('Encore')
advance(now+.1)
reusable.Enabled=true
advance(now+.1)
assert(reuseClicks==1 and not reusable.Enabled,'existing GUI visibility not observed')
closer.Cancel()
closer.Arm('Another Mime Quest')
reusable.Enabled=true
advance(now+.1)
assert(reuseClicks==2 and not reusable.Enabled,'reused GUI did not close for next completion')
closer.Cancel()
print('PASS reusable GUI visibility across completions')

local samReward=node('Frame','RewardPopup',hud)
node('TextLabel','Title',samReward,{Text='Sam gave you your reward'})
local samContinue=node('TextButton','Continue',samReward,{Text='Continue'})
local samClicks=0
samContinue.MouseButton1Click:Connect(function() samClicks+=1;samReward.Visible=false end)
local otherReward=node('Frame','RewardPopup',hud)
node('TextLabel','Title',otherReward,{Text='Bob gave you your reward'})
node('TextLabel','QuestName',otherReward,{Text="Sam's Reward"})
local otherContinue=node('TextButton','Continue',otherReward,{Text='Continue'})
local otherRewardClicks=0
otherContinue.MouseButton1Click:Connect(function() otherRewardClicks+=1 end)
advance(now+.5)
assert(samClicks==0 and otherRewardClicks==0,'reward popup must require confirmed arming')
closer.Arm("Sam's Reward",'Sam')
advance(now+.5)
assert(samClicks==1 and not samReward.Visible,'recorded NPC reward header did not identify Continue')
assert(otherRewardClicks==0 and otherReward.Visible,'wrong NPC reward was closed by matching quest title')
closer.Cancel();otherReward.Visible=false
print('PASS recorded reward header closes only the confirmed NPC reward popup')

local wrongKnown=node('Frame','QuestCompleteFrame',hud)
node('TextLabel','Title',wrongKnown,{Text='Bob gave you your reward'})
local wrongKnownContinue=node('TextButton','Continue',wrongKnown,{Text='Continue'})
local wrongKnownClicks=0
wrongKnownContinue.MouseButton1Click:Connect(function() wrongKnownClicks+=1 end)
closer.Arm("Sam's Reward",'Sam')
advance(now+.5)
assert(wrongKnownClicks==0 and wrongKnown.Visible,'known completion name overrode wrong NPC reward evidence')
closer.Cancel();wrongKnown.Visible=false
print('PASS wrong NPC reward header blocks even a known completion container')

samReward.Visible=true
closer.Arm("Sam's Reward",'Sam');closer.Cancel()
advance(now+.5)
assert(samClicks==1 and samReward.Visible,'cancelled reward closer clicked Continue')
samReward.Visible=false
closer.Arm("Sam's Reward",'Sam')
advance(now+9)
samReward.Visible=true
advance(now+.5)
assert(samClicks==1 and samReward.Visible,'expired reward closer clicked a later popup')
samReward.Visible=false
print('PASS reward popup cancellation and bounded timeout preserve later user interactions')


local function rewardFixture()
 local pg=node('PlayerGui','PlayerGui',world)
 local hubGui=node('ScreenGui','Hub',pg)
 local hudGui=node('ScreenGui','GameHUD',pg)
 local value=createMimePopupCloser(pg,hubGui)
 local function popup(npc,title)
  local panel=node('Frame','RewardPopup',hudGui)
  node('TextLabel','Title',panel,{Text=title or (npc..' gave you your reward')})
  return panel
 end
 return value,pg,hubGui,popup
end

do
 local value,pg,hg,popup=rewardFixture()
 local began=now;local clicked=0
 value.Arm('Sam Reward','Sam',true)
 task.delay(1,function()
  local panel=popup('Sam')
  task.delay(.8,function()
   local button=node('TextButton','Continue',panel,{Text='Continue'})
   button.MouseButton1Click:Connect(function()
    clicked+=1
    task.delay(.7,function() panel.Visible=false end)
   end)
  end)
 end)
 assert(value.Wait(function() return true end))
 assert(clicked==1 and now-began>=2.5 and now-began<3,'handoff did not await delayed popup/button/native close')
 value.Destroy()
 print('PASS reward handoff waits for delayed popup and Continue before next Talk')
end

do
 local value,pg,hg,popup=rewardFixture()
 local began=now;local clicked=0;local finished=false
 local panel=popup('Sam')
 local button=node('TextButton','Continue',panel,{Text='Continue'})
 button.MouseButton1Click:Connect(function()
  clicked+=1;panel.Visible=false;coroutine.yield(.8);finished=true
 end)
 value.Arm('Sam Reward','Sam',true)
 assert(value.Wait(function() return true end))
 assert(clicked==1 and finished and now-began>=.8,'handoff raced a yielding native close callback')
 value.Destroy()
 print('PASS reward handoff retains its wait through a yielding native close action')
end

do
 local value,pg,hg,popup=rewardFixture()
 local began=now;local panel=popup('Bob');local clicks=0
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() clicks+=1 end)
 value.Arm('Sam Reward','Sam',true)
 assert(value.Wait(function() return true end))
 assert(now-began>=8 and now-began<8.1 and clicks==0 and panel.Visible,'optional missing reward window touched another NPC')
 assert(pg.DescendantAdded.connections[1].Enabled==false,'watch timeout leaked handoff connection')
 value.Destroy()
 print('PASS no reward popup permits continuation after bounded window without touching another NPC')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() clicks+=1 end)
 value.Arm('Sam Reward','Sam',true)
 local ok,reason=value.Wait(function() return true end)
 assert(not ok and reason:find('still waiting',1,true) and clicks==1 and panel.Visible)
 -- Expired observation remains available instead of being cleared by timeout cleanup.
 local again,againReason=value.Wait(function() return true end)
 assert(not again and againReason==reason)
 value.Destroy()
 print('PASS failed reward close blocks next Talk and retains its timeout result')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0;local finished=false
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function()
  clicks+=1;coroutine.yield(9);panel.Visible=false;finished=true
 end)
 value.Arm('Sam Reward','Sam',true)
 local ok,reason=value.Wait(function() return true end)
 assert(not ok and reason:find('still waiting',1,true) and not finished and panel.Visible)
 advance(now+1.5)
 assert(finished and not panel.Visible)
 assert(value.Wait(function() return true end),'late native close could not recover on the next wait')
 assert(clicks==1,'recovering handoff re-clicked the reward choice')
 value.Destroy()
 print('PASS a late native close recovers on a later handoff without another click')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=node('Frame','QuestCompleteFrame',pg)
 node('TextLabel','Title',panel,{Text='Sam gave you your reward'})
 local button=node('TextButton','Continue',panel,{Text='Continue'})
 local clicks=0;button.MouseButton1Click:Connect(function() clicks+=1 end)
 value.Arm('Sam Reward','Sam',true)
 local ok=value.Wait(function() return true end)
 assert(not ok and panel.Visible and clicks==1,'gated known popup was force-hidden and falsely released')
 value.Destroy()
 print('PASS gated known completion requires native dismissal instead of forced hiding')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=node('Frame','QuestCompleteFrame',pg)
 node('TextLabel','Title',panel,{Text='Sam gave you your reward'})
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() end)
 value.Arm('Sam Reward','Sam')
 advance(now+.5)
 assert(not panel.Visible)
 local ok,reason=value.Wait(function() return true end)
 assert(not ok and reason:find('not confirmed',1,true),'legacy forced hiding was mistaken for a native close')
 value.Destroy()
 print('PASS pre-handoff forced hide never becomes confirmed native dismissal')
end

do
 for _,kind in ipairs({'cancel','respawn','conflict'}) do
  local value,pg,hg,popup=rewardFixture()
  local current=true;local began=now;local clicks=0
  value.Arm('Sam Reward','Sam',true)
  task.delay(.2,function()
   if kind=='cancel' then value.Cancel() else current=false end
  end)
  task.delay(.4,function()
   local panel=popup('Sam')
   node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() clicks+=1 end)
  end)
  local ok,reason=value.Wait(function() return current end)
  assert(not ok and reason:find('cancelled',1,true) and now-began<.3)
  advance(now+.4)
  assert(clicks==0,'cancelled handoff acted on later UI')
  value.Destroy()
 end
 print('PASS cancellation respawn and activity conflicts abort reward handoff without later clicks')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0
 local button=node('TextButton','Continue',panel,{Text='Continue',Active=false})
 button.MouseButton1Click:Connect(function() clicks+=1;panel.Visible=false end)
 value.Arm('Sam Reward','Sam',true)
 task.delay(4.5,function() button.Active=true end)
 assert(value.Wait(function() return true end) and clicks==1,'late enabled Continue was not observed')
 value.Destroy()
 print('PASS late Continue activation remains observed through the reward handoff')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0;local began=now
 value.Arm('Sam Reward','Sam',true)
 task.delay(14,function()
  node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function()
   clicks+=1;panel.Visible=false
  end)
 end)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}))
 assert(clicks==1 and now-began>=14 and now-began<14.5,'late Continue returned before native reward closure')
 assert(not pg.DescendantAdded.connections[#pg.DescendantAdded.connections].Enabled,'completed wait leaked observer')
 value.Destroy()
 print('PASS held reward waits for Continue appearing after the old eight-second limit')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0;local finished=false;local began=now
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function()
  clicks+=1;panel.Visible=false;coroutine.yield(20);finished=true
 end)
 value.Arm('Sam Reward','Sam',true)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}))
 assert(finished and clicks==1 and now-began>=20,'held reward raced long native handler')
 value.Destroy()
 print('PASS held reward waits for a long native close handler without another click')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() clicks+=1 end)
 value.Arm('Sam Reward','Sam',true)
 advance(now+9)
 local began=now
 task.delay(3,function() panel.Visible=false end)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}))
 assert(clicks==1 and now-began>=3,'revived observers replayed an already-dispatched reward')
 value.Destroy()
 print('PASS held reward can resume expired observers while preserving dispatched-click identity')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0;local current=true;local began=now
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() clicks+=1 end)
 local before=activeConnections()
 value.Arm('Sam Reward','Sam',true)
 task.delay(13,function() current=false end)
 local ok,reason=value.Wait(function() return current end,{stayUntilClosed=true})
 assert(not ok and reason:find('cancelled',1,true) and now-began>=13 and now-began<13.1)
 assert(panel.Visible and clicks==1 and activeConnections()==before,'cancelled held reward hid popup or leaked observers')
 value.Destroy()
 print('PASS held reward cancellation cleans observers without forcing dismissal')
end

do
 local value,pg,hg,popup=rewardFixture()
 local began=now
 value.Arm('Sam Reward','Sam',true)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}))
 assert(now-began>=8 and now-began<8.1,'missing popup became an indefinite held visit')
 value.Destroy()
 print('PASS absent reward remains bounded when no next-offer evidence is available')
end

do
 local value,pg,hg,popup=rewardFixture()
 local clicks=0;local began=now
 value.Arm('Sam Reward','Sam',true)
 assert(value.Wait(function() return true end,{stayUntilClosed=true,readyForNext=function() return true end}))
 assert(now-began<.1,'known next offer paid the optional-popup delay')
 task.delay(.3,function()
  local panel=popup('Sam')
  node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() clicks+=1;panel.Visible=false end)
 end)
 advance(now+8.2)
 assert(clicks==1,'early next-offer handoff lost the late native reward observer')
 assert(not pg.DescendantAdded.connections[#pg.DescendantAdded.connections].Enabled,'early next-offer observer leaked after its original window')
 value.Destroy()
 print('PASS explicit next offer skips absent-popup wait while retaining bounded late-popup cleanup')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0;local began=now
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function()
  clicks+=1;task.delay(11,function() panel.Visible=false end)
 end)
 value.Arm('Sam Reward','Sam',true)
 assert(value.Wait(function() return true end,{stayUntilClosed=true,readyForNext=function() return true end}))
 assert(clicks==1 and now-began>=11,'next-offer evidence bypassed an already-rendered reward')
 value.Destroy()
 print('PASS explicit next offer cannot override a visible reward or native close action')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0;local activated=0
 local button=node('TextButton','Continue',panel,{Text='Continue'})
 button.MouseButton1Click:Connect(function() clicks+=1;task.delay(11,function() panel.Visible=false end) end)
 button.Activated:Connect(function() activated+=1 end)
 local oldGetConnections=getconnections;getconnections=nil
 value.Arm('Sam Reward','Sam',true)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}))
 getconnections=oldGetConnections
 assert(clicks==1 and activated==0,'a pending native signal submitted a second event')
 value.Destroy()
 print('PASS held signal-only reward does not submit Activated while Click awaits confirmation')
end

do
 local value,pg,hg,popup=rewardFixture()
 value.Arm('Sam Reward','Sam',true)
 local options={stayUntilClosed=true,readyForNext=function() return true end}
 assert(value.Wait(function() return true end,options))
 assert(value.Wait(function() return true end,options))
 advance(now+9)
 assert(not pg.DescendantAdded.connections[#pg.DescendantAdded.connections].Enabled,'repeated cached readiness retained late-popup observers indefinitely')
 value.Destroy()
 print('PASS repeated next-offer readiness does not extend the bounded observer lifetime')
end

do
 local value,pg,hg,popup=rewardFixture()
 value.Arm('Sam Reward','Sam',true)
 local options={stayUntilClosed=true,readyForNext=function() return true end}
 assert(value.Wait(function() return true end,options))
 local panel=popup('Sam');local clicks=0;local began=now
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function()
  clicks+=1;task.delay(10,function() panel.Visible=false end)
 end)
 assert(value.Wait(function() return true end,options))
 assert(clicks==1 and now-began>=10,'cached early handoff ignored a subsequently rendered reward')
 value.Destroy()
 print('PASS later reward overrides cached next-offer readiness on the next phase')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=popup('Sam');local clicks=0
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() clicks+=1 end)
 value.Arm('Sam Reward','Sam',true)
 assert(not value.Wait(function() return true end))
 assert(clicks==1 and panel.Visible)
 local began=now;task.delay(4,function() panel.Visible=false end)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}))
 assert(clicks==1 and now-began>=4,'upgrading a failed bounded wait replayed the native reward action')
 value.Destroy()
 print('PASS held recovery from a failed bounded wait preserves its native submission')
end

do
 local value,pg,hg,popup=rewardFixture()
 local panel=node('Frame','QuestCompleteFrame',pg)
 node('TextLabel','Title',panel,{Text='Sam gave you your reward'})
 node('TextButton','Continue',panel,{Text='Continue'}).MouseButton1Click:Connect(function() end)
 value.Arm('Sam Reward','Sam')
 advance(now+.5)
 assert(not panel.Visible)
 local began=now
 local ok,reason=value.Wait(function() return true end,{stayUntilClosed=true})
 assert(not ok and reason:find('not confirmed',1,true) and now-began<.1,'held mode treated a forced hide as a pending native close')
 value.Destroy()
 print('PASS held mode rejects an earlier legacy forced hide without waiting indefinitely')
end


do
 for _,kind in ipairs({'text','image','transparent'}) do
  local value,pg,hg,popup=rewardFixture();local clicks=0
  local panel=popup('Sam','You finished the quest!')
  node('TextLabel','NPCName',panel,{Text='Sam'})
  local button=node(kind=='image' and 'ImageButton' or 'TextButton','Choice',panel,
   {Text=kind=='text' and 'OK' or (kind=='transparent' and 'Button' or ''),TextTransparency=kind=='transparent' and 1 or 0})
  if kind~='text' then node('TextLabel','Label',button,{Text='OK'}) end
  button.MouseButton1Click:Connect(function() clicks+=1;panel.Visible=false end)
  value.Arm('Sam Reward','Sam',true)
  assert(value.Wait(function() return true end,{stayUntilClosed=true}))
  assert(clicks==1 and not panel.Visible,'scoped completion sentence/OK was not handled: '..kind)
  value.Destroy()
 end
 print('PASS Sam completed-quest sentences close through scoped native text or composite OK')
end

do
 for _,body in ipairs({'When you finish the quest, come back.','You have not completed the quest.',
  'If you completed the quest, show me the items.'}) do
  local value,pg,hg,popup=rewardFixture();local clicks=0
  local panel=popup('Sam',body);node('TextLabel','NPCName',panel,{Text='Sam'})
  node('TextButton','OK',panel,{Text='OK'}).MouseButton1Click:Connect(function() clicks+=1 end)
  value.Arm('Sam Reward','Sam',true);advance(now+.5)
  assert(clicks==0 and panel.Visible,'future or negative message was mistaken for completion')
  value.Destroy()
 end
 print('PASS future and negative quest sentences do not authorize arbitrary OK clicks')
end

do
 for _,identity in ipairs({'unknown','Other'}) do
  local value,pg,hg,popup=rewardFixture();local clicks=0
  local panel=popup('Sam','You finished the quest!')
  if identity~='unknown' then node('TextLabel','NPCName',panel,{Text=identity}) end
  node('TextButton','OK',panel,{Text='OK'}).MouseButton1Click:Connect(function() clicks+=1 end)
  value.Arm('Sam Reward','Sam',true);advance(now+.5)
  assert(clicks==0 and panel.Visible,'unscoped/foreign OK was clicked')
  value.Destroy()
 end
 print('PASS generic completion OK still requires matching NPC or quest identity')
end

do
 local value,pg,hg,popup=rewardFixture();local clicks=0
 local panel=popup('Sam','You have completed the quest!');node('TextLabel','NPCName',panel,{Text='Sam'})
 local button=node('TextButton','OK',panel,{Text='OK',Interactable=false})
 button.MouseButton1Click:Connect(function() clicks+=1;panel.Visible=false end)
 value.Arm('Sam Reward','Sam',true);advance(now+.2)
 assert(clicks==0)
 task.delay(.6,function() button.Interactable=true end)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}) and clicks==1)
 value.Destroy()
 print('PASS completion OK waits for Interactable and observes it becoming ready')
end

do
 local pg=node('PlayerGui','PlayerGui',world);local hg=node('ScreenGui','Hub',pg)
 local panel=node('Frame','Popup',pg);local duplicateClicks=0
 node('TextLabel','Title',panel,{Text='You finished the quest!'})
 node('TextLabel','NPCName',panel,{Text='Sam'})
 local button=node('TextButton','OK',panel,{Text='OK'})
 button.MouseButton1Click:Connect(function() duplicateClicks+=1 end)
 local value=createMimePopupCloser(pg,hg,{acknowledging=function(candidate) return candidate==button end})
 value.Arm('Sam Reward','Sam',true)
 task.delay(.6,function() panel.Visible=false end)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}))
 assert(duplicateClicks==0,'completion observer duplicated the dialogue native OK action')
 value.Destroy()
 print('PASS completion packet during native dialogue OK observes closure without a duplicate click')
end


do
 local value,pg,hg,popup=rewardFixture();local clicks=0
 local panel=popup('Sam','You finished quest!');node('TextLabel','NPCName',panel,{Text='Sam'})
 node('TextButton','OK',panel,{Text='OK'}).MouseButton1Click:Connect(function() clicks+=1;panel.Visible=false end)
 value.Arm('Sam Reward','Sam',true)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}) and clicks==1)
 value.Destroy()
 print('PASS scoped completion sentence without article still uses the native OK handler')
end

do
 local value,pg,hg,popup=rewardFixture();local clicks=0
 local panel=popup('Sam','You finished questioning Sam.');node('TextLabel','NPCName',panel,{Text='Sam'})
 node('TextButton','OK',panel,{Text='OK'}).MouseButton1Click:Connect(function() clicks+=1 end)
 value.Arm('Sam Reward','Sam',true);advance(now+.5)
 assert(clicks==0 and panel.Visible);value.Destroy()
 print('PASS quest-like words do not authorize a completion popup OK')
end


do
 local pg=node('PlayerGui','PlayerGui',world);local hg=node('ScreenGui','Hub',pg)
 local panel=node('Frame','RewardPopup',pg);local title=node('TextLabel','Title',panel,{Text='You finished the quest!'})
 node('TextLabel','NPCName',panel,{Text='Sam'})
 local button=node('TextButton','OK',panel,{Text='OK'})
 local calls,sends,finished=0,0,{};local ready=false
 local value=productionPopupCloser(pg,hg,{
  beforePress=function(root,candidate)
   assert(root==panel and candidate==button and title.Text=='You finished the quest!')
   return function(sent,receipt) finished[#finished+1]={sent=sent,state=receipt.state} end
  end,
  press=function(candidate,current)
   calls+=1;assert(candidate==button and current())
   if not ready then return false,{state='notSent',pending=false,reason='Waiting for listener.'} end
   sends+=1;panel.Visible=false
   return true,{state='sent',pending=false}
  end,
 })
 value.Arm('Sam Reward','Sam',true)
 task.delay(.7,function() ready=true end)
 assert(value.Wait(function() return true end,{stayUntilClosed=true}))
 assert(calls>=2 and sends==1 and #finished==calls)
 for index,receipt in ipairs(finished) do
  assert(receipt.sent==(index==#finished) and receipt.state==(index==#finished and 'sent' or 'notSent'))
 end
 value.Destroy()
 print('PASS undispatched reward replies retry late readiness and finish their scoped receipts accurately')
end

do
 local pg=node('PlayerGui','PlayerGui',world);local hg=node('ScreenGui','Hub',pg)
 local panel=node('Frame','RewardPopup',pg)
 node('TextLabel','Title',panel,{Text='You finished the quest!'})
 node('TextLabel','NPCName',panel,{Text='Sam'})
 node('TextButton','OK',panel,{Text='OK'})
 local calls,finishes=0,0
 local value=productionPopupCloser(pg,hg,{
  beforePress=function()
   return function(sent,receipt) assert(sent and receipt.state=='uncertain');finishes+=1 end
  end,
  press=function() calls+=1;error('native delivery outcome unavailable') end,
 })
 value.Arm('Sam Reward','Sam',true);advance(now+2)
 assert(calls==1 and finishes==1 and panel.Visible)
 value.Destroy()
 print('PASS uncertain reward delivery retains one submission and a conservative handoff receipt')
end

do
 local pg=node('PlayerGui','PlayerGui',world);local hg=node('ScreenGui','Hub',pg)
 local panel=node('Frame','QuestCompleted',pg)
 node('TextLabel','Title',panel,{Text='I have a job for you.'})
 node('TextLabel','NPCName',panel,{Text='Sam'})
 local button=node('TextButton','OK',panel,{Text="I'll do it"});local clicks=0
 local value=productionPopupCloser(pg,hg,{press=function() clicks+=1;return true,{state='sent'} end})
 value.Arm('Sam Reward','Sam',true);advance(now+.6)
 assert(clicks==0 and panel.Visible,'stale OK name overrode the actual acceptance label')
 button.Text='Thanks';advance(now+.1)
 assert(clicks==1,'scoped Thanks completion reply was not recognized')
 value.Destroy()
 print('PASS a visible acceptance label overrides a stale OK name while scoped Thanks remains supported')
end

do
 local pg=node('PlayerGui','PlayerGui',world);local hg=node('ScreenGui','Hub',pg)
 local panel=node('Frame','QuestCompleted',pg)
 local title=node('TextLabel','Title',panel,{Text='You finished the quest!'})
 node('TextLabel','NPCName',panel,{Text='Sam'})
 local button=node('TextButton','OK',panel,{Text='OK'})
 local clicks,retired=0,false;local began=now
 local value=productionPopupCloser(pg,hg,{
  press=function()
   clicks+=1;title.Text='I have a job for you.';button.Text="I'll do it";retired=true
   return true,{state='sent',pending=false}
  end,
  acknowledged=function(root) return root==panel and retired end,
 })
 value.Arm('Sam Reward','Sam',true)
 task.delay(.1,function()
  retired=false
  button.Parent=nil
  node('TextButton','OK',panel,{Text="I'll do it"})
 end)
 local ok=value.Wait(function() return now-began<2 end,{stayUntilClosed=true})
 assert(ok and clicks==1 and panel.Visible and now-began<1,
  'retired completion root blocked or resubmitted when its transient receipt cleared')
 value.Destroy()
 print('PASS acknowledged popup retirement survives receipt clearing and a reused acceptance root')
end

do
 local pg=node('PlayerGui','PlayerGui',world);local hg=node('ScreenGui','Hub',pg)
 local panel=node('Frame','RewardPopup',pg)
 node('TextLabel','Title',panel,{Text='You finished the quest!'})
 node('TextLabel','NPCName',panel,{Text='Sam'})
 node('TextButton','OK',panel,{Text='OK'})
 local calls=0
 local value=productionPopupCloser(pg,hg,{press=function() calls+=1;return false,{state='notSent'} end})
 value.Arm('Sam Reward','Sam',true);advance(now+.1)
 local before=calls;assert(before>0)
 value.Cancel();advance(now+1)
 assert(calls==before,'a readiness retry survived cancellation')
 value.Destroy()
 print('PASS cancellation invalidates queued undispatched reward retries')
end

local baseline=activeConnections()
closer.Arm('Encore')
advance(now+.1)
assert(activeConnections()>baseline,'test did not attach watchers')
closer.Cancel()
assert(activeConnections()==baseline,'Cancel leaked temporary watchers')
reusable.Enabled=true
advance(now+10)
assert(reuseClicks==2 and reusable.Enabled,'stale delayed work closed after cancellation')
reusable.Enabled=false
closer.Arm('Encore')
advance(now+9)
assert(activeConnections()==baseline,'timeout leaked temporary watchers')
print('PASS cancellation and bounded timeout release all temporary watchers')

closer.Arm('Encore')
advance(now+.1)
hub.Destroying:Fire()
hub.Parent=nil
assert(activeConnections()==baseline-1,'Destroy leaked temporary or cleanup listener')
advance(now+10)
print('PASS destroy cleanup and stale callbacks')
'''

with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'mime_popup.luau'
    path.write_text(harness.replace('-- MIME_POPUP_HELPER', helper))
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)

