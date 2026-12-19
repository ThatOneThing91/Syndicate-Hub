"""Regression checks for the native NPC Talk/dialogue interaction shown by the live recording.

Run with luau and luau-compile; append --decoded source.lua for a release candidate.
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
start = source.index('local function createNpcQuestDialogue(deps)')
end = source.index('\nend', source.index(' return {Run=run', start)) + len('\nend')
helper = source[start:end]
harness = r'''
local cases=0
local function check(name,fn) fn();cases+=1;print('PASS '..name) end
local getconnections,fireproximityprompt,firesignal
local function signal()
 local self={connections={}}
 function self:Connect(fn)
  local c={Connected=true,fn=fn}
  function c:Disconnect() self.Connected=false end
  table.insert(self.connections,c);return c
 end
 function self:Fire(...)
  for _,c in ipairs(table.clone(self.connections)) do if c.Connected then c.fn(...) end end
 end
 function self:Count()
  local count=0;for _,c in ipairs(self.connections) do if c.Connected then count+=1 end end;return count
 end
 return self
end
local function node(class,name,parent,props)
 local self=props or {}
 self.ClassName=class;self.Name=name;self.Parent=parent;self.children={};self.DescendantAdded=signal()
 if self.Visible==nil then self.Visible=true end
 if self.Enabled==nil then self.Enabled=true end
 if self.Text==nil then self.Text='' end
 function self:IsA(kind)
  return kind==class or kind=='GuiObject' and (class=='Frame' or class=='TextLabel' or class=='TextButton' or class=='ImageButton')
   or kind=='GuiButton' and (class=='TextButton' or class=='ImageButton')
 end
 function self:IsDescendantOf(ancestor)
  local at=self.Parent;while at do if at==ancestor then return true end;at=at.Parent end;return false
 end
 function self:GetDescendants()
  local result={}
  local function visit(at) for _,child in ipairs(at.children) do table.insert(result,child);visit(child) end end
  visit(self);return result
 end
 if parent then
  table.insert(parent.children,self)
  local at=parent;while at do at.DescendantAdded:Fire(self);at=at.Parent end
 end
 return self
end
''' + helper + r'''
local function fixture()
 local f={time=0,current=true,triggered=0,pressed=0,onWait=nil,onTrigger=nil,onPress=nil}
 f.world=node('Folder','World')
 f.pg=node('PlayerGui','PlayerGui',f.world)
 f.hub=node('ScreenGui','Hub',f.pg)
 f.npc=node('Model','Sam',f.world)
 f.prompt=node('ProximityPrompt','TalkPrompt',f.npc,{ActionText='Talk'})
 f.deps={playerGui=f.pg,hubGui=f.hub,alive=function() return true end,
  now=function() return f.time end,
  wait=function(seconds) f.time+=seconds;if f.onWait then f.onWait() end end,
  trigger=function(prompt) assert(prompt==f.prompt);f.triggered+=1;if f.onTrigger then f.onTrigger() end;return true end,
  press=function(button) f.pressed+=1;f.lastButton=button;if f.onPress then f.onPress(button) end;return true end,
 }
 f.dialog=createNpcQuestDialogue(f.deps)
 function f:Run() return self.dialog.Run(self.npc,function() return self.current end) end
 function f:AddDialog(name,label,parent,buttonClass)
  local root=node('Frame',name or 'QuestDialog',parent or self.pg)
  local body=node('TextLabel','Body',root,{Text='The job: Win 10 Boat House Garage auctions'})
  local accept=node(buttonClass or 'TextButton','Choice',root,{Text=label or 'For sure.'})
  node('TextButton','Reject',root,{Text='Maybe later.'})
  return root,accept,body
 end
 return f
end
check('native Talk opens dialogue and For sure accepts the current NPC quest',function()
 local f=fixture()
 f.onTrigger=function() f:AddDialog() end
 f.onPress=function(button) assert(button.Text=='For sure.');f.current=false end
 assert(f:Run()==true and f.triggered==1 and f.pressed==1)
 assert(not f.dialog.Busy() and f.pg.DescendantAdded:Count()==0)
end)
check('hidden preloaded dialogue is eligible when Talk shows it',function()
 local f=fixture();local root=f:AddDialog();root.Visible=false
 f.onTrigger=function() root.Visible=true end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('preexisting visible dialogue blocks automatic Talk',function()
 local f=fixture();f:AddDialog()
 local ok,err=pcall(function() f:Run() end)
 assert(not ok and tostring(err):find('Close the current',1,true))
 assert(f.triggered==0 and f.pressed==0)
end)
check('an explicitly named Accept button supports NPC-specific wording',function()
 local f=fixture()
 f.onTrigger=function() local _,b=f:AddDialog(nil,'Let us do it!');b.Name='AcceptButton' end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('negative displayed wording overrides an Accept name',function()
 local f=fixture()
 f.onTrigger=function() local _,b=f:AddDialog(nil,'Maybe later.');b.Name='Accept' end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('unrelated newly visible Shop confirmation is ignored',function()
 local f=fixture()
 f.onTrigger=function() f:AddDialog('ShopConfirmation','Accept') end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('the hub interface is excluded even if it contains quest dialogue labels',function()
 local f=fixture()
 f.onTrigger=function() f:AddDialog(nil,nil,f.hub) end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('contradictory NPC speaker prevents clicking a new dialogue',function()
 local f=fixture()
 f.onTrigger=function() local root=f:AddDialog();node('TextLabel','NPCName',root,{Text='Other NPC'}) end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('nested recognized dialogue roots cannot submit twice',function()
 local f=fixture()
 f.onTrigger=function()
  local outer=node('Frame','QuestDialog',f.pg);f:AddDialog('QuestDialogFrame',nil,outer)
 end
 f.onWait=function() if f.time>=2 then f.current=false end end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)
check('Accept submits once while waiting for slow confirmation and changing text',function()
 local f=fixture();local body
 f.onTrigger=function() local _,_,text=f:AddDialog();body=text end
 f.onWait=function() body.Text='The job: '..tostring(f.time) end
 local ok,err=pcall(function() f:Run() end)
 assert(not ok and tostring(err):find('server confirmation',1,true))
 assert(f.pressed==1 and f.triggered==1 and f.time>=10 and f.time<10.2)
 assert(f.pg.DescendantAdded:Count()==0 and not f.dialog.Busy())
end)
check('a direct server confirmation completes without inventing a dialogue',function()
 local f=fixture();f.onTrigger=function() f.current=false end
 assert(f:Run() and f.triggered==1 and f.pressed==0)
end)
check('cancel stops dialogue actions and disconnects temporary listeners',function()
 local f=fixture()
 f.onWait=function() f.dialog.Cancel();f:AddDialog() end
 assert(f:Run() and f.pressed==0 and f.pg.DescendantAdded:Count()==0)
end)
check('a failed native Talk action reports failure and releases the worker',function()
 local f=fixture();f.deps.trigger=function() return false end
 assert(not pcall(function() f:Run() end));assert(not f.dialog.Busy() and f.pg.DescendantAdded:Count()==0)
end)
check('missing Talk prompt does not make a guessed remote call',function()
 local f=fixture();f.prompt.Enabled=false
 local ok,err=pcall(function() f:Run() end)
 assert(not ok and tostring(err):find('not loaded',1,true));assert(f.triggered==0)
end)
check('reused Continue choice advances changed pages then accepts once',function()
 local f=fixture();local body
 f.onTrigger=function() local _,_,text=f:AddDialog(nil,'Continue');body=text end
 f.onPress=function(button)
  if f.pressed==1 then body.Text='The job: page two'
  elseif f.pressed==2 then body.Text='The job: complete offer';button.Text='For sure.'
  else f.current=false end
 end
 assert(f:Run() and f.pressed==3)
end)
check('explicit Claim reward choice uses the native button handler',function()
 local f=fixture();f.onTrigger=function() f:AddDialog(nil,'Claim reward') end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('generic Dialog requires quest evidence from the initiated conversation',function()
 local f=fixture()
 f.onTrigger=function() local _,_,body=f:AddDialog('Dialog','Accept');body.Text='Buy this item?' end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('generic Dialog recognizes the video-observed The job text',function()
 local f=fixture();f.onTrigger=function() f:AddDialog('Dialog') end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('enabled ScreenGui wrapper with hidden dialogue content permits the native visit',function()
 local f=fixture();local screen=node('ScreenGui','QuestDialog',f.pg)
 local content=f:AddDialog('Dialog',nil,screen);content.Visible=false
 f.onTrigger=function() content.Visible=true end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.triggered==1 and f.pressed==1)
end)
check('empty enabled generic Dialogue wrapper does not block an automatic visit',function()
 local f=fixture();node('Frame','Dialogue',f.pg)
 f.onTrigger=function() f:AddDialog() end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('composite TextButton accepts its visible child For sure label',function()
 local f=fixture()
 f.onTrigger=function()
  local _,button=f:AddDialog(nil,'');button.Name='Option1'
  node('TextLabel','Label',button,{Text='For sure.'})
 end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('composite ImageButton rejects its visible Maybe later label',function()
 local f=fixture()
 f.onTrigger=function()
  local _,button=f:AddDialog(nil,'',nil,'ImageButton');button.Name='AcceptButton'
  node('TextLabel','Label',button,{Text='Maybe later.'})
 end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('Collect submits once even when its dialogue body changes while waiting',function()
 local f=fixture();local body
 f.onTrigger=function() local _,_,text=f:AddDialog(nil,'Collect');body=text end
 f.onWait=function() body.Text='The job: '..tostring(f.time) end
 assert(not pcall(function() f:Run() end));assert(f.pressed==1)
end)
check('Continue text can reuse an Accept-named button before final acceptance',function()
 local f=fixture();local body
 f.onTrigger=function() local _,button,text=f:AddDialog(nil,'Continue');button.Name='Accept';body=text end
 f.onPress=function(button)
  if f.pressed==1 then body.Text='The job: second page'
  elseif f.pressed==2 then body.Text='The job: final choice';button.Text='For sure.'
  else f.current=false end
 end
 assert(f:Run() and f.pressed==3)
end)
check('nested roots with an outer header share one Continue phase identity',function()
 local f=fixture()
 f.onTrigger=function()
  local outer=node('Frame','QuestDialog',f.pg)
  node('TextLabel','Header',outer,{Text='Sam offer'})
  f:AddDialog('QuestDialogFrame','Continue',outer)
 end
 f.onWait=function() if f.time>=2 then f.current=false end end
 assert(f:Run() and f.pressed==1)
end)
check('composite CollectReward image button submits only once while content changes',function()
 local f=fixture();local body
 f.onTrigger=function()
  local root,button,text=f:AddDialog(nil,'',nil,'ImageButton');body=text
  button.Name='CollectRewardButton'
  node('TextLabel','Label',button,{Text='Collect reward'})
 end
 f.onWait=function() body.Text='The job: '..tostring(f.time) end
 assert(not pcall(function() f:Run() end));assert(f.pressed==1)
end)
check('Continue waits for stable text instead of treating typewriter ticks as pages',function()
 local f=fixture();local body
 f.onTrigger=function() local _,_,text=f:AddDialog(nil,'Continue');body=text end
 f.onWait=function()
  if f.pressed==0 then
   body.Text=f.time<1 and 'The job: typing first '..tostring(f.time) or 'The job: first stable page'
  else
   body.Text=f.time<2 and 'The job: typing next '..tostring(f.time) or 'The job: next stable page'
  end
 end
 f.onPress=function()
  if f.pressed==1 then assert(f.time>=1.25,'Continue clicked during the first text animation')
  elseif f.pressed==2 then
   assert(f.time>=2.25,'Continue clicked during the next text animation');f.current=false
  else error('Duplicate Continue for the same stable page') end
 end
 assert(f:Run() and f.pressed==2 and f.triggered==1)
end)
local function nativeFixture()
 local f=fixture()
 f.deps.trigger=nil;f.deps.press=nil
 getconnections=nil;fireproximityprompt=nil;firesignal=nil
 fireproximityprompt=function(prompt)
  assert(prompt==f.prompt);f.triggered+=1
  local _,button=f:AddDialog()
  button.MouseButton1Click={kind='click'};button.Activated={kind='activated'}
  f.button=button
 end
 return f
end
check('native Talk and Click listener perform exactly one action',function()
 local f=nativeFixture();local activated=0
 getconnections=function(signal)
  if signal.kind=='click' then return {{Enabled=true,Fire=function() f.pressed+=1;f.current=false end}} end
  return {{Enabled=true,Fire=function() activated+=1 end}}
 end
 assert(f:Run() and f.triggered==1 and f.pressed==1 and activated==0)
 assert(not f.dialog.Busy() and f.pg.DescendantAdded:Count()==0)
end)
check('native press selects Activated when Click has no listeners',function()
 local f=nativeFixture();local fallback=0
 getconnections=function(signal)
  if signal.kind=='click' then return {} end
  return {{Enabled=true,Fire=function() f.pressed+=1;f.current=false end}}
 end
 firesignal=function() fallback+=1 end
 assert(f:Run() and f.pressed==1 and fallback==0)
end)
check('native press skips disabled listeners and supports Function callbacks',function()
 local f=nativeFixture();local disabled=0
 getconnections=function(signal)
  if signal.kind=='click' then return {{Enabled=false,Fire=function() disabled+=1 end}} end
  return {{Enabled=true,Function=function() f.pressed+=1;f.current=false end}}
 end
 assert(f:Run() and f.pressed==1 and disabled==0)
end)
check('native firesignal fallback sends a single Click event',function()
 local f=nativeFixture()
 firesignal=function(signal)
  assert(signal.kind=='click');f.pressed+=1;f.current=false
 end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)
check('native prompt exceptions release the worker and temporary watcher',function()
 local f=nativeFixture()
 fireproximityprompt=function() error('native prompt unavailable') end
 local ok,err=pcall(function() f:Run() end)
 assert(not ok and tostring(err):find('Could not activate the NPC Talk prompt',1,true))
 assert(f.pressed==0 and not f.dialog.Busy() and f.pg.DescendantAdded:Count()==0)
end)
check('native button without supported activation reports failure and cleans up',function()
 local f=nativeFixture()
 local ok,err=pcall(function() f:Run() end)
 assert(not ok and tostring(err):find('Could not activate the quest dialogue choice',1,true))
 assert(f.triggered==1 and f.pressed==0 and not f.dialog.Busy() and f.pg.DescendantAdded:Count()==0)
end)
check('native activation exceptions fail without duplicating another event',function()
 local f=nativeFixture();local attempted=0
 firesignal=function(signal)
  assert(signal.kind=='click');attempted+=1;error('native activation unavailable')
 end
 assert(not pcall(function() f:Run() end))
 assert(attempted==1 and f.pressed==0 and not f.dialog.Busy() and f.pg.DescendantAdded:Count()==0)
end)
check('recorded Thanks reward choice submits once through native dialogue',function()
 local f=fixture();local body
 f.onTrigger=function() local _,_,text=f:AddDialog(nil,'Thanks!');body=text end
 f.onPress=function(button) assert(button.Text=='Thanks!') end
 f.onWait=function()
  body.Text='As promised, your reward. '..tostring(f.time)
  if f.time>=2 then f.current=false end
 end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
 assert(f.pg.DescendantAdded:Count()==0 and not f.dialog.Busy())
end)
check('Thanks does not activate an unrelated generic dialogue',function()
 local f=fixture()
 f.onTrigger=function() local _,_,body=f:AddDialog('Dialog','Thanks!');body.Text='Here is your purchase.' end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('handoff waits for the owned Thanks panel to finish closing without clicking again',function()
 local f=fixture();local root
 f.onTrigger=function() root=f:AddDialog(nil,'Thanks!') end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
 local hideAt=f.time+1.2
 f.onWait=function() if f.time>=hideAt then root.Visible=false end end
 assert(f.dialog.WaitClear(f.npc,function() return true end))
 assert(f.time>=hideAt and f.pressed==1 and f.triggered==1)
end)
check('handoff reports a still-open owned dialogue and stops on cancellation',function()
 for _,cancel in ipairs({false,true}) do
  local f=fixture();f.onTrigger=function() f:AddDialog(nil,'Thanks!') end
  f.onPress=function() f.current=false end;assert(f:Run())
  local start=f.time
  f.onWait=cancel and function() f.dialog.Cancel() end or nil
  local ok,reason=f.dialog.WaitClear(f.npc,function() return true end)
  assert(not ok and type(reason)=='string' and f.pressed==1)
  assert(f.time-start<=3.2)
 end
end)
check('a fresh acceptance phase can reuse the prior reward choice button',function()
 local f=fixture();local root,button
 f.onTrigger=function()
  if not root then root,button=f:AddDialog(nil,'Thanks!')
  else root.Visible=true;button.Text='For sure.' end
 end
 f.onPress=function() root.Visible=false;f.current=false end
 assert(f:Run() and f.pressed==1)
 assert(f.dialog.WaitClear(f.npc,function() return true end))
 f.current=true
 assert(f:Run() and f.pressed==2 and f.triggered==2)
end)
print('NPC quest dialogue cases: '..cases)
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'npc_quest_dialog.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], str(path)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.argv[1], str(path)], check=True)
