"""Exercise actual grading discovery, worker, controller, UI and preset code.

python tests/test_grading_sources.py /path/to/luau [protected-build]
python tests/test_grading_sources.py /path/to/luau --decoded /path/to/source.lua

Roblox transport, UI primitives and time are mocked. The source filter,
grading worker, Include Truck Items callback and preset controller are not.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau = sys.argv[1]
if len(sys.argv) > 2 and sys.argv[2] == '--decoded':
    source = Path(sys.argv[3]).read_text()
else:
    build = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / 'StorageHunters'
    wrapper = build.read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte - key[i % len(key)] - (i + 1) % 251) % 256 for i, byte in enumerate(raw)).decode()

begin = source.index('local GradingEvents = ')
end = source.index('TrackConnection(ThisHubInstance.TestsExtraTabButton.Activated', begin)
backend = source[begin:end]
backend = backend[:backend.rfind('\nend)')]
begin = source.index("toggle(target,'Include Truck Items'")
end = source.index("section(target,'GRADING STATUS')", begin)
controls = source[begin:end]
begin = source.index('-- Isolate preset controller locals')
end = source.index('end -- End isolated automation preset controller scope', begin)
presets = source[begin:end] + 'end\n'
begin = source.index('    local suffixes = {K = 1e3')
end = source.index('    local function currentSnapshot(', begin)
amount_parser = 'do\n' + source[begin:end] + '\nend\n'
begin = source.index('ThisHubInstance.SetGradingMinimumValue = function(raw)')
end = source.index('\n\ntask.spawn(function()', begin)
minimum_setter = source[begin:end] + '\n'
begin = source.index('-- Safe item metadata.')
end = source.index('-- End safe item metadata.', begin)
safe_metadata = source[begin:end] + '\n'

harness = r'''
local function copy(value)
 if type(value)~='table' then return value end
 local result={};for key,child in pairs(value) do result[key]=copy(child) end;return result
end
local function entry(guid,source,vehicleGUID,id)
 return {guid=guid,source=source,vehicleGUID=vehicleGUID,data={ItemId=id or '101'}}
end
local function make(options)
 options=options or {}
 local now=100
 local jobs={}
 local task={}
 local os={clock=function() return now end}
 local function schedule(fn,wake,...)
  local args=table.pack(...)
  local job={thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end),wake=wake}
  table.insert(jobs,job);return job
 end
 function task.spawn(fn,...) return schedule(fn,now,...) end
 function task.defer(fn,...) return schedule(fn,now,...) end
 function task.delay(seconds,fn,...) return schedule(fn,now+seconds,...) end
 function task.wait(seconds) return coroutine.yield(seconds or .016) end
 local function pump(seconds)
  now+=seconds or .05
  local ready=jobs;jobs={}
  for _,job in ipairs(ready) do
   if job.wake<=now then
    local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
    if coroutine.status(job.thread)~='dead' then job.wake=now+(delay or 0);table.insert(jobs,job) end
   else table.insert(jobs,job) end
  end
 end
 local function runFor(seconds)
  local untilAt=now+seconds;while now<untilAt do pump(math.min(.05,untilAt-now)) end
 end
 local function untilDone(predicate,seconds)
  local untilAt=now+(seconds or 10)
  while now<untilAt do if predicate() then return end;pump() end
  assert(predicate(),'grading fixture timed out')
 end
 local function node(name,class,parent)
  local object={Name=name,ClassName=class,Parent=parent,children={}}
  if parent then parent.children[name]=object end
  function object:IsA(kind) return self.ClassName==kind end
  function object:FindFirstChild(child) return self.children[child] end
  function object:WaitForChild(child) return self:FindFirstChild(child) end
  return object
 end
 local ReplicatedStorage=node('ReplicatedStorage','ReplicatedStorage')
 local events=node('Events','Folder',ReplicatedStorage)
 local grading=node('Grading','Folder',events)
 local modules=node('Modules','Folder',ReplicatedStorage)
 local itemModule=node('Items','ModuleScript',modules)
 local mutatorModule=node('MutatorModule','ModuleScript',modules)
 local definitions=options.definitions or {['101']={Name='Inventory Painting',Rarity='Rare',BasePrice=100},
  ['102']={Name='Truck Sculpture',Rarity='Epic',BasePrice=500},
  ['201']={Name='Steel Safe',Rarity='Rare',BasePrice=500,IsSafe=true},
  ['202']={Name='Small Safe',Rarity='Rare',BasePrice=100,IsSafe=true},
  ['203']={Name='Luxury Safe',Rarity='Epic',BasePrice=500,IsSafe=true}}
 local priceCalls={}
 local pricing={}
 if not options.noPricing then
  function pricing:CalculatePriceForEntry(base,record)
   table.insert(priceCalls,{base=base,record=copy(record)})
   if options.price then return options.price(base,record) end
   if record.PriceError then error('item value unavailable') end
   if record.PriceUnknown then return nil end
   return base*(record.Multiplier or 1)
  end
 end
 local function require(module)
  if module==itemModule then return definitions end
  if module==mutatorModule then return pricing end
  error('unexpected module required')
 end
 local workspace={GetServerTimeNow=function() return now end}
 local State={GradingIncludeTruckItems=options.includeTruck==true,
  GradingMinimumValueEnabled=options.minimumEnabled==true,GradingMinimumValue=options.minimum or 0,
  AutoOpenGradedSafes=options.prioritySafes==true}
 local HubDestroyed=false
 local ThisHubInstance={State=State,TestsExtraPage={},InventoryRevision=0}
'''+amount_parser+minimum_setter+safe_metadata+r'''
 function ThisHubInstance.Destroy() HubDestroyed=true end
 local backendButtons={}
 local function New(class,properties,parent)
  local object=node(class,class,parent and parent.children and parent or nil)
  for key,value in pairs(properties or {}) do object[key]=value end
  return object
 end
 local function CreateActionButton(_,text,callback)
  local button={Text=text,callback=callback};backendButtons[text]=button;return button
 end
 local function Corner() end
 local UDim2={new=function() return {} end,fromOffset=function() return {} end}
 local UDim={new=function() return {} end}
 local Color3={fromRGB=function(...) return {...} end}
 local DarkerBackground={}
 local Enum={Font={Gotham='Gotham',GothamBold='GothamBold',Code='Code'},
  TextXAlignment={Left='Left'},TextYAlignment={Top='Top'}}
 local warnings={}
 local function warn(message) table.insert(warnings,tostring(message)) end
 local records={}
 local slots={}
 local unlocked=options.unlocked or 1
 local blockedInventory=false
 local blockedStart=false
 local inventoryFailure=false
 local inventoryResponse=nil
 local startResult=true
 local afterStart
 local calls={inventory=0,inventoryPending=0,starts={},state=0,reveal={},claim={}}
 local function remote(name,callback)
  local object=node(name,'RemoteFunction',grading)
  function object:InvokeServer(...) return callback(...) end
  return object
 end
 remote('GetGradableItems',function()
  calls.inventory+=1;calls.inventoryPending+=1
  local snapshot=copy(inventoryResponse or {items=records})
  while blockedInventory do task.wait(.05) end
  task.wait(.05);calls.inventoryPending-=1
  if inventoryFailure then error('inventory read failed') end
  return snapshot
 end)
 remote('GetSlotState',function()
  calls.state+=1
  return {unlockedCount=unlocked,slots=copy(slots)}
 end)
 remote('StartGrading',function(...)
  local args=table.pack(...)
  local request={slot=args[1],guid=args[2],source=args[3],vehicleGUID=args[4],args=args,at=now}
  table.insert(calls.starts,request)
  local result=startResult
  if afterStart then afterStart(request) end
  while blockedStart do task.wait(.05) end
  task.wait(.05)
  if result~=false and not (type(result)=='table' and (result.success==false or result.Success==false)) then
   slots[request.slot]={ItemGUID=request.guid,StartTime=now,RequiredDuration=10000,Source=request.source}
   for index=#records,1,-1 do
    local record=records[index]
    if (record.guid or record.Guid)==request.guid then table.remove(records,index) end
   end
  end
  return result
 end)
 remote('CollectGrade',function(slot)
  table.insert(calls.reveal,slot);return true
 end)
 remote('ClaimGradedItem',function(slot)
  table.insert(calls.claim,slot);slots[slot]=nil;return true
 end)
 local function installBackend()
'''+backend+r'''
  return ThisHubInstance.GradingController
 end
 local notices={}
 local previewRefreshes=0
 local toggleSetters={}
 local toggleValues={}
 local toggleCalls={}
 local minimumBox
 local function installControls()
  local Backend=ThisHubInstance
  local target={}
  local function notify(message) table.insert(notices,message) end
  local function refreshPreview() previewRefreshes+=1 end
  local rowSpecs={}
  local muted,ink={},{}
  local function row()
   local value={};rowSpecs[value]={};return value
  end
  local function make(class,properties)
   local object=properties or {}
   if class=='TextBox' then
    object.FocusLost={}
    minimumBox=object
   end
   return object
  end
  local function tint(object) return object end
  local function connect(event,callback) event.callback=callback end
  local function toggle(_,name,_,default,callback)
   assert(type(default)=='boolean','toggle default must be boolean')
   assert(type(callback)=='function','toggle callback missing')
   toggleValues[name]=default
   toggleSetters[name]=function(value)
    if toggleValues[name]==value then return true end
    toggleValues[name]=value;table.insert(toggleCalls,{name=name,value=value});callback(value);return true
   end
  end
'''+controls+r'''
 end
 installControls()
 local applyAutomationPreset,applyAutomationPreset2
 local function installPresets(pending1,pending2)
  local resizeHooks={}
  local offerThreshold=20
  local function shopOfferThresholdSetter(value) offerThreshold=value end
  local function quickSellModeGetter() return 'Grade fixture' end
  local function quickSellModeSetter() return true end
  local function notify(message) table.insert(notices,message) end
  local pendingAutomationPreset=pending1
  local pendingAutomationPreset2=pending2
  for _,name in ipairs({'Auto Bid','Pause Auction','Lost & Found Unloader','Instant Unload','Auto Open Safes',
   'Auto Wash','Auto Repair','Auto Collect Museum Gift','Auto Shop Offers','Quick Sell Preset',
   'Jump Button 1.5x Size','Auto Collect Daily Rewards'}) do
   toggleSetters[name]=function(value) table.insert(toggleCalls,{name=name,value=value});return true end
  end
'''+presets+r'''
 end
 installPresets(options.pending1,options.pending2)
 local controller
 if not options.delayBackend then controller=installBackend() end
 return {
  add=function(record) table.insert(records,record);ThisHubInstance.InventoryRevision+=1 end,
  addSilent=function(record) table.insert(records,record) end,
  enable=function(value) assert(controller,'backend not installed');return controller:SetEnabled(value) end,
  include=function(value) assert(controller,'backend not installed');return controller:SetIncludeTruckItems(value) end,
  uiInclude=function(value) return toggleSetters['Include Truck Items'](value) end,
  minimumEnabled=function(value) return controller:SetMinimumValueEnabled(value) end,
  minimum=function(value) return controller:SetMinimumValue(value) end,
  uiMinimumEnabled=function(value) return toggleSetters['Minimum Grading Value'](value) end,
  uiMinimum=function(raw) minimumBox.Text=raw;minimumBox.FocusLost.callback();return minimumBox.Text end,
  minimumText=function() return minimumBox.Text end,
  prioritySafes=function(value) State.AutoOpenGradedSafes=value==true end,
  included=function() return State.GradingIncludeTruckItems==true end,
  mode=function(value) return controller:SetMode(value) end,
  matcher=function(callback) return controller:SetMatcher(callback) end,
  controller=function() return controller end,
  previews=function() return previewRefreshes end,
  install=function() controller=installBackend();return controller end,
  button=function(name) assert(backendButtons[name],'missing grading button '..name).callback() end,
  preset1=function(value) applyAutomationPreset(value) end,
  preset2=function(value) applyAutomationPreset2(value) end,
  pump=pump,runFor=runFor,untilDone=untilDone,
  blockInventory=function(value) blockedInventory=value end,
  blockStart=function(value) blockedStart=value end,
  inventoryFailure=function(value) inventoryFailure=value end,
  inventoryResponse=function(value) inventoryResponse=value end,
  startResult=function(value) startResult=value end,
  afterStart=function(value) afterStart=value end,
  occupy=function(slot,guid,remaining) slots[slot]={ItemGUID=guid,StartTime=now,RequiredDuration=remaining or 0,Source='Vehicle'} end,
  close=function() ThisHubInstance.Destroy() end,
  calls=calls,state=State,toggleCalls=toggleCalls,toggleValues=toggleValues,notices=notices,warnings=warnings,
  definitions=definitions,priceCalls=priceCalls,
 }
end
local count=0
local failures={}
local function test(name,callback)
 local ok,err=pcall(callback)
 if ok then count+=1;print('PASS '..name)
 else table.insert(failures,name..': '..tostring(err));print('FAIL '..name..': '..tostring(err)) end
end
local function checkStart(request,guid,source,vehicleGUID)
 assert(request.guid==guid and request.source==source and request.vehicleGUID==vehicleGUID,'StartGrading transport identity/source changed')
 assert(request.args.n==4,'StartGrading argument arity changed')
end

test('Grade All defaults to explicit inventory only',function()
 local e=make({unlocked=3})
 e.add(entry('truck','Vehicle','truck-guid'));e.add(entry('inventory','Inventory'))
 e.add(entry('missing',nil));e.add(entry('unknown','Storage'))
 assert(not e.included() and not e.controller():GetIncludeTruckItems())
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==1,'default grading included cargo or unknown origin')
 checkStart(e.calls.starts[1],'inventory','Inventory',nil)
end)
test('inventory metadata aliases normalize only for filtering and preserve transport spelling',function()
 local e=make({unlocked=2})
 e.add({Guid='aliased',Source=' InVenTory ',VehicleGUID='',Data={ItemId='101'}})
 e.add(entry('normal','Inventory'))
 e.enable(true);e.untilDone(function() return #e.calls.starts==2 end)
 checkStart(e.calls.starts[1],'aliased',' InVenTory ','')
 checkStart(e.calls.starts[2],'normal','Inventory',nil)
end)
test('truck opt-in preserves original source and every supported vehicle GUID alias',function()
 for _,field in ipairs({'vehicleGUID','VehicleGUID','vehicleGuid','VehicleGuid'}) do
  local e=make();local item=entry(field,'Vehicle',nil,'102');item[field]='vehicle-'..field;e.add(item)
  e.include(true);e.enable(true);e.untilDone(function() return #e.calls.starts==1 end)
  checkStart(e.calls.starts[1],field,'Vehicle','vehicle-'..field)
 end
end)
test('inventory-only rejects conflicting source aliases and hidden vehicle metadata',function()
 local e=make({unlocked=3})
 e.add(entry('cargo-marked-inventory','Inventory','truck-guid'))
 e.add({guid='empty-mask',source='Inventory',vehicleGUID='',VehicleGUID='truck-guid',data={ItemId='101'}})
 e.add({guid='source-conflict',source='Inventory',Source='Vehicle',data={ItemId='101'}})
 e.add({guid='false-alias',source='Inventory',Source=false,data={ItemId='101'}})
 e.add(entry('unknown-source','',nil));e.add(entry('missing-source',nil,nil))
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==0,'conflicting or missing metadata passed inventory-only policy')
end)
test('AllowsSource exposes the same conservative policy to previews',function()
 local e=make();local c=e.controller()
 assert(c:AllowsSource(entry('i','Inventory')))
 assert(not c:AllowsSource(entry('v','Vehicle','truck')))
 assert(not c:AllowsSource({source='Inventory',vehicleGUID='',VehicleGUID='truck'}))
 assert(not c:AllowsSource({source='Inventory',Source='Truck'}))
 assert(not c:AllowsSource({}))
 e.include(true)
 assert(c:AllowsSource(entry('v','Vehicle','truck')))
 assert(c:AllowsSource({}), 'opt-in changed prior eligible-entry origin behavior')
end)
test('Grade Selected custom matcher cannot bypass inventory-only source filtering',function()
 local e=make({unlocked=3});local matched={}
 e.add(entry('wanted-truck','Vehicle','truck'));e.add(entry('wanted-inventory','Inventory'));e.add(entry('other-inventory','Inventory'))
 e.mode('Grade Selected');e.matcher(function(item) matched[item.guid]=true;return item.guid:find('wanted',1,true)~=nil end)
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==1 and e.calls.starts[1].guid=='wanted-inventory')
 assert(not matched['wanted-truck'],'source filter ran after the custom matcher')
end)
test('Grade Selected opt-in includes matching truck items while retaining selected filter',function()
 local e=make({unlocked=3})
 e.add(entry('wanted-truck','Vehicle','truck'));e.add(entry('wanted-inventory','Inventory'));e.add(entry('other-truck','Vehicle','truck'))
 e.mode('Grade Selected');e.matcher(function(item) return item.guid:find('wanted',1,true)~=nil end)
 e.include(true);e.enable(true);e.runFor(4)
 assert(#e.calls.starts==2 and e.calls.starts[1].guid=='wanted-truck' and e.calls.starts[2].guid=='wanted-inventory')
end)
test('Grade Selected native rarity filter also respects source policy',function()
 local e=make({unlocked=3})
 e.add(entry('rare-inventory','Inventory',nil,'101'));e.add(entry('rare-truck','Vehicle','truck','101'))
 e.add(entry('epic-inventory','Inventory',nil,'102'))
 e.mode('Grade Selected');e.button('[ ] Rare');e.enable(true);e.runFor(4)
 assert(#e.calls.starts==1 and e.calls.starts[1].guid=='rare-inventory')
end)
test('disabling truck inclusion during inventory RPC filters the returned snapshot',function()
 local e=make();e.add(entry('truck','Vehicle','truck'));e.include(true);e.blockInventory(true);e.enable(true)
 e.untilDone(function() return e.calls.inventoryPending>0 end)
 e.include(false);e.blockInventory(false);e.runFor(3)
 assert(#e.calls.starts==0,'old inventory request retained opt-in after it was disabled')
end)
test('enabling truck inclusion during inventory RPC applies current policy',function()
 local e=make();e.add(entry('truck','Vehicle','truck'));e.blockInventory(true);e.enable(true)
 e.untilDone(function() return e.calls.inventoryPending>0 end)
 e.include(true);e.blockInventory(false);e.untilDone(function() return #e.calls.starts==1 end)
 checkStart(e.calls.starts[1],'truck','Vehicle','truck')
end)
test('toggle off after first rejected start prevents remaining cached truck candidates',function()
 local e=make({unlocked=1});e.add(entry('truck-one','Vehicle','one'));e.add(entry('truck-two','Vehicle','two'))
 e.include(true);e.startResult(false);e.blockStart(true);e.enable(true)
 e.untilDone(function() return #e.calls.starts==1 end)
 e.include(false);e.blockStart(false);e.runFor(3)
 assert(#e.calls.starts==1,'second truck was sent from a prefiltered stale candidate list')
end)
test('toggle off between grading slots leaves subsequent truck items alone',function()
 local e=make({unlocked=3})
 e.add(entry('inventory-first','Inventory'));e.add(entry('truck-second','Vehicle','truck'));e.add(entry('inventory-third','Inventory'))
 e.include(true);e.afterStart(function(request) if request.guid=='inventory-first' then e.include(false) end end)
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==2 and e.calls.starts[1].guid=='inventory-first' and e.calls.starts[2].guid=='inventory-third')
end)
test('disabling cargo does not interrupt reveal and claim of an already occupied truck slot',function()
 local e=make();e.occupy(1,'already-started-truck',0);e.add(entry('next-truck','Vehicle','truck'))
 e.include(false);e.enable(true);e.untilDone(function() return #e.calls.claim==1 end);e.runFor(2)
 assert(#e.calls.reveal==1 and #e.calls.claim==1 and #e.calls.starts==0)
end)
test('turning Auto Grading off or destroying hub during inventory yield prevents starts',function()
 for _,mode in ipairs({'off','destroy'}) do
  local e=make();e.add(entry('inventory','Inventory'));e.blockInventory(true);e.enable(true)
  e.untilDone(function() return e.calls.inventoryPending>0 end)
  if mode=='off' then e.enable(false) else e.close() end
  e.blockInventory(false);e.runFor(3)
  assert(#e.calls.starts==0,mode..' allowed a late grading start')
 end
end)
test('UI toggle defaults off and persists choice before controller initialization',function()
 local e=make({delayBackend=true})
 assert(e.toggleValues['Include Truck Items']==false and not e.included())
 e.uiInclude(true);assert(e.included())
 local c=e.install();assert(c:GetIncludeTruckItems(),'backend initialization erased early UI choice')
 e.add(entry('truck','Vehicle','truck'));e.enable(true);e.untilDone(function() return #e.calls.starts==1 end)
 e.uiInclude(false);assert(not c:GetIncludeTruckItems(),'UI callback did not update live controller')
 assert(e.previews()==2,'source toggle did not refresh displayed eligible items')
end)
test('Preset1 enables truck inclusion before auto grading and disables both again',function()
 local e=make();e.add(entry('truck','Vehicle','truck'));e.preset1(true)
 assert(e.included() and e.controller():GetEnabled())
 local includeAt,gradingAt
 for index,call in ipairs(e.toggleCalls) do
  if call.name=='Include Truck Items' and call.value then includeAt=index end
  if call.name=='Auto Grading' and call.value then gradingAt=index end
 end
 assert(includeAt and gradingAt and includeAt<gradingAt,'Preset1 started grading before enabling cargo')
 e.untilDone(function() return #e.calls.starts==1 end)
 e.preset1(false);assert(not e.included() and not e.controller():GetEnabled())
end)
test('Preset2 alone never enables truck inclusion or grading',function()
 local e=make();e.preset2(true);e.runFor(2)
 assert(not e.included() and not e.controller():GetEnabled())
 for _,call in ipairs(e.toggleCalls) do assert(call.name~='Include Truck Items' and call.name~='Auto Grading') end
end)
test('Preset1 removal clears cargo even while independent Preset2 remains enabled',function()
 local e=make();e.preset1(true);e.preset2(true);e.preset1(false)
 assert(not e.included() and not e.controller():GetEnabled(),'Preset2 accidentally retained Preset1 cargo behavior')
end)
test('pending Preset1 selection preserves truck choice through delayed backend load',function()
 local e=make({delayBackend=true,pending1=true})
 assert(e.included(),'pending preset did not execute actual truck toggle callback')
 local c=e.install();assert(c:GetIncludeTruckItems(),'late controller lost pending preset source selection')
end)
test('minimum grading value defaults off and leaves legacy grading eligible',function()
 local e=make({unlocked=2,noPricing=true})
 assert(not e.state.GradingMinimumValueEnabled and not e.controller():GetMinimumValueEnabled())
 assert(e.state.GradingMinimumValue==0 and e.controller():GetMinimumValue()==0)
 assert(e.toggleValues['Minimum Grading Value']==false and e.minimumText()=='0')
 e.add(entry('legacy-unknown-value','Inventory',nil,'missing'))
 assert(e.controller():AllowsValue(entry('unknown','Inventory',nil,'missing')))
 e.enable(true);e.untilDone(function() return #e.calls.starts==1 end)
 assert(e.calls.starts[1].guid=='legacy-unknown-value')
end)
test('Grade All applies an inclusive minimum to real calculated item values',function()
 local e=make({unlocked=3,definitions={
  ['101']={Name='Below',BasePrice=499999},['102']={Name='Equal',BasePrice=500000},['103']={Name='Above',BasePrice=500001}}})
 assert(e.minimum('500k'));e.minimumEnabled(true)
 e.add(entry('below','Inventory',nil,'101'));e.add(entry('equal','Inventory',nil,'102'));e.add(entry('above','Inventory',nil,'103'))
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==2 and e.calls.starts[1].guid=='equal' and e.calls.starts[2].guid=='above')
 assert(e.controller():GetMode()=='Grade All','value gate changed grading mode')
 local snapshot=e.controller():GetSnapshot()
 assert(snapshot.minimumValueEnabled==true and snapshot.minimumValue==500000)
end)
test('value calculation merges mutation metadata and preserves the original entry',function()
 local e=make({price=function(base,data)
  assert(base==100 and data.ItemId=='101' and data.Quality=='outer' and data.Multiplier==5000)
  assert(data.Mutators[1]=='Gold' and data.source=='Inventory')
  return base*data.Multiplier
 end})
 local item=entry('mutated','Inventory');item.Multiplier=1;item.Quality='outer'
 item.data.Multiplier=5000;item.data.Mutators={'Gold'}
 assert(e.controller():GetItemValue(item)==500000)
 assert(item.Multiplier==1 and item.ItemId==nil,'value calculation mutated the source entry')
 assert(e.minimum('500,000'));e.minimumEnabled(true)
 assert(e.controller():AllowsValue(item))
 e.add(item);e.enable(true);e.untilDone(function() return #e.calls.starts==1 end)
 checkStart(e.calls.starts[1],'mutated','Inventory',nil)
end)
test('all supported nested item schemas use definition base price and merged metadata',function()
 local e=make()
 for _,field in ipairs({'data','Data','item','Item','ItemData'}) do
  local item={guid=field,source='Inventory',Multiplier=2}
  item[field]={ItemId='102',Multiplier=3}
  assert(e.controller():GetItemValue(item)==1500,field..' did not merge nested value metadata')
 end
 assert(e.controller():GetItemValue({ItemId='101',Multiplier=4})==400)
end)
test('unknown base value or failed mutation pricing is skipped even at minimum zero',function()
 local e=make({unlocked=6,minimumEnabled=true})
 local missing=entry('missing-definition','Inventory',nil,'unknown');missing.data.Value=999999;missing.Price=999999
 local failed=entry('calculator-error','Inventory');failed.data.PriceError=true
 local unknown=entry('calculator-unknown','Inventory');unknown.data.PriceUnknown=true
 local badNested=entry('bad-schema','Inventory');badNested.data='broken'
 e.definitions['103']={Name='Missing base',Price=999999}
 local noBase=entry('missing-base','Inventory',nil,'103');noBase.BasePrice=999999
 for _,item in ipairs({missing,failed,unknown,badNested,noBase}) do
  assert(e.controller():GetItemValue(item)==nil and not e.controller():AllowsValue(item))
  e.add(item)
 end
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==0,'unknown item value was treated as zero or a guessed value')
 local absent=make({minimumEnabled=true,noPricing=true})
 absent.add(entry('no-module-pricing','Inventory'));absent.enable(true);absent.runFor(3)
 assert(#absent.calls.starts==0,'missing calculator fell back to base price')
end)
test('nonfinite or negative base and calculated prices never pass the enabled gate',function()
 for _,value in ipairs({-1,math.huge,0/0}) do
  local base=make({minimumEnabled=true,definitions={['101']={BasePrice=value}}})
  assert(base.controller():GetItemValue(entry('bad-base','Inventory'))==nil)
  local calculated=make({minimumEnabled=true,price=function() return value end})
  assert(not calculated.controller():AllowsValue(entry('bad-result','Inventory')))
 end
 local zero=make({minimumEnabled=true,definitions={['101']={BasePrice=0}}})
 assert(zero.controller():GetItemValue(entry('free','Inventory'))==0)
 assert(zero.controller():AllowsValue(entry('free','Inventory')),'known zero price rejected at zero minimum')
end)
test('Grade Selected matcher cannot bypass minimum value or source selection',function()
 local e=make({unlocked=4,minimumEnabled=true,minimum=500})
 e.mode('Grade Selected');e.matcher(function(item) return item.guid:find('wanted',1,true)~=nil end)
 e.add(entry('wanted-low','Inventory',nil,'101'));e.add(entry('wanted-high','Inventory',nil,'102'))
 e.add(entry('other-high','Inventory',nil,'102'));e.add(entry('wanted-truck','Vehicle','truck','102'))
 e.enable(true);e.runFor(3)
 assert(#e.calls.starts==1 and e.calls.starts[1].guid=='wanted-high')
 e.include(true);e.untilDone(function() return #e.calls.starts==2 end)
 checkStart(e.calls.starts[2],'wanted-truck','Vehicle','truck')
 assert(e.controller():GetMode()=='Grade Selected')
end)
test('native selected rarity and minimum value must both match',function()
 local e=make({unlocked=3,minimumEnabled=true,minimum=200})
 e.mode('Grade Selected');e.button('[ ] Rare')
 local changed=entry('rare-mutated','Inventory',nil,'101');changed.data.Multiplier=2
 e.add(entry('rare-low','Inventory',nil,'101'));e.add(changed);e.add(entry('epic-high','Inventory',nil,'102'))
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==1 and e.calls.starts[1].guid=='rare-mutated')
end)
test('amount changed during inventory RPC applies to the returned snapshot',function()
 local e=make({minimumEnabled=true,minimum=100})
 e.add(entry('now-too-low','Inventory',nil,'102'));e.blockInventory(true);e.enable(true)
 e.untilDone(function() return e.calls.inventoryPending>0 end)
 assert(e.minimum(501));e.blockInventory(false);e.runFor(3)
 assert(#e.calls.starts==0,'old inventory RPC retained stale minimum')
end)
test('enabling or disabling value filter during inventory RPC uses current policy',function()
 for _,enabled in ipairs({false,true}) do
  local e=make({minimumEnabled=not enabled,minimum=500})
  e.add(entry('low','Inventory'));e.blockInventory(true);e.enable(true)
  e.untilDone(function() return e.calls.inventoryPending>0 end)
  e.minimumEnabled(enabled);e.blockInventory(false);e.runFor(3)
  assert((#e.calls.starts==0)==enabled,'current minimum toggle ignored')
 end
end)
test('rejected start followed by threshold change blocks remaining cached candidates',function()
 local e=make({minimumEnabled=true,minimum=100})
 e.add(entry('first','Inventory'));e.add(entry('second','Inventory'))
 e.startResult(false);e.blockStart(true);e.enable(true)
 e.untilDone(function() return #e.calls.starts==1 end)
 assert(e.minimum(101));e.blockStart(false);e.runFor(3)
 assert(#e.calls.starts==1,'cached candidate bypassed updated threshold after rejection')
end)
test('filter enabled after first rejected start blocks remaining cached low-value items',function()
 local e=make({minimum=101})
 e.add(entry('first','Inventory'));e.add(entry('second','Inventory'))
 e.startResult(false);e.blockStart(true);e.enable(true)
 e.untilDone(function() return #e.calls.starts==1 end)
 e.minimumEnabled(true);e.blockStart(false);e.runFor(3)
 assert(#e.calls.starts==1,'enabling filter did not protect cached grading candidates')
end)
test('rejected start refreshes item values before trying another candidate',function()
 local e=make({minimumEnabled=true,minimum=500})
 local second=entry('second-mutated','Inventory');second.data.Multiplier=5
 e.add(entry('first-rejected','Inventory',nil,'102'));e.add(second)
 e.startResult(false)
 e.afterStart(function(request)
  if request.guid=='first-rejected' then second.data.Multiplier=1 end
 end)
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts>0 and e.calls.starts[1].guid=='first-rejected')
 assert(e.calls.inventory>=2,'rejected grading start did not refresh item snapshot')
 for _,request in ipairs(e.calls.starts) do
  assert(request.guid~='second-mutated','stale mutation value sent the next cached item for grading')
 end
end)
test('threshold changed between slots prevents subsequent low-value starts',function()
 local e=make({unlocked=3,minimumEnabled=true,minimum=100})
 e.add(entry('first','Inventory'));e.add(entry('second-low','Inventory'));e.add(entry('third-high','Inventory',nil,'102'))
 e.afterStart(function(request) if request.guid=='first' then e.minimum(500) end end)
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==2 and e.calls.starts[1].guid=='first' and e.calls.starts[2].guid=='third-high')
end)
test('minimum value never interrupts revealing and claiming occupied grading slots',function()
 local e=make({minimumEnabled=true,minimum=1e12})
 e.occupy(1,'already-started-low-truck',0);e.add(entry('next-low','Inventory'))
 e.enable(true);e.untilDone(function() return #e.calls.claim==1 end);e.runFor(2)
 assert(#e.calls.reveal==1 and #e.calls.claim==1 and #e.calls.starts==0)
end)
test('amount textbox accepts raw suffix/comma formats and restores invalid input',function()
 local e=make({delayBackend=true})
 assert(e.uiMinimum('500k')=='500000' and e.state.GradingMinimumValue==500000)
 assert(e.uiMinimum('500,000')=='500000')
 assert(e.uiMinimum('$1.5m')=='1500000')
 for _,invalid in ipairs({'','-1','1,00','not money','1e6'}) do
  assert(e.uiMinimum(invalid)=='1500000' and e.state.GradingMinimumValue==1500000,'invalid textbox value committed')
 end
 assert(#e.notices==5,'invalid input did not report validation')
 e.uiMinimumEnabled(true)
 assert(e.state.GradingMinimumValueEnabled and e.toggleValues['Minimum Grading Value'])
 local c=e.install()
 assert(c:GetMinimumValueEnabled() and c:GetMinimumValue()==1500000,'late controller erased early UI settings')
 e.uiMinimumEnabled(false);assert(not c:GetMinimumValueEnabled())
 assert(e.previews()==5,'valid value/toggle changes did not refresh eligible preview')
 assert(e.minimum('500k') and c:GetMinimumValue()==500000)
 assert(not e.minimum('invalid') and c:GetMinimumValue()==500000)
end)
test('safe grading priority defaults off and ordinary safe opening does not reorder grading',function()
 local e=make({unlocked=3})
 e.state.AutoOpenSafes=true
 e.add(entry('normal-first','Inventory'));e.add(entry('safe-second','Inventory',nil,'201'));e.add(entry('normal-third','Inventory',nil,'102'))
 e.enable(true);e.untilDone(function() return #e.calls.starts==3 end)
 assert(e.calls.starts[1].guid=='normal-first' and e.calls.starts[2].guid=='safe-second' and e.calls.starts[3].guid=='normal-third')
end)
test('graded-safe mode stably prioritizes eligible safes without excluding normal items',function()
 local e=make({unlocked=3,prioritySafes=true})
 e.add(entry('normal-first','Inventory'));e.add(entry('safe-first','Inventory',nil,'201'))
 e.add(entry('normal-second','Inventory',nil,'102'));e.add(entry('safe-second','Inventory',nil,'203'))
 e.enable(true);e.untilDone(function() return #e.calls.starts==3 end)
 assert(e.calls.starts[1].guid=='safe-first' and e.calls.starts[2].guid=='safe-second' and e.calls.starts[3].guid=='normal-first')
end)
test('safe priority resolves outer item ID when nested data contains only metadata',function()
 local e=make({unlocked=2,prioritySafes=true,minimumEnabled=true,minimum=500})
 e.add(entry('normal-first','Inventory',nil,'102'))
 e.add({guid='outer-safe',source='Inventory',ItemId='201',data={Grade='A',Multiplier=2}})
 e.enable(true);e.untilDone(function() return #e.calls.starts==2 end)
 assert(e.calls.starts[1].guid=='outer-safe' and e.calls.starts[2].guid=='normal-first')
 checkStart(e.calls.starts[1],'outer-safe','Inventory',nil)
end)
test('safe priority preserves selected-item, source and minimum-value eligibility',function()
 local e=make({unlocked=3,prioritySafes=true,minimumEnabled=true,minimum=500})
 e.mode('Grade Selected');e.matcher(function(item) return item.guid:find('wanted',1,true)~=nil end)
 e.add(entry('wanted-normal','Inventory',nil,'102'));e.add(entry('other-safe','Inventory',nil,'201'))
 e.add(entry('wanted-low-safe','Inventory',nil,'202'));e.add(entry('wanted-truck-safe','Vehicle','truck','201'))
 e.add(entry('wanted-inventory-safe','Inventory',nil,'201'))
 e.enable(true);e.runFor(3)
 assert(#e.calls.starts==2 and e.calls.starts[1].guid=='wanted-inventory-safe' and e.calls.starts[2].guid=='wanted-normal')
 e.include(true);e.untilDone(function() return #e.calls.starts==3 end)
 checkStart(e.calls.starts[3],'wanted-truck-safe','Vehicle','truck')
end)
test('native rarity selection still excludes nonmatching safes from priority queue',function()
 local e=make({unlocked=3,prioritySafes=true})
 e.mode('Grade Selected');e.button('[ ] Rare')
 e.add(entry('rare-normal','Inventory'));e.add(entry('epic-safe','Inventory',nil,'203'));e.add(entry('rare-safe','Inventory',nil,'201'))
 e.enable(true);e.runFor(4)
 assert(#e.calls.starts==2 and e.calls.starts[1].guid=='rare-safe' and e.calls.starts[2].guid=='rare-normal')
end)
test('safe priority changes during inventory RPC use the current toggle',function()
 for _,priority in ipairs({false,true}) do
  local e=make({prioritySafes=not priority})
  e.add(entry('normal','Inventory'));e.add(entry('safe','Inventory',nil,'201'))
  e.blockInventory(true);e.enable(true);e.untilDone(function() return e.calls.inventoryPending>0 end)
  e.prioritySafes(priority);e.blockInventory(false);e.untilDone(function() return #e.calls.starts==1 end)
  assert(e.calls.starts[1].guid==(priority and 'safe' or 'normal'),'stale priority after inventory yield')
 end
end)
test('enabling safe priority after rejected start refreshes the cached queue',function()
 local e=make()
 e.add(entry('first-rejected','Inventory'));e.add(entry('normal-second','Inventory'));e.add(entry('safe-third','Inventory',nil,'201'))
 e.startResult(false);e.blockStart(true);e.enable(true);e.untilDone(function() return #e.calls.starts==1 end)
 assert(e.calls.starts[1].guid=='first-rejected')
 e.prioritySafes(true);e.startResult(true);e.blockStart(false)
 e.untilDone(function() return #e.calls.starts>=2 end)
 assert(e.calls.inventory>=2 and e.calls.starts[2].guid=='safe-third','safe enable retained old candidate order')
end)
test('disabling safe priority after rejected start restores fresh normal ordering',function()
 local e=make({prioritySafes=true})
 e.add(entry('normal-first','Inventory'));e.add(entry('safe-rejected','Inventory',nil,'201'));e.add(entry('safe-second','Inventory',nil,'203'))
 e.startResult(false);e.blockStart(true);e.enable(true);e.untilDone(function() return #e.calls.starts==1 end)
 assert(e.calls.starts[1].guid=='safe-rejected')
 e.prioritySafes(false);e.startResult(true);e.blockStart(false)
 e.untilDone(function() return #e.calls.starts>=2 end)
 assert(e.calls.inventory>=2 and e.calls.starts[2].guid=='normal-first','safe disable retained priority cached queue')
end)
test('safe opening preference alone never enables auto grading',function()
 local e=make()
 e.add(entry('safe','Inventory',nil,'201'));e.prioritySafes(true);e.runFor(3)
 assert(not e.controller():GetEnabled() and #e.calls.starts==0 and e.calls.inventory==0)
end)
test('empty grading checks once per pass then waits for new inventory',function()
 local e=make({unlocked=3});e.enable(true);e.runFor(9)
 assert(e.calls.inventory==1 and e.calls.state==1,'empty slots repeatedly queried the same eligible inventory')
 e.add(entry('new-item','Inventory'));e.untilDone(function() return #e.calls.starts==1 end,1)
end)
test('missed inventory event still recovers on grading fallback',function()
 local e=make();e.enable(true);e.runFor(2);e.addSilent(entry('missed-event','Inventory'))
 e.untilDone(function() return #e.calls.starts==1 end,10)
end)
test('grading uses occupied timer deadlines without early claim requests',function()
 local e=make();e.occupy(1,'timer-item',7);e.enable(true);e.runFor(6.9)
 assert(e.calls.state<=2 and #e.calls.claim==0 and #e.calls.reveal==0)
 e.untilDone(function() return #e.calls.claim==1 end,2)
end)
test('grading read errors retry instead of masquerading as empty inventory',function()
 local e=make();e.inventoryFailure(true);e.enable(true);e.runFor(3)
 assert(e.calls.inventory>=2 and #e.calls.starts==0)
 e.inventoryFailure(false);e.add(entry('recovered','Inventory'))
 e.untilDone(function() return #e.calls.starts==1 end,1)
end)
assert(#failures==0,table.concat(failures,'\n'))
print('PASS '..count..' actual grading source, value, lifecycle, UI and preset scenarios')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'grading_sources.luau'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
