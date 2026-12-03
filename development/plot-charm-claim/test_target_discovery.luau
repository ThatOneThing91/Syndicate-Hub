local Discovery = require("./TargetDiscovery")

local function guid(number)
    return string.format("%08x-0000-4000-8000-%012x", number, number)
end

local function instance(class, name, parent, attributes)
    local object = {ClassName = class, Name = name, Parent = nil, children = {}, attributes = attributes or {}}
    function object:IsA(kind) return self.ClassName == kind end
    function object:GetAttribute(key) return self.attributes[key] end
    function object:GetChildren() return table.clone(self.children) end
    function object:GetDescendants()
        local result = {}
        local function walk(node)
            for _, child in ipairs(node.children) do result[#result + 1] = child;walk(child) end
        end
        walk(self)
        return result
    end
    function object:IsDescendantOf(root)
        local node = self.Parent
        while node do if node == root then return true end;node = node.Parent end
        return false
    end
    function object:FindFirstChild(wanted)
        for _, child in ipairs(self.children) do if child.Name == wanted then return child end end
    end
    function object:FindFirstChildOfClass(wanted)
        for _, child in ipairs(self.children) do if child.ClassName == wanted then return child end end
    end
    function object:GetFullName()
        return self.Parent and self.Parent:GetFullName().."."..self.Name or self.Name
    end
    function object:MoveTo(nextParent)
        if self.Parent then table.remove(self.Parent.children, table.find(self.Parent.children, self)) end
        self.Parent = nextParent
        if nextParent then nextParent.children[#nextParent.children + 1] = self end
    end
    object:MoveTo(parent)
    return object
end

local world = instance("Workspace", "Workspace")
local plots = instance("Folder", "_Plots", world)
local player = instance("Player", "Player")
player.UserId = 101
local owned = instance("Model", "PlotA", plots, {OwnerUserId = player.UserId})
local other = instance("Model", "PlotB", plots, {OwnerUserId = 202})
local stock = instance("Folder", "Stock", owned)
local nested = instance("Folder", "Upstairs", stock)
local organizer = instance("Model", "DisplayGroup", nested)
local function gavel(parent, number, roll, extras)
    local attributes = {ItemId = "gavel-definition", CharmItemId = "1455", CharmRoll = roll, TrophyUid = guid(number)}
    for key, value in pairs(extras or {}) do attributes[key] = value end
    return instance("Model", "PlacedGavel"..number, parent, attributes)
end

local weak = gavel(stock, 3, 1.5)
local tie = gavel(nested, 2, 1.5)
local strongest = gavel(organizer, 1, 2.1, {GUID = guid(1), Guid = guid(11)})
gavel(other, 9, 999) -- Other owners cannot win selection.
gavel(world, 8, 999) -- No workspace-wide discovery.
gavel(stock, 10, 999, {IsStockItem = true})
gavel(stock, 40, 999, {ClubhouseLoan = true})
gavel(stock, 41, 999, {ClubhouseLoan = "loan-owner"})
gavel(stock, 42, 0.99)
gavel(stock, 43, 0)
gavel(stock, 44, -1)
gavel(stock, 45, math.huge)
gavel(stock, 46, nil)
local tool = instance("Tool", "HeldGavel", owned)
gavel(tool, 12, 999)
local storedContainer = instance("Model", "StoredItem", stock, {IsStockItem = true})
gavel(storedContainer, 13, 999)
local placedContainer = instance("Model", "AnotherPlacedItem", stock, {ItemId = "container-definition"})
gavel(placedContainer, 14, 999)
local character = instance("Model", "Character", owned)
instance("Humanoid", "Humanoid", character)
gavel(character, 15, 999)
gavel(stock, 16, 999, {CharmItemId = "777", ItemId = "1455"})
instance("Model", "DiamondCharmInventoryItem", stock, {ItemId = "1455", GUID = guid(17)})
instance("Model", "InvalidIdentity", stock, {CharmItemId = "1455", CharmRoll = 999, TrophyUid = "not-a-guid"})

local targets = Discovery.Find(world, player)
assert(#targets == 3, "non-placed, held, stored, foreign or unrelated items leaked into candidates")
assert(targets[1].model == strongest and targets[1].roll == 2.1)
assert(targets[1].amount == 2, "claim amount must floor the forged charm roll")
assert(targets[2].model == tie and targets[3].model == weak, "roll ties must follow stable identity order")
assert(targets[1].plot == owned and #targets[1].ids == 2)
assert(targets[1].ids[1] == guid(1) and targets[1].ids[2] == guid(11), "GUID aliases must deduplicate but remain independently validated")
assert(Discovery.IsCurrent(world, player, targets[1]))
table.sort(stock.children, function(a, b) return a.Name > b.Name end)
assert(Discovery.Find(world, player)[1].model == strongest, "descendant order changed the strongest candidate")
assert(Discovery.Find(world, player)[2].model == tie)

local named = instance("Model", guid(20), nested, {CharmItemId = 1455, CharmRoll = 1})
targets = Discovery.Find(world, player)
assert(#targets == 4 and targets[4].model == named and targets[4].ids[1] == guid(20), "UUID model name fallback failed")
local unknown = gavel(nested, 21, 0/0)
targets = Discovery.Find(world, player)
assert(#targets == 4, "invalid or nonpositive claim amount must not be eligible")
for _,target in ipairs(targets) do assert(target.model ~= unknown) end
local current = targets[1]
strongest.attributes.ClubhouseLoan = true
assert(not Discovery.IsCurrent(world, player, current), "a newly loaned gavel remained eligible")
strongest.attributes.ClubhouseLoan = nil

local old = targets[1]
strongest:MoveTo(nil)
assert(not Discovery.IsCurrent(world, player, old), "removed model remained a valid target")
local replacement = gavel(organizer, 1, 2.1, {GUID = guid(1), Guid = guid(11)})
targets = Discovery.Find(world, player)
assert(targets[1].model == replacement and not Discovery.IsCurrent(world, player, old), "replacement reused a stale model reference")
replacement.attributes.CharmRoll = 3
assert(not Discovery.IsCurrent(world, player, targets[1]), "changed roll was accepted from an old discovery")
targets = Discovery.Find(world, player)
replacement.attributes.TrophyUid = guid(30)
assert(not Discovery.IsCurrent(world, player, targets[1]), "changed identity was accepted from an old discovery")

player.attributes.PlotSlotSwitching = true
assert(#Discovery.Find(world, player) == 0)
player.attributes.PlotSlotSwitching = nil
player.attributes.InClubhouse = true
assert(#Discovery.Find(world, player) == 0)
player.attributes.InClubhouse = nil
other.attributes.OwnerUserId = player.UserId
assert(#Discovery.Find(world, player) == 0, "ambiguous duplicate-owned plots were arbitrarily selected")
other.attributes.OwnerUserId = 202
owned.attributes.OwnerUserId = 303
assert(#Discovery.Find(world, player) == 0, "name-based ownership fallback was used")
owned.attributes.OwnerUserId = player.UserId
plots:MoveTo(nil)
assert(#Discovery.Find(world, player) == 0)

print("PASS charm target discovery: strict ownership, nested placed models, identity aliases, roll ordering, carried/storage exclusions, replacement and plot switching")
