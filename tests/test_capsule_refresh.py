"""Run live capsule refresh regressions: python tests/test_capsule_refresh.py /path/to/luau.
An optional second argument supplies decoded source during development.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) > 2:
    source = Path(sys.argv[2]).read_text()
else:
    wrapper = (Path(__file__).resolve().parents[1]/'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i, b in enumerate(raw)).decode()
start = source.index(" section(testing,'TIME CAPSULE')")
end = source.index(" section(testing,'CRYSTAL CAVERN')", start)
test = r'''
local now=100
local os={clock=function() return now end}
local jobs={}
local task={spawn=function(fn) table.insert(jobs,{co=coroutine.create(fn),at=now}) end,
 wait=function(seconds) return coroutine.yield(seconds or .05) end}
local function tick(seconds)
 local stop=now+seconds
 while now<stop do
  now+=.05
  local ready=jobs;jobs={}
  for _,job in ipairs(ready) do
   if job.at<=now then
    local ok,delay=coroutine.resume(job.co);assert(ok,delay)
    if coroutine.status(job.co)~='dead' then job.at=now+(delay or .05);table.insert(jobs,job) end
   else table.insert(jobs,job) end
  end
 end
end
local function signal()
 local s={callbacks={}}
 function s:Fire(...) for _,fn in ipairs(self.callbacks) do fn(...) end end
 return s
end
local function connect(s,fn) table.insert(s.callbacks,fn) end
local function surface(visible)
 local s={Visible=visible,Parent=true,signals={},CanvasPosition={X=0,Y=438}}
 function s:GetPropertyChangedSignal(name)
  self.signals[name]=self.signals[name] or signal();return self.signals[name]
 end
 return s
end
local function visible(s,value) s.Visible=value;s:GetPropertyChangedSignal('Visible'):Fire() end
local gui={Parent=true,Enabled=true}
local root=surface(true)
local testing=surface(false)
local HubDestroyed=false
local workspace={GetServerTimeNow=function() return now end}
local UDim2={new=function() return {} end}
local rowSpecs={}
local function section() end
local function row() local r={};rowSpecs[r]={description={}};return r end
local actions={}
local function action(_,name,_,_,fn) actions[name]=fn end
local choice={open=false,sets=0,options={}}
function choice:IsOpen() return self.open end
function choice:SetOptions(options,selected,live) self.options=options;self.selected=selected;self.sets+=1;self.live=live end
function choice:SetLoading(value) self.loading=value end
local selectItem
local function dropdown(_,_,_,_,fn) selectItem=fn;return choice end
local notices={}
local notify=function(message) table.insert(notices,message) end
local warn=function() end
local catalog={Items={['1']={Name='Ruby',Rarity='Rare'}}}
local require=function() return catalog.Items end
local settings={Selected={Rarity={}},Match='Any'}
local engine={
 Resolve=function(data) return data,tostring(data.ItemId),catalog.Items[tostring(data.ItemId)] end,
 Match=function() return settings.Selected.Rarity.rare==true end,
 DisplayDetails=function() return 'Rare','None' end,
 Value=function(data) return data.Value end,
}
local filtersLoaded=true
local function sharedQuickSellFilterContext() return engine,catalog,settings,filtersLoaded end
local Backend={GetItemConfig=function() return catalog.Items['1'] end}
local serverSlot={Empty=true}
local serverItems={{guid='guid-b',ItemId='1',Value=100},{guid='guid-a',ItemId='1',Value=100}}
local statusCalls,itemCalls,placeCalls,collectCalls=0,0,0,0
local statusHook,itemHook
local folder={}
function folder:FindFirstChild(name) return self[name] end
local function remote(fn) return {IsA=function(_,kind) return kind=='RemoteFunction' end,InvokeServer=fn} end
for _,name in ipairs({'SlotUpdated','CycleRolled','UnlockedChanged','TierMutated'}) do
 folder[name]={IsA=function(_,kind) return kind=='RemoteEvent' end,OnClientEvent=signal()}
end
folder.GetSlotStates=remote(function()
 statusCalls+=1
 local result=table.clone(serverSlot)
 if statusHook then statusHook() end
 return {slots={[1]=result}}
end)
folder.GetCapsuleableItems=remote(function()
 itemCalls+=1
 local result=table.clone(serverItems)
 if itemHook then itemHook() end
 return {items=result}
end)
folder.PlaceItem=remote(function(_,slot,guid)
 assert(slot==1);placeCalls+=1
 for index,entry in ipairs(serverItems) do
  if entry.guid==guid then
   table.remove(serverItems,index);serverSlot={ItemData=entry,Ready=false,EndsAt=now+100}
   folder.SlotUpdated.OnClientEvent:Fire(1,serverSlot)
   return {ok=true}
  end
 end
 return {ok=false,reason='missing item'}
end)
folder.CollectItem=remote(function(_,slot)
 assert(slot==1);collectCalls+=1
 if not serverSlot.Ready then return {ok=false,reason='not ready'} end
 table.insert(serverItems,serverSlot.ItemData);serverSlot={Empty=true}
 folder.SlotUpdated.OnClientEvent:Fire(1,serverSlot)
 return {ok=true}
end)
local events={FindFirstChild=function(_,name) if name=='TimeCapsule' then return folder end end}
local storage={FindFirstChild=function(_,name)
 if name=='Events' then return events end
 if name=='Modules' then return {FindFirstChild=function(_,module) return module=='Items' and {} or nil end} end
end}
local game={GetService=function() return storage end}
'''+source[start:end]+r'''
tick(10)
assert(statusCalls==0 and itemCalls==0,'hidden tab polled the server')
assert(actions['Refresh Capsule Items']==nil and actions['Refresh Capsule Status']==nil,'manual refresh rows remain')
filtersLoaded=false
statusHook=function() statusHook=nil;error('initial status read unavailable') end
itemHook=function() task.wait(.4) end
visible(testing,true);tick(.2)
choice.open=true
assert(choice.loading and #choice.options==0,'picker did not expose its initial loading state')
tick(.5);itemHook=nil
assert(statusCalls==1 and itemCalls==1 and #choice.options==2,'visible tab did not load automatically')
assert(capsuleStatus.Text:find('retrying automatically',1,true),'initial failed status read did not show retry state')
assert(choice.open and choice.live==true and not choice.loading,'first server response did not populate the open picker')
assert(choice.options[1]:find('Ruby',1,true),'missing Quick Sell catalog blocked runtime item names')
assert(choice.options[1]:find('100',1,true),'fallback item value was discarded')
filtersLoaded=true;tick(1.2)
assert(choice.options[1]:find('Rare',1,true),'catalog becoming ready did not enrich cached rows')
assert(#choice.options==2,'empty Quick Sell selections hid all server-eligible items')
settings.Selected.Rarity.rare=true;capsuleTick()
choice.open=false
tick(1.2)
assert(statusCalls>=2 and capsuleState(capsuleSlot,now)=='empty','initial status failure did not recover without Refresh')
assert(#notices==0 and testing.CanvasPosition.Y==438,'automatic loading notified or reset scroll')
local first,second=choice.options[1],choice.options[2]
assert(capsuleItemsByOption[first]=='guid-a' and capsuleItemsByOption[second]=='guid-b','duplicate labels are unstable')
selectItem(second)
local sets=choice.sets
serverItems={serverItems[2],serverItems[1]}
tick(9.2)
assert(itemCalls>=2 and choice.sets==sets,'unchanged response rebuilt the dropdown: calls='..itemCalls..', sets='..choice.sets..'/'..sets)
assert(capsuleItemsByOption[selectedCapsuleOption]=='guid-b','refresh lost the selected GUID')

choice.open=true
serverItems={{guid='guid-b',ItemId='1',Value=250}}
folder.SlotUpdated.OnClientEvent:Fire(1,serverSlot)
tick(2.2)
assert(choice.open and choice.sets==sets+1 and #choice.options==1 and choice.live,'open picker did not receive new server options')
assert(capsuleItemsByOption[selectedCapsuleOption]=='guid-b','open refresh lost the selected GUID')
selectItem(choice.options[1])
choice.open=false;tick(1.2)
assert(#choice.options==1 and capsuleItemsByOption[selectedCapsuleOption]=='guid-b')
assert(selectedCapsuleOption:find('$250',1,true),'updated item value not shown after close')
local before=itemCalls
settings.Selected.Rarity.rare=nil;settings.Selected.Rarity.common=true;capsuleTick()
assert(#choice.options==0 and itemCalls==before,'filter change unnecessarily queried inventory')
assert(capsuleDetails.Text:find('Quick Sell selections',1,true),'filtered-empty state was not distinguished')
settings.Selected.Rarity.common=nil;settings.Selected.Rarity.rare=true;capsuleTick()
assert(#choice.options==1 and itemCalls==before,'cached inventory did not follow filters')
assert(testing.CanvasPosition.Y==438)

serverSlot={ItemData=serverItems[1],Ready=false,EndsAt=now+50}
statusHook=function()
 statusHook=nil
 serverSlot={ItemData=serverItems[1],Ready=true}
 folder.SlotUpdated.OnClientEvent:Fire(1,serverSlot)
end
assert(refreshCapsuleStatus(false))
assert(capsuleState(capsuleSlot,now)=='ready','old status read overwrote a newer SlotUpdated')
local saved=capsuleSlot
folder.SlotUpdated.OnClientEvent:Fire(1,nil)
assert(capsuleSlot==saved and capsuleStatusDirty,'malformed update erased the last slot')
itemHook=function()
 itemHook=nil
 serverItems={{guid='guid-c',ItemId='1',Value=500}}
 folder.CycleRolled.OnClientEvent:Fire('unknown event schema')
end
assert(not refreshCapsuleItems(false,false))
assert(capsuleItemsCache==nil and capsuleItemsDirty,'stale inventory read was committed')
tick(3.2)
assert(capsuleItemsByOption[selectedCapsuleOption]=='guid-c','invalidated inventory never recovered')

before=itemCalls
itemHook=function() task.wait(.4) end
task.spawn(function() refreshCapsuleItems(false,false) end)
task.spawn(function() refreshCapsuleItems(false,false) end)
tick(.2);assert(itemCalls==before+1 and capsuleItemsBusy,'parallel item requests escaped the busy guard')
tick(.4);itemHook=nil;assert(not capsuleItemsBusy)

serverSlot={Empty=true};folder.SlotUpdated.OnClientEvent:Fire(1,serverSlot)
actions['Place Selected Item']()
assert(placeCalls==1 and #choice.options==0 and capsuleState(capsuleSlot,now)=='running','place did not update status and item list')
serverSlot.Ready=true;folder.SlotUpdated.OnClientEvent:Fire(1,serverSlot)
actions['Collect Capsule Slot 1']()
assert(collectCalls==1 and #choice.options==1 and capsuleState(capsuleSlot,now)=='empty','collect did not update status and item list')
local noticeCount=#notices
itemHook=function() error('temporary inventory failure') end
assert(not refreshCapsuleItems(false,false) and not capsuleItemsBusy)
itemHook=nil
assert(#notices==noticeCount,'automatic failure spammed notifications')
visible(root,false)
before=itemCalls;local statusBefore=statusCalls
folder.TierMutated.OnClientEvent:Fire()
tick(12)
assert(itemCalls==before and statusCalls==statusBefore,'minimized hub kept polling')
visible(root,true);tick(.3)
assert(itemCalls==before+1 and statusCalls==statusBefore+1,'restore did not refresh stale data')
serverItems={['1']={ItemData={UUID='nested-guid',ItemId='1',Value=750}}}
assert(refreshCapsuleItems(false,false))
assert(capsuleItemsByOption[selectedCapsuleOption]=='nested-guid','string array index replaced the nested item GUID')
local priorOptions=choice.options
local priorPlaceCalls=placeCalls
statusHook=function() task.wait(.6) end
itemHook=function() task.wait(.6) end
task.spawn(function() actions['Place Selected Item']() end)
task.spawn(function() refreshCapsuleItems(false,false) end)
tick(.2);gui.Parent=nil;tick(.7)
assert(placeCalls==priorPlaceCalls and not capsuleActionBusy,'closing the hub during validation still placed an item')
assert(choice.options==priorOptions and not capsuleItemsBusy,'late response updated a destroyed picker')
HubDestroyed=true;tick(1.1)
assert(capsuleState({ItemData={},EndsAt=now-1},now)=='unknown','timer alone announced a ready item')
print('PASS capsule live refresh: initial catalog delay, open picker loading, live options, visibility, polling, filters, stable GUIDs, stale responses, busy guards, actions and events')
'''
# Use the actual shared resolver so nested ItemData/GUID fixtures exercise its
# production behavior instead of a simplified inventory mock.
resolve_start=source.index('function Engine.Resolve(')
resolve_end=source.index('local function exclusiveMarker(',resolve_start)
resolver=source[resolve_start:resolve_end].replace('function Engine.Resolve(', 'function engine.Resolve(', 1)
test=test.replace('local filtersLoaded=true',resolver+'\nlocal filtersLoaded=true',1)
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp)/'capsule-refresh.luau'
    path.write_text(test)
    subprocess.run([sys.argv[1], str(path)], check=True)
