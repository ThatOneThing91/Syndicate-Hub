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
 f.deps={playerGui=f.pg,hubGui=f.hub,alive=function() return true end,dialogueTimeout=10,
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
check('recorded Mime offer accepts I will do it and ignores its decline and help choices',function()
 local f=fixture();f.npc.Name='Mime'
 f.onTrigger=function()
  local root=node('Frame','Dialog',f.pg)
  node('TextLabel','Line',root,{Text='Welcome to the carnival! I have a job for you.'})
  node('TextButton','AcceptButton',root,{Text='How do I get Carnival Tokens?'})
  node('TextButton','AcceptButton',root,{Text='What can I play here?'})
  node('TextButton','AcceptButton',root,{Text='Maybe later.'})
  node('TextButton','Option1',root,{Text="I'll do it."})
 end
 f.onPress=function(button) assert(button.Text=="I'll do it.");f.current=false end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)
check('natural introduction can finish before a late acceptance option appears',function()
 local f=fixture();f.deps.dialogueTimeout=nil;local root,body,added
 f.onTrigger=function()
  root=node('Frame','Dialog',f.pg)
  body=node('TextLabel','Body',root,{Text='Welcome! I have a job for you.'})
 end
 f.onWait=function()
  if f.time<14 then body.Text='I have a job for you. Typing '..tostring(f.time)
  elseif not added then added=true;node('TextButton','Option1',root,{Text="I'll do it."}) end
 end
 f.onPress=function() assert(f.time>=14 and f.time<15);f.current=false end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)
check('partial acceptance text is not submitted before the full choice appears',function()
 local f=fixture();local choice
 f.onTrigger=function() local _,button=f:AddDialog('Dialog',"I'll do");choice=button end
 f.onWait=function() if f.time>=1 then choice.Text="I'll do it." end end
 f.onPress=function() assert(f.time>=1);f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('NPC-owned billboard dialogue accepts the recorded Mime choice',function()
 local f=fixture();f.npc.Name='Mime'
 f.onTrigger=function()
  local root=node('BillboardGui','Conversation',f.npc)
  node('TextLabel','Offer',root,{Text='Welcome to the carnival! I have a job for you.'})
  node('TextButton','Option1',root,{Text="I'll do it."})
 end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1 and f.npc.DescendantAdded:Count()==0)
end)
check('PlayerGui billboard requires the visited NPC as its Adornee',function()
 local f=fixture()
 f.onTrigger=function()
  local anchor=node('Part','Head',f.npc)
  local root=node('BillboardGui','Conversation',f.pg,{Adornee=anchor})
  node('TextLabel','Offer',root,{Text='I have a job for you.'})
  node('TextButton','Option1',root,{Text="I'll do it."})
 end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('another NPC billboard is ignored even with a nested named QuestDialog',function()
 for _,inPlayerGui in ipairs({false,true}) do
  local f=fixture();local other=node('Model','Other',f.world)
  f.onTrigger=function()
   local root=node('BillboardGui','Conversation',inPlayerGui and f.pg or other,{Adornee=other})
   f:AddDialog('QuestDialog',"I'll do it.",root)
  end
  assert(not pcall(function() f:Run() end));assert(f.pressed==0)
 end
end)
check('disabled billboard stays inert and becomes eligible only when enabled',function()
 for _,show in ipairs({false,true}) do
  local f=fixture();local root=node('BillboardGui','Conversation',f.npc,{Enabled=false})
  f:AddDialog('Dialog',"I'll do it.",root)
  f.onTrigger=function() root.Enabled=show end
  f.onPress=function() f.current=false end
  local ok=pcall(function() f:Run() end)
  assert(ok==show and f.pressed==(show and 1 or 0))
 end
end)
check('billboard retargeting to another NPC cannot submit a later choice',function()
 local f=fixture();local other=node('Model','Other',f.world);local root,added
 f.onTrigger=function()
  root=node('BillboardGui','Conversation',f.pg,{Adornee=f.npc})
  node('TextLabel','Offer',root,{Text='I have a job for you.'})
 end
 f.onWait=function()
  if not added then
   added=true;root.Adornee=other;node('TextButton','Choice',root,{Text="I'll do it."})
  end
 end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('rebuilt final acceptance buttons do not repeat a pending server submission',function()
 local f=fixture();local root,replaced
 f.onTrigger=function() root=f:AddDialog('Dialog',"I'll do it.") end
 f.onWait=function()
  if f.time>=1 and not replaced then
   replaced=true
   for _,child in ipairs(root.children) do if child:IsA('GuiButton') then child.Visible=false end end
   node('TextButton','NewOption',root,{Text="I'll do it."})
  end
 end
 assert(not pcall(function() f:Run() end));assert(f.pressed==1)
end)
check('timed-out owned conversation resumes without another Talk or a manual close',function()
 local f=fixture();local root
 f.onTrigger=function()
  root=node('Frame','Dialog',f.pg)
  node('TextLabel','Body',root,{Text='I have a job for you. Please wait.'})
 end
 assert(not pcall(function() f:Run() end));assert(f.triggered==1 and f.pressed==0)
 f.prompt.Enabled=false
 node('TextButton','Option1',root,{Text="I'll do it."})
 assert(f.dialog.WaitClear(f.npc,function() return true end))
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)
check('resuming a timed-out submitted choice preserves its one-submission lock',function()
 local f=fixture();local root
 f.onTrigger=function() root=f:AddDialog('Dialog',"I'll do it.") end
 assert(not pcall(function() f:Run() end));assert(f.pressed==1)
 for _,child in ipairs(root.children) do if child:IsA('GuiButton') then child.Visible=false end end
 node('TextButton','NewOption',root,{Text="I'll do it."})
 local finishAt=f.time+1
 f.onWait=function() if f.time>=finishAt then f.current=false end end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)
check('cancellation clears owned timeout resume permission',function()
 local f=fixture();local root
 f.onTrigger=function() root=node('Frame','Dialog',f.pg);node('TextLabel','Body',root,{Text='I have a job for you.'}) end
 assert(not pcall(function() f:Run() end));f.dialog.Cancel()
 node('TextButton','Option1',root,{Text="I'll do it."})
 local ok,err=pcall(function() f:Run() end)
 assert(not ok and tostring(err):find('Close the current',1,true) and f.pressed==0 and f.triggered==1)
end)
check('owned timeout permission cannot resume another NPC conversation',function()
 local f=fixture()
 f.onTrigger=function() local root=node('Frame','Dialog',f.pg);node('TextLabel','Body',root,{Text='I have a job for you.'}) end
 assert(not pcall(function() f:Run() end))
 local other=node('Model','Other',f.world);node('ProximityPrompt','TalkPrompt',other,{ActionText='Talk'})
 local ok,err=pcall(function() f.dialog.Run(other,function() return true end) end)
 assert(not ok and tostring(err):find('Close the current',1,true) and f.pressed==0 and f.triggered==1)
end)
check('foreign billboard choices cannot leak through an outer recognized dialogue',function()
 local f=fixture();local other=node('Model','Other',f.world)
 f.onTrigger=function()
  local outer=node('Frame','QuestDialog',f.pg)
  local foreign=node('BillboardGui','Conversation',outer,{Adornee=other})
  node('TextLabel','Offer',foreign,{Text='I have a job for you.'})
  node('TextButton','Choice',foreign,{Text="I'll do it."})
 end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('foreign billboard evidence cannot authorize a generic outer choice',function()
 local f=fixture();local other=node('Model','Other',f.world)
 f.onTrigger=function()
  local outer=node('Frame','Dialog',f.pg)
  node('TextButton','Choice',outer,{Text='Accept'})
  local foreign=node('BillboardGui','Conversation',outer,{Adornee=other})
  node('TextLabel','Offer',foreign,{Text='I have a job for you.'})
 end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0)
end)
check('timeout resume expires when its logical quest phase is no longer pending',function()
 local f=fixture();local pending=true;local root
 f.onTrigger=function() root=f:AddDialog('Dialog',"I'll do it.") end
 assert(not pcall(function() f.dialog.Run(f.npc,function() return true end,function() return pending end) end))
 assert(f.pressed==1)
 pending=false
 local ok,err=pcall(function() f:Run() end)
 assert(not ok and tostring(err):find('Close the current',1,true),'old submission lock reused for a new quest phase')
 assert(f.pressed==1 and f.triggered==1)
 root.Visible=false
 f.onTrigger=function() root.Visible=true end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==2 and f.triggered==2,'a fresh quest retained the expired submit lock')
end)
check('logical retry remains resumable after the previous physical visit ends',function()
 local f=fixture();local physical=true;local pending=true;local root
 f.onTrigger=function() root=node('Frame','Dialog',f.pg);node('TextLabel','Body',root,{Text='I have a job for you.'}) end
 assert(not pcall(function() f.dialog.Run(f.npc,function() return physical end,function() return pending end) end))
 physical=false
 node('TextButton','Choice',root,{Text="I'll do it."})
 assert(f.dialog.WaitClear(f.npc,function() return true end))
 f.onPress=function() pending=false end
 assert(f.dialog.Run(f.npc,function() return pending end,function() return pending end))
 assert(f.pressed==1 and f.triggered==1,'physical restore caused Talk to restart instead of resuming the owned offer')
end)

check('ready final choice outranks an earlier already-used Continue without a throttle delay',function()
 local f=fixture();local root,button;local readyAt
 f.onTrigger=function() root,button=f:AddDialog(nil,'Continue') end
 f.onPress=function(chosen)
  if f.pressed==1 then
   assert(chosen==button);readyAt=f.time
   node('TextButton','AcceptNewQuest',root,{Text="I'll do it."})
  else
   assert(chosen.Text=="I'll do it." and f.time-readyAt<=0.11,'final acceptance waited behind Continue')
   f.current=false
  end
 end
 assert(f:Run() and f.pressed==2 and f.triggered==1)
end)
check('visible final choice accepts while body text and visible graphemes are still animating',function()
 local f=fixture();local root,body,readyAt
 f.onTrigger=function() root=node('Frame','Dialog',f.pg);body=node('TextLabel','Body',root,{Text='I have a job for you.',MaxVisibleGraphemes=1}) end
 f.onWait=function()
  body.Text='I have a job for you. '..tostring(f.time);body.MaxVisibleGraphemes+=1
  if f.time>=.8 and not readyAt then readyAt=f.time;node('TextButton','Choice',root,{Text="I'll do it."}) end
 end
 f.onPress=function() assert(f.time-readyAt<=.11 and body.MaxVisibleGraphemes<30);f.current=false end
 assert(f:Run() and f.pressed==1)
end)
check('persistent visit waits beyond the old deadline for a delayed acceptance option',function()
 local f=fixture();f.deps.stayUntilConfirmed=true;local root,readyAt
 f.onTrigger=function() root=node('Frame','Dialog',f.pg);node('TextLabel','Body',root,{Text='I have a job for you.'}) end
 f.onWait=function()
  assert(f.time<50,'persistent dialogue did not finish')
  if f.time>=42 and not readyAt then readyAt=f.time;node('TextButton','Choice',root,{Text="I'll do it."}) end
 end
 f.onPress=function() assert(f.time-readyAt<=.11);f.current=false end
 assert(f:Run() and f.pressed==1 and f.triggered==1 and f.time>=42)
end)
check('persistent submitted quest waits for actual confirmation without submitting twice',function()
 local f=fixture();f.deps.stayUntilConfirmed=true;local reports={}
 f.deps.report=function(message) reports[#reports+1]=message end
 f.onTrigger=function() f:AddDialog(nil,"I'll do it.") end
 f.onWait=function() assert(f.time<60);if f.time>=48 then f.current=false end end
 assert(f:Run() and f.time>=48 and f.pressed==1 and f.triggered==1 and #reports>=1)
end)
check('persistent pending dialogue still cancels promptly without another action',function()
 local f=fixture();f.deps.stayUntilConfirmed=true
 f.onTrigger=function() local root=node('Frame','Dialog',f.pg);node('TextLabel','Body',root,{Text='I have a job for you.'}) end
 f.onWait=function() if f.time>=42 then f.dialog.Cancel() end end
 assert(f:Run() and f.time>=42 and f.time<42.2 and f.pressed==0 and f.triggered==1)
end)
check('confirmed reward can advance into an owned next offer without another Talk',function()
 local f=fixture();local root,button
 f.onTrigger=function() root,button=f:AddDialog(nil,'Thanks!') end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
 assert(not f.dialog.ReadyForNext(f.npc),'stale Thanks was mistaken for next acceptance')
 button.Text="I'll do it."
 assert(f.dialog.ReadyForNext(f.npc))
 assert(f.dialog.WaitClear(f.npc,function() return true end,true))
 f.current=true
 assert(f:Run() and f.pressed==2 and f.triggered==1,'owned next page restarted Talk')
end)
check('next-offer readiness ignores stale reward buttons before the real acceptance choice',function()
 local f=fixture();local root
 f.onTrigger=function() root=f:AddDialog(nil,'Thanks!') end
 f.onPress=function() f.current=false end
 assert(f:Run())
 node('TextButton','AcceptQuest',root,{Text='For sure.'})
 assert(f.dialog.ReadyForNext(f.npc))
 assert(f.dialog.WaitClear(f.npc,function() return true end,true))
 f.current=true
 f.onPress=function(button) assert(button.Text=='For sure.','old Thanks was repeated');f.current=false end
 assert(f:Run() and f.pressed==2 and f.triggered==1)
end)
check('next-offer shortcut cannot authorize a foreign or preexisting conversation',function()
 local f=fixture();local root=f:AddDialog(nil,"I'll do it.")
 assert(not f.dialog.ReadyForNext(f.npc))
 assert(f.dialog.WaitClear(f.npc,function() return true end,true))
 assert(not pcall(function() f:Run() end) and f.triggered==0 and f.pressed==0)
end)
check('post-trigger activation failure retries the owned dialogue without another Talk or duplicate submit',function()
 local f=fixture();f.deps.stayUntilConfirmed=true
 f.onTrigger=function() f:AddDialog(nil,"I'll do it.") end
 f.deps.press=function() f.pressed+=1;error('native handler failed after dispatch') end
 assert(not pcall(function() f:Run() end));assert(f.triggered==1 and f.pressed==1)
 f.onWait=function() if f.time>=1 then f.current=false end end
 assert(f:Run() and f.triggered==1 and f.pressed==1)
end)
check('native final handler confirmation is not delayed by remaining yielded animation code',function()
 local f=nativeFixture();f.deps.stayUntilConfirmed=true;local jobs={};local callbackFinished=false
 f.deps.spawn=function(fn) jobs[#jobs+1]={at=f.time,thread=coroutine.create(fn)} end
 getconnections=function(sig)
  if sig.kind~='click' then return {} end
  return {{Enabled=true,Fire=function()
   f.pressed+=1;f.current=false;coroutine.yield(40);callbackFinished=true
  end}}
 end
 f.onWait=function()
  for _,job in ipairs(jobs) do
   if job.at<=f.time and coroutine.status(job.thread)~='dead' then
    local ok,delay=coroutine.resume(job.thread);assert(ok,delay);job.at=f.time+(type(delay)=='number' and delay or 0)
   end
  end
 end
 assert(f:Run() and f.pressed==1 and f.triggered==1 and f.time<=.11 and not callbackFinished)
 getconnections=nil;firesignal=nil;fireproximityprompt=nil
end)


check('failed Talk resumes its previously quiet surface when it renders during retry backoff',function()
 local f=fixture();local root,button=f:AddDialog(nil,"I'll do it.");root.Visible=false
 f.onTrigger=function() error('Talk yielded before the UI appeared') end
 assert(not pcall(function() f:Run() end) and f.triggered==1)
 root.Visible=true
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)
check('failed Talk resumes a late surface explicitly identifying the same NPC',function()
 local f=fixture()
 f.onTrigger=function() error('Talk dispatch failed after sending') end
 assert(not pcall(function() f:Run() end))
 local root=f:AddDialog(nil,"I'll do it.")
 node('TextLabel','NPCName',root,{Text='Sam'})
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)
check('failed Talk does not claim a late unidentified or foreign NPC dialogue',function()
 for _,name in ipairs({'unknown','Other'}) do
  local f=fixture()
  f.onTrigger=function() error('Talk dispatch failed after sending') end
  assert(not pcall(function() f:Run() end))
  local root=f:AddDialog(nil,"I'll do it.")
  if name~='unknown' then node('TextLabel','NPCName',root,{Text=name}) end
  local ok,err=pcall(function() f:Run() end)
  assert(not ok and tostring(err):find('Close the current',1,true) and f.pressed==0 and f.triggered==1)
 end
end)
check('failed Talk resumes a late owned NPC billboard without retriggering its prompt',function()
 local f=fixture()
 f.onTrigger=function() error('Talk dispatch failed after sending') end
 assert(not pcall(function() f:Run() end))
 local root=node('BillboardGui','Conversation',f.npc)
 node('TextLabel','Body',root,{Text='I have a job for you.'})
 node('TextButton','Choice',root,{Text="I'll do it."})
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
end)


check('one native click starts both confirmation and UI-close handlers despite a yielded callback',function()
 local f=nativeFixture();f.deps.stayUntilConfirmed=true
 local jobs={};local confirmations,closes=0,0;local finished=false
 f.deps.spawn=function(fn) jobs[#jobs+1]={at=f.time,thread=coroutine.create(fn)} end
 getconnections=function(sig)
  if sig.kind~='click' then return {} end
  return {
   {Enabled=true,Fire=function() confirmations+=1;f.current=false;coroutine.yield(45);finished=true end},
   {Enabled=true,Fire=function() closes+=1;f.button.Parent.Visible=false end},
  }
 end
 f.onWait=function()
  local i=1
  while i<=#jobs do
   local job=jobs[i]
   if job.at<=f.time and coroutine.status(job.thread)~='dead' then
    local ok,delay=coroutine.resume(job.thread);assert(ok,delay);job.at=f.time+(type(delay)=='number' and delay or 0)
   end
   i+=1
  end
 end
 assert(f:Run() and confirmations==1 and closes==1 and not finished and f.time<=.11)
 assert(not f.button.Parent.Visible,'native UI-close handler was suppressed by confirmation')
 getconnections=nil;firesignal=nil;fireproximityprompt=nil
end)
check('cancellation before a queued native click starts prevents all of its callbacks',function()
 local f=nativeFixture();local jobs={};local callbacks=0
 f.deps.spawn=function(fn) jobs[#jobs+1]=coroutine.create(fn) end
 getconnections=function(sig)
  if sig.kind~='click' then return {} end
  return {{Enabled=true,Fire=function() callbacks+=1 end},{Enabled=true,Fire=function() callbacks+=1 end}}
 end
 f.onWait=function()
  f.current=false
  for _,thread in ipairs(jobs) do if coroutine.status(thread)~='dead' then local ok,err=coroutine.resume(thread);assert(ok,err) end end
 end
 assert(f:Run() and callbacks==0 and f.triggered==1)
 getconnections=nil;firesignal=nil;fireproximityprompt=nil
end)


check('non-interactable final choices wait until enabled instead of consuming submission',function()
 local f=fixture();local button;local readyAt
 f.onTrigger=function() local _,b=f:AddDialog();button=b;button.Interactable=false end
 f.onWait=function() if f.time>=1 and not readyAt then readyAt=f.time;button.Interactable=true end end
 f.onPress=function() assert(readyAt and f.time-readyAt<=.11);f.current=false end
 assert(f:Run() and f.pressed==1 and f.time>=1)
end)
check('discovery with no UI yields the NPC queue and safely retries quiet Talk later',function()
 local f=fixture();f.deps.stayUntilConfirmed=true
 assert(f.dialog.Run(f.npc,function() return f.current end,nil,'discover')=='unavailable')
 assert(f.time>=8 and f.time<8.2 and f.triggered==1 and f.pressed==0)
 f.onTrigger=function() f:AddDialog() end
 f.onPress=function() f.current=false end
 assert(f.dialog.Run(f.npc,function() return f.current end,nil,'discover')==true)
 assert(f.triggered==2 and f.pressed==1)
end)
check('late owned discovery UI is resumed without another Talk',function()
 local f=fixture();f.deps.stayUntilConfirmed=true
 local root=f:AddDialog();root.Visible=false
 assert(f.dialog.Run(f.npc,function() return f.current end,nil,'discover')=='unavailable')
 root.Visible=true;f.prompt.Enabled=false
 f.onPress=function() f.current=false end
 assert(f.dialog.Run(f.npc,function() return f.current end,nil,'discover')==true)
 assert(f.triggered==1 and f.pressed==1)
end)
check('discovery keeps a pending visible offer beyond the no-UI budget',function()
 local f=fixture();f.deps.stayUntilConfirmed=true;local root,added
 f.onTrigger=function() root=node('Frame','QuestDialog',f.pg);node('TextLabel','Body',root,{Text='I have a job for you.'}) end
 f.onWait=function()
  assert(f.time<15)
  if f.time>=12 and not added then added=true;node('TextButton','Choice',root,{Text="I'll do it."}) end
 end
 f.onPress=function() f.current=false end
 assert(f.dialog.Run(f.npc,function() return f.current end,nil,'discover')==true)
 assert(f.triggered==1 and f.pressed==1 and f.time>=12)
end)
check('discovery never times out or retries a submitted final choice',function()
 local f=fixture();f.deps.stayUntilConfirmed=true
 f.onTrigger=function() f:AddDialog() end
 f.onWait=function() assert(f.time<26);if f.time>=24 then f.current=false end end
 assert(f.dialog.Run(f.npc,function() return f.current end,nil,'discover')==true)
 assert(f.triggered==1 and f.pressed==1 and f.time>=24)
end)
check('explicit owned no-quest and incomplete messages close safely and defer any visit phase',function()
 for _,text in ipairs({'No quests available.','You already have an active quest.','Finish your current quest first.',
  'This quest is on cooldown.','Your next quest will be available in 5 minutes.'}) do
  for _,reason in ipairs({'discover','next','ready'}) do
   local f=fixture();f.deps.stayUntilConfirmed=true;local root
   f.onTrigger=function()
    root=node('Frame','QuestDialog',f.pg)
    node('TextLabel','Body',root,{Text=text})
    node('TextButton','Close',root,{Text='Close'})
   end
   f.onPress=function(button) assert(button.Text=='Close');root.Visible=false end
   f.onWait=function() assert(f.time<2,'terminal quest dialogue did not release') end
   assert(f.dialog.Run(f.npc,function() return f.current end,nil,reason)=='unavailable')
   assert(f.triggered==1 and f.pressed==1 and f.current)
  end
 end
end)
check('terminal wording cannot close a still-visible positive offer including disabled choices',function()
 for _,disabled in ipairs({false,true}) do
  local f=fixture();f.deps.stayUntilConfirmed=true;local button
  f.onTrigger=function()
   local root,b,body=f:AddDialog();button=b;body.Text='No quests available.'
   button.Interactable=not disabled
   node('TextButton','Close',root,{Text='Close'})
  end
  f.onWait=function() if f.time>=1 then button.Interactable=true end;assert(f.time<3) end
  f.onPress=function(chosen) assert(chosen==button,'no-quest text dismissed a live offer');f.current=false end
  assert(f.dialog.Run(f.npc,function() return f.current end,nil,'discover')==true)
  assert(f.pressed==1)
 end
end)
check('generic Close and silence never confirm a known next quest',function()
 local f=fixture();f.deps.stayUntilConfirmed=true
 f.onTrigger=function()
  local root=node('Frame','QuestDialog',f.pg)
  node('TextLabel','Body',root,{Text='Please wait while I get your quest.'})
  node('TextButton','Close',root,{Text='Close'})
 end
 f.onWait=function() assert(f.time<13);if f.time>=12 then f.current=false end end
 assert(f.dialog.Run(f.npc,function() return f.current end,nil,'next')==true)
 assert(f.time>=12 and f.pressed==0 and f.triggered==1)
end)
check('unrelated or foreign terminal text does not authorize a dismiss action',function()
 for _,foreign in ipairs({false,true}) do
  local f=fixture();f.deps.stayUntilConfirmed=true
  f.onTrigger=function()
   local root=node('Frame',foreign and 'QuestDialog' or 'ShopConfirmation',f.pg)
   node('TextLabel','Body',root,{Text='No quests available.'})
   node('TextButton','Close',root,{Text='Close'})
   if foreign then node('TextLabel','NPCName',root,{Text='Other NPC'}) end
  end
  f.onWait=function() assert(f.time<13);if f.time>=12 then f.current=false end end
  assert(f.dialog.Run(f.npc,function() return f.current end,nil,'next')==true)
  assert(f.pressed==0)
 end
end)
check('terminal no-quest state waits until its native dismissal really closes',function()
 local f=fixture();f.deps.stayUntilConfirmed=true;local root;local clicked
 f.onTrigger=function()
  root=node('Frame','QuestDialog',f.pg)
  node('TextLabel','Body',root,{Text='No quests available.'})
  node('TextButton','Close',root,{Text='Close'})
 end
 f.onPress=function() clicked=f.time end
 f.onWait=function() assert(f.time<5);if clicked and f.time>=clicked+2 then root.Visible=false end end
 assert(f.dialog.Run(f.npc,function() return f.current end,nil,'next')=='unavailable')
 assert(f.pressed==1 and f.time>=clicked+2)
end)
check('dialogue frame wrappers still require quest evidence before accepting',function()
 for _,text in ipairs({'The job: Collect 10 items.','Buy a wrench?'}) do
  local f=fixture()
  f.onTrigger=function() local _,_,body=f:AddDialog('DialogueFrame');body.Text=text end
  f.onPress=function() f.current=false end
  local ok=pcall(function() f:Run() end)
  assert(ok==(text:find('The job:',1,true)~=nil))
  assert(f.pressed==(ok and 1 or 0))
 end
end)

check('late discovery UI transfers provenance to a fresh logical phase without its old callback',function()
 for _,cancel in ipairs({false,true}) do
  local f=fixture();f.deps.stayUntilConfirmed=true
  local old=true;local new=true;local oldCalls=0
  local root=f:AddDialog();root.Visible=false
  assert(f.dialog.Run(f.npc,function() return old end,function() oldCalls+=1;return old end,'discover')=='unavailable')
  old=false
  if cancel then f.dialog.Cancel() end
  root.Visible=true;f.prompt.Enabled=false
  f.onPress=function() new=false end
  assert(f.dialog.Run(f.npc,function() return new end,function() return new end,'discover')==true)
  assert(f.triggered==1 and f.pressed==1 and not new)
 end
end)
check('discovery provenance survives a different NPC visit without transferring its authority',function()
 local f=fixture();f.deps.stayUntilConfirmed=true
 local old=true;local nextPending=true
 local root=f:AddDialog();root.Visible=false
 assert(f.dialog.Run(f.npc,function() return old end,nil,'discover')=='unavailable');old=false
 local other=node('Model','Other',f.world);node('ProximityPrompt','TalkPrompt',other,{ActionText='Talk'})
 f.deps.trigger=function() return true end
 assert(f.dialog.Run(other,function() return true end,nil,'discover')=='unavailable')
 root.Visible=true;f.prompt.Enabled=false
 f.onPress=function() nextPending=false end
 assert(f.dialog.Run(f.npc,function() return nextPending end,nil,'marker')==true)
 assert(f.pressed==1 and not nextPending)
end)
check('fresh discovery phase cannot use no-action provenance for a foreign or unidentified late root',function()
 for _,speaker in ipairs({'Other','unknown'}) do
  local f=fixture();f.deps.stayUntilConfirmed=true;local old=true
  assert(f.dialog.Run(f.npc,function() return old end,nil,'discover')=='unavailable');old=false
  local root=f:AddDialog()
  if speaker~='unknown' then node('TextLabel','NPCName',root,{Text=speaker}) end
  assert(f.dialog.Run(f.npc,function() return true end,nil,'discover')=='unavailable')
  assert(f.triggered==1 and f.pressed==0,'unowned late dialogue was interacted with')
 end
end)
check('explicit same-NPC late discovery surface transfers without reopening Talk',function()
 local f=fixture();f.deps.stayUntilConfirmed=true;local old=true;local current=true
 assert(f.dialog.Run(f.npc,function() return old end,nil,'discover')=='unavailable');old=false
 local root=f:AddDialog();node('TextLabel','NPCName',root,{Text='Sam'})
 f.onPress=function() current=false end
 assert(f.dialog.Run(f.npc,function() return current end,nil,'marker')==true)
 assert(f.triggered==1 and f.pressed==1)
end)
check('discovery provenance expires and cannot authorize a later preexisting dialogue',function()
 local f=fixture();f.deps.stayUntilConfirmed=true;local old=true
 local root=f:AddDialog();root.Visible=false
 assert(f.dialog.Run(f.npc,function() return old end,nil,'discover')=='unavailable');old=false
 f.time+=61;root.Visible=true
 assert(f.dialog.Run(f.npc,function() return true end,nil,'discover')=='unavailable')
 assert(f.triggered==1 and f.pressed==0)
end)
check('missing or ambiguous Talk prompts and foreign open UI defer discovery before dispatch',function()
 for _,failure in ipairs({'missing','ambiguous','foreign','gui'}) do
  local f=fixture();f.deps.stayUntilConfirmed=true
  if failure=='missing' then f.prompt.Enabled=false
  elseif failure=='ambiguous' then node('ProximityPrompt','NPCQuestPrompt',f.npc,{ActionText='Talk'})
  elseif failure=='foreign' then local root=f:AddDialog();node('TextLabel','NPCName',root,{Text='Other'})
  else f.pg.Parent=nil end
  assert(f.dialog.Run(f.npc,function() return true end,nil,'discover')=='unavailable')
  assert(f.triggered==0 and f.pressed==0 and not f.dialog.Busy())
  assert(f.pg.DescendantAdded:Count()==0)
 end
end)
check('fresh discovery callback must authorize every resumed no-action dialogue',function()
 local f=fixture();f.deps.stayUntilConfirmed=true;local old=true
 local root=f:AddDialog();root.Visible=false
 assert(f.dialog.Run(f.npc,function() return old end,nil,'discover')=='unavailable');old=false
 root.Visible=true
 assert(f.dialog.Run(f.npc,function() return false end,nil,'discover')==false)
 assert(f.triggered==1 and f.pressed==0)
end)
check('expired submitted phase never transfers a discovery action or loses its uncertain lock',function()
 local f=fixture();local old=true
 f.onTrigger=function() f:AddDialog() end
 assert(not pcall(function() f.dialog.Run(f.npc,function() return old end,nil,'discover') end))
 assert(f.pressed==1)
 old=false
 local ok=pcall(function() f.dialog.Run(f.npc,function() return true end,nil,'discover') end)
 assert(not ok and f.triggered==1 and f.pressed==1)
end)

check('another NPC using a shared generic root invalidates its stale discovery ownership',function()
 for _,shape in ipairs({'same','ancestor','descendant'}) do
  local f=fixture();f.deps.stayUntilConfirmed=true
  local outer=node('Frame',shape=='descendant' and 'Container' or 'QuestDialog',f.pg)
  local inner=node('Frame',shape=='descendant' and 'QuestDialogFrame' or 'Content',outer)
  node('TextLabel','Body',inner,{Text='The job: Collect ten items.'})
  node('TextButton','Choice',inner,{Text="I'll do it."})
  outer.Visible=false
  local old=true
  assert(f.dialog.Run(f.npc,function() return old end,nil,'discover')=='unavailable');old=false
  if shape=='ancestor' then outer.Name='Container';inner.Name='QuestDialogFrame'
  elseif shape=='descendant' then outer.Name='QuestDialog';inner.Name='Content' end
  local other=node('Model','Other',f.world);node('ProximityPrompt','TalkPrompt',other,{ActionText='Talk'})
  local otherCurrent=true
  f.deps.trigger=function() outer.Visible=true;return true end
  f.onPress=function() otherCurrent=false;outer.Visible=false end
  assert(f.dialog.Run(other,function() return otherCurrent end,nil,'marker')==true)
  assert(f.pressed==1)
  if shape=='ancestor' then outer.Name='QuestDialog';inner.Name='Content'
  elseif shape=='descendant' then outer.Name='Container';inner.Name='QuestDialogFrame' end
  outer.Visible=true
  local fresh=true
  f.onPress=function() fresh=false end
  assert(f.dialog.Run(f.npc,function() return fresh end,nil,'discover')=='unavailable')
  assert(f.pressed==1 and fresh,'stale discovery clicked a surface subsequently owned by another NPC: '..shape)
 end
end)
check('reused shared surface requires explicit matching NPC identity before late discovery can resume',function()
 local f=fixture();f.deps.stayUntilConfirmed=true
 local root=f:AddDialog();root.Visible=false;local old=true
 assert(f.dialog.Run(f.npc,function() return old end,nil,'discover')=='unavailable');old=false
 local other=node('Model','Other',f.world);node('ProximityPrompt','TalkPrompt',other,{ActionText='Talk'})
 local otherCurrent=true
 f.deps.trigger=function() root.Visible=true;return true end
 f.onPress=function() otherCurrent=false;root.Visible=false end
 assert(f.dialog.Run(other,function() return otherCurrent end,nil,'marker')==true)
 node('TextLabel','NPCName',root,{Text='Sam'});root.Visible=true
 local fresh=true;f.onPress=function() fresh=false end
 assert(f.dialog.Run(f.npc,function() return fresh end,nil,'marker')==true)
 assert(f.pressed==2 and not fresh)
end)

check('Sam completion OK with no current completion packet closes then talks again before acceptance',function()
 local f=fixture();local root;local okButton;local ackAt;local accepted=false
 f.onTrigger=function()
  if f.triggered==1 then
   root,okButton=f:AddDialog('Dialog','OK');root.children[1].Text='You finished the quest!'
  else
   assert(ackAt and not root.Visible and not accepted)
   root=f:AddDialog('Dialog',"I'll do it.")
  end
 end
 f.onPress=function(button)
  if f.pressed==1 then assert(button==okButton);ackAt=f.time;root.Visible=false
  else accepted=true;f.current=false end
 end
 assert(f:Run() and f.triggered==2 and f.pressed==2 and accepted)
end)
check('Sam completion OK waits for real UI closure before the next Talk',function()
 local f=fixture();local root;local hideAt
 f.onTrigger=function()
  if f.triggered==1 then root=f:AddDialog('QuestDialog','OK');root.children[1].Text='You have completed the quest!'
  else assert(hideAt and f.time>=hideAt);f:AddDialog() end
 end
 f.onPress=function()
  if f.pressed==1 then hideAt=f.time+1.5 else f.current=false end
 end
 f.onWait=function() if hideAt and f.time>=hideAt then root.Visible=false end end
 assert(f:Run() and f.triggered==2 and f.pressed==2)
end)
check('completion acknowledgment also waits for its native callback after the UI hides',function()
 local f=fixture();local root;local receipt;local finishAt
 f.onTrigger=function()
  if f.triggered==1 then root=f:AddDialog('Dialog','OK');root.children[1].Text='You finished the quest!'
  else assert(finishAt and f.time>=finishAt);f:AddDialog() end
 end
 f.deps.press=function(button)
  f.pressed+=1
  if f.pressed==1 then
   root.Visible=false;receipt={pending=true};finishAt=f.time+1.3;return true,receipt
  end
  f.current=false;return true
 end
 f.onWait=function() if finishAt and f.time>=finishAt then receipt.pending=false end end
 assert(f:Run() and f.triggered==2 and f.pressed==2)
end)
check('QuestCompleted arriving during OK leaves the next phase to the controller without double Talk',function()
 local f=fixture();local root,button
 f.onTrigger=function() root,button=f:AddDialog('Dialog','OK');root.children[1].Text='You finished the quest!' end
 f.onPress=function() assert(f.dialog.Acknowledging(button));f.current=false end
 assert(f:Run() and f.triggered==1 and f.pressed==1)
 assert(f.dialog.Acknowledging(button),'reward closer lost the in-flight OK identity')
 root.Visible=false
 assert(not f.dialog.Acknowledging(button))
end)
check('QuestCompleted arriving after OK but before UI closure prevents a competing next Talk',function()
 local f=fixture();local root;local clicked
 f.onTrigger=function() root=f:AddDialog('Dialog','OK');root.children[1].Text='You finished the quest!' end
 f.onPress=function() clicked=true end
 f.onWait=function() if clicked and f.time>=.5 then f.current=false end end
 assert(f:Run() and f.triggered==1 and f.pressed==1 and root.Visible)
end)
check('OK alone and future or negative quest messages never become completion acknowledgments',function()
 for _,body in ipairs({'Do you want to buy an item?','When you finish the quest, come back.',
  'You have not completed the quest.','If you completed the quest, show me the items.'}) do
  local f=fixture()
  f.onTrigger=function() local root=f:AddDialog('QuestDialog','OK');root.children[1].Text=body end
  assert(not pcall(function() f:Run() end))
  assert(f.pressed==0 and f.triggered==1)
 end
end)
check('another NPC completion OK is never acknowledged for Sam',function()
 local f=fixture()
 f.onTrigger=function()
  local root=f:AddDialog('QuestDialog','OK');root.children[1].Text='You finished the quest!'
  node('TextLabel','NPCName',root,{Text='Other'})
 end
 assert(not pcall(function() f:Run() end))
 assert(f.pressed==0 and f.triggered==1)
end)
check('completion acknowledgment supports a visible child OK over hidden default button text',function()
 local f=fixture();local root
 f.onTrigger=function()
  if f.triggered==1 then
   local button;root,button=f:AddDialog('QuestDialog','Button');button.TextTransparency=1
   root.children[1].Text='You finished the quest!';node('TextLabel','Label',button,{Text='OK'})
  else f:AddDialog() end
 end
 f.onPress=function() if f.pressed==1 then root.Visible=false else f.current=false end end
 assert(f:Run() and f.pressed==2 and f.triggered==2)
end)
check('one phase cannot repeatedly acknowledge the same completion and reopen Talk',function()
 local f=fixture();local root;f.deps.stayUntilConfirmed=true
 f.onTrigger=function() root=f:AddDialog('QuestDialog','OK');root.children[1].Text='You finished the quest!' end
 f.onPress=function() root.Visible=false end
 f.onWait=function() assert(f.time<3);if f.time>=2 then f.current=false end end
 assert(f:Run() and f.triggered==2 and f.pressed==1)
end)

check('already visible matching Sam completion receipt is acknowledged before any new Talk',function()
 for _,name in ipairs({'QuestDialog','RewardPopup'}) do
  local f=fixture();local root=f:AddDialog(name,'OK')
  root.children[1].Text='You finished the quest!';node('TextLabel','NPCName',root,{Text='Sam'})
  f.onPress=function()
   if f.pressed==1 then assert(f.triggered==0);root.Visible=false else f.current=false end
  end
  f.onTrigger=function() assert(f.pressed==1 and not root.Visible);f:AddDialog() end
  assert(f:Run() and f.triggered==1 and f.pressed==2)
 end
end)
check('ordinary scoped RewardPopup after Talk can acknowledge completion without the article',function()
 local f=fixture();local root
 f.onTrigger=function()
  if f.triggered==1 then
   root=f:AddDialog('RewardPopup','OK');root.children[1].Text='You finished quest!'
   node('TextLabel','NPCName',root,{Text='Sam'})
  else f:AddDialog() end
 end
 f.onPress=function() if f.pressed==1 then root.Visible=false else f.current=false end end
 assert(f:Run() and f.triggered==2 and f.pressed==2)
end)
check('ordinary reward popup observes identity and completion text replicated after its container',function()
 local f=fixture();local root,title,speaker;local ready
 f.onTrigger=function()
  if f.triggered==1 then
   root=node('Frame','RewardPopup',f.pg);title=node('TextLabel','Title',root)
   speaker=node('TextLabel','NPCName',root);node('TextButton','OK',root,{Text='OK'})
  else f:AddDialog() end
 end
 f.onWait=function()
  if f.time>=1 and not ready then ready=true;title.Text='You finished the quest!';speaker.Text='Sam' end
 end
 f.onPress=function() if f.pressed==1 then assert(ready);root.Visible=false else f.current=false end end
 assert(f:Run() and f.triggered==2 and f.pressed==2)
end)
check('ordinary foreign or unidentified reward popup cannot authorize nested completion OK',function()
 for _,speaker in ipairs({'Other','unknown'}) do
  local f=fixture()
  f.onTrigger=function()
   local root=node('Frame','RewardPopup',f.pg)
   if speaker~='unknown' then node('TextLabel','NPCName',root,{Text=speaker}) end
   local nested=f:AddDialog('QuestDialog','OK',root);nested.children[1].Text='You finished the quest!'
  end
  assert(not pcall(function() f:Run() end));assert(f.pressed==0 and f.triggered==1)
 end
end)
check('a rebuilt OK button in the acknowledged completion root retains the duplicate-click guard',function()
 local f=fixture();local root,original
 f.onTrigger=function() root,original=f:AddDialog('Dialog','OK');root.children[1].Text='You finished the quest!' end
 f.onPress=function() f.current=false end
 assert(f:Run() and f.pressed==1)
 original.Visible=false
 local replacement=node('TextButton','OK',root,{Text='OK'})
 assert(f.dialog.Acknowledging(replacement),'rebuilt completion OK lost its in-flight acknowledgement')
 local unrelated=node('Frame','Popup',f.pg);local other=node('TextButton','OK',unrelated,{Text='OK'})
 assert(not f.dialog.Acknowledging(other))
 root.Visible=false;assert(not f.dialog.Acknowledging(replacement))
end)
check('proven notSent final reply retries promptly without another Talk or a submission lock',function()
 local f=fixture();local attempts=0;local reports={}
 f.onTrigger=function() f:AddDialog() end
 f.deps.report=function(message) table.insert(reports,message) end
 f.deps.press=function()
  attempts+=1
  if f.time<.5 then return false,{state='notSent',pending=false,reason='Reply is covered.'} end
  f.pressed+=1;f.current=false;return true,{state='sent',pending=false}
 end
 assert(f:Run() and f.triggered==1 and f.pressed==1 and attempts>=2 and f.time<1)
 assert(#reports==1 and reports[1]=='Reply is covered.')
end)
check('proven notSent acknowledgment retries its same receipt instead of consuming it',function()
 local f=fixture();local root;local attempts=0
 f.onTrigger=function()
  if f.triggered==1 then root=f:AddDialog('Dialog','Thanks!');root.children[1].Text='You finished quest!'
  else f:AddDialog() end
 end
 f.deps.press=function()
  attempts+=1
  if attempts==1 then return false,{state='notSent',pending=false,reason='Input is not ready.'} end
  f.pressed+=1
  if f.pressed==1 then root.Visible=false else f.current=false end
  return true,{state='sent',pending=false}
 end
 assert(f:Run() and f.triggered==2 and f.pressed==2 and attempts==3)
end)
check('sent and uncertain final receipts keep their submission lock across rebuilt replies',function()
 for _,state in ipairs({'sent','uncertain'}) do
  local f=fixture();local root,button
  f.onTrigger=function() root,button=f:AddDialog() end
  f.deps.press=function()
   f.pressed+=1;button.Visible=false;node('TextButton','Accept',root,{Text="I'll do it."})
   return true,{state=state,pending=false}
  end
  f.onWait=function() if f.time>=2 then f.current=false end end
  assert(f:Run() and f.pressed==1 and f.triggered==1)
 end
end)
check('persistent readiness diagnostics survive the normal dialogue deadline',function()
 local f=fixture();local lastReport;f.deps.stayUntilConfirmed=true;f.deps.dialogueTimeout=.3
 f.onTrigger=function() f:AddDialog() end
 f.deps.report=function(message) lastReport=message end
 f.deps.press=function() return false,{state='notSent',pending=false,reason='Native input is unavailable.'} end
 f.onWait=function() if f.time>=1 then f.current=false end end
 assert(f:Run() and lastReport=='Native input is unavailable.' and f.triggered==1)
end)
check('contextual completed Thanks acknowledges then Talks again without a completion packet',function()
 local f=fixture();local root
 f.onTrigger=function()
  if f.triggered==1 then root=f:AddDialog('Dialog','Thanks!');root.children[1].Text='You finished quest!'
  else f:AddDialog() end
 end
 f.onPress=function() if f.pressed==1 then root.Visible=false else f.current=false end end
 assert(f:Run() and f.pressed==2 and f.triggered==2)
end)
check('uncertain delivery reports its diagnosis immediately without retrying a final reply',function()
 local f=fixture();local reports={};f.deps.stayUntilConfirmed=true;f.deps.dialogueTimeout=.3
 f.onTrigger=function() f:AddDialog() end
 f.deps.report=function(message) table.insert(reports,{message=message,at=f.time}) end
 f.deps.press=function()
  f.pressed+=1;return true,{state='uncertain',pending=false,reason='Delivery could not be confirmed; waiting.'}
 end
 f.onWait=function() if f.time>=1 then f.current=false end end
 assert(f:Run() and f.pressed==1 and f.triggered==1)
 assert(reports[1].at==0 and reports[#reports].message=='Delivery could not be confirmed; waiting.')
end)
check('acknowledged completion can reuse its root or reply for an offer with stale completion text',function()
 for _,reuseButton in ipairs({false,true}) do
  local f=fixture();local root,button;local receipt;local readyAt
  f.onTrigger=function() root,button=f:AddDialog('Dialog','Thanks!');root.children[1].Text='You finished quest!' end
  f.deps.press=function(choice)
   f.pressed+=1
   if f.pressed==1 then
    assert(choice==button)
    if reuseButton then button.Text="I'll do it."
    else button.Visible=false;node('TextButton','Accept',root,{Text="I'll do it."}) end
    receipt={state='sent',pending=true};readyAt=f.time+.5
    return true,receipt
   end
   assert(f.time>=readyAt and not receipt.pending and f.triggered==1)
   assert(f.dialog.RewardAcknowledged(f.npc,root))
   f.current=false;return true,{state='sent',pending=false}
  end
  f.onWait=function()
   if f.time<readyAt then assert(f.pressed==1 and not f.dialog.RewardAcknowledged(f.npc))
   else receipt.pending=false end
  end
  assert(f:Run() and f.pressed==2 and f.triggered==1)
 end
end)
check('completion acknowledgment survives its server event only until owned forward UI evidence',function()
 local f=fixture();local root,button;local receipt={state='sent',pending=true}
 f.onTrigger=function() root,button=f:AddDialog('Dialog','Thanks!');root.children[1].Text='You finished quest!' end
 f.deps.press=function() f.pressed+=1;f.current=false;return true,receipt end
 assert(f:Run() and f.pressed==1 and not f.dialog.RewardAcknowledged(f.npc))
 receipt.pending=false
 assert(not f.dialog.RewardAcknowledged(f.npc),'unchanged receipt was treated as closed')
 button.Text="I'll do it."
 assert(f.dialog.RewardAcknowledged(f.npc,root))
 local other=node('Model','Other',f.world)
 assert(not f.dialog.RewardAcknowledged(other,root))
 local foreign=node('Frame','Dialog',f.pg)
 assert(not f.dialog.RewardAcknowledged(f.npc,foreign))
 f.time+=61;assert(not f.dialog.RewardAcknowledged(f.npc))
 f.time=0;f.dialog.Cancel();assert(not f.dialog.RewardAcknowledged(f.npc))
end)
check('distinct explicitly named completion receipts acknowledge once each before acceptance',function()
 local f=fixture();local root
 f.onTrigger=function()
  if f.triggered<=2 then
   root=f:AddDialog('Dialog','Thanks!');root.children[1].Text='You finished quest!'
   node('TextLabel','NPCName',root,{Text='Sam'})
   node('TextLabel','QuestName',root,{Text='Sam quest '..tostring(f.triggered)})
  else f:AddDialog() end
 end
 f.onPress=function() if f.pressed<=2 then root.Visible=false else f.current=false end end
 assert(f:Run() and f.pressed==3 and f.triggered==3)
end)
check('scoped closer acknowledgment transfers its exact popup into a native next offer',function()
 for _,name in ipairs({'RewardPopup','QuestCompleted'}) do
  local f=fixture();local root,button=f:AddDialog(name,'OK')
  root.children[1].Text='You finished quest!';node('TextLabel','NPCName',root,{Text='Sam'})
  local finish=f.dialog.BeginRewardAcknowledgement(f.npc,root,button)
  assert(type(finish)=='function' and not f.dialog.ReadyForNext(f.npc))
  root.children[1].Text='I have a job for you.';button.Text="I'll do it."
  finish(true,{state='sent',pending=false})
  assert(f.dialog.RewardAcknowledged(f.npc,root) and f.dialog.ReadyForNext(f.npc))
  assert(f.dialog.WaitClear(f.npc,function() return true end,true))
  f.onPress=function() f.current=false end
  assert(f:Run() and f.pressed==1 and f.triggered==0)
 end
end)
check('closer acknowledgment cannot retain ownership after notSent cancellation or foreign scope',function()
 for _,failure in ipairs({'notSent','cancel','foreign'}) do
  local f=fixture();local root,button=f:AddDialog('QuestCompleted','OK')
  root.children[1].Text='You finished quest!'
  node('TextLabel','NPCName',root,{Text=failure=='foreign' and 'Other' or 'Sam'})
  local finish=f.dialog.BeginRewardAcknowledgement(f.npc,root,button)
  if failure=='foreign' then assert(finish==nil)
  else
   assert(type(finish)=='function')
   if failure=='cancel' then f.dialog.Cancel();finish(true,{state='sent',pending=false})
   else finish(false,{state='notSent',pending=false}) end
  end
  button.Text="I'll do it."
  assert(not f.dialog.RewardAcknowledged(f.npc,root) and not f.dialog.ReadyForNext(f.npc))
 end
end)
check('an acknowledged popup retargeted to another NPC is not a completed handoff',function()
 for _,name in ipairs({'RewardPopup','QuestCompleted'}) do
  local f=fixture();local root,button=f:AddDialog(name,'OK')
  root.children[1].Text='You finished quest!'
  local speaker=node('TextLabel','NPCName',root,{Text='Sam'})
  local finish=f.dialog.BeginRewardAcknowledgement(f.npc,root,button)
  finish(true,{state='sent',pending=false})
  speaker.Text='Other';button.Text="I'll do it."
  assert(not f.dialog.RewardAcknowledged(f.npc,root) and not f.dialog.ReadyForNext(f.npc))
 end
end)
check('unchanged explicitly named completion receipt is never acknowledged repeatedly',function()
 local f=fixture();local root
 f.onTrigger=function()
  root=f:AddDialog('Dialog','Thanks!');root.children[1].Text='You finished quest!'
  node('TextLabel','NPCName',root,{Text='Sam'});node('TextLabel','QuestName',root,{Text='Same quest'})
 end
 f.onPress=function() root.Visible=false end
 f.onWait=function() if f.time>=2 then f.current=false end end
 assert(f:Run() and f.pressed==1 and f.triggered==2)
end)
check('quest-like words do not match the bounded completion sentence parser',function()
 local f=fixture()
 f.onTrigger=function() local root=f:AddDialog('QuestDialog','OK');root.children[1].Text='You finished questioning Sam.' end
 assert(not pcall(function() f:Run() end));assert(f.pressed==0 and f.triggered==1)
end)
print('NPC quest dialogue cases: '..cases)
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'npc_quest_dialog.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], str(path)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.argv[1], str(path)], check=True)

