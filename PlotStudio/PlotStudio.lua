--[[
  PLOT COPIER V4.0 | Storage Hunters
  Replaces the old Plot Studio interface (backed up in PlotStudio/Archive).
  Captures replicated builds as relative JSON blueprints.
  Local JSON: SyndicateHub/SavedBases/<name>.json
  Optional public GitHub library: SavedBases/index.json
  Paste is experimental, verifies each supported category, and never deletes items.
  CHECK SPOTS is read-only. PASTE / REPAIR always targets your own plot.
]]
local Players=game:GetService("Players")
local RS=game:GetService("ReplicatedStorage")
local Http=game:GetService("HttpService")
local UIS=game:GetService("UserInputService")
local CoreGui=game:GetService("CoreGui")
local player=Players.LocalPlayer
if not player then return end
local VERSION="4.0"
local GUI_NAME="Syndicate_PlotCopier"
local ENV=_G
pcall(function() if type(getgenv)=="function" then ENV=getgenv() end end)
local KEY="__SyndicatePlotCopier"
if type(ENV[KEY])=="function" then pcall(ENV[KEY]) end
-- Switching from the old Plot Studio should also close its old loops and GUI.
local oldShutdown=ENV["__StorageHunters_PlotStudio"]
if type(oldShutdown)=="function" then pcall(oldShutdown) end
for _,where in ipairs({CoreGui,player:WaitForChild("PlayerGui")}) do
    for _,guiName in ipairs({GUI_NAME,"StorageHunters_PlotStudio"}) do
        local prior=where:FindFirstChild(guiName)
        if prior then prior:Destroy() end
    end
end
local alive=true
local busy=false
local cancel=false
local conns={}
local current=nil
local selectedPlot=nil
local selectedBase=nil
local library={}
local armed,pasteButton
local function disarm()
    armed=nil
    if pasteButton then pasteButton.Text="PASTE / REPAIR" end
end
local logs={}
local folder="SyndicateHub/SavedBases"
local baseUrl="https://raw.githubusercontent.com/ThatOneThing91/Syndicate-Hub/main/SavedBases/"
local function log(msg)
    table.insert(logs,os.date("%H:%M:%S").." "..tostring(msg))
    if #logs>80 then table.remove(logs,1) end
    print("[Plot Copier] "..tostring(msg))
end
local function connect(sig,fn)
    local c=sig:Connect(fn)
    table.insert(conns,c)
    return c
end
local function make(typ,props,parent)
    local a=Instance.new(typ)
    for k,v in pairs(props or {}) do a[k]=v end
    a.Parent=parent
    return a
end
local function round(obj,r)
    make("UICorner",{CornerRadius=UDim.new(0,r or 8)},obj)
    return obj
end
local function stroke(obj)
    make("UIStroke",{Color=Color3.fromRGB(70,55,110),Thickness=1,Transparency=.25},obj)
    return obj
end
local COLORS={
    bg=Color3.fromRGB(13,13,23),side=Color3.fromRGB(24,23,39),
    raised=Color3.fromRGB(35,32,52),purple=Color3.fromRGB(162,109,255),
    ink=Color3.fromRGB(241,237,255),dim=Color3.fromRGB(164,160,188),
    green=Color3.fromRGB(119,219,169),red=Color3.fromRGB(248,117,143)
}
local GUI=make("ScreenGui",{Name=GUI_NAME,ResetOnSpawn=false,
    ZIndexBehavior=Enum.ZIndexBehavior.Sibling,DisplayOrder=10030,
    IgnoreGuiInset=true},nil)
local guiSet=false
if type(gethui)=="function" then
    guiSet=pcall(function() GUI.Parent=gethui() end) and GUI.Parent~=nil
end
if not guiSet then
    guiSet=pcall(function() GUI.Parent=CoreGui end) and GUI.Parent~=nil
end
if not guiSet then GUI.Parent=player:WaitForChild("PlayerGui") end
local viewport=workspace.CurrentCamera and workspace.CurrentCamera.ViewportSize or Vector2.new(1000,700)
local W=math.min(660,math.max(340,viewport.X-26))
local H=math.min(555,math.max(425,viewport.Y-34))
local win=round(make("Frame",{Name="Window",Size=UDim2.fromOffset(W,H),
    Position=UDim2.new(.5,-W/2,.5,-H/2),BackgroundColor3=COLORS.bg,
    BorderSizePixel=0,ClipsDescendants=true},GUI),12)
stroke(win)
local top=make("Frame",{BackgroundColor3=COLORS.side,BorderSizePixel=0,
    Size=UDim2.new(1,0,0,62)},win)
local function txt(parent,value,x,y,w,h,size,col,bold)
    return make("TextLabel",{BackgroundTransparency=1,Text=tostring(value),
        Position=UDim2.fromOffset(x,y),Size=UDim2.fromOffset(w,h),
        TextColor3=col or COLORS.ink,TextSize=size or 13,
        Font=bold and Enum.Font.GothamBold or Enum.Font.Gotham,
        TextXAlignment=Enum.TextXAlignment.Left,
        TextYAlignment=Enum.TextYAlignment.Center,
        TextTruncate=Enum.TextTruncate.AtEnd},parent)
end
txt(top,"PLOT COPIER",16,8,270,29,21,COLORS.ink,true)
txt(top,"V"..VERSION.."  •  STORAGE HUNTERS  /  SAVED BASES",18,36,430,17,10,COLORS.purple,true)
local function btn(parent,title,x,y,w,h,handler,primary)
    local b=round(make("TextButton",{Text=title,TextSize=12,
        Font=Enum.Font.GothamBold,TextColor3=primary and COLORS.bg or COLORS.ink,
        BackgroundColor3=primary and COLORS.purple or COLORS.raised,
        BorderSizePixel=0,Size=UDim2.fromOffset(w,h),
        Position=UDim2.fromOffset(x,y),AutoButtonColor=true},parent),7)
    if handler then connect(b.Activated,function()
        if alive then
            local ok,err=pcall(handler)
            if not ok then log("UI error: "..tostring(err)) end
        end
    end) end
    return b
end
local status=txt(win,"Select a plot on the left, then COPY PLOT.",16,H-51,W-32,18,12,COLORS.dim,false)
local detail=txt(win,"",16,H-31,W-32,15,10,COLORS.dim,false)
local function inform(message,isError)
    log(message)
    if status and status.Parent then
        status.Text=message
        status.TextColor3=isError and COLORS.red or COLORS.green
    end
end
local minimized=false
local bubble=round(make("TextButton",{Text="◈",Visible=false,
    Size=UDim2.fromOffset(48,48),Position=UDim2.new(0,16,0,90),
    BackgroundColor3=COLORS.purple,TextColor3=COLORS.bg,
    TextSize=27,Font=Enum.Font.GothamBold,BorderSizePixel=0},GUI),24)
local function shutdown()
    if not alive then return end
    alive=false; cancel=true
    for _,c in ipairs(conns) do pcall(function() c:Disconnect() end) end
    GUI:Destroy()
    ENV[KEY]=nil
