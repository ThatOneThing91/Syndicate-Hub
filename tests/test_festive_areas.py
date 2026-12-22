"""Run the real Christmas/Advent routing helpers with isolated world fixtures.

Usage: python test_festive_areas.py /path/to/luau /path/to/decoded-source.lua
"""
from pathlib import Path
import subprocess
import sys
import tempfile
from seasonal_source import read_source

source = read_source(sys.argv[2] if len(sys.argv)>2 else None)


def block(start, end):
    first = source.index(start)
    return source[first:source.index(end, first)]


rules = block('local AreaAuctions = {', '\nlocal AreaNames = {')
naming = block('ThisHubInstance.GetAuctionDropName = function(', '\nlocal function GetGarageEntry(')
scan = block('ThisHubInstance.ScanFarmAuctions = function(', '\nThisHubInstance.FindFarmableAuction = function(')
pickup = block('ThisHubInstance.GetPickupAuctionArea = function(', '\nThisHubInstance.VisitPickupLostFound = function(')
teleport = block('local function TeleportToSelectedLostFound(', '\nThisHubInstance.GetLostFoundArea = function(')
storage = block('ThisHubInstance.GetLostFoundStorageArea = function(', '\nlocal function CheckLostAndFound(')

harness = r'''
local function fixture()
    local methods = {}
    local function node(name, class, parent)
        local result = setmetatable({Name=name, ClassName=class, Parent=parent, children={}}, {__index=methods})
        if parent then table.insert(parent.children, result) end
        return result
    end
    function methods:IsA(class)
        return self.ClassName==class or class=='BasePart' and self.ClassName=='Part'
    end
    function methods:GetChildren() return table.clone(self.children) end
    function methods:GetDescendants()
        local result={}
        for _, child in ipairs(self.children) do
            table.insert(result,child)
            for _, descendant in ipairs(child:GetDescendants()) do table.insert(result,descendant) end
        end
        return result
    end
    function methods:FindFirstChild(name, recursive)
        for _, child in ipairs(self.children) do if child.Name==name then return child end end
        if recursive then
            for _, child in ipairs(self.children) do
                local found=child:FindFirstChild(name,true)
                if found then return found end
            end
        end
    end
    function methods:FindFirstChildWhichIsA(class,recursive)
        for _, child in ipairs(self.children) do if child:IsA(class) then return child end end
        if recursive then
            for _, child in ipairs(self.children) do
                local found=child:FindFirstChildWhichIsA(class,true)
                if found then return found end
            end
        end
    end
    local workspace=node('Workspace','Workspace')
    local areas=node('Areas','Folder',workspace)
    local christmas=node('Christmas','Folder',areas)
    local box=node('Lost and Found Box','Part',christmas)
    box.CFrame=100
    node('LostFoundPrompt','ProximityPrompt',box)
    local debris=node('_Debris','Folder',workspace)
    local garages=node('Garages','Folder',debris)
    local root={CFrame=0,Position=0}
    local function GetRoot() return root end
    local function GetGaragesFolder() return garages end
    local function GetPlayerMoney() return 1000000 end
    local function GetGaragePrice(garage) return garage.price or 1,'cash' end
    local HubDestroyed=false
    local State={SelectedArea='Christmas',LostFoundUnloader=true,Farming=true}
    local RunIds={LostFound=1}
    local ThisHubInstance={
        IndexAuctionSerial=1,
        AuctionSnapshots={}, AuctionPriceHistory={}, AuctionPriceKinds={},
        GetPlayerAuctionNetWorth=function() return 1000000 end,
        GetGarageAuctionNetWorth=function() return nil end,
        IsOwnAuctionDrop=function() return true end,
        IsFarmGarageAvailable=function(garage) return garage.available~=false end,
        CheckAuctionFunds=function() return true end,
    }
    local task={wait=function() end}
    local Vector3={new=function() return 0 end}
__RULES__
__NAMING__
__SCAN__
__PICKUP__
__TELEPORT__
__STORAGE__
    return {
        hub=ThisHubInstance, state=State, areas=areas, christmas=christmas, box=box, root=root,
        garages=garages, node=node, lists=AreaAuctions,
        find=GetGarageByNameForArea, teleport=TeleportToSelectedLostFound,
    }
end
local count=0
local function test(name, callback) callback();count+=1;print('PASS '..name) end

test('exact Christmas and Advent auction names stay separate',function()
    local f=fixture()
    assert(#f.lists.Christmas==4 and #f.lists.Advent==25)
    for index=1,4 do
        local name='Christmas Garage '..index
        assert(f.lists.Christmas[index]==name)
        assert(f.hub.GetAuctionNameForArea('Christmas',name)==name)
        assert(f.hub.GetAuctionNameForArea('Advent',name)==nil)
    end
    for index=1,25 do
        local name='Advent Garage '..index
        assert(f.lists.Advent[index]==name)
        assert(f.hub.GetAuctionNameForArea('Advent',name)==name)
        assert(f.hub.GetAuctionNameForArea('Christmas',name)==nil)
    end
    for _, name in ipairs({'Christmas Garage 0','Christmas Garage 5','Christmas Garage 01',
        'Advent Garage 0','Advent Garage 26','Advent Garage 09','Thanksgiving Garage 1'}) do
        assert(f.hub.GetAuctionNameForArea('Christmas',name)==nil)
        assert(f.hub.GetAuctionNameForArea('Advent',name)==nil)
    end
end)
test('legacy Christmas world container still supplies only exact Advent garages',function()
    local f=fixture()
    local advent=f.node('Advent Garage 9','Model',f.christmas)
    local christmas=f.node('Christmas Garage 4','Model',f.christmas)
    f.node('Advent Garage 26','Model',f.christmas)
    f.node('Christmas Garage 5','Model',f.christmas)
    assert(f.find('Advent','Advent Garage 9')==advent)
    assert(f.find('Christmas','Christmas Garage 4')==christmas)
    assert(f.find('Christmas','Advent Garage 9')==nil)
    assert(f.find('Advent','Christmas Garage 4')==nil)
    local a=f.hub.ScanFarmAuctions('Advent',true)
    local c=f.hub.ScanFarmAuctions('Christmas',true)
    assert(#a.entries==1 and a.entries[1].garage==advent)
    assert(#c.entries==1 and c.entries[1].garage==christmas)
end)
test('shared live garage folder cannot mix holiday areas',function()
    local f=fixture()
    local advent=f.node('Advent Garage 25','Model',f.garages)
    local christmas=f.node('Christmas Garage 1','Model',f.garages)
    f.node('Thanksgiving Garage 4','Model',f.garages)
    assert(f.find('Advent','Advent Garage 25')==advent)
    assert(f.find('Christmas','Christmas Garage 1')==christmas)
    assert(f.find('Christmas','Advent Garage 25')==nil)
    local a=f.hub.ScanFarmAuctions('Advent',true)
    local c=f.hub.ScanFarmAuctions('Christmas',true)
    assert(#a.entries==1 and a.entries[1].garage==advent)
    assert(#c.entries==1 and c.entries[1].garage==christmas)
end)
test('explicit Advent world area has first lookup priority and both roots remain scannable',function()
    local f=fixture()
    local stale=f.node('Advent Garage 1','Model',f.christmas)
    local area=f.node('Advent','Folder',f.areas)
    local current=f.node('Advent Garage 1','Model',area)
    assert(f.find('Advent','Advent Garage 1')==current)
    local scanned=f.hub.ScanFarmAuctions('Advent',true)
    assert(#scanned.entries==2 and scanned.entries[1].garage==current)
    assert(scanned.entries[2].garage==stale)
end)
test('an empty streaming Advent folder cannot hide legacy Advent garage instances',function()
    local f=fixture()
    f.node('Advent','Folder',f.areas)
    local legacy=f.node('Advent Garage 17','Model',f.christmas)
    f.node('Christmas Garage 3','Model',f.christmas)
    assert(f.find('Advent','Advent Garage 17')==legacy)
    local scanned=f.hub.ScanFarmAuctions('Advent',true)
    assert(#scanned.entries==1 and scanned.entries[1].garage==legacy)
end)
test('world area appearance is resolved without stale root caching',function()
    local f=fixture()
    local old=f.node('Advent Garage 2','Model',f.christmas)
    assert(f.find('Advent','Advent Garage 2')==old)
    local area=f.node('Advent','Folder',f.areas)
    local current=f.node('Advent Garage 2','Model',area)
    assert(f.find('Advent','Advent Garage 2')==current)
end)
test('manual pickup area follows exact garage name before ancestor label',function()
    local f=fixture()
    local advent=f.node('Advent Garage 8','Model',f.christmas)
    assert(f.hub.GetPickupAuctionArea(advent)=='Advent')
    local adventArea=f.node('Advent','Folder',f.areas)
    local christmas=f.node('Christmas Garage 3','Model',adventArea)
    f.state.SelectedArea='Advent'
    assert(f.hub.GetPickupAuctionArea(christmas)=='Christmas')
end)
test('new Christmas Lost and Found uses the confirmed direct box',function()
    local f=fixture()
    local adventArea=f.node('Advent','Folder',f.areas)
    local adventBox=f.node('Lost and Found Box','Part',adventArea)
    adventBox.CFrame=200
    assert(f.teleport('Christmas',true))
    assert(f.root.CFrame==100 and f.hub.LostFoundDestination.area=='Christmas')
    assert(f.hub.GetLostFoundStorageArea('Christmas')=='Christmas')
    assert(f.hub.GetLostFoundStorageArea('Admin Event')=='Admin Storage')
end)
test('Advent cannot borrow the newly confirmed Christmas Lost and Found',function()
    local f=fixture()
    f.node('Advent Garage 8','Model',f.christmas)
    assert(not f.teleport('Advent',true))
    assert(f.root.CFrame==0 and not f.hub.LostFoundDestination)
    assert(f.teleport('Christmas',true))
    local destination=f.hub.LostFoundDestination
    assert(not f.teleport('Advent',true))
    assert(f.root.CFrame==100 and f.hub.LostFoundDestination==destination)
end)
test('separate Advent box preserves Advent movement and storage context',function()
    local f=fixture()
    local adventArea=f.node('Advent','Folder',f.areas)
    local adventBox=f.node('Lost and Found Box','Part',adventArea)
    adventBox.CFrame=200
    assert(f.teleport('Advent',true))
    assert(f.root.CFrame==200 and f.hub.LostFoundDestination.area=='Advent')
    assert(f.hub.GetLostFoundStorageArea('Advent')=='Advent')
    assert(f.state.SelectedArea=='Christmas')
end)
print('PASS '..count..' festive-area cases')
'''
for marker, text in (
    ('__RULES__', rules), ('__NAMING__', naming), ('__SCAN__', scan),
    ('__PICKUP__', pickup), ('__TELEPORT__', teleport), ('__STORAGE__', storage),
):
    harness = harness.replace(marker, text)
with tempfile.TemporaryDirectory(prefix='syndicate-festive-areas-') as directory:
    path = Path(directory) / 'festive_areas.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
