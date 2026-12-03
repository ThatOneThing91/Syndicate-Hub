"""Exercise drink identity, purchase dispatch and catalog-refresh recovery.
Run: python tests/test_drink_purchase.py /path/to/luau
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
def block(start, end):
    return source[source.index(start):source.index(end, source.index(start))]

helper = block('local drinkPurchaseCatalog=(function()', 'local function findDrinkCatalogRecord(')
purchase = block('local function runDrinkPurchase(', 'local function buySelectedDrinks(')
test = r'''
local function normalizedDrinkName(value)
 if type(value)~='string' then return nil end
 return value:lower():gsub('[^%w]','')
end
local function newResolver(items,drinks)
 local modules={Items=items,EnergyDrinks=drinks}
 function modules:FindFirstChild(name) return self[name] end
 local replicated={FindFirstChild=function(_,name) assert(name=='Modules');return modules end}
 local game={GetService=function(_,name) assert(name=='ReplicatedStorage');return replicated end}
 local require=function(object) return object end
'''+helper+r'''
 return drinkPurchaseCatalog
end
local function rush()
 return {id='auction-rush-potion',itemId='893',stockName='Auction Rush Potion',category='Energy'}
end
local function find(resolver,value,drink)
 return resolver.Find(value,drink,nil,{})
end
local resolver=newResolver({['893']={Name='Auction Rush Potion',EnergyDrinkId=7}}, {})
local potion=rush()
assert(resolver.Resolve(potion)=='7' and potion.id=='auction-rush-potion')
assert(resolver.Resolve({id='18'})=='18','existing shop IDs must stay unchanged')
assert(not find(resolver,{{Name='Auction Rush Potion',DrinkId='8'}},potion),'conflicting shop ID accepted')
assert(not find(resolver,{{Name='Different Potion',DrinkId='7'}},potion),'different named product accepted')
local row={Name='Auction Rush Potion',DrinkId='7',ItemId='893',Stock=2}
assert(find(resolver,{row},potion)==row)
assert(not find(resolver,{[7]={Stock=2}},potion),'array position treated as shop ID')
assert(find(resolver,{['7']={Stock=2}},potion),'known shop ID dictionary not matched')

resolver=newResolver({}, {})
potion=rush()
assert(not resolver.Resolve(potion),'missing definitions guessed an ID')
assert(find(resolver,{{Name='Auction Rush Potion',ItemId='893',Stock=1}},potion))
assert(not resolver.Resolve(potion),'ItemId was promoted to shop ID')
assert(not find(resolver,{{Name='Auction Rush Potion',Id='893'}},potion))
assert(not resolver.Resolve(potion),'ambiguous generic inventory Id was promoted')
assert(find(resolver,{{Name='Auction Rush Potion',DrinkId='7',Id='893'}},potion))
assert(resolver.Resolve(potion)=='7','explicit DrinkId should override inventory Id')

resolver=newResolver({}, {})
potion=rush()
assert(not find(resolver,{{Name='Auction Rush Potion',DrinkId='7',EnergyDrinkId='8'}},potion))
assert(not resolver.Resolve(potion),'conflicting explicit shop IDs accepted')
assert(not find(resolver,{{Name='Auction Rush Potion',DrinkId='7'},{Name='Auction Rush Potion',DrinkId='8'}},potion))
assert(not resolver.Resolve(potion),'conflicting catalog records accepted')
resolver=newResolver({}, {[1]={Name='Auction Rush Potion'}})
assert(not resolver.Resolve(rush()),'bare EnergyDrinks array index accepted')
resolver=newResolver({}, {['7']={Name='Auction Rush Potion',ItemId='893'}})
assert(resolver.Resolve(rush())=='7','named EnergyDrinks map did not resolve')
resolver=newResolver({}, {['7']={Name='Auction Rush Potion',DrinkId='8',EnergyDrinkId='9'}})
assert(not resolver.Resolve(rush()),'conflicting IDs fell back to dictionary key')
resolver=newResolver({}, {{Name='Auction Rush Potion',DrinkId='7'}, {Name='Auction Rush Potion',DrinkId='8'}})
assert(not resolver.Resolve(rush()),'duplicate conflicting definitions accepted')
resolver=newResolver({['893']={Name='Another Potion',EnergyDrinkId='7'}}, {})
assert(not resolver.Resolve(rush()),'changed inventory definition accepted')
resolver=newResolver({[893]={Name='Auction Rush Potion',EnergyDrinkId='7'}}, {})
assert(resolver.Resolve(rush())=='7','numeric inventory key unsupported')
print('PASS Auction Rush catalog identity: explicit mapping, inventory IDs, array indexes, conflicts and missing definitions')

local drinkPurchaseCatalog=newResolver({}, {})
local drinkAvailable,drinkBought={},{}
local notices={}
local notify=function(message) table.insert(notices,message) end
local updateDrinkStockFromBuyResult=function() end
local sent={}
local callback
local drinkBuyRemote={InvokeServer=function(_,id)
 table.insert(sent,id)
 if callback then callback() end
 return true
end}
'''+purchase+r'''
potion=rush()
assert(not runDrinkPurchase(potion,true) and #sent==0,'unresolved purchase reached server')
drinkPurchaseCatalog.Find({Name='Auction Rush Potion',DrinkId='7'},potion,nil,{})
callback=function() assert(not runDrinkPurchase(potion,false),'duplicate in-flight purchase allowed') end
assert(runDrinkPurchase(potion,false))
callback=nil
assert(#sent==1 and sent[1]=='7' and drinkBought[potion.id] and not potion.purchasing)
assert(not runDrinkPurchase(potion,false) and #sent==1,'already purchased restock bought twice')
assert(runDrinkPurchase({id='1',stockName='Luck Drink 1'},true) and sent[2]=='1')
drinkAvailable[potion.id]=false
assert(not runDrinkPurchase(potion,true) and #sent==2,'unavailable item purchased')
drinkAvailable[potion.id]=true
drinkBuyRemote.InvokeServer=function() error('temporary server failure') end
assert(not runDrinkPurchase(potion,true) and not potion.purchasing,'failed request left purchase stuck')
print('PASS purchase dispatch: resolved shop IDs only, no duplicate requests, availability and failed-request recovery')
'''
test += r'''
-- A restock can trigger buying before GetCatalog resolves the new potion's ID.
-- The completed refresh must retry that selection without another restock/toggle.
drinkPurchaseCatalog=newResolver({}, {})
potion=rush()
local drinkItems={potion}
local drinkSelected={[potion.id]=true}
local drinkAutoBuy=true
local drinkRestockVersion=1
local drinkPrice,drinkQuantity,catalogLoaded,catalogFetchSucceeded={},{},{},{}
local drinkCatalogState,drinkRefreshState
local refreshDrinkDropdown=function() end
local queued={}
local task={spawn=function(fn) table.insert(queued,fn) end,wait=function() end}
local function flush()
 while #queued>0 do table.remove(queued,1)() end
end
drinkAvailable={[potion.id]=true}
drinkBought={}
sent={}
drinkBuyRemote.InvokeServer=function(_,id) table.insert(sent,id);return true end
local drinkCatalogRemote={InvokeServer=function(_,category)
 if category=='Energy' then return {{Name='Auction Rush Potion',DrinkId='7',ItemId='893',Stock=2}} end
 return {}
end}
'''+block('local function collectDrinkNames(', 'local drinkPurchaseCatalog=(function()')+block('local function findDrinkCatalogRecord(', 'local function formatDrinkAmount(')+block('local function buySelectedDrinks(', 'local function onDrinkRestocked(')+r'''
buySelectedDrinks()
flush()
assert(#sent==0,'pre-catalog worker guessed the new shop ID')
refreshDrinkCatalogs()
flush()
assert(#sent==1 and sent[1]=='7','catalog completion did not resume the selected potion')
refreshDrinkCatalogs()
flush()
assert(#sent==1,'repeat catalog refresh duplicated an already purchased restock')
print('PASS asynchronous restock ordering: unresolved selection resumes after catalog refresh exactly once')
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)/'rush.luau'
    path.write_text(test)
    subprocess.run([sys.argv[1], str(path)], check=True)