end
ENV[KEY]=shutdown
btn(top,"—",W-88,15,32,32,function()
    minimized=true
    win.Visible=false
    bubble.Visible=true
end)
btn(top,"×",W-47,15,32,32,shutdown)
connect(bubble.Activated,function()
    minimized=false
    bubble.Visible=false
    win.Visible=true
end)
local dragStart,original,dragging
connect(top.InputBegan,function(i)
    if i.UserInputType==Enum.UserInputType.MouseButton1 or
        i.UserInputType==Enum.UserInputType.Touch then
        dragging=true; dragStart=i.Position;original=win.Position
    end
end)
connect(top.InputEnded,function(i)
    if i.UserInputType==Enum.UserInputType.MouseButton1 or
        i.UserInputType==Enum.UserInputType.Touch then dragging=false end
end)
connect(UIS.InputChanged,function(i)
    if dragging and (i.UserInputType==Enum.UserInputType.MouseMovement
        or i.UserInputType==Enum.UserInputType.Touch) then
        local d=i.Position-dragStart
        win.Position=UDim2.new(original.X.Scale,original.X.Offset+d.X,
            original.Y.Scale,original.Y.Offset+d.Y)
    end
end)
-- Resolve the actual active Player instead of displaying a hard-coded "(PLAYER)".
-- The game has used OwnerUserId, owner attributes, and
-- OwnerHeadshot.OwnerName (TextLabel/StringValue) in different layouts.
-- Only claim someone is active when they exist in Players.
local function ownerInfo(plot)
    local names,ids={},{}
    local function observe(value)
        if typeof(value)=="Instance" then
            if value:IsA("Player") then
                ids[#ids+1]=value.UserId
                names[#names+1]=value.Name
            elseif value:IsA("ObjectValue") then
                observe(value.Value)
            elseif value:IsA("StringValue") then
                names[#names+1]=value.Value
            elseif value:IsA("IntValue") or value:IsA("NumberValue") then
                ids[#ids+1]=value.Value
            elseif value:IsA("TextLabel") or value:IsA("TextButton")
                or value:IsA("TextBox") then
                names[#names+1]=value.Text
            end
        elseif type(value)=="number" and value>0 then
            ids[#ids+1]=value
        elseif type(value)=="string" and value~="" then
            names[#names+1]=value
        end
    end
    for _,key in ipairs({"OwnerUserId","OwnerId","OwnerID",
        "PlayerUserId","UserId"}) do
        observe(plot:GetAttribute(key))
    end
    for _,key in ipairs({"OwnerUsername","OwnerName","Owner",
        "PlayerName","Username","OwnedBy"}) do
        observe(plot:GetAttribute(key))
    end
    for _,key in ipairs({"Owner","OwnerPlayer","Player","OwnerName",
        "OwnerUserId","OwnerUsername"}) do
        local child=plot:FindFirstChild(key)
        if child then observe(child) end
    end
    local sign=plot:FindFirstChild("OwnerHeadshot",true)
    if sign then
        for _,key in ipairs({"OwnerName","OwnerUsername","Username",
            "PlayerName","OwnerUserId"}) do
            local child=sign:FindFirstChild(key,true)
            if child then observe(child) end
        end
    end
    -- Numeric IDs take priority, including numeric strings stored in labels.
    for _,id in ipairs(ids) do
        local p=Players:GetPlayerByUserId(tonumber(id) or 0)
        if p then return p,nil end
    end
    local people=Players:GetPlayers()
    local candidate
    for _,raw in ipairs(names) do
        local value=tostring(raw):match("^%s*(.-)%s*$")
        local handle=value:match("@([%w_]+)")
        local norm=(handle or value):lower()
        local number=tonumber(norm)
        if number then
            local byId=Players:GetPlayerByUserId(number)
            if byId then return byId,nil end
        end
        if norm~="" and norm~="player" and norm~="none" and
            norm~="unclaimed" and norm~="nobody" and norm~="empty" and
            norm~="no owner" and norm~="available" then
            candidate=candidate or (handle or value)
            -- Match true account usernames first. DisplayNames can repeat,
            -- so only use them when they are uniquely matched in this server.
            for _,p in ipairs(people) do
                if p.Name:lower()==norm then return p,nil end
            end
            local match,matches=nil,0
            for _,p in ipairs(people) do
                if p.DisplayName:lower()==norm then
                    match=p;matches=matches+1
                end
            end
            if matches==1 then return match,nil end
        end
    end
    return nil,candidate
end
local function plotOwner(plot)
    for _,key in ipairs({"OwnerUserId","OwnerId","OwnerID","PlayerUserId","UserId"}) do
        local id=tonumber(plot:GetAttribute(key))
        if id and id>0 then return id==player.UserId end
    end
    local owner=ownerInfo(plot)
    return owner==player
end
local function plotOwnerLabel(plot)
    local owner,unverified=ownerInfo(plot)
    if owner==player then return "@"..owner.Name.." (YOU)" end
    if owner then return "@"..owner.Name end
    if unverified then return tostring(unverified).." (unverified)" end
    return "NO OWNER SHOWN"
end
local function plotFrame(plot)
    if not plot then return nil end
    local x,y,z=plot:GetAttribute("OriginX"),plot:GetAttribute("OriginY"),plot:GetAttribute("OriginZ")
    local base=plot:FindFirstChild("Base")
    local floorPart=base and base:FindFirstChild("Floor")
    if type(x)=="number" and type(y)=="number" and type(z)=="number" then
        local sy=plot:GetAttribute("SizeY")
        if type(sy)=="number" then y=y+sy/2
        elseif floorPart and floorPart:IsA("BasePart") then
            y=floorPart.Position.Y+floorPart.Size.Y/2 end
        return CFrame.new(x,y,z)*CFrame.Angles(0,math.rad(plot:GetAttribute("RotationY") or 0),0)
    end
    if floorPart and floorPart:IsA("BasePart") then
        return CFrame.new(floorPart.Position+Vector3.new(0,floorPart.Size.Y/2,0))*
            (floorPart.CFrame-floorPart.CFrame.Position)
    end
end
local function plots()
    local f=workspace:FindFirstChild("_Plots")
    local a=f and f:GetChildren() or {}
    table.sort(a,function(x,y)return x.Name<y.Name end)
    return a
end
local function ownPlot()
    for _,p in ipairs(plots()) do
        if plotOwner(p) then return p end
    end
end
local function getSelectedPlot()
    for _,p in ipairs(plots()) do
        if p.Name==selectedPlot then return p end
    end
end
local function getStoreyHeight()
    local h=15
    pcall(function()
        local cfg=require(RS.Modules.PlotConfig)
        if type(cfg.StoreyHeight)=="number" then h=cfg.StoreyHeight end
    end)
    return math.clamp(h,6,30)
end
local unpackArgs=table.unpack or unpack
local function packCf(cf)
    return {cf:GetComponents()}
end
local function unpackCf(a)
    if type(a)~="table" or #a~=12 then return nil end
    for _,n in ipairs(a) do
        if type(n)~="number" or n~=n or math.abs(n)>10000000 then return nil end
    end
    local cf=CFrame.new(unpackArgs(a))
    local r,u,f=cf.RightVector,cf.UpVector,cf.LookVector
    if math.abs(r.Magnitude-1)>.002 or math.abs(u.Magnitude-1)>.002 or
        math.abs(f.Magnitude-1)>.002 or math.abs(r:Dot(u))>.002 or
        (r:Cross(u)+f).Magnitude>.003 then return nil end
    return cf
end
local function safeName(n)
    return tostring(n or "Base"):gsub("[^%w_%-%s]",""):gsub("%s+","_"):sub(1,58)
end
local function hasFileAPI()
    return type(writefile)=="function" and type(readfile)=="function" and
        type(listfiles)=="function"
end
local function ensureFolder()
    if type(makefolder)~="function" then return end
    pcall(makefolder,"SyndicateHub")
    pcall(makefolder,folder)
end
local function normalizeBlueprint(bp)
    -- V3.3 incorrectly classified item "114" in category Shelves as a Floor.
    -- The old JSON remains intact on disk. Migrate it after each load.
    local changed=0
    for _,piece in ipairs(bp.parts or {}) do
        local category=tostring(piece.category or "")
        if piece.kind=="Floor" and category~="Floors" and
            category~="Structures" and tostring(piece.id or "")~="32" then
            piece.kind="Item"
            piece.legacyBounds=true
            changed=changed+1
        end
        if piece.kind=="Roof" and
            tostring(piece.id or ""):match("^Roof_") and
            (piece.style==nil or piece.style=="Hip") then
            piece.style=tostring(piece.id):match("^Roof_(.+)")
        end
    end
    return changed
end
local function getBPfromText(source)
    local ok,data=pcall(function() return Http:JSONDecode(source) end)
    if not ok or type(data)~="table" or data.format~="plotcopier-1"
        or type(data.parts)~="table" or #data.parts>12000 then
        return nil,"Invalid Plot Copier JSON"
    end
    for _,piece in ipairs(data.parts) do
        if type(piece)~="table" or type(piece.kind)~="string" then
            return nil,"Invalid blueprint piece"
        end
    end
    local migrated=normalizeBlueprint(data)
    if migrated>0 then
        log("Reclassified "..migrated.." old shelf/display pieces from Floor to Item.")
    end
    return data
end
local function classify(rootName,category,id,name,wallCf,wallLength,roofStyle)
    if typeof(wallCf)=="CFrame" and
        type(wallLength)=="number" and wallLength>1 then return "Wall" end
    if category=="Floors" or rootName=="Floors" or
        (tostring(id or "")=="32" and
            (category=="Structures" or category=="Furniture")) then
        return "Floor"
    end

    -- Some roof pieces carry an ItemId and live under Structures instead
    -- of the Rooves folder. Detect those before the generic Item fallback.
    local objectName=tostring(name or ""):lower()
    local itemId=tostring(id or "")
    if category=="Roofs" or rootName=="Roofs" or rootName=="Rooves" or roofStyle~=nil or
        itemId:match("^Roof_") then
        return "Roof"
    end
    if category=="Structures" then
        if objectName=="roof" or objectName:match("^roof[%s_%-]") then
            return "Roof"
        end
        if objectName=="floor" or objectName:match("^floor[%s_%-]") then
            return "Floor"
        end
    end

    -- Preserve all other identified items as furniture/shapes/decor.
    if id~=nil then return "Item" end
    return nil
end
local function extractFinish(object)
    local representative,topScore=nil,-1
    local pieces=object:IsA("BasePart") and {object} or object:GetDescendants()
    local sample={}
    for _,part in ipairs(pieces) do
        if part:IsA("BasePart") and part.Transparency<.96 then
            local colored=math.max(part.Color.R,part.Color.G,part.Color.B)-
                math.min(part.Color.R,part.Color.G,part.Color.B)
            local area=part.Size.X*part.Size.Z+
                part.Size.X*part.Size.Y+part.Size.Y*part.Size.Z
            local score=math.log(math.max(1,area))+
                (colored>.10 and 1 or 0)
            if score>topScore then representative=part;topScore=score end
            if #sample<80 then
                sample[#sample+1]={name=part.Name,
                    color={part.Color.R,part.Color.G,part.Color.B},
                    material=part.Material.Name,
                    transparency=part.Transparency}
            end
        end
    end
    local source=representative
    local color=source and source.Color or nil
    local material=source and source.Material.Name or nil
    local attrColor=object:GetAttribute("Color")
        or object:GetAttribute("PaintColor")
        or object:GetAttribute("CustomColor")
    local attrMaterial=object:GetAttribute("Material")
        or object:GetAttribute("CustomMaterial")
    if typeof(attrColor)=="Color3" then color=attrColor end
    if typeof(attrMaterial)=="EnumItem" then material=attrMaterial.Name
    elseif type(attrMaterial)=="string" then material=attrMaterial end
    return color and {color.R,color.G,color.B} or nil,material,sample
end
-- Physical plot inventory. Never count nearby arbitrary new models as success:
-- every placed piece must match the saved item's type, identity, geometry
-- and position. A single destination model can satisfy ONE source piece.
local ROOTS={"Structures","Floors","Furniture","Shapes","Decorations","Roofs",
    "Rooves","Outdoor","Shelves","Doors","Windows"}
local function scene(plot,includeIgnored)
    local result,seen,ignored={},{},0
    for _,rootName in ipairs(ROOTS) do
        local root=plot:FindFirstChild(rootName)
        if root then
            for _,m in ipairs(root:GetDescendants()) do
                local isModel=m:IsA("Model")
                local isPart=m:IsA("BasePart")
                local outer=m:FindFirstAncestorOfClass("Model")
                if (isModel and (not outer or not outer:IsDescendantOf(root)) or
                    isPart and (not outer or not outer:IsDescendantOf(root))) and
                    not seen[m] then
                    seen[m]=true
                    local wallCf=m:GetAttribute("WallCFrame")
                    local wallLen=m:GetAttribute("WallLength")
                    local id=m:GetAttribute("ItemId")
                    local cat=tostring(m:GetAttribute("Category") or
                        m:GetAttribute("ItemCategory") or rootName)
                    local kind=classify(rootName,cat,id,m.Name,
                        wallCf,wallLen,m:GetAttribute("RoofStyle"))
                    if kind then
                        local ok,box,size=pcall(function()
                            if m:IsA("BasePart") then return m.CFrame,m.Size end
                            return m:GetBoundingBox()
                        end)
                        if ok and typeof(box)=="CFrame" and typeof(size)=="Vector3" then
                            local cf=kind=="Wall" and wallCf or box
                            if kind=="Item" and m:IsA("Model") then
                                local op,pivot=pcall(function()return m:GetPivot()end)
                                if op then cf=pivot end
                            end
                            local guid=m:GetAttribute("GUID")
                            if guid~=nil and tostring(guid)=="" then guid=nil end
                            result[#result+1]={object=m,kind=kind,
                                id=id~=nil and tostring(id) or nil,
                                category=cat,cf=cf,boundsCf=box,
                                size=size,length=wallLen,lv=tonumber(m:GetAttribute("Storey")),
                                style=m:GetAttribute("RoofStyle") or tostring(id):match("^Roof_(.+)") or
                                    (kind=="Roof" and "Hip" or nil),
                                guid=guid and tostring(guid) or nil,
                                grouped=m:GetAttribute("GroupId")~=nil or m:GetAttribute("GroupGUID")~=nil}
                        else ignored=ignored+1 end
                    else ignored=ignored+1 end
                end
            end
        end
    end
    if includeIgnored then return result,ignored end
    return result
end
local function capture(plot)
    local origin=plotFrame(plot)
    if not origin then return nil,"Could not read this plot's origin" end
    local bp={format="plotcopier-1",version=1,
        name=plot.Name.."_"..os.date("%Y%m%d_%H%M"),
        creator=(function()
            local owner,raw=ownerInfo(plot)
            return owner and owner.Name or raw or "Unknown"
        end)(),
        sourcePlot=plot.Name,created=os.time(),storeyHeight=getStoreyHeight(),parts={}}
    local items,ignored=scene(plot,true)
    if #items>12000 then return nil,"Plot exceeds the 12,000 piece save limit" end
    for _,item in ipairs(items) do
        local object,cf,size=item.object,item.cf,item.size
        local lv=item.lv or math.floor((cf.Position.Y-origin.Position.Y)/bp.storeyHeight+.1)
        local row={kind=item.kind,id=item.id,category=item.category,
            lv=math.clamp(math.floor(lv),0,4),name=object.Name,
            cf=packCf(origin:ToObjectSpace(cf)),size={size.X,size.Y,size.Z}}
        row.color,row.material,row.finishParts=extractFinish(object)
        row.finishGuid=object:GetAttribute("GUID")
        if item.kind=="Item" then
            -- The model pivot can sit at a foot or hinge, well outside the box center.
            row.boundsOffset=packCf(cf:ToObjectSpace(item.boundsCf))
            row.grouped=item.grouped or nil
        elseif item.kind=="Wall" then row.length=item.length
        elseif item.kind=="Roof" then
            row.style=item.style or "Hip"
            row.roofSettings={}
            for _,key in ipairs({"RoofPitch","RoofHeight","RoofSlope",
                "RoofWidth","RoofDepth","RoofLength","RoofX","RoofZ",
                "RoofRotation","RoofOverhang","RoofThickness"}) do
                local value=object:GetAttribute(key)
                if type(value)=="number" then row.roofSettings[key]=value end
            end
        end
        bp.parts[#bp.parts+1]=row
    end
    if #bp.parts==0 then return nil,"No supported structures visible; plot may not have streamed in" end
    local byCategory={}
    local colored=0
    for _,piece in ipairs(bp.parts) do
        byCategory[piece.category]=(byCategory[piece.category] or 0)+1
        if piece.color then colored=colored+1 end
    end
    local summary={}
    for category,count in pairs(byCategory) do
        summary[#summary+1]=tostring(category)..":"..count
    end
    table.sort(summary)
    log("Source categories: "..table.concat(summary,", "))
    log("Appearance recorded for "..colored.."/"..#bp.parts.." objects.")
    for _,child in ipairs(plot:GetChildren()) do
        local lower=child.Name:lower()
        if lower:find("sale",1,true) or
            lower:find("sell",1,true) or
            lower:find("display",1,true) or
            lower:find("shelf",1,true) then
            log("Possible additional sale/display folder: "..
                child.Name.." ("..#child:GetChildren().." children)")
        end
    end
    return bp,ignored
end
local function validSize(size)
    if type(size)~="table" or #size~=3 then return false end
    for i=1,3 do
        local n=tonumber(size[i])
        if not n or not (n>0 and n<10000) then return false end
    end
    return true
end
local function canPlace(part)
    if not unpackCf(part.cf) or not validSize(part.size) then return false end
    if part.kind=="Wall" then return part.id~=nil and (tonumber(part.length) or 0)>=1 end
    if part.kind=="Floor" or part.kind=="Roof" then return true end
    if part.kind=="Item" then
        -- Keep the game's captured category rather than silently dropping
        -- furniture, windows and decorations. The server can still reject
        -- unsupported categories; verification remains mandatory.
        return part.id~=nil and type(part.category)=="string" and
            part.category~="" and #part.category<60
    end
    return false
end
local function stat(bp)
    local counts={Wall=0,Floor=0,Item=0,Roof=0}
    local supported=0
    for _,p in ipairs(bp.parts or {}) do
        counts[p.kind]=(counts[p.kind] or 0)+1
        if canPlace(p) then supported=supported+1 end
    end
    return counts,supported
end
local panelW=math.floor((W-44)/2)
local panelY=91
local panelH=H-316
local left=round(make("Frame",{Position=UDim2.fromOffset(14,panelY),
    Size=UDim2.fromOffset(panelW,panelH),BackgroundColor3=COLORS.side,
    BorderSizePixel=0},win),9)
local right=round(make("Frame",{Position=UDim2.fromOffset(30+panelW,panelY),
    Size=UDim2.fromOffset(panelW,panelH),BackgroundColor3=COLORS.side,
    BorderSizePixel=0},win),9)
txt(left,"VISIBLE PLOTS",10,8,panelW-20,22,12,COLORS.ink,true)
txt(right,"SAVED BASES",10,8,panelW-20,22,12,COLORS.ink,true)
local function scroll(parent)
    local f=make("ScrollingFrame",{Position=UDim2.fromOffset(6,33),
        Size=UDim2.new(1,-12,1,-39),BackgroundTransparency=1,BorderSizePixel=0,
        ScrollBarThickness=4,CanvasSize=UDim2.fromOffset(0,0)},parent)
    return f
end
local leftScroll,rightScroll=scroll(left),scroll(right)
local function fillScroll(scrollObj,rows,selected,clicked)
    for _,child in ipairs(scrollObj:GetChildren()) do
        if child:IsA("TextButton") then child:Destroy() end
    end
    for i,row in ipairs(rows) do
        local b=round(make("TextButton",{Text="  "..row.label,TextSize=11,
            TextXAlignment=Enum.TextXAlignment.Left,Font=Enum.Font.Gotham,
            TextTruncate=Enum.TextTruncate.AtEnd,
            TextColor3=COLORS.ink,BackgroundColor3=
                selected==row.id and COLORS.purple or COLORS.raised,
            BackgroundTransparency=selected==row.id and .18 or 0,
            Size=UDim2.new(1,-5,0,30),
            Position=UDim2.fromOffset(0,(i-1)*34),
            BorderSizePixel=0},scrollObj),6)
        -- Destroyed row buttons automatically disconnect these handlers.
        -- Do not retain a new global connection on every live refresh.
        b.Activated:Connect(function() clicked(row.id) end)
    end
    scrollObj.CanvasSize=UDim2.fromOffset(0,#rows*34+4)
end
local nameY=panelY+panelH+10
local nameEntry=round(make("TextBox",{Position=UDim2.fromOffset(14,nameY),
    Size=UDim2.fromOffset(W-28,31),Text="",PlaceholderText="Name this copied base",
    TextSize=13,TextColor3=COLORS.ink,
    PlaceholderColor3=COLORS.dim,BackgroundColor3=COLORS.raised,
    ClearTextOnFocus=false,Font=Enum.Font.Gotham,BorderSizePixel=0},win),7)
local buttonY=nameY+40
local bw=math.floor((W-46)/3)
local function action(slot,row,title,fn,primary)
    return btn(win,title,14+(slot-1)*(bw+9),buttonY+(row-1)*37,
        bw,31,fn,primary)
end
local function sortedLibrary()
    local a={}
    for id,item in pairs(library) do
        a[#a+1]={id=id,label=item.label}
    end
    table.sort(a,function(x,y)return x.label<y.label end)
    return a
end
local refresh
local plotListSignature=nil
local updatePlotRows
updatePlotRows=function(force)
    local rows={}
    local identity={}
    for _,p in ipairs(plots()) do
        local label=p.Name.."  •  "..plotOwnerLabel(p)
        rows[#rows+1]={id=p.Name,label=label}
        identity[#identity+1]=label
    end
    local signature=table.concat(identity,"|").."|selected:"..tostring(selectedPlot)
    if not force and signature==plotListSignature then return end
    plotListSignature=signature
    fillScroll(leftScroll,rows,selectedPlot,function(value)
        selectedPlot=value
        local plot=getSelectedPlot()
        if plot then
            inform("Selected "..plot.Name.." — "..plotOwnerLabel(plot))
        end
        updatePlotRows(true)
    end)
end
refresh=function()
    updatePlotRows(true)
    fillScroll(rightScroll,sortedLibrary(),selectedBase,function(value)
        if busy then return end
        selectedBase=value
        disarm()
        local item=library[value]
        if item and item.bp then
            current=item.bp
            nameEntry.Text=current.name or ""
        end
        refresh()
    end)
    if current then
        local counts,supported=stat(current)
        detail.Text=string.format("%d saved parts  |  %d supported for paste  |  W:%d F:%d I:%d R:%d",
            #current.parts,supported,counts.Wall,counts.Floor,counts.Item,counts.Roof)
    else
        detail.Text="Copy a visible plot to capture its structure."
    end
end
local function loadLocal()
    if type(listfiles)~="function" or type(readfile)~="function" then return end
    ensureFolder()
    local ok,items=pcall(listfiles,folder)
    if not ok or type(items)~="table" then return end
    for _,filePath in ipairs(items) do
        if type(filePath)=="string" and filePath:lower():match("%.json$") and
            not filePath:match("_progress_") and not filePath:match("plotstudio_diagnostic%.json$") then
            local got,contents=pcall(readfile,filePath)
            if got then
                local bp=getBPfromText(contents)
                if bp then
                    local id="local:"..filePath
                    library[id]={label="💾 "..tostring(bp.name),bp=bp,path=filePath}
                end
            end
        end
    end
end
local function downloadLibrary()
    if busy then inform("Cannot refresh library during paste",true);return end
    inform("Reading SavedBases/index.json from GitHub...")
    task.spawn(function()
        local ok,data=pcall(function()
            return Http:JSONDecode(game:HttpGet(baseUrl.."index.json?v="..os.time()))
        end)
        if not alive then return end
        if not ok or type(data)~="table" then
            inform("GitHub index unavailable. Private repositories need public access.",true)
            return
        end
        local entries=data.bases or data
        if type(entries)~="table" then
            inform("GitHub index requires a 'bases' array",true);return
        end
        local discovered=0
        for _,entry in ipairs(entries) do
            if type(entry)=="table" and type(entry.file)=="string" and
                entry.file:match("^[%w_%.-]+%.json$") then
                local id="online:"..entry.file
                library[id]={label="☁ "..tostring(entry.name or entry.file),
                    remoteFile=entry.file}
                discovered=discovered+1
            end
        end
        refresh()
        inform("Online library: "..discovered.." entries listed")
    end)
end
local function chooseBase()
    if not selectedBase or not library[selectedBase] then return current end
    local entry=library[selectedBase]
    if entry.bp then return entry.bp end
    if entry.remoteFile then
        local ok,body=pcall(function()
            return game:HttpGet(baseUrl..entry.remoteFile.."?v="..os.time())
        end)
        if not ok then return nil,"Could not fetch public blueprint: "..entry.remoteFile end
        local bp,err=getBPfromText(body)
        if not bp then return nil,err end
        entry.bp=bp
        current=bp
        return bp
    end
    return current
end
local function saveCurrent()
    if busy then inform("Stop the current transfer first",true);return end
    disarm()
    if not current then inform("Copy a plot or select a base first",true);return end
    local newName=nameEntry.Text
    if newName=="" then newName=current.name or "CopiedBase" end
    newName=safeName(newName)
    if newName=="" then inform("Choose a valid base name",true);return end
    current.name=newName
    local output=Http:JSONEncode(current)
    local file=folder.."/"..newName..".json"
    if hasFileAPI() then
        ensureFolder()
        local ok,err=pcall(writefile,file,output)
        if not ok then inform("JSON save failed: "..tostring(err),true);return end
        library["local:"..file]={label="💾 "..newName,bp=current,path=file}
        selectedBase="local:"..file
        inform("Saved "..newName.." to "..file)
    else
        library["memory:"..newName]={label="◉ "..newName.." (session only)",bp=current}
        selectedBase="memory:"..newName
        inform("No file APIs: saved for this session. Use COPY JSON to export.",true)
    end
    refresh()
end
local function copyJson()
    local bp,err=chooseBase()
    if not bp then inform(err or "Nothing to export",true);return end
    local payload=Http:JSONEncode(bp)
    local clip=setclipboard or toclipboard
    if type(clip)~="function" then
        print("PLOT COPIER JSON:\n"..payload)
        inform("Clipboard unavailable; JSON printed to executor console",true)
    else
        local ok=pcall(clip,payload)
        inform(ok and "Full blueprint JSON copied to clipboard" or
            "Could not copy JSON",not ok)
    end
end
local function expectedCf(part,origin)
    local cf=unpackCf(part.cf)
    return cf and origin*cf or nil
end
-- A 0.25-stud grid step must never count as the same spot.
local POSITION_EPS,SIZE_EPS,ANGLE_EPS=.10,.10,1
local function rotationError(a,b,wall)
    local horizontal=a.RightVector:Dot(b.RightVector)+a.LookVector:Dot(b.LookVector)
    -- A wall may swap ends, but cannot also turn upside down.
    local trace=a.UpVector:Dot(b.UpVector)+(wall and math.abs(horizontal) or horizontal)
    return math.deg(math.acos(math.clamp((trace-1)*.5,-1,1)))
end
local function sameType(p,row)
    if p.kind~=row.kind then return false end
    if p.kind=="Item" then
        return p.id~=nil and row.id==tostring(p.id) and
            (p.category==row.category or row.category=="Furniture" or
            row.category=="Structures" or row.category=="Decorations")
    end
    if p.kind=="Roof" then return not p.style or row.style==p.style end
    return not p.id or row.id==tostring(p.id)
end
local function sameGeometry(p,row)
    if not validSize(p.size) then return false end
    if p.kind=="Wall" then
        return tonumber(p.length) and row.length and
            math.abs(tonumber(p.length)-row.length)<=SIZE_EPS
    end
    local size=row.size
    return math.abs(tonumber(p.size[1])-size.X)<=SIZE_EPS and
        math.abs(tonumber(p.size[2])-size.Y)<=SIZE_EPS and
        math.abs(tonumber(p.size[3])-size.Z)<=SIZE_EPS
end
local function observedCf(p,row)
    return p.legacyBounds and row.boundsCf or row.cf
end
local function mismatch(p,desired,row)
    if not sameType(p,row) then return "identity" end
    if row.lv and tonumber(p.lv) and row.lv~=tonumber(p.lv) then return "storey" end
    if not sameGeometry(p,row) then return "size" end
    local actual=observedCf(p,row)
    local delta=desired.Position-actual.Position
    if delta.Magnitude>POSITION_EPS then return "position" end
    if rotationError(desired,actual,p.kind=="Wall")>ANGLE_EPS then return "rotation" end
    if p.kind=="Wall" then
        local sign=desired.RightVector:Dot(actual.RightVector)<0 and -1 or 1
        local span=(desired.RightVector*tonumber(p.length)-actual.RightVector*(sign*row.length))*.5
        if (delta+span).Magnitude>POSITION_EPS or (delta-span).Magnitude>POSITION_EPS then
            return "wall ends"
        end
    end
end
local function reconcile(bp,origin,physical,holds)
    local matched,links,issues={},{},{}
    local buckets,byGuid={},{}
    local function bucketKey(x,y,z)
        return x..":"..y..":"..z
    end
    local function bucketCoord(position)
        return math.floor(position.X/4),math.floor(position.Y/4),math.floor(position.Z/4)
    end
    local function index(j,key)
        local list=buckets[key]
        if not list then list={};buckets[key]=list end
        list[#list+1]=j
    end
    local needBounds=false
    for _,p in ipairs(bp.parts) do if p.legacyBounds then needBounds=true;break end end
    for j,row in ipairs(physical) do
        local key=bucketKey(bucketCoord(row.cf.Position))
        index(j,key)
        if needBounds then
            local other=bucketKey(bucketCoord(row.boundsCf.Position))
            if other~=key then index(j,other) end
        end
        if row.guid then
            if byGuid[row.guid]~=nil then byGuid[row.guid]=false else byGuid[row.guid]=j end
        end
    end
    -- Assign exact matches first. Nearby objects are diagnostics, never successes.
    local candidates,near,order={},{},{}
    for i,p in ipairs(bp.parts) do
        local edges,neighbors,seen={},{},{}
        local desired=expectedCf(p,origin)
        if desired then
            local x,y,z=bucketCoord(desired.Position)
            for dx=-1,1 do for dy=-1,1 do for dz=-1,1 do
                local list=buckets[bucketKey(x+dx,y+dy,z+dz)]
                if list then
                    for _,j in ipairs(list) do
                        local real=physical[j]
                        if not seen[j] and sameType(p,real) then
                            seen[j]=true
                            local observed=observedCf(p,real)
                            local distance=(desired.Position-observed.Position).Magnitude
                            if distance<=(p.kind=="Roof" and 3 or 2) or
                                (p.legacyBounds and (desired.Position-real.cf.Position).Magnitude<=POSITION_EPS) then
                                if not mismatch(p,desired,real) then
                                    edges[#edges+1]={index=j,distance=distance}
                                else
                                    neighbors[#neighbors+1]=j
                                end
                            end
                        end
                    end
                end
            end end end
        end
        table.sort(edges,function(a,b)
            if a.distance==b.distance then return a.index<b.index end
            return a.distance<b.distance
        end)
        candidates[i],near[i]=edges,neighbors
        order[i]=i
    end
    table.sort(order,function(a,b)
        local ac,bc=#candidates[a],#candidates[b]
        if ac==bc then return a<b end
        return ac<bc
    end)
    local assigned={}
    local function assign(i,seen)
        for _,edge in ipairs(candidates[i]) do
            local j=edge.index
            if not seen[j] then
                seen[j]=true
                if not assigned[j] or assign(assigned[j],seen) then
                    assigned[j]=i
                    return true
                end
            end
        end
        return false
    end
    for _,i in ipairs(order) do assign(i,{}) end
    local count=0
    for j,i in pairs(assigned) do
        matched[i],links[i]=true,physical[j].object
        count=count+1
    end

    -- Require an unassigned model AND a unique target in both directions.
    -- A destination GUID retained after an interrupted move takes priority.
    local claims,reserved={},{}
    for key,hold in pairs(holds or {}) do
        local i=tonumber(key)
        local j=byGuid[hold.guid]
        if i and bp.parts[i] and not matched[i] and j and not assigned[j] and
            sameType(bp.parts[i],physical[j]) then reserved[j]=true end
    end
    for i,p in ipairs(bp.parts) do
        if not matched[i] then
            local hold=holds and holds[tostring(i)]
            local issue={kind="missing"}
            if not canPlace(p) then
                issue.kind="unsupported"
            elseif hold then
                local j=byGuid[hold.guid]
                if j and not assigned[j] and sameType(p,physical[j]) then
                    issue.index=j
                    issue.tracked=true
                else
                    issue.kind="pending"
                end
            else
                for _,j in ipairs(near[i]) do
                    if not assigned[j] and not reserved[j] then
                        if issue.index then issue.kind="ambiguous" end
                        issue.index=j
                        claims[j]=(claims[j] or 0)+1
                    end
                end
            end
            if issue.index and issue.tracked then
                claims[issue.index]=(claims[issue.index] or 0)+1
            end
            issues[i]=issue
        end
    end
    for i,issue in pairs(issues) do
        local j=issue.index
        if j then
            if claims[j]>1 or issue.kind=="ambiguous" then
                issue.kind="ambiguous"
            else
                local p,row=bp.parts[i],physical[j]
                local desired=expectedCf(p,origin)
                local actual=observedCf(p,row)
                issue.kind="off"
                issue.row=row
                issue.reason=mismatch(p,desired,row)
                issue.distance=(desired.Position-actual.Position).Magnitude
                issue.angle=rotationError(desired,actual,p.kind=="Wall")
                issue.uniqueGuid=row.guid and byGuid[row.guid]==j
            end
        end
    end
    return matched,count,links,issues
end
local function remote(name)
    local e=RS:FindFirstChild("Events")
    local p=e and e:FindFirstChild("Plot")
    if not p then return nil end
    -- Placement remotes use Place* names, while finish remotes are named
    -- ColorItem/MaterialItem directly. Check the exact event before fallback.
    local direct=p:FindFirstChild(name)
    if direct and direct:IsA("RemoteEvent") then return direct end
    local placement=p:FindFirstChild("Place"..name)
    return placement and placement:IsA("RemoteEvent") and placement or nil
end
local function placeOne(part,origin,storey,stagingCf)
    local cf=stagingCf or expectedCf(part,origin)
    if not cf then return false,"Invalid captured CFrame" end
    local lv=math.clamp(math.floor(tonumber(part.lv) or 0),0,4)
    if part.kind=="Wall" then
        local r=remote("Wall")
        if not r then return false,"PlaceWall remote unavailable" end
        local length=tonumber(part.length)
        if not length or length<1 then return false,"Missing wall length" end
        local a=cf.Position-cf.RightVector*(length*.5)
        local b=cf.Position+cf.RightVector*(length*.5)
        local d=b-a
        local refY=origin.Position.Y+lv*storey
        -- Preserve the vertical offset observed in the captured editor call.
        a=Vector3.new(a.X,refY-.3405,a.Z)
        b=Vector3.new(b.X,refY-.3405,b.Z)
        r:FireServer(part.id,"Walls",a,b,length,
            math.atan2(-d.Z,d.X),refY,nil,nil,nil,lv)
    elseif part.kind=="Floor" then
        local r=remote("Floor")
        if not r then return false,"PlaceFloor remote unavailable" end
        r:FireServer(part.id or "32","Floors",cf,
            tonumber(part.size and part.size[1]) or 4,
            tonumber(part.size and part.size[3]) or 4,nil,nil,lv)
    elseif part.kind=="Item" then
        local r=remote("Item")
        if not r then return false,"PlaceItem remote unavailable" end
        local sz=part.size or {2,2,2}
        local optionalSize=part.category=="Shapes" and
            Vector3.new(tonumber(sz[1]) or 2,tonumber(sz[2]) or 2,
                tonumber(sz[3]) or 2) or nil
        -- Preserve actual item ID and category instead of replacing it
        -- with a guessed generic item.
        r:FireServer(part.id,part.category,cf,nil,nil,.25,optionalSize,lv)
    elseif part.kind=="Roof" then
        local r=remote("Roof")
        if not r then return false,"PlaceRoof remote unavailable" end
        local pos=origin:ToObjectSpace(cf).Position
        local roofStyle=part.style or
            tostring(part.id or ""):match("^Roof_(.+)") or "Hip"
        local rgb=part.color
        local color=type(rgb)=="table" and Color3.new(
            tonumber(rgb[1]) or .5,tonumber(rgb[2]) or .5,
            tonumber(rgb[3]) or .5) or Color3.fromRGB(90,90,90)
        r:FireServer(roofStyle,pos.X,pos.Z,
            tonumber(part.size and part.size[1]) or 10,
            tonumber(part.size and part.size[3]) or 10,
            .6,.8,.4,color,tostring(part.material or "Slate"),nil,lv)
    else
        return false,"Unsupported captured type"
    end
    return true
end

-- Controlled finish transfer. The archived builder knows a possible
-- MaterialItem(GUID, material-name) call. ColorItem may not be present.
-- Test ONE actual destination item and verify its appearance before batch
-- requests; otherwise stop and print exact diagnostics.
local function finishDistance(rgb,other)
    if type(rgb)~="table" or type(other)~="table" then return math.huge end
    return math.max(math.abs((tonumber(rgb[1]) or 0)-(tonumber(other[1]) or 0)),
        math.abs((tonumber(rgb[2]) or 0)-(tonumber(other[2]) or 0)),
        math.abs((tonumber(rgb[3]) or 0)-(tonumber(other[3]) or 0)))
end
local function finishRemotes()
    local parent=RS:FindFirstChild("Events")
    parent=parent and parent:FindFirstChild("Plot")
    local result={}
    if parent then
        for _,entry in ipairs(parent:GetChildren()) do
            if entry:IsA("RemoteEvent") and
                (entry.Name:lower():find("color",1,true) or
                entry.Name:lower():find("paint",1,true) or
                entry.Name:lower():find("material",1,true) or
                entry.Name:lower():find("roof",1,true) or
                entry.Name:lower():find("shelf",1,true)) then
                result[#result+1]=entry.Name
            end
        end
    end
    table.sort(result)
    return table.concat(result,", ")
end
local function syncFinishes()
    if busy then inform("Stop the active build before syncing finishes",true);return end
    local bp,err=chooseBase()
    if not bp then inform(err or "Select a saved base",true);return end
    local hasFinishes=0
    for _,piece in ipairs(bp.parts) do
        if piece.color or piece.material then hasFinishes=hasFinishes+1 end
    end
    if hasFinishes==0 then
        inform("This old JSON did not save colors. Recapture the source plot with V3.4.",true)
        return
    end
    local plot=ownPlot()
    local origin=plot and plotFrame(plot)
    if not origin then inform("Your owned plot is unavailable",true);return end
    local physical=scene(plot)
    local _,confirmed,links=reconcile(bp,origin,physical)
    local colorRemote=remote("ColorItem")
    local materialRemote=remote("MaterialItem")
    log("Finish remotes available: "..finishRemotes())
    log("Finish data: "..hasFinishes.."/"..#bp.parts..
        " source pieces; "..confirmed.." matched to destination.")
    local jobs={color={},material={}}
    local withoutGuid=0
    for i,p in ipairs(bp.parts) do
        local obj=links[i]
        if obj then
            local guid=obj:GetAttribute("GUID")
            if guid==nil then
                withoutGuid=withoutGuid+1
            else
                local color,material=extractFinish(obj)
                if p.color and finishDistance(p.color,color)>.08 then
                    jobs.color[#jobs.color+1]={object=obj,
                        guid=tostring(guid),rgb=p.color,kind=p.kind,index=i}
                end
                if p.material and material~=p.material then
                    jobs.material[#jobs.material+1]={object=obj,
                        guid=tostring(guid),material=p.material,
                        kind=p.kind,index=i}
                end
            end
        end
    end
    log("Finish work: "..#jobs.color.." colors, "..#jobs.material..
        " materials, "..withoutGuid.." matched objects without GUID.")
    if #jobs.color==0 and #jobs.material==0 then
        inform("No verifiable color/material changes needed for matched objects.")
        return
    end
    if #jobs.color>0 and not colorRemote then
        log("ColorItem remote not found; need a Cobalt capture from manually recoloring ONE object.")
    end
    if #jobs.material>0 and not materialRemote then
        log("MaterialItem remote not found; need a Cobalt capture from manually changing ONE material.")
    end
    if not colorRemote and not materialRemote then
        inform("Paint remotes unknown. COPY LOG and send a Cobalt color-change capture.",true)
        return
    end
    busy=true;cancel=false
    task.spawn(function()
        local runOk,problem=pcall(function()
            local finished,unconfirmed,testsFailed=0,0,0
            for _,category in ipairs({"color","material"}) do
                local list=jobs[category]
                local r=category=="color" and colorRemote or materialRemote
                if #list>0 and r and alive and not cancel then
                    local function check(job)
                        if not job.object.Parent then return false end
                        local actualColor,actualMaterial=extractFinish(job.object)
                        if category=="color" then
                            return finishDistance(job.rgb,actualColor)<.065
                        end
                        return actualMaterial==job.material
                    end
                    local function send(job)
                        if category=="color" then
                            local v=job.rgb
                            r:FireServer(job.guid,Color3.new(
                                tonumber(v[1]) or 1,tonumber(v[2]) or 1,tonumber(v[3]) or 1))
                        else
                            r:FireServer(job.guid,job.material)
                        end
                    end
                    local probe=list[1]
                    local ok,reason=pcall(send,probe)
                    local passed=false
                    if ok then
                        for attempt=1,9 do
                            if not alive or cancel then break end
                            if check(probe) then passed=true;break end
                            task.wait(.2)
                        end
                    end
                    if passed then
                        finished=finished+1
                        log(category.." finish probe verified on #"..
                            tostring(probe.index).."; applying matched finishes.")
                        for j=2,#list do
                            if cancel or not alive then break end
                            local job=list[j]
                            local succeed,why=pcall(send,job)
                            if not succeed then
                                unconfirmed=unconfirmed+1
                                if unconfirmed<6 then log(category.." #"..job.index..
                                    " rejected: "..tostring(why)) end
                            else
                                finished=finished+1
                            end
                            task.wait(.10)
                        end
                    else
                        testsFailed=testsFailed+1
                        log(category.." probe NOT verified: "..
                            tostring(ok and "server did not change finish" or reason)..
                            ". No bulk "..category.." requests sent.")
                    end
                end
            end
            log("Finish requests sent after verified probe: "..finished..
                ", immediate send errors: "..unconfirmed..
                ", unsupported/failed probe stages: "..testsFailed)
            inform("FINISH SYNC: "..finished..
                " requests after probe; inspect colors. COPY LOG for unsupported types.",
                testsFailed>0)
        end)
        busy=false
        if not runOk then inform("Finish sync error: "..tostring(problem),true) end
    end)
end

local function progressPath(bp,plot)
    local identity=safeName(bp.name or "SavedBase")
    return folder.."/_progress_"..identity.."_"..
        tostring(bp.created or 0).."_"..safeName(plot.Name)..".json"
end
-- Only free-standing items use this path. Structural, wall-mounted, stock
-- and grouped objects have different placement rules.
local freeStanding={Furniture=true,Shelves=true,Decorations=true,Decor=true,
    Outdoor=true,Shapes=true}
local function movable(p)
    return p.kind=="Item" and freeStanding[p.category] and not p.grouped
end
local function pivotTarget(p,origin,row)
    local target=expectedCf(p,origin)
    if p.legacyBounds then
        -- Old saves contain the bounding box. MoveItem needs the model pivot.
        return target*row.boundsCf:ToObjectSpace(row.cf)
    end
    return target
end
-- Project all three axes into plot space. Rotated shelves can be much wider
-- than their nominal size on one axis.
local function halfExtent(cf,size)
    return (cf.RightVector:Abs()*size.X+cf.UpVector:Abs()*size.Y+
        cf.LookVector:Abs()*size.Z)*.5
end
local function stageSpot(plot,origin,p,physical,bp)
    if not movable(p) or not canPlace(p) then return nil end
    local level=tonumber(p.lv) or 0
    local supports,blocked={},{}
    local function add(cf,size,canSupport,object)
        local localCf=origin:ToObjectSpace(cf)
        local flat=localCf.UpVector.Y>.9999 and
            math.max(math.abs(localCf.RightVector.X),math.abs(localCf.RightVector.Z))>.9999
        local box={center=localCf.Position,half=halfExtent(localCf,size),object=object}
        if canSupport and flat then supports[#supports+1]=box end
        blocked[#blocked+1]=box
    end
    local base=plot:FindFirstChild("Base")
    local floor=base and base:FindFirstChild("Floor")
    if floor and floor:IsA("BasePart") then add(floor.CFrame,floor.Size,level==0,floor) end
    for _,row in ipairs(physical) do
        add(row.boundsCf,row.size,row.kind=="Floor" and row.lv==level,row.object)
    end
    local target=unpackCf(p.cf)
    local offset=unpackCf(p.boundsOffset)
    local box=offset and target*offset or target
    local size=Vector3.new(tonumber(p.size[1]),tonumber(p.size[2]),tonumber(p.size[3]))
    local half=halfExtent(box,size)
    -- Legacy pivots may be anywhere inside the box. Reserve extra clearance.
    if not offset and not p.legacyBounds then half=half*2 end
    local function free(center,support,pivot)
        for _,other in ipairs(blocked) do
            if other~=support then
                local d=(other.center-center):Abs()
                if d.X<other.half.X+half.X+.25 and d.Z<other.half.Z+half.Z+.25 and
                    d.Y<other.half.Y+half.Y-.02 then return false end
            end
        end
        -- Check physical obstacles outside the saved inventory as well, e.g.
        -- a vehicle, a player standing there, or a prop with no item ID.
        local querySize=Vector3.new(math.max(.02,2*half.X-.03),
            math.max(.02,2*half.Y-.03),math.max(.02,2*half.Z-.03))
        local hits=workspace:GetPartBoundsInBox(origin*CFrame.new(center),querySize)
        for _,hit in ipairs(hits) do
            if hit~=support.object and not hit:IsDescendantOf(support.object) and
                (hit.CanCollide or hit.Transparency<.96) then return false end
        end
        if bp then
            for _,other in ipairs(bp.parts) do
                if other~=p and other.id==p.id then
                    local cf=unpackCf(other.cf)
                    if cf and ((cf.Position-pivot).Magnitude<=2 or
                        (cf.Position-center).Magnitude<=2) then return false end
                end
            end
        end
        return true
    end
    local tested=0
    for _,surface in ipairs(supports) do
        local top=surface.center.Y+surface.half.Y
        local dx=surface.half.X-half.X-.5
        local dz=surface.half.Z-half.Z-.5
        if dx>0 and dz>0 then
            local y=top+half.Y
            if not offset and not p.legacyBounds then y=box.Position.Y end
            -- Try the center and progressively wider rings, on the same storey.
            for ring=0,5 do
                for x=-ring,ring do for z=-ring,ring do
                    if math.max(math.abs(x),math.abs(z))==ring then
                        local function grid(n) return math.round(n*4)*.25 end
                        local shift=Vector3.new(grid(surface.center.X+dx*x/5-box.Position.X),
                            y-box.Position.Y,grid(surface.center.Z+dz*z/5-box.Position.Z))
                        local center=box.Position+shift
                        local d=(center-surface.center):Abs()
                        if d.X<=dx and d.Z<=dz and
                            (math.abs(shift.X)>2*half.X+.5 or math.abs(shift.Z)>2*half.Z+.5) then
                            tested=tested+1
                            if free(center,surface,target.Position+shift) then return origin*(target+shift) end
                            if tested>=150 then return nil end
                        end
                    end
                end end
            end
        end
    end
end
-- Event names alone don't describe the editor's move protocol. Only enable
-- moves when the player's local diagnostic shows a successful placement of
-- a normal item. Build fresh arguments, never replay a recorded GUID or CFrame.
local function moveProfile()
    if not remote("MoveItem") then return nil,"MoveItem unavailable" end
    local reason="Run PlotStudio_Diagnostic, cancel a chair move, then move the same chair and finish the report."
    if type(readfile)~="function" then return nil,"No local diagnostic file access" end
    local ok,report=pcall(function()
        return Http:JSONDecode(readfile(folder.."/plotstudio_diagnostic.json"))
    end)
    if not ok or type(report)~="table" or report.schema~="plotstudio-diagnostic-1" or
        report.placeId~=game.PlaceId or not report.player or report.player.userId~=player.UserId or
        type(report.capturedRemoteCalls)~="table" then return nil,reason end
    local target=report.targetPlot
    if not target or not target.objects or report.ownTargetVerified~=true then return nil,reason end
    local begin,undo,move
    for _,call in ipairs(report.capturedRemoteCalls) do
        if call.remote=="BeginMoveItem" then begin=call.args
        elseif call.remote=="CancelMoveItem" then undo=call.args;begin=nil
        elseif call.remote=="MoveItem" then move=call.args;break end
    end
    if not move then return nil,reason end
    local unknown="Unrecognized move arguments. Keep the diagnostic for review."
    local function arg(args,i)
        return args.values[i] and args.values[i].value
    end
    local n=move.argumentCount
    if type(n)~="number" or n<2 or n>10 or move.truncated then return nil,unknown end
    local guid,cf
    local profile={n=n}
    for i=1,n do
        local value=arg(move,i)
        if type(value)=="string" and value~="" and not profile.guid then
            profile.guid=i
            guid=value
        elseif type(value)=="table" and value.type=="CFrame" and not profile.frame then
            profile.frame=i
            cf=unpackCf(value.components)
        elseif type(value)=="table" and value.type=="nil" then
            -- Preserve argument slots, including trailing nils.
        elseif value==.25 and not profile.grid then profile.grid=i
        elseif i==n and type(value)=="number" and value%1==0 and value>=0 and value<=4 then
            profile.level=i
        else return nil,unknown end
    end
    if not cf or not guid then return nil,unknown end
    local sample
    for _,row in ipairs(target.objects) do
        if row.attributes and row.attributes.GUID==guid and movable(row) then
            local actual=row.cframe and unpackCf(row.cframe.components)
            if not actual or (cf.Position-actual.Position).Magnitude>POSITION_EPS or
                rotationError(cf,actual)>ANGLE_EPS or sample then return nil,unknown end
            sample=row
        end
    end
    if not sample then return nil,"Move sample could not be verified on the destination plot" end
    if profile.level and arg(move,profile.level)~=sample.attributes.Storey then return nil,unknown end
    if begin then
        if begin.argumentCount~=1 or arg(begin,1)~=guid or not remote("BeginMoveItem") then
            return nil,unknown
        end
        profile.begin=true
        if undo and remote("CancelMoveItem") then
            if undo.argumentCount==0 then profile.undo=0
            elseif undo.argumentCount==1 and arg(undo,1)==guid then profile.undo=1 end
        end
        if not profile.undo then return nil,reason end
    end
    return profile
end
local function getProfile()
    local ok,profile,reason=pcall(moveProfile)
    if not ok then return nil,"Invalid local movement diagnostic" end
    return profile,reason
end
local function sendMove(profile,guid,cf,level)
    local event=remote("MoveItem")
    if not event then error("MoveItem unavailable") end
    local args={[profile.guid]=guid,[profile.frame]=cf}
    if profile.grid then args[profile.grid]=.25 end
    if profile.level then args[profile.level]=level end
    if profile.begin then remote("BeginMoveItem"):FireServer(guid) end
    event:FireServer(unpackArgs(args,1,profile.n))
end
local function cancelMove(profile,guid)
    if not profile.undo then return end
    pcall(function()
        local event=remote("CancelMoveItem")
        if profile.undo==0 then event:FireServer() else event:FireServer(guid) end
    end)
end
local sessionProgress={}
local function readProgress(bp,plot)
    local p={format="plotcopier-progress-1",
        name=bp.name,created=bp.created or 0,plot=plot.Name,
        owner=player.UserId,attempts={},held={},lastMissing={},updated=os.time()}
    local path=progressPath(bp,plot)
    local old=sessionProgress[path]
    if not old and type(readfile)=="function" then
        local valid,data=pcall(function()return Http:JSONDecode(readfile(path))end)
        if valid then old=data end
    end
    if type(old)=="table" and old.format==p.format and old.name==p.name and
        old.created==p.created and old.plot==p.plot and old.owner==p.owner then
        if type(old.attempts)=="table" then p.attempts=old.attempts end
        if type(old.held)=="table" then
            for key,record in pairs(old.held) do
                local piece=bp.parts[tonumber(key)]
                if type(record)=="table" and piece and record.id==piece.id and
                    record.category==piece.category and record.lv==piece.lv and
                    unpackCf(record.cf) and unpackCf(piece.cf) and
                    table.concat(record.cf,",")==table.concat(piece.cf,",") then
                    p.held[tostring(key)]=record
                end
            end
        end
    end
    return p,path
end
local function writeProgress(p,path,missing)
    p.updated=os.time()
    p.lastMissing=missing
    sessionProgress[path]=p
    if type(writefile)=="function" then
        ensureFolder()
        local ok,err=pcall(function() writefile(path,Http:JSONEncode(p)) end)
        if not ok then log("Progress checkpoint failed: "..tostring(err)) end
    end
end
local function issueSummary(bp,issues,origin)
    local counts={off=0,missing=0,pending=0,ambiguous=0,unsupported=0}
    local shown=0
    for i,p in ipairs(bp.parts) do
        local issue=issues[i]
        if issue then
            counts[issue.kind]=counts[issue.kind]+1
            if shown<24 then
                local desired=unpackCf(p.cf)
                local description="#"..i.." "..p.kind.." "..tostring(p.id or p.style)..
                    " "..issue.kind.." | target "..tostring(desired and desired.Position)
                if issue.row then
                    local actual=origin:ToObjectSpace(observedCf(p,issue.row))
                    description=description..string.format(" | got %s | %s, %.3f studs, %.2f deg",
                        tostring(actual.Position),issue.reason,issue.distance,issue.angle)
                end
                log(description)
                shown=shown+1
            end
        end
    end
    log(string.format("Spots: %d off, %d missing, %d ambiguous, %d pending, %d unsupported",
        counts.off,counts.missing,counts.ambiguous,counts.pending,counts.unsupported))
    return counts
end
local function sameDestination(plot,origin)
    if not alive or not plot or not plot.Parent or plot.Parent~=workspace:FindFirstChild("_Plots")
        or not plotOwner(plot) then return false end
    local cf=plotFrame(plot)
    return cf and (cf.Position-origin.Position).Magnitude<.01 and rotationError(cf,origin)<.1
end
local function snapshot(bp,plot,origin,progress)
    local physical=scene(plot)
    local ids,objects={},{}
    for _,row in ipairs(physical) do
        objects[row.object]=true
        if row.guid then ids[row.guid]=(ids[row.guid] or 0)+1 end
    end
    -- STOP can land between PlaceItem and replication of its GUID. Recover
    -- by the saved temporary pivot only if just one matching piece exists.
    local holds,empty={},{}
    for key,record in pairs(progress.held) do
        local i=tonumber(key)
        local p=bp.parts[i]
        local spot=unpackCf(record.spot)
        holds[key]=record
        if not record.guid and p and spot then
            spot=origin*spot
            local candidate,nearby=nil,0
            for _,row in ipairs(physical) do
                if sameType(p,row) then
                    local distance=(spot.Position-row.cf.Position).Magnitude
                    if distance<=2 then nearby=nearby+1 end
                    if distance<=POSITION_EPS and row.category==p.category and
                        sameGeometry(p,row) and rotationError(spot,row.cf)<=ANGLE_EPS and
                        row.guid and ids[row.guid]==1 then candidate=row end
                end
            end
            if nearby==1 and candidate then
                holds[key]={guid=candidate.guid}
            elseif nearby==0 then empty[i]=true end
        end
    end
    local matched,count,links,issues=reconcile(bp,origin,physical,holds)
    local extras={}
    for key,record in pairs(holds) do
        local i=tonumber(key)
        if links[i] and record.guid and ids[record.guid] and
            links[i]:GetAttribute("GUID")~=record.guid then extras[i]=true end
    end
    return {physical=physical,matched=matched,count=count,links=links,issues=issues,
        ids=ids,objects=objects,empty=empty,extras=extras}
end
local function checkSpots()
    if busy then inform("Stop the active transfer first",true);return end
    disarm()
    local bp,err=chooseBase()
    if not bp then inform(err or "Select a saved base",true);return end
    local own=ownPlot()
    local origin=plotFrame(own)
    if not origin then inform("Your owned plot is unavailable",true);return end
    local state=snapshot(bp,own,origin,readProgress(bp,own))
    log("CHECK SPOTS | "..own.Name.." | "..tostring(bp.name).." | plot-local coordinates")
    local c=issueSummary(bp,state.issues,origin)
    local profile,reason=getProfile()
    local held=c.ambiguous+c.pending+c.unsupported
    detail.Text=profile and "Move sample verified. See COPY LOG for details." or
        "Moves off. See COPY LOG for setup and spot details."
    if not profile then log("Moves off: "..reason) end
    if next(state.extras) then
        inform("A temporary item remains alongside a correct copy. Review the plot.",true)
        return state
    end
    inform(string.format("%d/%d correct | %d off | %d missing | %d held",
        state.count,#bp.parts,c.off,c.missing,held),state.count<#bp.parts)
    return state
end
local function canMove(p,issue)
    if not issue or issue.kind~="off" or not issue.uniqueGuid or not movable(p) then return false end
    local row=issue.row
    return (issue.reason=="position" or issue.reason=="rotation") and
        row.category==p.category and not row.grouped and row.object:GetAttribute("GUID")==row.guid
end
local function orderedTargets(bp)
    local list={}
    for lv=0,4 do
        for _,kind in ipairs({"Floor","Wall","Item","Roof"}) do
            for i,p in ipairs(bp.parts) do
                if p.kind==kind and math.clamp(math.floor(tonumber(p.lv) or 0),0,4)==lv then
                    list[#list+1]=i
                end
            end
        end
    end
    return list
end
local function transfer(bp,own,origin,state,progress,path,profile,approved)
    local baseline=state
    local order=orderedTargets(bp)
    local sent,moved,staged,total=0,0,0,#bp.parts
    local attempted={}
    local stopped
    local function active()
        if not alive or cancel or stopped then return false end
        if not sameDestination(own,origin) then
            stopped="Destination or ownership changed"
            return false
        end
        return true
    end
    local function checkpoint()
        local remaining={}
        for i=1,total do
            if not state.matched[i] then remaining[#remaining+1]=i end
        end
        writeProgress(progress,path,remaining)
    end
    local function hold(i,guid,spot)
        local p=bp.parts[i]
        progress.held[tostring(i)]={id=p.id,category=p.category,lv=p.lv,cf=p.cf,
            guid=guid,spot=spot and packCf(origin:ToObjectSpace(spot)) or nil}
        checkpoint()
    end
    local function complete(nextState)
        if #nextState.physical<#state.physical then return false end
        for id in pairs(state.ids) do if not nextState.ids[id] then return false end end
        for i in pairs(state.matched) do if not nextState.matched[i] then return false end end
        return true
    end
    local function scan()
        for attempt=1,3 do
            if not active() then return false end
            local nextState=snapshot(bp,own,origin,progress)
            if complete(nextState) then
                state=nextState
                for i in pairs(state.matched) do
                    local key=tostring(i)
                    if not state.extras[i] and progress.held[key] and
                        progress.held[key].guid==state.links[i]:GetAttribute("GUID") then
                        progress.held[key]=nil
                    end
                end
                return true
            end
            if attempt<3 then task.wait(.45) end
        end
        stopped="Plot scan lost objects. Let the plot load before resuming"
        return false
    end
    local function place(i,spot)
        if not active() then return false end
        local key=tostring(i)
        local ok,sentOK,reason=pcall(placeOne,bp.parts[i],origin,tonumber(bp.storeyHeight) or 15,spot)
        progress.attempts[key]=(tonumber(progress.attempts[key]) or 0)+1
        if not ok or not sentOK then
            log("Placement #"..i.." failed: "..tostring(ok and reason or sentOK))
            return false
        end
        sent=sent+1
        attempted[i]=true
        return true
    end
    local function fromThisRun(row)
        return not baseline.objects[row.object] and not baseline.ids[row.guid]
    end
    local function unknownArrival(p)
        -- A late or unexpectedly distant copy of the same model might be the
        -- original placement. Don't pay for another while that is unresolved.
        local used={}
        for _,obj in pairs(state.links) do used[obj]=true end
        for _,row in ipairs(state.physical) do
            if not used[row.object] and fromThisRun(row) and sameType(p,row) then return true end
        end
        return false
    end
    local function direct(pass)
        local targets={}
        for _,i in ipairs(order) do
            local issue=state.issues[i]
            -- A movable item that got no response takes the staging path
            -- after settling. An off-target item is never placed a second time.
            if issue and issue.kind=="missing" and
                (pass==1 or (attempted[i] and not (profile and movable(bp.parts[i])))) then
                targets[#targets+1]=i
            end
        end
        local batch=pass==1 and 7 or 4
        for first=1,#targets,batch do
            local before=state
            local last=math.min(first+batch-1,#targets)
            for j=first,last do
                if not active() then return end
                local i=targets[j]
                local issue=state.issues[i]
                if issue and issue.kind=="missing" and
                    (pass==1 or not unknownArrival(bp.parts[i])) then
                    place(i)
                    task.wait(pass==1 and .075 or .13)
                end
            end
            if not active() then return end
            task.wait(pass==1 and .4 or .7)
            if not scan() then return end
            -- A server snap can be farther than the normal two-stud search.
            -- Only associate a new GUID when exactly one request and one new
            -- free-standing model in this batch share that identity.
            local used={}
            for _,object in pairs(state.links) do used[object]=true end
            for _,pending in pairs(state.issues) do
                if pending.row then used[pending.row.object]=true end
            end
            for j=first,last do
                local i=targets[j]
                local p,issue=bp.parts[i],state.issues[i]
                if issue and issue.kind=="missing" and movable(p) and attempted[i] then
                    local requests,arrivals,candidate=0,0,nil
                    for k=first,last do
                        local other=bp.parts[targets[k]]
                        if other.id==p.id and other.category==p.category then requests=requests+1 end
                    end
                    for _,row in ipairs(state.physical) do
                        if not used[row.object] and not before.objects[row.object] and
                            not before.ids[row.guid] and sameType(p,row) then
                            arrivals=arrivals+1
                            candidate=row
                        end
                    end
                    if requests==1 and arrivals==1 and candidate.guid and state.ids[candidate.guid]==1
                        and candidate.category==p.category and sameGeometry(p,candidate)
                        and not candidate.grouped and (not candidate.lv or candidate.lv==p.lv) then
                        hold(i,candidate.guid)
                        log("Tracked displaced placement #"..i.." by new destination GUID.")
                    end
                end
            end
            if first==1 or last%35<batch or last==#targets then
                inform("PASS "..pass.." | "..state.count.."/"..total.." correct | "..sent.." placements sent")
                checkpoint()
            end
        end
    end
    local function fix(i,issue)
        local p,row=bp.parts[i],issue.row
        local guid=row.guid
        if not active() or not canMove(p,issue) or not row.object:IsDescendantOf(own) then return false end
        if not issue.tracked and approved[i]~=guid and not (attempted[i] and fromThisRun(row)) then
            log("Held #" ..i.." because the destination item changed")
            return false
        end
        hold(i,guid)
        if not active() then return false end
        local ok,err=pcall(sendMove,profile,guid,pivotTarget(p,origin,row),tonumber(p.lv) or 0)
        if ok then
            for _,delay in ipairs({.25,.4,.7,1.2}) do
                task.wait(delay)
                if not scan() then break end
                local linked=state.links[i]
                if linked and linked:GetAttribute("GUID")==guid then
                    moved=moved+1
                    checkpoint()
                    log("Verified move #"..i.." on "..own.Name)
                    return true
                end
            end
        end
        if sameDestination(own,origin) then cancelMove(profile,guid) end
        log("Move #"..i.." not confirmed. No replacement ordered. "..tostring(err or ""))
        return false
    end
    local function stage(i)
        local p=bp.parts[i]
        if unknownArrival(p) then log("Held #"..i.." due to an unidentified arrival");return true end
        local spot=stageSpot(own,origin,p,state.physical,bp)
        if not spot then log("No clear temporary spot for #"..i);return true end
        local before=state
        hold(i,nil,spot)
        if not place(i,spot) then
            progress.held[tostring(i)]=nil
            return false
        end
        staged=staged+1
        log("Temporary spot for #"..i..": "..tostring(origin:ToObjectSpace(spot).Position))
        for _,delay in ipairs({.3,.45,.75,1.2}) do
            task.wait(delay)
            if not scan() then return false end
            local arrival,others=nil,0
            for _,row in ipairs(state.physical) do
                if not before.objects[row.object] and not before.ids[row.guid] and sameType(p,row) then
                    others=others+1
                    if row.guid and state.ids[row.guid]==1 and row.category==p.category and
                        sameGeometry(p,row) and (row.cf.Position-spot.Position).Magnitude<=POSITION_EPS and
                        rotationError(row.cf,spot)<=ANGLE_EPS then arrival=row end
                end
            end
            if others>1 or state.matched[i] then
                stopped="Unexpected arrival during staging #"..i..". Check spots before continuing."
                return false
            end
            if arrival then
                hold(i,arrival.guid,spot)
                if not scan() then return false end
                local issue=state.issues[i]
                if issue and issue.tracked and canMove(p,issue) then return fix(i,issue) end
                break
            end
        end
        log("Could not identify one new item at the temporary spot for #"..i)
        return false
    end
    log("Starting "..tostring(bp.name).." on "..own.Name..". "..state.count.."/"..total.." already correct.")
    if next(baseline.empty) then
        -- Only retry an empty staging record on a newly confirmed run, after
        -- two independent scans with no arrival at the saved temporary spot.
        task.wait(2)
        if scan() then
            for i in pairs(baseline.empty) do
                if state.empty[i] and not unknownArrival(bp.parts[i]) then
                    progress.held[tostring(i)]=nil
                end
            end
        end
    end
    if scan() then direct(1) end
    if active() and state.count<total then
        -- Even a single blocked piece gets a recovery attempt. Give replication
        -- time to catch up before deciding that anything is missing.
        task.wait(1.5)
        if scan() and state.count>baseline.count then direct(2) end
    end
    if profile and active() and state.count<total and scan() then
        local movesOK=true
        for _,i in ipairs(order) do
            if cancel or stopped or not alive then break end
            local issue=state.issues[i]
            if canMove(bp.parts[i],issue) then
                if not fix(i,issue) then movesOK=false;break end
            end
        end
        if movesOK and active() then
            for _,i in ipairs(order) do
                if cancel or stopped or not alive then break end
                local issue=state.issues[i]
                if issue and issue.kind=="missing" and attempted[i] and movable(bp.parts[i]) then
                    task.wait(.05)
                    if not scan() then break end
                    issue=state.issues[i]
                    if issue and issue.kind=="missing" and not stage(i) then
                        log("Further staging paused to avoid stranded items.")
                        break
                    end
                end
            end
        end
    end
    if active() then task.wait(.45);scan() end
    checkpoint()
    issueSummary(bp,state.issues,origin)
    log(sent.." placements sent, "..staged.." staged, "..moved.." moves verified.")
    if not alive then return end
    if stopped then inform(stopped,true);return end
    if next(state.extras) then inform("An extra item remains. Review temporary spots.",true);return end
    local title=cancel and "STOPPED" or (state.count==total and "VERIFIED" or "INCOMPLETE")
    inform(title.." | "..state.count.."/"..total.." correct | "..moved.." moved | "..
        (total-state.count).." unresolved",cancel or state.count<total)
end
local function paste()
    if busy then inform("Already transferring. Use STOP if needed.",true);return end
    local bp,err=chooseBase()
    if not bp then inform(err or "Select a saved base",true);return end
    local own=ownPlot()
    local origin=plotFrame(own)
    if not origin then inform("Your owned plot is unavailable",true);return end
    local progress,path=readProgress(bp,own)
    local state=snapshot(bp,own,origin,progress)
    if next(state.extras) then
        disarm()
        inform("Extra item at a temporary spot. Review it before repairing.",true)
        return
    end
    if state.count==#bp.parts then
        disarm()
        inform("All "..state.count.." spots match. No changes needed.")
        return
    end
    local profile,reason=getProfile()
    local approved,n={},0
    for i,issue in pairs(state.issues) do
        if profile and canMove(bp.parts[i],issue) then
            approved[i]=issue.row.guid
            n=n+1
        end
    end
    local overlap=#state.physical>0 and state.count==0
    local valid=armed and armed.bp==bp and armed.plot==own and sameDestination(own,armed.origin)
        and armed.overlap==overlap and armed.n==n and armed.count==state.count
        and armed.size==#state.physical and armed.moves==(profile~=nil)
    if valid then
        for i,guid in pairs(approved) do if armed.approved[i]~=guid then valid=false;break end end
    end
    if not valid then
        armed={bp=bp,plot=own,origin=origin,overlap=overlap,approved=approved,n=n,
            count=state.count,size=#state.physical,moves=profile~=nil}
        pasteButton.Text=overlap and "CONFIRM OVERLAP" or "CONFIRM REPAIR"
        if not profile then log("Moves off: "..reason) end
        detail.Text=profile and ("Move "..n.." identified items and stage blocked items if needed.") or
            "Direct paste only. See COPY LOG for move setup."
        inform((overlap and "Overlap risk. " or "")..own.Name.." | "..state.count.."/"..#bp.parts..
            " correct. Confirm to place missing pieces.",overlap)
        return
    end
    disarm()
    busy=true;cancel=false
    task.spawn(function()
        local ok,problem=pcall(transfer,bp,own,origin,state,progress,path,profile,approved)
        busy=false
        if not ok then inform("Transfer error: "..tostring(problem),true) end
    end)
end
action(1,1,"COPY PLOT",function()
    if busy then inform("Stop the current paste first",true);return end
    local p=getSelectedPlot()
    if not p then inform("Select a visible player plot first",true);return end
    local bp,ignored=capture(p)
    if not bp then inform(ignored,true);return end
    current=bp
    selectedBase=nil
    nameEntry.Text=bp.name
    disarm()
    refresh()
    inform("Captured "..#bp.parts.." objects from "..p.Name..
        " ("..ignored.." skipped). Press SAVE BASE.")
end,true)
action(2,1,"SAVE BASE",saveCurrent,true)
action(3,1,"COPY JSON",copyJson)
pasteButton=action(1,2,"PASTE / REPAIR",paste,true)
if bw<135 then pasteButton.TextSize=10 end
action(2,2,"STOP",function()
    cancel=true
    disarm()
    if busy then inform("Stopping after current verification...")
    else inform("Nothing is currently pasting") end
end)
action(3,2,"READ GITHUB",downloadLibrary)
local extraY=buttonY+81
btn(win,"SYNC FINISHES",14,extraY+1,bw,25,syncFinishes,true)
btn(win,"CHECK SPOTS",14+bw+9,extraY+1,bw,25,checkSpots,true)
btn(win,"COPY LOG",14+2*(bw+9),extraY+1,bw,25,function()
    local payload=table.concat(logs,"\n")
    local clip=setclipboard or toclipboard
    if type(clip)=="function" then pcall(clip,payload) end
    print(payload)
    inform("Diagnostic log copied or printed")
end)
loadLocal()
refresh()
-- Refresh plot-owner display while the GUI is open, without rebuilding
-- the saved-base list or disturbing the selected plot.
task.spawn(function()
    while alive do
        task.wait(1.5)
        if alive and win.Visible then
            local ok,err=pcall(function() updatePlotRows(false) end)
            if not ok then log("Plot list refresh failed: "..tostring(err)) end
        end
    end
end)
inform("Plot Copier V"..VERSION.." ready. Plot usernames refresh automatically.")
print("[Plot Copier] V"..VERSION.." | Local storage "..folder.." | Plot Studio legacy archived.")
