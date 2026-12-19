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

start = source.index('local function createMimePopupCloser(playerGui, hubGui)')
ending = '\n return {Arm=arm,Cancel=cancel,Destroy=destroy}\nend'
helper = source[start:source.index(ending, start)+len(ending)]

harness = r'''
local tasks={}
local now=0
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
  nextTask.callback()
  limit=limit-1
  assert(limit>0,'event loop did not quiesce')
 end
 now=to
end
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
