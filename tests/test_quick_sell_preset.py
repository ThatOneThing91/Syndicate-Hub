"""Exercise the Quick Sell Preset toggle, catalog refresh and restoration in Luau.

python tests/test_quick_sell_preset.py /path/to/luau [--decoded source.lua]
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
setup = block(" local isQuickSell=filterName=='Quick Sell'", ' local layoutWidth=500')
controls = block(' local modeButton=button(', '\n for _,group in ipairs(groups) do\n  local block=newBlock(52)')
catalog = block(' local function loadCatalog()', '\n local function readInventorySafety()')
preset = block("  section(target,'QUICK SELL HELPERS')", "  action(target,'Restore X-removed items'")

harness = engine + """
local filterName='Quick Sell'
local sharedQuickSellFilterContext,quickSellModeSetter,quickSellModeGetter
local resizeHooks,refreshButton={},{Activated={}}
local function connect(signal,fn) signal.fire=fn end
local function noop() end
local refreshPreview,layoutFilter,buildOptions,section=noop,noop,noop,noop
local UDim2,Color3,accent={new=noop,fromOffset=noop},{fromRGB=noop},{Lerp=noop}
local newBlock,label=noop, function() return {} end
local wearable,apply
local function button(_,text)
 local control={Text=text,Activated={}}
 if text=='OFF' then wearable=control end
 return control
end
local function toggle(_,name,_,default,fn)
 assert(name=='Quick Sell Preset' and not default)
 apply=fn
end
local gui,diagnosticText,diagnosticStatus={Parent=true},{},{}
local function notify() error(diagnosticText.Text) end
local task={spawn=function(fn) fn() end}

-- Only the selected groups in the report define the preset. Other live
-- mutations on individual items must remain unselected.
local events="absolute zero, acid, black ice, bulletproof, burnt, camo, candy cane, caustic, chamoy, christmas lights, clockwork, cranberry crush, deep fried, encrypted, festive, fortified, frostbitten, frozen, gingerbread, gobbler's gold, gravy, gummy, icicle, jestered, northern lights, nuclear, pickle jar, pickled, polished brass, radioactive, red nosed, redacted, seized, senescence, shocked, snowballed, snowflake, spicy, steam, swampy, vaulted, warforged, wet, whipped cream, whiteout, woven, wrapped"
local regular="amethyst, ancient, antique, aquamarine, artifact, broken, carnelian, emerald, gem, hologram, lapis, mint, morganite, onyx, perfect, police, pure, quest, rainbow, ruby, sapphire, secret, spotless, titanium, void"
local function definitions(csv)
 local rows={}
 for _,name in ipairs(string.split(csv,', ')) do table.insert(rows,{Name=name}) end
 return rows
end
local modules={
 Items={{Name='Tea Potion',Category='Food',Rarity='Rare'},{Rarity='Legendary'},{Rarity='Mythical'},
  [945]={Name='Access Card',Category='Tool',Rarity='Rare'},
  [936]={Name='Business Bowler',Category='Accessories',Rarity='Rare'}},
 MutatorModule={
  EventMutations=definitions('Frozen, Broken, Falling Leaves, Spellbound'),
  Mutations=definitions('Broken, Frozen, dirty, mastery, tiny, silver, gold, Falling Leaves, Spellbound'),
 },
 EnergyDrinks={},
}
table.insert(modules.MutatorModule.EventMutations,{Name='Old Test',Retired=true})
table.insert(modules.MutatorModule.Mutations,{Name='Wrapped',Available=false})
function modules:FindFirstChild(name) return self[name] end
local game={GetService=function() return {WaitForChild=function() return modules end} end}
local function require(module) return module end
""" + setup + controls + catalog + preset + """
local function expect(group,csv)
 local selected=table.clone(settings.Selected[group])
 if csv then
  for _,name in ipairs(string.split(csv,', ')) do
   assert(selected[name],group..' missing '..name)
   selected[name]=nil
  end
 end
 assert(not next(selected),group..' unexpected '..tostring(next(selected)))
end
local function checkPreset()
 assert(settings.Mode=='Keep Selected' and modeButton.Text==settings.Mode)
 assert(settings.AllowAccessories==false and wearable.Text=='OFF')
 expect('Event Mutations',events)
 expect('Mutations',regular)
 expect('Rarity','exclusive, legendary, mythical')
 expect('Consumables')
end
local function checkManual()
 assert(settings.Mode=='Sell Selected' and modeButton.Text==settings.Mode)
 assert(settings.AllowAccessories==true and wearable.Text=='ON')
 expect('Event Mutations','frozen')
 expect('Mutations','broken, dirty')
 expect('Rarity','rare')
 expect('Consumables','1')
end
local function refresh()
 refreshButton.Activated.fire()
 assert(loaded and not loading)
 for group,csv in pairs({['Event Mutations']=events,Mutations=regular}) do
  local names={}
  for _,row in ipairs(options[group]) do
   assert(not names[row.key],group..' repeats '..row.key)
   names[row.key]=true
  end
  assert(not names['falling leaves'] and not names.spellbound and not names['old test'],group..' lists old events')
  assert(not names[group=='Mutations' and 'frozen' or 'broken'],group..' mixes categories')
  for _,name in ipairs(string.split(csv,', ')) do assert(names[name],group..' omits '..name) end
 end
end

wearable.Activated.fire()
assert(settings.AllowAccessories)
settings.Selected['Event Mutations']={frozen=true,['falling leaves']=true}
settings.Selected.Mutations={broken=true,dirty=true,spellbound=true}
settings.Selected.Rarity={rare=true}
settings.Selected.Consumables={['1']=true}
apply(true)
checkPreset()
settings.Selected.Mutations.dirty=true
settings.Selected['Event Mutations'].wrapped=nil
refresh()
checkPreset()
assert(table.find(catalog.HiddenMutations,'old test') and table.find(catalog.HiddenMutations,'falling leaves'))
assert(not table.find(catalog.HiddenMutations,'wrapped'))

-- Evaluate the actual rules with overlapping tags and independent protections.
local function decision(id,tags,status,rarity)
 local result,reason=Engine.Evaluate({ItemId=id,Mutations=tags,Rarity=rarity},catalog,settings,'example')
 assert(result==status,result..' '..tostring(reason))
end
decision(945,{'Mastery','Candy Cane'},'Keep')
decision(945,{'Dirty','Broken'},'Keep')
decision(945,{'Gold','Onyx'},'Keep')
decision(945,{'Mastery','Silver'},'Keep','Mythical')
decision(945,{'Mastery','Silver'},'Would sell')
decision(945,{'Dirty','Tiny'},'Would sell')
decision(945,{'Unknown Test'},'Unknown')
decision(936,{'Mastery'},'Protected')
decision(1,{},'Protected')
apply(false)
checkManual()

-- Loading the other preset must not mix its selections into Quick Sell.
apply(true)
resizeHooks.__quickSellPreset2Setter(true)
checkPreset()
refresh()
checkPreset()
resizeHooks.__quickSellPreset2Setter(false)
checkPreset()
apply(false)
checkManual()
resizeHooks.__quickSellPreset2Setter(true)
apply(true)
checkPreset()
apply(false)
assert(settings.Mode=='Keep Selected' and settings.Selected.Mutations.dirty)
assert(not settings.Selected['Event Mutations']['falling leaves'])
resizeHooks.__quickSellPreset2Setter(false)
checkManual()
print('Quick Sell Preset toggle, refresh and restoration passed')
"""

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'quick-sell-preset.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
