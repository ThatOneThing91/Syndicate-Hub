"""Exercise actual Quick Sell wearable decisions, safety reads, UI and sale batches.

python tests/test_quick_sell_wearables.py /path/to/luau [--decoded source.lua]
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) > 2:
    assert sys.argv[2] == '--decoded' and len(sys.argv) == 4
    source = Path(sys.argv[3]).read_text()
else:
    wrapper = (Path(__file__).resolve().parents[1] / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i,b in enumerate(raw)).decode()


def block(start, end):
    at = source.index(start)
    return source[at:source.index(end, at+len(start))]


engine = block('local Engine={}', '-- Expose the Quick Sell mode only')
safety = block(' local function readInventorySafety()', '\n local reading=false')
eligibility = block('  local function eligibleGuids()', '\n  local function refreshPawnRate()')
seller = block('  local function sellMatching(reason)', "\n  toggle(target,'Pawn rate trigger'")
toggle = block('  local accessoriesBlock=newBlock(', '\n end\n for _,group in ipairs(groups)')
favorite_join = block('  for guid,item in pairs(data) do\n', '\n  inventory=data;refreshPreview()')

harness = r'''
local GUID='11111111-1111-1111-1111-111111111111'
local OTHER='22222222-2222-2222-2222-222222222222'
local function clone(value)
 if type(value)~='table' then return value end
 local result={};for k,v in pairs(value) do result[k]=clone(v) end;return result
end
'''+engine+r'''
local function setup(category)
 local catalog={Items={['100']={Name='Soft Cap',Category=category or 'Accessories',Rarity='Rare'},
  ['200']={Name='Vase',Category='Decoration',Rarity='Rare'}},
  Consumables={},EventNames={frozen=true},MutationNames={mint=true}}
 local settings={Mode='Sell Selected',AllowAccessories=false,AccessoryState={},WornItems={},
  Selected={Consumables={},['Event Mutations']={},Mutations={},Rarity={rare=true}}}
 return catalog,settings
end
local cases=0
local function test(name,fn) fn();cases+=1;print('PASS '..name) end
local function decision(data,catalog,settings,guid)
 return Engine.Evaluate(data,catalog,settings,guid or GUID)
end

test('accessory permission remains subordinate to both filter modes and every selection group',function()
 for _,mode in ipairs({'Sell Selected','Keep Selected'}) do
  for _,group in ipairs({'Rarity','Mutations','Event Mutations'}) do
   for _,match in ipairs({false,true}) do
    local catalog,settings=setup()
    settings.Mode=mode;settings.AllowAccessories=true;settings.AccessoryState[GUID]=false
    settings.Selected={Consumables={},['Event Mutations']={},Mutations={},Rarity={}}
    local data={ItemId='100'}
    if group=='Rarity' then settings.Selected.Rarity.legendary=true;data.Rarity=match and 'Legendary' or 'Rare'
    elseif group=='Mutations' then settings.Selected.Mutations.mint=true;data.Mutations=match and {'mint'} or {}
    else settings.Selected['Event Mutations'].frozen=true;data.Mutations=match and {'frozen'} or {} end
    local expected=(mode=='Sell Selected' and match) or (mode=='Keep Selected' and not match)
    local status=decision(data,catalog,settings)
    assert(status==(expected and 'Would sell' or 'Keep'),mode..' '..group..' '..tostring(match)..': '..status)
    settings.AllowAccessories=false
    assert(decision(data,catalog,settings)=='Protected','OFF let a wearable through filters')
   end
  end
 end
end)

test('wearable category aliases and item metadata obey the same OFF and ON filter gates',function()
 for _,metadata in ipairs({{Category='Accessories'},{Category='accessories'},
  {Category='Accessory'},{Category='Wearable'},{Category='Wearables'},{category='wearables'},
  {ItemType='Wearable'}}) do
  local catalog,settings=setup();catalog.Items['100'].Category=nil
  for k,v in pairs(metadata) do catalog.Items['100'][k]=v end
  local data={ItemId='100',Equipped=false}
  assert(decision(data,catalog,settings)=='Protected','unrecognized wearable bypassed OFF')
  settings.AllowAccessories=true
  assert(decision(data,catalog,settings)=='Would sell','unequipped wearable could not enter matching sale')
  settings.Selected.Rarity={legendary=true}
  assert(decision(data,catalog,settings)=='Keep','ON bypassed nonmatching selected filters')
 end
 local catalog,settings=setup('Decoration')
 assert(decision({ItemId='100',ItemType='Wearable',Equipped=false},catalog,settings)=='Protected')
 assert(decision({Category='Wearable',data={ItemId='100',Category='Decoration',Equipped=false}},catalog,settings)=='Protected',
  'nested ordinary category erased outer wearable classification')
end)

test('wearables with no selections or unknown mutation data do not sell',function()
 for _,mode in ipairs({'Sell Selected','Keep Selected'}) do
  local catalog,settings=setup();settings.AllowAccessories=true;settings.Mode=mode
  settings.AccessoryState[GUID]=false;settings.Selected.Rarity={}
  assert(decision({ItemId='100'},catalog,settings)=='Keep','empty filter selection sold wearable')
  settings.Selected.Rarity.rare=true
  assert(decision({ItemId='100',Mutations={'unrecognized-effect'}},catalog,settings)=='Unknown')
 end
end)

test('equipped worn favorite and unknown-status wearables stay protected with permission ON',function()
 local catalog,settings=setup();settings.AllowAccessories=true
 assert(decision({ItemId='100'},catalog,settings)=='Protected','unknown equipment status was treated as unequipped')
 settings.AccessoryState[GUID]=true
 assert(decision({ItemId='100',Equipped=false},catalog,settings)=='Protected','false item flag overrode worn GUID')
 settings.AccessoryState[GUID]=false;settings.WornItems['100']=true
 assert(decision({ItemId='100',Equipped=false},catalog,settings)=='Protected','unidentified worn duplicate lost protection')
 settings.WornItems={}
 for _,data in ipairs({{ItemId='100',Equipped=true},{ItemId='100',IsEquipped=true},
  {ItemId='100',Worn=true},{ItemId='100',isWorn=true},
  {ItemId='100',Favorite=true},{Equipped=true,data={ItemId='100',Equipped=false}}}) do
  assert(decision(data,catalog,settings)=='Protected','positive worn/favorite evidence bypassed protection')
 end
end)

test('unrelated items and hard protections keep their original filter behavior',function()
 local catalog,settings=setup()
 assert(decision({ItemId='200'},catalog,settings)=='Would sell','accessory OFF blocked ordinary decoration')
 catalog.Items['100'].Name='Fishing Rod';settings.AllowAccessories=true;settings.AccessoryState[GUID]=false
 assert(decision({ItemId='100'},catalog,settings)=='Protected','wearable permission bypassed protected item type')
 catalog.Items['100'].Name='Soft Cap';catalog.Consumables['100']=true
 assert(decision({ItemId='100'},catalog,settings)=='Protected','wearable permission bypassed consumable protection')
 assert(decision({ItemId='missing'},catalog,settings)=='Unknown')
end)

local function readSafety(full,accessories,fail)
 local player={Character={GetDescendants=function() return accessories or {} end}}
 local game={GetService=function(_,service)
  assert(service=='ReplicatedStorage')
  return {Events={Inventory={GetPlayerInventory={InvokeServer=function()
   if fail then error('inventory read unavailable') end
   return full
  end}}}}
 end}
'''+safety+r'''
 return readInventorySafety()
end
local function accessory(attributes)
 return {IsA=function(_,class) return class=='Accessory' end,
  GetAttribute=function(_,key) return attributes[key] end}
end

test('inventory GUID aliases retain explicit unequipped state through item wrappers',function()
 for _,key in ipairs({'guid','Guid','UUID','GUID','UniqueId'}) do
  for _,wrapped in ipairs({false,true}) do
   local row=wrapped and {data={ItemId='100',Equipped=false}} or {ItemId='100',Equipped=false}
   row[key]=GUID
   local states=readSafety({items={row}})
   assert(states[GUID]==false,'inventory row lost unequipped state: '..key..' wrapped='..tostring(wrapped))
   local catalog,settings=setup();settings.AllowAccessories=true;settings.AccessoryState=states
   assert(decision({ItemId='100'},catalog,settings)=='Would sell','verified unequipped row remained blocked')
  end
 end
 local states=readSafety({items={[GUID]={data={ItemId='100',Equipped=false}}}})
 assert(states[GUID]==false,'dictionary GUID was lost inside item wrapper')
end)

test('positive equipment evidence wins over conflicting false flags across wrappers and character',function()
 for _,row in ipairs({{guid=GUID,Equipped=false,data={ItemId='100',Worn=true}},
  {guid=GUID,Worn=true,data={ItemId='100',Equipped=false}},
  {Guid=GUID,data={ItemId='100',isEquipped=1}},
  {Guid=GUID,data={ItemId='100',EquippedSlot='Head'}}}) do
  local states=readSafety({items={row}})
  assert(states[GUID]==true,'equipped evidence was erased by wrapper')
 end
 local states=readSafety({items={{guid=GUID,data={ItemId='100',Equipped=false}}}},
  {accessory({UUID=GUID,ItemId='100'})})
 assert(states[GUID]==true,'inventory false erased character-worn GUID')
end)

test('known worn GUID protects only that copy while unidentified worn accessories remain conservative',function()
 local inventory={items={{guid=GUID,data={ItemId='100',Equipped=false}},
  {guid=OTHER,data={ItemId='100',Equipped=false}}}}
 local states,worn=readSafety(inventory,{accessory({UUID=GUID,ItemId='100'})})
 local catalog,settings=setup();settings.AllowAccessories=true
 settings.AccessoryState=states;settings.WornItems=worn
 assert(decision({ItemId='100'},catalog,settings,GUID)=='Protected')
 assert(decision({ItemId='100'},catalog,settings,OTHER)=='Would sell','known worn copy blocked every unequipped duplicate')
 states,worn=readSafety(inventory,{accessory({ItemId='100'})})
 settings.AccessoryState=states;settings.WornItems=worn
 assert(decision({ItemId='100'},catalog,settings,OTHER)=='Protected','unidentified character wearable lost conservative protection')
end)

test('missing inventory status never invents unequipped state and favorites remain associated with GUID',function()
 local states=readSafety({items={{guid=GUID,data={ItemId='100'}}}})
 assert(states[GUID]==nil)
 states=readSafety(nil,{},true);assert(states[GUID]==nil)
 local _,_,favorites=readSafety({items={{guid=GUID,data={ItemId='100',Favorite=true}}}})
 assert(favorites[GUID]==true,'nested favorite was detached from its item GUID')
 for _,row in ipairs({{guid=GUID,Favorite=true,data={ItemId='100',Favorite=false}},
  {guid=GUID,Favorite=false,data={ItemId='100',Favorite=true}}}) do
  local _,_,f=readSafety({items={row}})
  assert(f[GUID]==true,'false wrapper flag erased favorite evidence')
 end
end)

test('invalid or conflicting character GUIDs retain catalog-level worn protection',function()
 for _,attributes in ipairs({{UUID='not-an-item-guid',ItemId='100'},
  {UUID=GUID,Guid=OTHER,ItemId='100'}}) do
  local states,worn=readSafety({items={{guid=OTHER,data={ItemId='100',Equipped=false}}}},
   {accessory(attributes)})
  local catalog,settings=setup();settings.AllowAccessories=true
  settings.AccessoryState=states;settings.WornItems=worn
  assert(decision({ItemId='100'},catalog,settings,OTHER)=='Protected',
   'invalid character identity authorized a possibly worn duplicate')
 end
end)

test('mixed-case GUIDs identify the same worn copy without protecting an unequipped duplicate',function()
 local lower='aabbccdd-1122-3344-5566-aabbccddeeff'
 local upper=lower:upper()
 local states,worn=readSafety({items={{guid=lower,data={ItemId='100',Equipped=false}},
  {guid=OTHER,data={ItemId='100',Equipped=false}}}},
  {accessory({UUID=upper,Guid=lower,ItemId='100'})})
 local catalog,settings=setup();settings.AllowAccessories=true
 settings.AccessoryState=states;settings.WornItems=worn
 for _,guid in ipairs({lower,upper}) do
  assert(decision({ItemId='100',Equipped=false},catalog,settings,guid)=='Protected',
   'GUID case difference hid character-worn state')
  assert(not Engine.SelectionMatch({ItemId='100'},catalog,settings,guid),
   'normalized safety map lost grading worn protection')
 end
 assert(decision({ItemId='100'},catalog,settings,OTHER)=='Would sell',
  'case-equivalent GUID aliases were misclassified as ambiguous catalog-only identity')
 assert(Engine.ItemGuid({UUID=upper,Guid=lower},upper)==lower)
end)

test('conflicting dictionary and explicit GUIDs never authorize an unequipped association',function()
 local lower='aabbccdd-1122-3344-5566-aabbccddeeff'
 local states=readSafety({items={[lower]={guid=OTHER,data={ItemId='100',Equipped=false}}}})
 assert(states[lower]==nil and states[OTHER]==nil,'ambiguous inventory identity was accepted as unequipped')
 assert(Engine.ItemGuid({guid=OTHER},lower)==nil,'dictionary UUID conflict was silently ignored')
 local catalog,settings=setup();settings.AllowAccessories=true;settings.AccessoryState=states
 assert(decision({ItemId='100'},catalog,settings,lower)=='Protected')
 assert(decision({ItemId='100'},catalog,settings,OTHER)=='Protected')
end)

test('actual pawn snapshot joins favorites across GUID case without changing sale IDs',function()
 local lower='aabbccdd-1122-3344-5566-aabbccddeeff'
 local upper=lower:upper()
 local _,_,favorites=readSafety({items={{guid=lower,data={ItemId='100',Favorite=true}}}})
 local data={[upper]={ItemId='100',Equipped=false}}
'''+favorite_join+r'''
 assert(data[upper] and data[upper].Favorite==true and data[lower]==nil,
  'favorite join lost protection or rewrote the outbound pawn GUID')
 local catalog,settings=setup();settings.AllowAccessories=true
 assert(decision(data[upper],catalog,settings,upper)=='Protected')
end)

test('actual accessory toggle changes permission without overwriting mode or selected filters',function()
 local catalog,settings=setup();settings.Mode='Keep Selected'
 local selected=settings.Selected;local rarity=selected.Rarity
 local controls,refreshes={},0
 local UDim2={new=function() return {} end,fromOffset=function() return {} end}
 local Color3={fromRGB=function() return {} end}
 local muted={};local accent={Lerp=function() return {} end}
 local function newBlock() return {} end
 local function label(_,text,props) return props end
 local function button(_,text,props) props.Text=text;props.Activated={};table.insert(controls,props);return props end
 local function connect(signal,fn) signal.fn=fn end
 local function refreshPreview() refreshes+=1 end
'''+toggle+r'''
 assert(not settings.AllowAccessories and #controls==1 and controls[1].Text=='OFF')
 controls[1].Activated.fn()
 assert(settings.AllowAccessories and controls[1].Text=='ON' and refreshes==1)
 assert(settings.Mode=='Keep Selected' and settings.Selected==selected and selected.Rarity==rarity and rarity.rare)
 controls[1].Activated.fn()
 assert(not settings.AllowAccessories and controls[1].Text=='OFF' and refreshes==2)
 assert(settings.Mode=='Keep Selected' and settings.Selected==selected and selected.Rarity==rarity)
end)

local function saleFixture(change)
 local catalog,settings=setup();settings.AllowAccessories=true
 local inventory,server,calls={},{},{}
 for i=1,205 do
  local guid=string.format('item-%03d',i)
  server[guid]={ItemId='100',Equipped=false};settings.AccessoryState[guid]=false
 end
 local manualSaleExclusions={}
 local function isProtectedThanksgivingFood() return false end
 local function readFreshInventory()
  inventory=clone(server);return true
 end
 local game={GetService=function(_,service)
  assert(service=='ReplicatedStorage')
  return {Events={Pawn={SellItems={InvokeServer=function(_,batch)
   assert(#batch>0,'empty sale batch was sent')
   table.insert(calls,clone(batch))
   for _,guid in ipairs(batch) do
    assert(server[guid],'stale or duplicated sale GUID')
    server[guid]=nil
   end
   return {success=true,sold=#batch,totalEarned=#batch}
  end}}}}
 end}
 local now=100
 local os={clock=function() return now end}
 local gui={Parent=true}
 local task={spawn=function(fn) fn() end,wait=function(delay)
  now+=delay or .01
  if #calls==1 and change then local fn=change;change=nil;fn(settings,manualSaleExclusions,server,gui) end
 end}
 local selling,loaded,lastSale=false,true,-math.huge
 local function notify() end
'''+eligibility+seller+r'''
 sellMatching('Manual')
 return calls,server,settings
end

test('actual sale worker rechecks wearable permission before every batch',function()
 local calls,remaining=saleFixture(function(settings) settings.AllowAccessories=false end)
 assert(#calls==1 and #calls[1]==200,'OFF after first batch still sold cached wearables')
 local count=0;for _ in pairs(remaining) do count+=1 end;assert(count==5)
end)

test('actual sale worker rechecks changed filter selections and manual exclusions before every batch',function()
 for _,mode in ipairs({'selection','exclusion','empty','keep-selected'}) do
  local calls,remaining=saleFixture(function(settings,excluded)
   if mode=='selection' then settings.Selected.Rarity={legendary=true}
   elseif mode=='empty' then settings.Selected.Rarity={}
   elseif mode=='keep-selected' then settings.Mode='Keep Selected'
   else for i=201,205 do excluded[string.format('item-%03d',i)]=true end end
  end)
  assert(#calls==1 and #calls[1]==200,'cached queue bypassed changed '..mode)
  local count=0;for _ in pairs(remaining) do count+=1 end;assert(count==5)
 end
end)

test('newly equipped or favorited wearables are reread before later batches',function()
 for _,flag in ipairs({'Equipped','Favorite'}) do
  local calls,remaining=saleFixture(function(_,_,server)
   for _,data in pairs(server) do data[flag]=true end
  end)
  assert(#calls==1 and #calls[1]==200,'fresh '..flag..' flag was ignored by later batch')
  local count=0;for _ in pairs(remaining) do count+=1 end;assert(count==5)
 end
end)

test('closing the hub between sale batches prevents subsequent requests',function()
 local calls,remaining=saleFixture(function(_,_,_,gui) gui.Parent=nil end)
 assert(#calls==1 and #calls[1]==200,'destroyed hub sent another sale batch')
 local count=0;for _ in pairs(remaining) do count+=1 end;assert(count==5)
end)

test('unchanged eligible filters still sell all permitted wearable copies',function()
 local calls,remaining=saleFixture()
 assert(#calls==2 and #calls[1]==200 and #calls[2]==5 and next(remaining)==nil)
end)

print('PASS '..cases..' Quick Sell wearable groups')
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'quick-sell-wearables.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
