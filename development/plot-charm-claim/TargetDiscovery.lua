-- Read-only target discovery. The claim caller must validate each candidate ID
-- with CharmClaim('status', id); an inventory GUID is not assumed to be TrophyUid.
local TargetDiscovery = {}

local function uuid(value)
    if type(value) ~= "string" or #value ~= 36 then return nil end
    local a, b, c, d, e = value:match("^(%x+)%-(%x+)%-(%x+)%-(%x+)%-(%x+)$")
    if not a or #a ~= 8 or #b ~= 4 or #c ~= 4 or #d ~= 4 or #e ~= 12 then return nil end
    return value
end

local function ownPlot(world, player)
    if not world or not player or player:GetAttribute("PlotSlotSwitching") == true
        or player:GetAttribute("InClubhouse") == true then return nil end
    local userId = tonumber(player.UserId)
    if not userId or userId <= 0 or userId ~= userId or userId == math.huge then return nil end
    local plots = world:FindFirstChild("_Plots")
    if not plots then return nil end
    local found
    for _, plot in ipairs(plots:GetChildren()) do
        if tonumber(plot:GetAttribute("OwnerUserId")) == userId then
            -- No name/display-name fallback or first-match choice during a swap.
            if found then return nil end
            found = plot
        end
    end
    return found
end

local function itemContainer(object)
    if object:IsA("Tool") or object:GetAttribute("IsStockItem") or object:GetAttribute("ClubhouseLoan") then return true end
    if not object:IsA("Model") then return false end
    return object:FindFirstChildOfClass("Humanoid") ~= nil
        or object:GetAttribute("ItemId") ~= nil
        or object:GetAttribute("CharmItemId") ~= nil
        or uuid(object:GetAttribute("TrophyUid")) ~= nil
        or uuid(object:GetAttribute("GUID")) ~= nil
        or uuid(object:GetAttribute("Guid")) ~= nil
end

local function describe(model, plot)
    if not model:IsA("Model") or not model:IsDescendantOf(plot)
        or model:GetAttribute("IsStockItem") or model:GetAttribute("ClubhouseLoan")
        or model:FindFirstChildOfClass("Humanoid") then return nil end
    -- ItemId describes the gavel itself. Only CharmItemId identifies its charm.
    if tostring(model:GetAttribute("CharmItemId")) ~= "1455" then return nil end
    -- CharmForgeConfig.CharmClaim floors CharmRoll and requires a positive
    -- amount. Missing/invalid replicated rolls wait for a later discovery.
    local roll = tonumber(model:GetAttribute("CharmRoll"))
    if not roll or roll ~= roll or roll == math.huge or roll < 1 then return nil end
    local amount = math.floor(roll)
    local ancestor = model.Parent
    while ancestor and ancestor ~= plot do
        -- Nested organizational Folders/Models are allowed. Models carrying item
        -- identity and Tools are inventory/placed-item containers, not plot roots.
        if itemContainer(ancestor) then return nil end
        ancestor = ancestor.Parent
    end
    if ancestor ~= plot then return nil end
    local ids, seen = {}, {}
    local function add(value)
        local id = uuid(value)
        if id and not seen[id:lower()] then
            seen[id:lower()] = true
            ids[#ids + 1] = id -- Preserve the server's original string casing.
        end
    end
    add(model:GetAttribute("TrophyUid"))
    add(model:GetAttribute("GUID"))
    add(model:GetAttribute("Guid"))
    add(model.Name)
    if #ids == 0 then return nil end
    return {model = model, plot = plot, ids = ids, roll = roll, amount = amount}
end

function TargetDiscovery.Find(world, player)
    local plot = ownPlot(world, player)
    if not plot then return {} end
    local targets = {}
    for _, object in ipairs(plot:GetDescendants()) do
        local target = describe(object, plot)
        if target then targets[#targets + 1] = target end
    end
    -- Eligibility and amount do not establish current claim readiness.
    table.sort(targets, function(a, b)
        local left, right = a.roll or -math.huge, b.roll or -math.huge
        if left ~= right then return left > right end
        local aid, bid = table.concat(a.ids, "|"):lower(), table.concat(b.ids, "|"):lower()
        if aid ~= bid then return aid < bid end
        return a.model:GetFullName() < b.model:GetFullName()
    end)
    if ownPlot(world, player) ~= plot then return {} end
    return targets
end

function TargetDiscovery.IsCurrent(world, player, target)
    if type(target) ~= "table" or not target.model or not target.plot then return false end
    if ownPlot(world, player) ~= target.plot then return false end
    local current = describe(target.model, target.plot)
    if not current or current.roll ~= target.roll or type(target.ids) ~= "table"
        or #current.ids ~= #target.ids then return false end
    for index, id in ipairs(current.ids) do
        if id ~= target.ids[index] then return false end
    end
    return true
end

return TargetDiscovery
