--[[
  PLOT COPIER V4.43 | Storage Hunters
  Replaces the old Plot Studio interface (backed up in PlotStudio/Archive).
  Captures replicated builds as relative JSON blueprints.
  Local JSON: SyndicateHub/SavedBases/<name>.json
  DELETE BASE removes only a selected local or session blueprint after confirmation.
  Paste is experimental, verifies each supported category, and never deletes items.
  CHECK SPOTS is read-only. BUILD FOR selects an authorized destination separately from COPY PLOT.
]]
local Players=game:GetService("Players")
local RS=game:GetService("ReplicatedStorage")
local Http=game:GetService("HttpService")
local UIS=game:GetService("UserInputService")
local player=Players.LocalPlayer
if not player then return end
local playerGui=player:WaitForChild("PlayerGui")
local VERSION="4.43"
local GUI_NAME="Syndicate_PlotCopier"
local ENV=_G
pcall(function() if type(getgenv)=="function" then ENV=getgenv() end end)
local KEY="__SyndicatePlotCopier"
if type(ENV[KEY])=="function" then pcall(ENV[KEY]) end
-- Switching from the old Plot Studio should also close its old loops and GUI.
local oldShutdown=ENV["__StorageHunters_PlotStudio"]
if type(oldShutdown)=="function" then pcall(oldShutdown) end
for _,guiName in ipairs({GUI_NAME,"StorageHunters_PlotStudio"}) do
    local prior=playerGui:FindFirstChild(guiName)
    if prior then prior:Destroy() end
end
local alive=true
local busy=false
local cancel=false
local conns={}
local current=nil
local selectedPlot=nil
local selectedBase=nil
local library={}
local armed,pasteButton,deleteButton,deletion,checking,detail,spotButton
local repair={sell={}}
-- Optional, narrowly scoped capability from the private loader. Never written
-- to a save, included in the public script or sent to the GitHub API.
repair.uploadKey=...
local floorButtons={}
local panelMarks,targetMarks,marksExpire={},{},0
local function clearMarks()
    for _,mark in ipairs(panelMarks) do mark:Destroy() end
    table.clear(panelMarks)
    for _,mark in ipairs(targetMarks) do mark:Destroy() end
    table.clear(targetMarks)
end
local function disarm()
    -- Invalidate the timer and confirmation even when a UI write fails.
    local oldArm,oldCheck=armed,checking
    armed,deletion,checking=nil,nil,nil
    if repair.stackButton then repair.stackButton.Text="MOVE PODIUMS" end
    if repair.guideButton then repair.guideButton.Text="GUIDE SHAPE" end
    clearMarks()
    repair.focus=nil
    repair.guide=nil
    if oldArm and oldArm.onlyLevel~=nil then
        local button=floorButtons[oldArm.onlyLevel]
        if button then button.Text=oldArm.label end
    end
    if oldCheck and oldCheck.paste and detail then detail.Text="" end
    if spotButton then spotButton.Visible=false end
    if repair.sell.button then repair.sell.button.Text="STACK SELL AREA" end
    if deleteButton then deleteButton.Text="DELETE BASE" end
    if pasteButton then pasteButton.Text="PASTE / REPAIR" end
end
local logs={}
local folder="SyndicateHub/SavedBases"
local function log(msg)
    table.insert(logs,os.date("%H:%M:%S").." "..tostring(msg))
    if #logs>180 then table.remove(logs,1) end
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
-- The editor and placement tasks must be able to update these controls
-- with ordinary player permissions, including after yielding a frame.
local GUI=make("ScreenGui",{Name=GUI_NAME,ResetOnSpawn=false,Enabled=true,
    ZIndexBehavior=Enum.ZIndexBehavior.Sibling,DisplayOrder=10030,
    IgnoreGuiInset=true},playerGui)
local viewport=workspace.CurrentCamera and workspace.CurrentCamera.ViewportSize or Vector2.new(1000,700)
local W=math.min(660,math.max(340,viewport.X-26))
local H=math.min(555,math.max(425,viewport.Y-34))
local win=round(make("Frame",{Name="Window",Visible=true,Size=UDim2.fromOffset(W,H),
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
local status=txt(win,"Select a plot on the left, then COPY PLOT.",16,H-51,W-32,18,12,COLORS.dim,false)
detail=txt(win,"",16,H-31,W-32,15,10,COLORS.dim,false)
function repair.renderStatus(message,color)
    if status and status.Parent then
        status.Text=message
        status.TextColor3=color
    end
end
local function inform(message,isError)
    log(message)
    pcall(repair.renderStatus,message,isError and COLORS.red or COLORS.green)
end
local function btn(parent,title,x,y,w,h,handler,primary)
    local b=round(make("TextButton",{Text=title,TextSize=12,
        Font=Enum.Font.GothamBold,TextColor3=primary and COLORS.bg or COLORS.ink,
        BackgroundColor3=primary and COLORS.purple or COLORS.raised,
        BorderSizePixel=0,Size=UDim2.fromOffset(w,h),
        Position=UDim2.fromOffset(x,y),AutoButtonColor=true},parent),7)
    if handler then connect(b.Activated,function()
        if alive then
            local ok,err=pcall(handler)
            if not ok then
                disarm()
                inform(title.." error: "..tostring(err),true)
                detail.Text="Action stopped. COPY LOG includes the full error."
            end
        end
    end) end
    return b
end
local minimized=false
local bubble=round(make("TextButton",{Text="◈",Visible=false,
    Size=UDim2.fromOffset(48,48),Position=UDim2.new(0,16,0,90),
    BackgroundColor3=COLORS.purple,TextColor3=COLORS.bg,
    TextSize=27,Font=Enum.Font.GothamBold,BorderSizePixel=0},GUI),24)
local function shutdown()
    if not alive then return end
    alive=false; cancel=true
    clearMarks()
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
-- Only for synchronous editor callbacks and progress rendering. A callback
-- that suspends cannot resume the paste, authorize an order or repaint later.
function repair.runNow(fn,...)
    local thread=coroutine.create(fn)
    local ok,value=coroutine.resume(thread,...)
    if coroutine.status(thread)~="dead" then
        pcall(coroutine.close,thread)
        return false
    end
    return ok,value
end
-- The native Build menu already selected its server target. Re-selecting
-- it during transfer could invalidate the editor's current guest session.
do
    local pg=playerGui
    local labels={}
    local function externalLabel(obj)
        return (obj:IsA("TextLabel") or obj:IsA("TextButton")) and not obj:IsDescendantOf(GUI)
    end
    local function track(obj)
        local ok,external=pcall(externalLabel,obj)
        if ok and external then labels[obj]=true end
    end
    if pg.DescendantAdded then
        connect(pg.DescendantAdded,track)
        connect(pg.DescendantRemoving,function(obj) labels[obj]=nil end)
        for _,obj in ipairs(pg:GetDescendants()) do track(obj) end
    end
    local function visible(obj)
        while obj and obj~=pg do
            if obj==GUI or (obj:IsA("ScreenGui") and obj.Enabled==false) or
                (obj:IsA("GuiObject") and not obj.Visible) or
                obj.Name=="ExperienceChat" or obj.Name=="Chat" then return false end
            obj=obj.Parent
        end
        return obj==pg
    end
    local function bannerText(obj)
        local raw=obj.Text
        if raw and raw:find("Building on",1,true) and visible(obj) then return raw end
    end
    function repair.banner()
        if not pg.DescendantAdded then
            table.clear(labels)
            for _,obj in ipairs(pg:GetDescendants()) do track(obj) end
        end
        local name,money
        for obj in pairs(labels) do
            local ok,raw=pcall(bannerText,obj)
            if not ok or not raw then continue end
            local t=raw:gsub("<[^>]*>",""):gsub("’","'"):gsub("%s+"," "):lower()
            if not t:match("^%s*building on ") then continue end
            local who=t:match("^%s*building on (.-)'s plot%f[%W]")
            if not who or who=="" or name then return "?",false end
            name=who
            money=t:match("%$%s*([%d,%.]+)%s*[kmbt]?%s+left")
        end
        return name,money and money:find("[1-9]")~=nil
    end
    -- The game can show a display name here even though BUILD FOR lists
    -- usernames. An explicit @handle always means the account username.
    local function matchesBanner(p,name)
        if name:sub(1,1)=="@" then return p.Name:lower()==name:sub(2) end
        return p.Name:lower()==name or p.DisplayName:lower():gsub("%s+"," ")==name
    end
    local function checkBanner(owner,name)
        if name=="?" then return "Cannot identify the active Build plot." end
        if not matchesBanner(owner,name) then
            return "Build shows "..name..". Open Build on @"..owner.Name.."'s plot."
        end
        for _,p in ipairs(Players:GetPlayers()) do
            if p~=owner and matchesBanner(p,name) then
                return "More than one player matches "..name..". Build stopped."
            end
        end
    end
    function repair.destination()
        local g=repair.guest
        local name,funds=repair.banner()
        if not g then
            if name and checkBanner(player,name) then return nil,"Exit guest build mode or select BUILD FOR." end
            return ownPlot()
        end
        if not g.plot.Parent or g.plot.Parent~=workspace:FindFirstChild("_Plots") or
            g.owner.Parent~=Players or ownerInfo(g.plot)~=g.owner then
            return nil,"Player or plot changed. Select BUILD FOR again."
        end
        if not name then return nil,"Open the game's Build menu on @"..g.owner.Name.."'s plot." end
        local reason=checkBanner(g.owner,name)
        if reason then return nil,reason end
        if not funds then return g.plot,"No positive build allowance shown for @"..g.owner.Name end
        return g.plot
    end
    -- Use the editor's own active BuildState. It owns the guest request
    -- format and lifetime. Never copy a session into a blueprint or log.
    local buildJob
    local function activeEditor(expectedOwner)
        if not buildJob or not buildJob.module.Parent then
            local scripts=player:FindFirstChild("PlayerScripts")
            local module=RS:FindFirstChild("BuildState",true)
                or (scripts and scripts:FindFirstChild("BuildState",true))
                or pg:FindFirstChild("BuildState",true)
            if not module or not module:IsA("ModuleScript") then
                return nil,"BuildState unavailable. Open Build on the selected plot."
            end
            local job={module=module}
            buildJob=job
            -- A module waiting for the editor must not hang a preview.
            task.spawn(function()
                local ok,value=pcall(require,module)
                if ok and type(value)=="table" then job.editor=value end
                job.done=true
            end)
        end
        if not buildJob.done then return nil,"BuildState loading. Retry when Build opens." end
        local editor=buildJob.editor
        if not editor or type(editor.GetBuildOwner)~="function" or type(editor.FireBuildEvent)~="function" then
            buildJob=nil
            return nil,"BuildState helper unavailable. Reopen Build on the selected plot."
        end
        if not editor.isOpen then return nil,"BuildState is closed. Reopen Build on the selected plot." end
        local ok,owner=repair.runNow(editor.GetBuildOwner)
        if not ok then return nil,"Build owner check unavailable. Reopen Build and retry." end
        if owner~=expectedOwner then
            return nil,"Build owner changed. Reopen Build on @"..expectedOwner.Name.."'s plot."
        end
        return editor
    end
    function repair.allowed(plot)
        local dst,why=repair.destination()
        if dst~=plot or why then return false,why end
        if repair.guest then
            local editor,reason=activeEditor(repair.guest.owner)
            return editor~=nil,reason
        end
        return true
    end
    function repair.ownerEditor(plot)
        local dst,why=repair.destination()
        if repair.guest or dst~=plot or why or ownPlot()~=plot then
            return nil,why or "Open Build on your own plot first."
        end
        return activeEditor(player)
    end
    function repair.editorEvent(editor,event,...)
        -- Forward nil slots unchanged. A rejected editor action is final.
        local sent,result=repair.runNow(editor.FireBuildEvent,event,...)
        if not sent or result==false then
            error("Build event failed. Reopen Build and check the selected plot.",0)
        end
    end
    function repair.fireBuild(event,...)
        local run=repair.stack and repair.stack.active
        local editor,why
        if run and run.moveOnly then
            editor,why=repair.ownerEditor(run.plot)
            if not editor or editor~=run.editor then error(why or "Build editor changed.",0) end
        elseif repair.guest then
            editor,why=activeEditor(repair.guest.owner)
            if not editor then error(why,0) end
        else
            event:FireServer(...)
            return
        end
        repair.editorEvent(editor,event,...)
    end
    function repair.visit(plot)
        local char=player.Character
        local cf=plotFrame(plot)
        if not char or not cf or not char:FindFirstChild("HumanoidRootPart") then return false end
        local base=plot:FindFirstChild("Base")
        local floor=base and base:FindFirstChild("Floor")
        if not floor or not floor:IsA("BasePart") then return false end
        local params=RaycastParams.new()
        params.FilterDescendantsInstances={char}
        params.RespectCanCollide=true
        local size=floor.Size
        for _,z in ipairs({-.42,.42,0}) do
            for _,x in ipairs({0,-.4,.4}) do
                local at=floor.CFrame*Vector3.new(size.X*x,size.Y/2+7,size.Z*z)
                local hit=workspace:Raycast(at,Vector3.new(0,-9,0),params)
                if hit and hit.Instance:IsDescendantOf(plot) and hit.Normal.Y>.98 and
                    math.abs(hit.Position.Y-cf.Y)<1 then
                    char:PivotTo(CFrame.new(hit.Position+Vector3.new(0,4,0))*CFrame.Angles(0,math.rad(plot:GetAttribute("RotationY") or 0),0))
                    return true
                end
            end
        end
        return false
    end
end
local function getSelectedPlot()
    for _,p in ipairs(plots()) do
        if p.Name==selectedPlot then return p end
    end
end
-- A module or storey lookup can yield inside pcall. Never suspend the
-- placement thread on it. Pending checks apply only to upper levels.
local configJob
local function plotConfig()
    if not configJob then
        local job={}
        configJob=job
        task.spawn(function()
            local ok,value=pcall(function() return require(RS.Modules.PlotConfig) end)
            if ok and type(value)=="table" then job.value=value end
            job.done=true
        end)
    end
    local job=configJob
    if job.done then configJob=nil end
    return job.value or {},not job.done
end
local accessJobs=setmetatable({},{__mode="k"})
local function levelChecks(plot,issues,bp)
    local needs={}
    for i in pairs(issues) do
        local p=bp.parts[i]
        local lv=tonumber(p.lv)
        if lv and lv>0 then needs[lv]=true end
        local ceiling=tonumber(p.ceilingStorey)
        if ceiling and ceiling>0 then needs[ceiling]=true end
    end
    local result={}
    if not next(needs) then return result end
    local cfg,pending=plotConfig()
    local subject=repair.guest and repair.guest.owner or player
    local jobs=accessJobs[plot] or {}
    if jobs.subject~=subject then jobs={subject=subject} end
    accessJobs[plot]=jobs
    for lv in pairs(needs) do
        if pending then
            result[lv]="access pending"
        elseif type(cfg.IsStoreyUnlocked)=="function" then
            local job=jobs[lv]
            if not job then
                job={}
                jobs[lv]=job
                task.spawn(function()
                    local ok,allowed=pcall(cfg.IsStoreyUnlocked,subject,lv)
                    if not ok then job.reason="access unavailable"
                    elseif allowed==false then job.reason="locked" end
                    job.done=true
                end)
            end
            if job.done then
                result[lv]=job.reason
                jobs[lv]=nil
            else
                result[lv]="access pending"
            end
        end
    end
    return result
end
local function getStoreyHeight()
    local h=15
    pcall(function()
        local cfg=plotConfig()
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
-- The floor catalog ID can also occur in unrelated furniture categories.
local function isCeiling(piece)
    return piece.category=="Ceilings" and tostring(piece.id)=="40"
end
-- A ceiling can support the next deck while belonging to the room below.
-- V4.4 kept only the deck level. Preserve a plausible original storey on
-- new captures and require a flat, thin panel near a real storey boundary.
local function ceilingLevels(box,size,base,h,raw)
    local plane=math.round((box.Y-base)/h)
    if plane<1 or plane>5 or box.UpVector.Y<.9999 or size.Y>.15 or
        math.abs(box.Y-base+size.Y*.5-plane*h)>.12 then return end
    local owner=plane-1
    if raw==plane and raw<=4 then owner=raw end
    return math.min(4,plane),owner
end
local function floorCategory(category,id)
    return category=="Floors" or (category=="Ceilings" and tostring(id)=="40") or (tostring(id or "")=="32" and
        (category=="Structures" or category=="Structural" or
        category=="Ceilings" or category=="Furniture"))
end
-- Storey is zero-based. A stale zero tag on a genuinely elevated slab
-- must not send every floor to ground. Only infer from a thin, horizontal
-- slab near a storey plane; keep an intentional off-plane slab's own tag.
local function slabPlane(cf,thickness,base,h,tag)
    if not cf or not thickness or thickness<=0 or thickness>2 or math.abs(cf.UpVector.Y)<.9999 then return end
    local y=cf.Y-base
    local lv=math.round(y/h)
    local tolerance=thickness*.5+.25
    if lv>0 and (not tag or tag==0) then tolerance=math.max(tolerance,.1*h) end
    if lv>=0 and lv<=4 and math.abs(y-lv*h)<=tolerance then return math.abs(lv) end
end
-- A builder may turn a thin panel onto its side. Reorient the box for
-- support checks only. Placement must keep the original axes and size.
local function platformBounds(box,size)
    if math.abs(box.RightVector.Y)>.9999 then
        return box*CFrame.Angles(0,0,math.pi/2),Vector3.new(size.Y,size.X,size.Z)
    elseif math.abs(box.LookVector.Y)>.9999 then
        return box*CFrame.Angles(math.pi/2,0,0),Vector3.new(size.X,size.Z,size.Y)
    end
    return box,size
end
-- Run the same geometry checks on captured models, older blueprints and
-- replicated arrivals. A custom platform keeps its own ID, pivot and size.
local function structuralLevel(kind,category,tag,box,size,base,h,id)
    if kind=="Floor" then return slabPlane(box,size.Y,base,h,tag) or tag end
    if kind~="Item" and kind~="Wall" then return tag end
    if kind=="Item" and (category=="Shapes" or category=="Structural" or category=="Structures" or category=="Ceilings") then
        local surface,dims=platformBounds(box,size)
        local plane=slabPlane(surface,dims.Y,base,h,tag)
        if plane and plane>0 and math.min(dims.X,dims.Z)>=6 and
            math.abs(surface.Y-base-h*plane)<=dims.Y*.5+.25 then
            return plane,true
        end
    end
    -- A thin upright cube can extend into both adjacent slabs. Recover
    -- only one-storey panels whose center and bottom identify the same level.
    if category=="Shapes" and tostring(id)=="258" and math.abs(box.UpVector.Y)>.9999
        and math.min(size.X,size.Z)<=.051 and size.Y>h and size.Y<=h+1.5 then
        local center=box.Y-base
        local level=math.round(center/h-.5)
        if level>=1 and level<=4 and (not tag or tag==0 or tag==level-1) and
            math.abs(center-(level+.5)*h)<=.5 and math.abs(center-size.Y*.5-level*h)<=1 then
            return level
        end
    end
    -- Some low outdoor props retain the storey below their actual base.
    -- Require the whole box to begin on the next level, close to its deck.
    if kind=="Item" and category=="Outdoor" and tostring(id)=="280" and tag and tag>=1 and tag<4 then
        local half=(math.abs(box.RightVector.Y)*size.X+math.abs(box.UpVector.Y)*size.Y+
            math.abs(box.LookVector.Y)*size.Z)*.5
        local clearance=box.Y-base-half-(tag+1)*h
        if clearance>=-.15 and clearance<=3 and half<h*.5 then return tag+1 end
    end
    if tag and tag~=0 then return tag end
    -- A tall ground-floor model can have a high pivot. Use its lowest point.
    local half=(math.abs(box.RightVector.Y)*size.X+math.abs(box.UpVector.Y)*size.Y+
        math.abs(box.LookVector.Y)*size.Z)*.5
    local bottom=box.Y-base-half
    local lv=math.floor((bottom+.25)/h)
    if lv>=1 and lv<=4 then return lv end
    return tag
end
local function isDeck(p)
    return p.kind=="Floor" or (p.kind=="Item" and p.deck==true)
end
local function levelOf(p)
    return math.clamp(math.floor(tonumber(p.lv) or 0),0,4)
end
local function validSize(size)
    if type(size)~="table" or #size~=3 then return false end
    for i=1,3 do
        local n=tonumber(size[i])
        if not n or not (n>0 and n<10000) then return false end
    end
    return true
end
local function normalizeLevels(bp)
    local h=tonumber(bp.storeyHeight)
    if not h or h<6 or h>30 then h=getStoreyHeight() end
    bp.storeyHeight=h
    local n=0
    for _,p in ipairs(bp.parts) do
        p.deck=nil
        local cf=unpackCf(p.cf)
        if not cf or not validSize(p.size) then continue end
        local box=cf
        if p.kind=="Item" and p.boundsOffset then
            local offset=unpackCf(p.boundsOffset)
            if not offset then continue end
            box=cf*offset
        end
        local tag=tonumber(p.lv)
        local size=Vector3.new(tonumber(p.size[1]),tonumber(p.size[2]),tonumber(p.size[3]))
        local plane,deck=structuralLevel(p.kind,p.category,tag,box,size,0,h,p.id)
        if isCeiling(p) then
            plane,p.ceilingStorey=ceilingLevels(box,size,0,h,tonumber(p.ceilingStorey))
            if not plane then continue end
        end
        p.deck=deck
        if p.kind=="Floor" and plane==0 and tag and tag>=1 and tag<=4 and tag%1==0 and not bp.plotRelativeFloors then
            -- A legacy storey-local slab has a base-relative height plus a
            -- positive level. Convert it once, never offset a live object.
            p.cf=packCf(cf+Vector3.new(0,h*tag,0))
            n+=1
        elseif plane and plane~=tag then
            p.lv=plane
            n+=1
        end
    end
    bp.plotRelativeFloors=true
    if n>0 then log("Resolved "..n.." saved level assignments from plot geometry.") end
end
local function normalizeBlueprint(bp)
    -- V3.3 incorrectly classified item "114" in category Shelves as a Floor.
    -- The old JSON remains intact on disk. Migrate it after each load.
    local changed=0
    for _,piece in ipairs(bp.parts or {}) do
        local category=tostring(piece.category or "")
        if piece.kind=="Item" and floorCategory(category,piece.id) then
            -- V4.4 stored ceiling #40 as an item pivot. Convert once,
            -- just like older floor saves. Preserve indices and finishes.
            local pivot=unpackCf(piece.cf)
            local offset=unpackCf(piece.boundsOffset)
            if pivot and (offset or not piece.boundsOffset) then
                piece.cf=packCf(offset and pivot*offset or pivot)
                piece.boundsOffset=nil
                piece.kind="Floor"
                changed+=1
            end
        end
        if piece.kind=="Wall" and (category=="Windows" or category=="Doors") then
            -- Earlier saves sometimes stored the host's frame in place of
            -- the opening's pivot. It is unsafe to send this as another wall.
            piece.kind="UnknownOpening"
            log("Old "..category.." entry has no pivot. Recapture the original plot.")
        end
        if piece.kind=="Floor" and category=="Shelves" and tostring(piece.id or "")~="32" then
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
    normalizeLevels(bp)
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
        log("Corrected "..migrated.." floor, ceiling or shelf entries in memory.")
    end
    return data
end
local function openingCategory(cat)
    return cat=="Windows" or cat=="Doors"
end
local function buildCategory(m,rootName)
    local cat,other=m:GetAttribute("Category"),m:GetAttribute("ItemCategory")
    if openingCategory(cat) then return cat end
    if openingCategory(other) then return other end
    if openingCategory(rootName) then return rootName end
    if other and (cat=="Structures" or cat=="Furniture") then return tostring(other) end
    return tostring(cat or other or rootName)
end
local function classify(rootName,category,id,name,wallCf,wallLength,roofStyle)
    if openingCategory(category) then return id~=nil and "Item" or nil end
    if typeof(wallCf)=="CFrame" and
        type(wallLength)=="number" and wallLength>1 then return "Wall" end
    if floorCategory(category,id) or rootName=="Floors" then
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
    if category=="Structures" or category=="Structural" then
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
    local isWall=object:GetAttribute("WallCFrame") and not openingCategory(buildCategory(object,""))
    local function belongsToOpening(part)
        while part and part~=object do
            if openingCategory(buildCategory(part,"")) then return true end
            part=part.Parent
        end
        return false
    end
    for _,part in ipairs(pieces) do
        if part:IsA("BasePart") and part.Transparency<.96 and not (isWall and belongsToOpening(part)) then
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
    return color and {color.R,color.G,color.B} or nil,material,sample,
        typeof(attrColor)=="Color3" or nil,
        (typeof(attrMaterial)=="EnumItem" or type(attrMaterial)=="string") or nil
end
-- Physical plot inventory. Never count nearby arbitrary new models as success:
-- every placed piece must match the saved item's type, identity, geometry
-- and position. A single destination model can satisfy ONE source piece.
local ROOTS={"Structures","Floors","Furniture","Shapes","Decorations","Roofs",
    "Rooves","Outdoor","Shelves","Doors","Windows","Walls","Ceilings",
    "Structural","Lights","Tables","Chairs","Kitchen","Railings","Fences"}
local function scene(plot,includeIgnored,pulse)
    local result,ignored={},0
    local roots=plot:GetChildren()
    -- A bare plot has no inventory roots. Skip configuration and bounds
    -- entirely. Empty folders are common immediately after claiming a plot.
    local populated=false
    for _,root in ipairs(roots) do
        if root.Name~="Base" and (not root:IsA("Folder") or #root:GetChildren()>0) then
            populated=true
            break
        end
    end
    if not populated then return result,ignored end
    local cfg=plotConfig()
    local frame,h=plotFrame(plot),math.clamp(tonumber(cfg.StoreyHeight) or 15,6,30)
    local folders=type(cfg.CategoryToFolder)=="table" and cfg.CategoryToFolder or {}
    -- Multiple storeys may expose sibling folders with identical names.
    -- Keep the instances instead of looking up only the first by name.
    local visited=0
    for _,root in ipairs(roots) do
        local key=root.Name:lower():gsub("[ _%-]","")
        if key=="base" then continue end
        local rootName=root.Name
        local tagged=root:GetAttribute("ItemId") or root:GetAttribute("WallCFrame") or
            root:GetAttribute("RoofStyle") or root:GetAttribute("Category")=="Floors" or
            root:GetAttribute("ItemCategory")=="Floors"
        if rootName==folders.Floors and not table.find(ROOTS,rootName) then rootName="Floors"
        elseif rootName==folders.Shelves and not table.find(ROOTS,rootName) then rootName="Shelves"
        elseif not table.find(ROOTS,rootName) then
            if key=="storeys" or key=="stories" or key=="levels" or key:match("^level%d+$") or
                key:match("^storey%d+$") or key:match("^floor%d+$") then
                rootName="Structures"
            elseif tagged and (root:GetAttribute("Category")=="Floors" or
                root:GetAttribute("ItemCategory")=="Floors") then
                rootName="Floors"
            elseif tagged and root:GetAttribute("ItemId") and buildCategory(root,rootName)=="Ceilings" then
                rootName="Ceilings"
            elseif tagged and root:GetAttribute("ItemId") and buildCategory(root,rootName)=="Shelves" then
                rootName="Shelves"
            else continue end
        end
        do
            -- A storey or group may itself be a Model. Don't let its aggregate
            -- bounds swallow individual slabs, or turn a floor's trim into slabs.
            local containers,slabParents={},{}
            if rootName=="Shapes" or rootName=="Furniture" or rootName=="Floors" or rootName=="Roofs" or rootName=="Rooves" or
                rootName=="Structures" or rootName=="Structural" or rootName=="Ceilings" or rootName=="Walls" then
                for _,child in ipairs(root:GetDescendants()) do
                    visited+=1
                    if pulse and visited%256==0 and not pulse("Scanning plot",visited) then return end
                    if (child:IsA("Model") or child:IsA("BasePart")) and
                        (child:GetAttribute("ItemId") or child:GetAttribute("WallCFrame") or
                        child:GetAttribute("RoofStyle") or child:GetAttribute("Category")=="Floors" or
                        child:GetAttribute("ItemCategory")=="Floors") then
                        local slab=child:GetAttribute("GUID") and
                            floorCategory(buildCategory(child,rootName),child:GetAttribute("ItemId"))
                        local parent=child.Parent
                        while parent and parent~=plot and (not containers[parent] or (slab and not slabParents[parent])) do
                            containers[parent]=true
                            if slab then slabParents[parent]=true end
                            parent=parent.Parent
                        end
                    end
                end
            end
            local function visit(m,inside,folder)
                visited+=1
                if pulse and visited%256==0 and not pulse("Reading models",visited) then
                    error("Check cancelled")
                end
                local isModel=m:IsA("Model")
                local isPart=m:IsA("BasePart")
                if not isModel and not isPart then
                    if m.Name=="Floors" or m.Name=="Ceilings" then folder=m.Name
                    elseif m.Name=="Shelves" or m.Name==folders.Shelves then folder="Shelves" end
                end
                if isModel or isPart then
                    local wallCf=m:GetAttribute("WallCFrame")
                    local wallLen=m:GetAttribute("WallLength")
                    local id=m:GetAttribute("ItemId")
                    local cat=buildCategory(m,folder)
                    local kind=classify(folder,cat,id,m.Name,
                        wallCf,wallLen,m:GetAttribute("RoofStyle"))
                    if inside and not (inside=="Wall" and openingCategory(cat)) and
                        not (kind=="Floor" and m:GetAttribute("GUID") and floorCategory(cat,id)) then kind=nil end
                    if containers[m] then
                        local group=cat=="Shapes" and (m:GetAttribute("GroupId") or
                            m:GetAttribute("GroupGUID") or m.Name:lower():find("group",1,true))
                        if group or (not id and not wallCf and not m:GetAttribute("RoofStyle")) then kind=nil end
                    end
                    if kind then
                        local ok,box,size=pcall(function()
                            if m:IsA("BasePart") then return m.CFrame,m.Size end
                            -- An unaligned model box can inflate a rotated
                            -- one-part slab. Use its real size and orientation.
                            if kind=="Floor" or cat=="Shapes" then
                                local children=m:GetChildren()
                                if #children==1 and children[1]:IsA("BasePart") then
                                    return children[1].CFrame,children[1].Size
                                end
                                -- An attachment or value beside the cylinder
                                -- must not switch measurement to model axes.
                                if cat=="Shapes" and tostring(id)=="260" then
                                    local part
                                    for _,node in ipairs(m:GetDescendants()) do
                                        if not node:IsA("BasePart") then continue end
                                        if part then part=nil;break end
                                        part=node
                                    end
                                    if part then return part.CFrame,part.Size end
                                end
                            end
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
                            local raw=tonumber(m:GetAttribute("Storey"))
                            local lv,deck,ceilingStorey=raw
                            if frame then
                                lv,deck=structuralLevel(kind,cat,lv,kind=="Wall" and cf or box,size,frame.Y,h,id)
                                if cat=="Ceilings" and tostring(id)=="40" then
                                    local surface,owner=ceilingLevels(box,size,frame.Y,h,raw)
                                    lv,ceilingStorey=surface or lv,owner
                                end
                            end
                            result[#result+1]={object=m,kind=kind,
                                id=id~=nil and tostring(id) or nil,
                                category=cat,cf=cf,boundsCf=box,
                                size=size,length=wallLen,height=tonumber(m:GetAttribute("WallHeight")),
                                lv=lv,deck=deck,ceilingStorey=ceilingStorey,
                                style=m:GetAttribute("RoofStyle") or tostring(id):match("^Roof_(.+)") or
                                    (kind=="Roof" and "Hip" or nil),
                                guid=guid and tostring(guid) or nil,
                                grouped=m:GetAttribute("GroupId")~=nil or m:GetAttribute("GroupGUID")~=nil}
                            inside=kind
                        else ignored=ignored+1 end
                    elseif not inside and not containers[m] then ignored=ignored+1 end
                end
                if inside=="Wall" or (not inside and not isPart) or (inside~="Floor" and slabParents[m]) then
                    for _,child in ipairs(m:GetChildren()) do visit(child,inside,folder) end
                end
            end
            if tagged and (root:IsA("Model") or root:IsA("BasePart")) then
                visit(root,nil,rootName)
            else
                for _,child in ipairs(root:GetChildren()) do visit(child,nil,rootName) end
            end
        end
    end
    if includeIgnored then return result,ignored end
    return result
end
local function inferredStorey(item,origin,h)
    if item.lv then return item.lv end
    local y=item.cf.Position.Y-origin.Position.Y
    if item.kind=="Floor" then return math.round((y+item.size.Y*.5)/h) end
    if item.kind=="Roof" then return math.round((y-item.size.Y*.5)/h)-1 end
    if item.category=="Lights" then y=item.boundsCf.Position.Y-origin.Position.Y-item.size.Y*.5 end
    return math.floor((y+(item.category=="Lights" and .15 or h*.1))/h)
end
-- Use the center of the visible opening, not a hinge, to locate its wall.
-- Work in wall coordinates so a rotated plot and a reversed wall both work.
local function wallFit(cf,length,height,box,size,pivot,live)
    if not cf or not length or length<=0 then return false end
    local pos=cf:PointToObjectSpace(box.Position)
    if math.abs(pos.X)>length*.5+.1 or
        math.abs(pos.Y)>height*.5+.5 then return false end
    -- An open door's bounding box can swing out of the wall. A hinge
    -- still on the wall is evidence to defer it, never a freestanding door.
    if math.abs(pos.Z)>1 then
        local hinge=cf:PointToObjectSpace(pivot.Position)
        return false,math.abs(hinge.Z)<=.75 and math.abs(hinge.X)<=length*.5
    end
    local axis=size.X>=size.Z and box.RightVector or box.LookVector
    local width=math.abs(cf.RightVector:Dot(box.RightVector))*size.X+
        math.abs(cf.RightVector:Dot(box.LookVector))*size.Z
    if math.abs(axis:Dot(cf.RightVector))<.96 or
        math.abs(pos.X)+width*.5>length*.5+.5 then return false,true end
    -- A second parallel wall can pass the one-stud center test even
    -- though it cannot touch the opening. Project both actual boxes onto
    -- its normal. Leave swung doors and unknown wall bounds undecided.
    if live and live.boundsCf and math.abs(axis:Dot(cf.RightVector))>.9999 and
        math.abs(cf:PointToObjectSpace(pivot.Position).Z-pos.Z)<.05 then
        local function halfDepth(reference,frame,dims)
            local normal=frame:VectorToObjectSpace(reference.LookVector):Abs()
            return normal:Dot(dims)*.5
        end
        local center=live.cf:PointToObjectSpace(live.boundsCf.Position)
        local depth=halfDepth(live.cf,live.boundsCf,live.size)+halfDepth(cf,box,size)
        if math.abs(pos.Z)>depth+math.abs(center.Z)+.15 then return false,true,true end
    end
    return true,true
end
local function wallReference(obj)
    local id=obj:GetAttribute("WallGUID") or obj:GetAttribute("WallGuid")
    if id and tostring(id)~="" then return tostring(id) end
end
-- The old one-stud test sometimes admitted two parallel walls. Only
-- reconsider a closed, upright door centered on the actual wall plane.
local function flushDoor(cf,length,height,box,size,pivot)
    local pos=cf:PointToObjectSpace(box.Position)
    local axis=size.X>=size.Z and box.RightVector or box.LookVector
    local width,depth=math.max(size.X,size.Z),math.min(size.X,size.Z)
    return cf.UpVector.Y>.99999 and box.UpVector.Y>.99999 and pivot.UpVector.Y>.99999 and width>2*depth and
        math.max(math.abs(pivot.RightVector:Dot(cf.RightVector)),math.abs(pivot.LookVector:Dot(cf.RightVector)))>.99999 and
        math.abs(axis:Dot(cf.RightVector))>.99999 and math.abs(pos.Z)<.02 and
        math.abs(cf:PointToObjectSpace(pivot.Position).Z)<.02 and
        math.abs(pos.X)+width*.5<=length*.5+.02 and math.abs(pos.Y)+size.Y*.5<=height*.5+.02
end
-- Persist only piece indices as attachment references. Reconstruct them for
-- older saves from geometry. Never use a source GUID for a destination call.
-- Projecting windows can have a pivot more than a stud from the
-- wall. Require the actual window envelope to reach the wall surface.
function repair.windowFit(cf,length,height,box,size)
    if not cf or not length or length<=0 or cf.UpVector.Y<.9999 or box.UpVector.Y<.9999 then return false end
    local point=cf:PointToObjectSpace(box.Position)
    local axis=size.X>=size.Z and box.RightVector or box.LookVector
    local width,depth=math.max(size.X,size.Z),math.min(size.X,size.Z)
    return math.abs(axis:Dot(cf.RightVector))>.9999 and
        math.abs(point.Z)<=math.min(1.26,depth*.5+.26) and
        math.abs(point.X)+width*.5<=length*.5+.02 and
        math.abs(point.Y)+size.Y*.5<=height*.5+.02
end
-- Evaluate the physical panel, not its assigned storey. Custom panels
-- can begin on the level below the window they support.
function repair.panelFits(frame,dims,box,size)
    if not frame or not dims or not box or not size or math.abs(box.UpVector.Y)<.999 then return false end
    local normal=box.LookVector
    local across=box.RightVector
    if size.Z>size.X then normal,across=across,normal end
    local function extent(axis)
        local v=frame:VectorToObjectSpace(axis):Abs()
        if math.max(v.X,v.Y,v.Z)<.9999 then return nil end
        return v:Dot(dims)*.5
    end
    local w,h,d=extent(across),extent(box.UpVector),extent(normal)
    if not w or not h or not d or d<.02 or d>1.01 or h<2 then return false end
    local delta=box.Position-frame.Position
    return math.abs(delta:Dot(normal))<=d+.06 and
        math.abs(delta:Dot(across))+math.max(size.X,size.Z)*.5<=w+.05 and
        math.abs(delta:Dot(box.UpVector))+size.Y*.5<=h+.05
end
function repair.panelMount(bp,mount,ref)
    local n,choice,linked=0
    for j,q in ipairs(bp.parts) do
        if q.category~="Shapes" or q.kind~="Item" or q.deck or q.grouped or not validSize(q.size) then continue end
        local cf,offset=unpackCf(q.cf),unpackCf(q.boundsOffset)
        if cf and offset and repair.panelFits(cf*offset,Vector3.new(tonumber(q.size[1]),
            tonumber(q.size[2]),tonumber(q.size[3])),mount.box,mount.size) then
            n+=1;choice=j
            if ref and q.finishGuid and tostring(q.finishGuid)==ref then linked=j end
        end
    end
    if linked or (not ref and n==1) then
        mount.index,mount.panel,mount.reason=linked or choice,true,nil
    else
        mount.reason=mount.reason.." | "..n.." fitting shape panels"
    end
end
local function supportPlan(bp,items,tick)
    local plan={openings={},supports={}}
    local walls,floors={},{}
    -- Index horizontal decks in plot space. Rotated slabs need their full
    -- projected footprint. Keep tilted and oversized spans in a spill list.
    local cells,spill={},{}
    local function key(x,z) return x..":"..z end
    local h=tonumber(bp.storeyHeight) or 15
    for i,p in ipairs(bp.parts) do
        if tick and i%128==0 and not tick("Indexing decks",i) then return end
        if p.kind~="Wall" and not isDeck(p) then continue end
        local cf=unpackCf(p.cf)
        if cf and p.kind=="Wall" then
            walls[#walls+1]={i=i,cf=cf,p=p}
        elseif cf and isDeck(p) and validSize(p.size) then
            local dims=p.size
            if p.deck then
                local size=Vector3.new(tonumber(dims[1]),tonumber(dims[2]),tonumber(dims[3]))
                cf,size=platformBounds(cf*(unpackCf(p.boundsOffset) or CFrame.identity),size)
                dims={size.X,size.Y,size.Z}
            end
            if cf.Y<h*.5 or math.abs(cf.UpVector.Y)<.9999 then continue end
            local floor={i=i,cf=cf,dims=dims}
            floors[#floors+1]=floor
            local half=cf.RightVector:Abs()*(tonumber(dims[1])*.5+.02)+
                cf.LookVector:Abs()*(tonumber(dims[3])*.5+.02)
            local x0,x1=math.floor((cf.X-half.X)/16),math.floor((cf.X+half.X)/16)
            local z0,z1=math.floor((cf.Z-half.Z)/16),math.floor((cf.Z+half.Z)/16)
            if math.abs(cf.UpVector.X)+math.abs(cf.UpVector.Z)>0 or (x1-x0+1)*(z1-z0+1)>64 then
                spill[#spill+1]=floor
            else
                for x=x0,x1 do for z=z0,z1 do
                    local k=key(x,z)
                    local list=cells[k] or {}
                    cells[k]=list
                    list[#list+1]=floor
                end end
            end
        end
    end
    for i,p in ipairs(bp.parts) do
        if tick and i%128==0 and not tick("Linking supports",i) then return end
        local opening=openingCategory(p.category)
        if p.kind~="Item" or p.deck or (not opening and #floors==0) then continue end
        local pivot=unpackCf(p.cf)
        if not pivot or not validSize(p.size) then continue end
        local box=pivot*(unpackCf(p.boundsOffset) or CFrame.identity)
        local size=Vector3.new(tonumber(p.size[1]),tonumber(p.size[2]),tonumber(p.size[3]))
        if opening then
            local source=items and items[i].object
            local ref=source and wallReference(source)
            local mount={box=box,size=size}
            local near=false
            local candidates=0
            local legacy=not source and p.category=="Doors" and p.wallUnresolved==true and
                p.wallReason==nil and p.wallIndex==nil and unpackCf(p.boundsOffset) and {}
            local flush
            for _,wall in ipairs(walls) do
                local w=wall.p
                local nested=source and source:IsDescendantOf(items[wall.i].object)
                if nested then near=true end
                if tonumber(w.lv)~=tonumber(p.lv) then continue end
                local live=items and not nested and not ref and items[wall.i]
                local fits,close=wallFit(wall.cf,tonumber(w.length),tonumber(w.height) or h,box,size,pivot,live)
                near=near or close
                if legacy and close then
                    if not fits or not validSize(w.size) then
                        legacy=nil
                    elseif flushDoor(wall.cf,tonumber(w.length),tonumber(w.height) or h,box,size,pivot) then
                        if flush then legacy=nil else flush=wall.i end
                    else
                        -- A nearby wall is only excludable when the saved
                        -- span identifies its thin axis and leaves an air gap.
                        local span=math.max(tonumber(w.size[1]),tonumber(w.size[3]))
                        local depth=math.min(tonumber(w.size[1]),tonumber(w.size[3]))
                        local gap=math.abs(wall.cf:PointToObjectSpace(box.Position).Z)-
                            (depth+math.min(size.X,size.Z))*.5
                        if math.abs(span-tonumber(w.length))>.02 or gap<=.15 then legacy=nil
                        else table.insert(legacy,wall.i) end
                    end
                end
                if nested and ref and tostring(w.finishGuid)~=ref then mount.reason="conflicting source wall link";break end
                if nested and not fits then mount.reason="recapture with the door closed";break end
                if not fits then continue end
                if nested then
                    mount.index=wall.i
                    candidates=1
                    break
                end
                if (not ref or ref==tostring(w.finishGuid)) and
                    (not p.wallIndex or p.wallIndex==wall.i) then
                    mount.index=wall.i
                    candidates+=1
                end
            end
            if p.wallUnresolved then
                mount.reason=type(p.wallReason)=="string" and p.wallReason or "unclear saved wall link, recapture with the door closed"
                if legacy and flush then
                    mount.index,mount.checkWalls=flush,legacy
                end
            elseif candidates>1 then mount.reason="ambiguous source wall"
            elseif not mount.reason and not mount.index and (near or ref or p.wallIndex) then
                mount.reason=ref and "unmatched source wall link" or "source wall unclear"
            end
            if source then
                if mount.reason then p.wallUnresolved=true;p.wallReason=mount.reason else p.wallIndex=mount.index end
            end
            if not source and openingCategory(p.category) and not p.wallIndex and
                mount.reason=="unmatched source wall link" and unpackCf(p.boundsOffset) then
                local found,n,same=nil,0,0
                local fit=p.category=="Doors" and flushDoor or repair.windowFit
                for _,wall in ipairs(walls) do
                    local w=wall.p
                    if tonumber(w.lv)~=tonumber(p.lv) then continue end
                    same+=1
                    if fit(wall.cf,tonumber(w.length),tonumber(w.height) or h,box,size,pivot) then
                        found,n=wall.i,n+1
                    end
                end
                if n==1 then
                    mount.index,mount.reason,mount.recovered=found,nil,true
                else
                    mount.reason=mount.reason.." | "..n.." fitting walls | "..same.." saved on level, "..#walls.." total"
                end
            end
            if mount.reason and mount.reason:find("unmatched source wall link",1,true) and #walls==0 then
                if source and ref then p.panelRef=ref end
                if not source and not p.wallIndex and unpackCf(p.boundsOffset) then
                    repair.panelMount(bp,mount,p.panelRef)
                end
            end
            plan.openings[i]=mount
        else
            -- Storey tags alone don't distinguish a light hanging underneath
            -- a deck from an ornament standing on it. Use the actual contact.
            local hanger=p.category=="Lights" or p.category=="Ceilings"
            local nearby=cells[key(math.floor(box.X/16),math.floor(box.Z/16))]
            local candidates=nearby or spill
            if nearby and #spill>0 then
                candidates=table.clone(nearby)
                for _,f in ipairs(spill) do table.insert(candidates,f) end
                table.sort(candidates,function(a,b) return a.i<b.i end)
            end
            for _,f in ipairs(candidates) do
                local dims=f.dims
                local up=f.cf.UpVector
                local pos=f.cf:PointToObjectSpace(box.Position)
                if math.abs(pos.X)>tonumber(dims[1])*.5+.01 or math.abs(pos.Z)>tonumber(dims[3])*.5+.01 then
                    continue
                end
                local half=(math.abs(up:Dot(box.RightVector))*size.X+math.abs(up:Dot(box.UpVector))*size.Y+
                    math.abs(up:Dot(box.LookVector))*size.Z+tonumber(dims[2]))*.5
                local dy=pos.Y*(up.Y<0 and -1 or 1)
                if math.abs(dy-half)<=.25 or (hanger and math.abs(dy+half)<=.5) then
                    plan.supports[i]=plan.supports[i] or {}
                    table.insert(plan.supports[i],f.i)
                end
            end
        end
    end
    return plan
end
local function roofSettings(object)
    local settings={}
    for _,key in ipairs({"RoofPitch","RoofHeight","RoofSlope","RoofWidth","RoofDepth",
        "RoofLength","RoofX","RoofZ","RoofRotation","RoofOverhang","RoofThickness"}) do
        local value=object:GetAttribute(key)
        if type(value)=="number" then settings[key]=value end
    end
    return settings
end
repair.podiumNames={["114"]="Wooden Large Floor Podium",["124"]="Modern Large Floor Podium"}
-- Only known Outdoor vehicles are outside the main build. Keep the full
-- save and its indices for wall links, progress records and CHECK SPOTS.
repair.vehicleIds={[9007]=true,[9009]=true,[9010]=true,[9036]=true,[9037]=true,
    [9040]=true,[9053]=true,[9062]=true,[9065]=true}
function repair.isVehicle(p)
    return p.kind=="Item" and p.category=="Outdoor" and repair.vehicleIds[tonumber(p.id)]
end
function repair.buildScope(bp)
    local scope={total=#bp.parts,ignored={}}
    for i,p in ipairs(bp.parts) do
        if repair.isVehicle(p) then
            scope.ignored[i]=true
            scope.total-=1
        end
    end
    return scope
end
-- A repeatedly unanswered outdoor order must not become the first
-- guest placement probe on every repair. Keep matching and moving live ones.
function repair.holdGuestOutdoor(p,issue)
    return repair.guest and p.kind=="Item" and p.category=="Outdoor" and not repair.isVehicle(p)
        and issue and issue.kind=="missing" and (issue.attempts or 0)>=3
end
-- Catalog entries with a known free-standing Outdoor pivot. Do not infer
-- a move contract for other catalog entries just from their category.
repair.heightItems={["205"]=true,["232"]=true,["233"]=true,["235"]=true,["280"]=true}
function repair.heightItem(p)
    return p.kind=="Item" and p.category=="Outdoor" and repair.heightItems[tostring(p.id)]
end
repair.guestMoveLimit=30
-- An old save can identify the catalog entry without enough geometry
-- to move it safely. Still leave its purchase to the plot owner.
function repair.ownerSupplies(p)
    return repair.guest and p.kind=="Item" and p.category=="Shelves" and
        repair.podiumNames[tostring(p.id)]~=nil
end
function repair.isPodium(p)
    local name=repair.podiumNames[tostring(p.id)]
    if p.kind~="Item" or p.category~="Shelves" or not name or
        p.deck or not validSize(p.size) then return false end
    -- A grouped blueprint still records each member's individual pose.
    -- Only use that pose for an ungrouped, confirmed guest source.
    if p.grouped and not repair.guest then return false end
    return p.name==name or p.salePoints~=nil or p.legacyBounds or
        ((p.name~=nil or repair.guest) and math.abs(p.size[1]-7.6)<.02 and math.abs(p.size[2]-.6)<.02 and
            math.abs(p.size[3]-10.05)<.02)
end
-- The selling surface is defined by the shelf's attachments. Neither a
-- bounding-box center nor a catalog-wide offset identifies this surface.
function repair.salePoints(row)
    if row.salePoints~=nil then return row.salePoints or nil end
    local points,seen={},{}
    for _,att in ipairs(row.object:GetDescendants()) do
        if not att:IsA("Attachment") or not att.Name:match("^SnapPoint") then continue end
        local name=att.Name
        if seen[name] or #points>=32 or typeof(att.WorldCFrame)~="CFrame" then
            row.salePoints=false
            row.slotError="ambiguous selling points"
            return
        end
        seen[name]=true
        local w,d=tonumber(att:GetAttribute("SlotWidth")),tonumber(att:GetAttribute("SlotDepth"))
        local point={name=name,cf=packCf(row.cf:ToObjectSpace(att.WorldCFrame))}
        if w and d and w>0 and d>0 and w<=64 and d<=64 then
            point.width,point.depth=w,d
        end
        table.insert(points,point)
    end
    table.sort(points,function(a,b) return a.name<b.name end)
    row.salePoints=#points>0 and points or false
    return row.salePoints or nil
end
local function capture(plot,items,ignored)
    local origin=plotFrame(plot)
    if not origin then return nil,"Could not read this plot's origin" end
    local bp={format="plotcopier-1",version=1,plotRelativeFloors=true,
        name=plot.Name.."_"..os.date("%Y%m%d_%H%M"),
        creator=(function()
            local owner,raw=ownerInfo(plot)
            return owner and owner.Name or raw or "Unknown"
        end)(),
        sourcePlot=plot.Name,created=os.time(),storeyHeight=getStoreyHeight(),parts={}}
    if not items then items,ignored=scene(plot,true) end
    if #items>12000 then return nil,"Plot exceeds the 12,000 piece save limit" end
    for _,item in ipairs(items) do
        local object,cf,size=item.object,item.cf,item.size
        local lv=inferredStorey(item,origin,bp.storeyHeight)
        local row={kind=item.kind,id=item.id,category=item.category,
            lv=math.clamp(math.floor(lv),0,4),ceilingStorey=item.ceilingStorey,name=object.Name,
            cf=packCf(origin:ToObjectSpace(cf)),size={size.X,size.Y,size.Z}}
        row.color,row.material,row.finishParts,row.customColor,row.customMaterial=extractFinish(object)
        row.finishGuid=object:GetAttribute("GUID")
        if item.kind=="Item" then
            -- The model pivot can sit at a foot or hinge, well outside the box center.
            row.boundsOffset=packCf(cf:ToObjectSpace(item.boundsCf))
            row.grouped=item.grouped or nil
            row.deck=item.deck
            if repair.isPodium(row) then
                row.salePoints=repair.salePoints(item)
                row.slotError=item.slotError
            end
        elseif item.kind=="Wall" then row.length=item.length;row.height=item.height
        elseif item.kind=="Roof" then
            row.style=item.style or "Hip"
            row.roofSettings=roofSettings(object)
        end
        bp.parts[#bp.parts+1]=row
    end
    if #bp.parts==0 then return nil,"No supported structures visible; plot may not have streamed in" end
    local plan=supportPlan(bp,items)
    local mounted,unclear=0,0
    for _,mount in pairs(plan.openings) do
        if mount.reason then unclear+=1 elseif mount.index then mounted+=1 end
    end
    log("Door/window wall links: "..mounted.." linked, "..unclear.." unclear.")
    local byCategory,slabs,platforms,totals={},{},{},{}
    local colored=0
    for _,piece in ipairs(bp.parts) do
        byCategory[piece.category]=(byCategory[piece.category] or 0)+1
        local lv=levelOf(piece)
        totals[lv]=(totals[lv] or 0)+1
        if piece.kind=="Floor" then slabs[lv]=(slabs[lv] or 0)+1 end
        if piece.deck then platforms[lv]=(platforms[lv] or 0)+1 end
        if piece.color then colored=colored+1 end
    end
    local summary={}
    for category,count in pairs(byCategory) do
        summary[#summary+1]=tostring(category)..":"..count
    end
    table.sort(summary)
    log("Source storey height "..bp.storeyHeight.." | "..table.concat(summary,", "))
    for level=0,4 do
        if totals[level] then
            log(string.format("F%d | captured %d parts | %d slabs, %d platform candidates",
                level+1,totals[level],slabs[level] or 0,platforms[level] or 0))
        end
    end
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
local function canPlace(part)
    if not unpackCf(part.cf) or not validSize(part.size) then return false end
    if part.kind=="Wall" then return part.id~=nil and (tonumber(part.length) or 0)>=1 end
    if isCeiling(part) then return part.kind=="Floor" and part.ceilingStorey~=nil end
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
-- F1 through F5 are human-facing labels. Only the placement calls use 0..4.
local function showFloors(bp,state,activeLevel)
    local rows={}
    for lv=0,4 do rows[lv]={parts=0,matchedParts=0,saved=0,verified=0,available=0,platforms=0} end
    for i,p in ipairs(bp and bp.parts or {}) do
        if state and state.scope and state.scope.ignored[i] then continue end
        local row=rows[levelOf(p)]
        row.parts+=1
        if state and state.matched[i] then row.matchedParts+=1 end
        if not isDeck(p) then continue end
        if p.deck then row.platforms+=1 end
        row.saved+=1
        if state then
            local issue=state.issues[i]
            if state.matched[i] then row.verified+=1
            elseif issue and (issue.kind=="missing" or issue.kind=="partial") then row.available+=1
            elseif issue then row.reason=issue.reason or issue.kind end
        end
    end
    for lv,row in pairs(rows) do
        local button=floorButtons[lv]
        if not button or (armed and armed.onlyLevel==lv) then continue end
        local label="F"..(lv+1).."  "
        if not bp then label=label.."—"
        elseif state and row.saved==0 and row.parts>0 then
            label=label..row.matchedParts.."/"..row.parts.."\nparts only"
        else
            if state and row.saved>0 then label=label..row.verified.."/"..row.saved
            else label=label.."Deck "..row.saved end
            label=label.."\n"..row.parts..(row.parts==1 and " part" or " parts")
        end
        button.Text=label
        button.BackgroundColor3=activeLevel==lv and COLORS.purple or COLORS.raised
        button.TextColor3=activeLevel==lv and COLORS.bg or row.parts==0 and COLORS.dim or
            row.saved==0 and state and (row.matchedParts==row.parts and COLORS.green or COLORS.red) or
            (row.saved==0 and lv>0) and COLORS.red or
            not state and COLORS.ink or row.verified==row.saved and COLORS.green or COLORS.red
    end
    return rows
end
local panelW=math.floor((W-44)/2)
local panelY=103
local panelH=H-328
local left=round(make("Frame",{Position=UDim2.fromOffset(14,panelY),
    Size=UDim2.fromOffset(panelW,panelH),BackgroundColor3=COLORS.side,
    BorderSizePixel=0},win),9)
local right=round(make("Frame",{Position=UDim2.fromOffset(30+panelW,panelY),
    Size=UDim2.fromOffset(panelW,panelH),BackgroundColor3=COLORS.side,
    BorderSizePixel=0},win),9)
repair.selector=btn(left,"BUILD FOR ▾  ME",6,4,panelW-12,25,function()
    if busy then return end
    disarm()
    repair.picking=not repair.picking
    repair.redraw(true)
end,true)
repair.selector.TextSize=11
txt(right,W<440 and "SAVES" or "SAVED BASES",8,8,panelW-90,22,11,COLORS.ink,true)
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
    Size=UDim2.fromOffset(W-208,31),Text="",PlaceholderText=W<460 and "Base name" or "Name this copied base",
    TextSize=13,TextColor3=COLORS.ink,
    PlaceholderColor3=COLORS.dim,BackgroundColor3=COLORS.raised,
    ClearTextOnFocus=false,Font=Enum.Font.Gotham,BorderSizePixel=0},win),7)
do
    local sell=repair.sell
    sell.custom=true
    sell.mode=btn(win,"STAND HERE",W-187,nameY,82,31,function()
        if busy then return end
        disarm()
        sell.custom=not sell.custom
        sell.mode.Text=sell.custom and "STAND HERE" or "SAVED FIRST"
        inform(sell.custom and "Stand on a selling square for STACK SELL AREA or MOVE PODIUMS." or
            "Saved stacks first. With none saved, stand on a bottom square.")
    end)
    sell.mode.TextSize=10
    txt(win,"Stacks",W-99,nameY,41,31,11,COLORS.dim,true)
    sell.count=round(make("TextBox",{Position=UDim2.fromOffset(W-56,nameY),Size=UDim2.fromOffset(42,31),
        Text="1",TextSize=15,TextColor3=COLORS.ink,BackgroundColor3=COLORS.raised,
        ClearTextOnFocus=true,Font=Enum.Font.GothamBold,BorderSizePixel=0},win),7)
    function sell.quantity()
        local value=sell.count.Text
        local n=value:match("^%d+$") and tonumber(value)
        if n and n>=1 and n<=800 then return n end -- same 12,000-piece ceiling as saves
        return nil,"Enter a whole stack count from 1 to 800."
    end
    connect(sell.count:GetPropertyChangedSignal("Text"),function()
        if not busy and (armed or checking or deletion) then disarm();inform("Stack count changed. Preview again.") end
    end)
end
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
    local identity={repair.picking and "pick" or "source"}
    repair.selector.Text=repair.picking and "CANCEL  •  PICK PLAYER" or
        ("BUILD FOR ▾  "..(repair.guest and "@"..repair.guest.owner.Name or "ME"))
    repair.selector.TextTruncate=Enum.TextTruncate.AtEnd
    if repair.stackButton then
        local moving=armed and ((armed.ownerRun and armed.ownerRun.moveOnly) or (armed.stacks and armed.podiumButton))
        repair.stackButton.Text=moving and "CONFIRM MOVES" or
            (armed and armed.podiumButton and armed.guestJobs and ("CONFIRM "..#armed.guestJobs) or "MOVE PODIUMS")
    end
    if repair.layoutTools then repair.layoutTools() end
    if repair.picking then table.insert(rows,{id=false,label="My plot"}) end
    for _,p in ipairs(plots()) do
        if repair.picking then
            local owner=ownerInfo(p)
            if owner and owner~=player then
                local label="@"..owner.Name.."  •  "..p.Name
                table.insert(rows,{id={owner=owner,plot=p},label=label})
                table.insert(identity,label)
            end
            continue
        end
        local label=p.Name.."  •  "..plotOwnerLabel(p)
        rows[#rows+1]={id=p.Name,label=label}
        identity[#identity+1]=label
    end
    local signature=table.concat(identity,"|").."|selected:"..tostring(selectedPlot)
    if not force and signature==plotListSignature then return end
    plotListSignature=signature
    fillScroll(leftScroll,rows,selectedPlot,function(value)
        if busy then return end
        disarm()
        if repair.picking then
            repair.picking=false
            if value and (value.owner.Parent~=Players or ownerInfo(value.plot)~=value.owner) then
                updatePlotRows(true);inform("Plot changed. Select again.",true);return
            end
            repair.guest=value or nil
            updatePlotRows(true)
            if not value then inform("My plot selected. Exit guest Build before pasting.");return end
            local dst,why=repair.destination()
            if dst then inform(why or ("Building for @"..value.owner.Name),why~=nil);return end
            local ok,arrived=pcall(repair.visit,value.plot)
            inform((ok and arrived and "Open Build on " or "Go to and open Build on ").."@"..value.owner.Name.."'s plot.")
            return
        end
        selectedPlot=value
        local plot=getSelectedPlot()
        if plot then
            inform("Selected "..plot.Name.." — "..plotOwnerLabel(plot))
        end
        updatePlotRows(true)
    end)
end
repair.redraw=updatePlotRows
refresh=function()
    updatePlotRows(true)
    fillScroll(rightScroll,sortedLibrary(),selectedBase,function(value)
        if busy then return end
        selectedBase=value
        disarm()
        local item=library[value]
        if item and item.bp then
            current=item.bp
            nameEntry.Text=item.stem or current.name or ""
            inform("Selected "..nameEntry.Text..". Tap PASTE / REPAIR to preview.")
        end
        refresh()
    end)
    local levels=showFloors(current)
    if current then
        local counts,supported=stat(current)
        local platforms=0
        for _,row in pairs(levels) do platforms+=row.platforms end
        detail.Text=string.format("%d parts | %d slabs + %d possible platforms | W:%d I:%d R:%d",
            #current.parts,counts.Floor,platforms,counts.Wall,counts.Item,counts.Roof)
        if supported<#current.parts then detail.Text=(#current.parts-supported).." unsupported | "..detail.Text end
    else
        detail.Text="Copy a visible plot to capture its structure."
    end
end
-- Only direct children of SavedBases are candidates. A file picker may
-- return an absolute workspace path or Windows separators. Never derive a
-- deletion path from the name field or from the contents of a blueprint.
local function baseFile(path)
    if type(path)~="string" then return end
    local normalized=path:gsub("\\","/")
    if ("/"..normalized.."/"):find("/../",1,true) then return end
    local dir,file=normalized:match("^(.*)/([^/]+)$")
    if not file or (dir~=folder and dir:sub(-#folder-1)~="/"..folder) then return end
    local key=file:lower()
    if not key:match("^.+%.json$") or key:find("_progress_",1,true) or
        key=="plotstudio_diagnostic.json" or key:find(":",1,true) then return end
    return folder.."/"..file,file:sub(1,-6)
end
local function loadLocal()
    if type(listfiles)~="function" or type(readfile)~="function" then return end
    ensureFolder()
    local ok,items=pcall(listfiles,folder)
    if not ok or type(items)~="table" then return end
    for _,filePath in ipairs(items) do
        local file,name=baseFile(filePath)
        if file then
            local got,contents=pcall(readfile,filePath)
            if got then
                local ok,bp=pcall(getBPfromText,contents)
                if ok and bp then
                    library["local:"..file]={label="💾 "..name,bp=bp,path=filePath,stem=name}
                end
            end
        end
    end
end
local function chooseBase()
    local item=library[selectedBase]
    return item and item.bp or current
end
local function saveCurrent()
    if busy then inform("Stop the current transfer first",true);return end
    disarm()
    if not current then inform("Copy a plot or select a base first",true);return end
    local newName=nameEntry.Text
    if newName=="" then newName=current.name or "CopiedBase" end
    newName=safeName(newName)
    if newName=="" then inform("Choose a valid base name",true);return end
    local file=folder.."/"..newName..".json"
    if not baseFile(file) then inform("That name is reserved. Choose another.",true);return end
    local saved=table.clone(current)
    saved.name=newName
    if hasFileAPI() then
        ensureFolder()
        local ok,err=pcall(writefile,file,Http:JSONEncode(saved))
        if not ok then inform("JSON save failed: "..tostring(err),true);return end
        selectedBase="local:"..file
        library[selectedBase]={label="💾 "..newName,bp=saved,path=file}
        inform("Saved "..newName.." to "..file)
    else
        selectedBase="memory:"..newName
        library[selectedBase]={label="◉ "..newName.." (session only)",bp=saved}
        inform("No file access. Saved "..newName.." for this session only.",true)
    end
    current=saved
    nameEntry.Text=newName
    refresh()
end
-- Only the selected save goes to the fixed, write-only blueprint inbox.
-- A receipt is "published" only after the sync job reads back the Git blob.
do
 (function()
    local endpoint="https://plotstudio-saves.syndicate-hub.workers.dev"
    local sending,latest
    local function sameData(a,b)
        if type(a)~="table" then return a==b end
        if type(b)~="table" then return false end
        for k,v in pairs(a) do if not sameData(v,b[k]) then return false end end
        for k in pairs(b) do if a[k]==nil then return false end end
        return true
    end
    local function savedEntry()
        local entry=library[selectedBase]
        if not entry or entry.bp~=current or not current or current.format~="plotcopier-1"
            or type(current.parts)~="table" or #current.parts==0 or #current.parts>12000 then
            return nil,"Select a saved base first."
        end
        local name,raw
        if entry.path then
            local file,stem=baseFile(entry.path)
            if not file or selectedBase~="local:"..file then return nil,"Select a local save." end
            local read,data=pcall(readfile,entry.path)
            if not read or type(data)~="string" then return nil,"Cannot read this save." end
            local ok,disk=pcall(getBPfromText,data)
            if not ok or not disk then return nil,"Invalid local save." end
            if not sameData(disk,current) then
                -- First saves may still have unrounded floats or unmigrated
                -- floor fields. Compare both through the same JSON reader.
                local valid,selected=pcall(function() return getBPfromText(Http:JSONEncode(current)) end)
                if not valid or not sameData(disk,selected) then
                    return nil,"Local save changed. Reload Plot Studio first."
                end
            end
            name,raw=stem,data
        elseif selectedBase=="memory:"..current.name then
            name,raw=current.name,Http:JSONEncode(current)
        else return nil,"Select a local or session save." end
        local stem=safeName(name)
        if stem=="" or not baseFile(folder.."/"..stem..".json") then return nil,"Choose a valid save name." end
        if #raw>8*1024*1024 then return nil,"Save exceeds the 8 MB upload limit." end
        return {entry=entry,raw=raw,stem=stem}
    end
    local function report(job,message,err)
        if not alive then return end
        if latest==job and library[selectedBase]==job.entry and not busy and not checking and not armed and not deletion then
            inform(message,err)
        else log(message) end
    end
    local function call(send,path,body)
        local ok,r=pcall(send,{Url=endpoint..path,Method=body and "POST" or "GET",
            Headers={["Content-Type"]="application/json",Authorization="Bearer "..repair.uploadKey},Body=body})
        if not ok or type(r)~="table" then return nil end
        local parsed,data=pcall(Http.JSONDecode,Http,r.Body or "")
        return tonumber(r.StatusCode or r.Status),parsed and type(data)=="table" and data or {}
    end
    local function publish(job)
        job.done=true
        log("Published in SavedBases/"..job.file)
        report(job,"GitHub verified | "..job.stem..".json in SavedBases")
    end
    local function receipt(job,send,attempt)
        if not alive or job.done then return end
        local code,res=call(send,"/status/"..job.file)
        if code==200 and res.file==job.file and res.state=="published" then
            publish(job)
        elseif attempt<30 and alive then
            task.delay(60,receipt,job,send,attempt+1)
        else
            report(job,"GitHub still unconfirmed | "..job.stem..". Keep the local copy.",true)
        end
    end
    function repair.uploadSelected()
        if busy or checking then inform("Wait for the current action to finish.",true);return end
        if sending then inform("Upload already in progress.");return end
        disarm()
        local ok,job,why=pcall(savedEntry)
        if not ok then inform("Unable to read this saved base.",true);return end
        if not job then inform(why,true);return end
        if type(repair.uploadKey)~="string" or #repair.uploadKey~=64 or not repair.uploadKey:match("^%x+$") then
            inform("Use your private Plot Studio loader for GitHub uploads.",true);return
        end
        local send=request or http_request or (syn and syn.request) or (http and http.request) or
            (fluxus and fluxus.request) or ENV.request
        if type(send)~="function" then inform("This device has no HTTP upload support.",true);return end
        sending,latest=job,job
        repair.uploadButton.Text="UPLOADING..."
        detail.Text="Public GitHub backup. Only the selected saved base is sent."
        inform("Uploading "..job.stem.." to SavedBases...")
        local function finish()
            if sending==job then
                sending=nil
                if alive then repair.uploadButton.Text=repair.uploadLabel end
            end
        end
        if task.delay then task.delay(45,function()
            if sending==job then finish();report(job,"Upload timed out. Check SavedBases before retrying.",true) end
        end) end
        task.spawn(function()
            local code,res=call(send,"/upload/"..job.stem,job.raw)
            job.raw=nil
            finish()
            if not alive then return end
            local file=res and res.file
            local hash=type(file)=="string" and file:sub(#job.stem+1):match("^%-([a-f0-9]+)%.json$")
            if not hash or #hash~=32 or file:sub(1,#job.stem)~=job.stem then
                local err=code==403 and "Private loader not accepted." or code==429 and "Queue busy. Try later." or
                    code==422 and "Invalid blueprint." or code==413 and "Check the save size." or "Check connection."
                report(job,"Upload unconfirmed. "..err,true)
                return
            end
            job.file=file
            if code==200 and res.state=="published" then publish(job)
            elseif code==202 and res.state=="queued" then
                log("Queued for GitHub | SavedBases/"..file)
                report(job,"GitHub queued | "..job.stem.." | Sync continues if you leave.")
                if task.delay then task.delay(60,receipt,job,send,1) end
            else report(job,"GitHub upload unconfirmed. Keep your local copy.",true) end
        end)
    end
 end)()
end
local function deleteSelected()
    if busy then inform("Stop the transfer first.",true);return end
    local id,confirm=selectedBase,deletion
    local entry=library[id]
    disarm()
    if not entry or entry.bp~=current then inform("Select a saved base on the right first.",true);return end
    local name,body=current.name
    if entry.path then
        local file,stem=baseFile(entry.path)
        if not file or id~="local:"..file then inform("Cannot delete this path.",true);return end
        name=stem
        if type(delfile)~="function" then inform("File deletion unavailable on this device.",true);return end
        local ok,data=pcall(readfile,entry.path)
        if not ok or type(data)~="string" or not getBPfromText(data) then
            inform("Cannot verify this saved base. No file removed.",true);return
        end
        body=data
    elseif id~="memory:"..name then
        inform("Select a local or session base.",true);return
    end
    if not confirm or confirm.entry~=entry or os.clock()>confirm.untilTime then
        deletion={entry=entry,body=body,untilTime=os.clock()+12}
        deleteButton.Text="DELETE?"
        detail.Text="Tap DELETE? again within 12 seconds. STOP cancels. Your plot stays intact."
        inform("Delete saved base "..name.."?",true)
        return
    end
    if confirm.body~=body or entry~=library[selectedBase] then
        inform("The save changed. Nothing deleted.",true);return
    end
    if entry.path then
        local ok,result=pcall(delfile,entry.path)
        if not ok or result==false then inform("Could not delete "..name..".",true);return end
        local verified,exists
        if type(isfile)=="function" then
            verified,exists=pcall(isfile,entry.path)
        else
            verified,exists=pcall(function()
                for _,path in ipairs(listfiles(folder)) do
                    if baseFile(path)==baseFile(entry.path) then return true end
                end
                return false
            end)
        end
        if not verified or exists~=false then inform("Could not verify deletion of "..name..".",true);return end
    end
    library[id]=nil
    selectedBase,current=nil,nil
    nameEntry.Text=""
    refresh()
    inform("Deleted saved base "..name..". Your plot is unchanged.")
end
-- Remove only round-off from a plot-space quarter-grid coordinate or
-- cardinal rotation. Keep the exact height, free angles and custom offsets.
function repair.podiumPose(p)
    local cf=unpackCf(p.cf)
    if not cf or p.legacyBounds then return cf end
    local function clean(n)
        local v=math.round(n*4)/4
        return math.abs(v-n)<.0005 and v or n
    end
    local facing=cf.Rotation
    local yaw=math.atan2(-cf.RightVector.Z,cf.RightVector.X)
    local cardinal=CFrame.Angles(0,math.round(yaw/(math.pi/2))*(math.pi/2),0)
    if (cardinal.RightVector-cf.RightVector).Magnitude<.0001 and
        (cardinal.UpVector-cf.UpVector).Magnitude<.0001 then facing=cardinal end
    return CFrame.new(clean(cf.X),cf.Y,clean(cf.Z))*facing
end
local function expectedCf(part,origin)
    local cf=repair.isPodium(part) and repair.podiumPose(part) or unpackCf(part.cf)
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
    if p.kind~=row.kind or isCeiling(p)~=isCeiling(row) then return false end
    if p.kind=="Item" then
        if openingCategory(p.category) or openingCategory(row.category) then
            return p.category==row.category and p.id~=nil and row.id==tostring(p.id)
        end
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
    -- Older cylinder saves can contain the whole model box (diameter,
    -- length, diameter). Accept the child's X-axis measurement only when
    -- the relative frame proves the same center, shaft and circular ends.
    if p.category=="Shapes" and tostring(p.id)=="260" and row.category=="Shapes" and
        not p.legacyBounds and not p.deck and math.abs(size.Y-size.Z)<.001 and
        math.abs(tonumber(p.size[1])-tonumber(p.size[3]))<.001 and
        math.abs(tonumber(p.size[1])-size.Y)<=SIZE_EPS and
        math.abs(tonumber(p.size[2])-size.X)<=SIZE_EPS and
        math.abs(tonumber(p.size[3])-size.Z)<=SIZE_EPS then
        local saved=unpackCf(p.boundsOffset)
        if saved and row.boundsCf and row.cf then
            local relative=(row.cf*saved):ToObjectSpace(row.boundsCf)
            if relative.Position.Magnitude<=.01 and math.abs(relative.RightVector.Y)>.999999 then
                return true
            end
        end
    end
    return math.abs(tonumber(p.size[1])-size.X)<=SIZE_EPS and
        math.abs(tonumber(p.size[2])-size.Y)<=SIZE_EPS and
        math.abs(tonumber(p.size[3])-size.Z)<=SIZE_EPS
end
local function observedCf(p,row)
    return p.legacyBounds and row.boundsCf or row.cf
end
local function mismatch(p,desired,row)
    if not sameType(p,row) then return "identity" end
    if isCeiling(p) and not row.ceilingStorey then return "ceiling size or height" end
    if row.lv and tonumber(p.lv) and row.lv~=tonumber(p.lv) then return "storey" end
    if p.kind=="Roof" and type(p.roofSettings)=="table" then
        for _,field in ipairs({"RoofHeight","RoofOverhang","RoofRotation","RoofPitch"}) do
            local wanted=tonumber(p.roofSettings[field])
            local got=row.object and tonumber(row.object:GetAttribute(field))
            if wanted and (not got or math.abs(wanted-got)>.001) then return field end
        end
    end
    if not sameGeometry(p,row) then return "size" end
    local actual=observedCf(p,row)
    local delta=desired.Position-actual.Position
    local podium=repair.isPodium(p)
    if delta.Magnitude>(podium and .01 or POSITION_EPS) then return "position" end
    if rotationError(desired,actual,p.kind=="Wall")>(podium and .15 or ANGLE_EPS) then return "rotation" end
    if podium and not p.legacyBounds and p.boundsOffset then
        local offset=unpackCf(p.boundsOffset)
        if not offset then return "invalid podium offset" end
        local box=desired*offset
        if (box.Position-row.boundsCf.Position).Magnitude>.01 then return "podium box position" end
        if rotationError(box,row.boundsCf)>.15 then return "podium box rotation" end
    end
    if p.deck then
        -- A platform's pivot may match while its supporting surface is off.
        local box=desired*(unpackCf(p.boundsOffset) or CFrame.identity)
        if (box.Position-row.boundsCf.Position).Magnitude>POSITION_EPS then return "deck position" end
        if rotationError(box,row.boundsCf)>ANGLE_EPS then return "deck rotation" end
    end
    if p.kind=="Wall" then
        local sign=desired.RightVector:Dot(actual.RightVector)<0 and -1 or 1
        local span=(desired.RightVector*tonumber(p.length)-actual.RightVector*(sign*row.length))*.5
        if (delta+span).Magnitude>POSITION_EPS or (delta-span).Magnitude>POSITION_EPS then
            return "wall ends"
        end
    end
end
-- A door can be at the exact saved pivot with a solid wall still behind it.
-- Only test opaque rectangular wall parts, excluding nested opening models.
-- A mesh/union's bounding box cannot prove that the opening is obstructed.
local function solidAtOpening(wall,center)
    local localPoint=wall.cf:PointToObjectSpace(center)
    local point=wall.cf*Vector3.new(localPoint.X,localPoint.Y,0)
    local obj=wall.object
    local function solid(part)
        if not part:IsA("Part") or part.Transparency>=.96 or part.Material==Enum.Material.Glass then
            return false
        end
        if part.Shape and part.Shape~=Enum.PartType.Block then return false end
        local pos=part.CFrame:PointToObjectSpace(point):Abs()
        local half=part.Size*.5
        return pos.X<half.X and pos.Y<half.Y and pos.Z<half.Z
    end
    local function visit(node)
        if node~=obj and openingCategory(buildCategory(node,"")) then return false end
        if node:IsA("BasePart") then return solid(node) end
        for _,child in ipairs(node:GetChildren()) do
            if visit(child) then return true end
        end
        return false
    end
    return visit(obj)
end
local function checkSupport(bp,plan,origin,physical,byGuid,matched,links,issues)
    local removed=0
    local walls,objects={},{}
    for _,row in ipairs(physical) do
        if row.kind=="Wall" then walls[#walls+1]=row end
        objects[row.object]=row
    end
    local function block(i,reason)
        if matched[i] then removed+=1 end
        matched[i],links[i]=nil,nil
        issues[i]={kind="blocked",reason=reason}
    end
    for i,indices in pairs(plan.supports) do
        if plan.ignored and plan.ignored[i] then continue end
        local supported=false
        for _,index in ipairs(indices) do
            if matched[index] then supported=true;break end
        end
        if not supported then
            local primary=indices[1]
            block(i,(isCeiling(bp.parts[primary]) and "waiting for ceiling #" or "waiting for upper slab #")..primary)
            issues[i].support=primary
        end
    end
    -- A saved partition can terminate exactly on the glazing plane.
    -- Model bounds include end caps. Compare wall centerline endpoints
    -- in both the blueprint and the destination before allowing the joint.
    local savedWalls={}
    for j,obj in pairs(links) do
        if matched[j] and bp.parts[j].kind=="Wall" then savedWalls[obj]=bp.parts[j] end
    end
    local function endsAt(frame,branch,length,center)
        if not frame or not branch or not length or length<=0 or
            frame.UpVector.Y<.9999 or branch.UpVector.Y<.9999 or
            math.abs(frame.RightVector:Dot(branch.RightVector))>.0005 then return false end
        local point=frame:PointToObjectSpace(branch.Position)
        local window=frame:PointToObjectSpace(center)
        return math.abs(math.abs(point.Z)-length*.5)<.015 and
            math.abs(point.X-window.X)<=2.01 and math.abs(window.Z)<=.25
    end
    local function savedJoint(p,mount,host,wall,box)
        if p.category~="Windows" or tostring(p.id)~="335" or not host or
            not p.wallIndex or p.wallIndex~=mount.index or p.wallUnresolved or
            not wall.guid or not byGuid[wall.guid] or not host.guid or not byGuid[host.guid] or
            math.abs(mount.size.X-4)>.02 or math.abs(mount.size.Y-5)>.02 or
            math.abs(mount.size.Z-.4)>.02 then return false end
        local a,b=savedWalls[host.object],savedWalls[wall.object]
        return a and b and tonumber(a.lv)==tonumber(p.lv) and tonumber(b.lv)==tonumber(p.lv)
            and endsAt(host.cf,wall.cf,wall.length,box.Position)
            and endsAt(unpackCf(a.cf),unpackCf(b.cf),tonumber(b.length),mount.box.Position)
    end
    local function opening(i,mount)
        if mount.reason and not mount.checkWalls then return mount.reason end
        local p=bp.parts[i]
        local box=origin*mount.box
        local target=expectedCf(p,origin)
        local index=mount.index
        local host=index and objects[links[index]]
        local obj=links[i]
        if index and not host then return "waiting for wall #"..index end
        if mount.panel then
            if not host or host.category~="Shapes" or host.grouped or not host.guid or not byGuid[host.guid] or
                not repair.panelFits(host.boundsCf,host.size,box,mount.size) then return "shape panel changed" end
            for _,other in ipairs(physical) do
                if other~=host and other.category=="Shapes" and repair.panelFits(other.boundsCf,other.size,box,mount.size) then
                    return "multiple live shape panels fit"
                end
            end
            if obj and wallReference(obj)~=host.guid then return "shape attachment not verified" end
            if not obj and issues[i] and issues[i].kind=="missing" then issues[i].panel=index end
        end
        if mount.checkWalls then
            local h=tonumber(bp.storeyHeight) or 15
            if not host.guid or not byGuid[host.guid] then return "wall ID missing or duplicated" end
            if not flushDoor(host.cf,host.length,host.height or h,box,mount.size,target) then return mount.reason end
            if obj then
                local door=objects[obj]
                if wallReference(obj)~=host.guid then return mount.reason end
                if not flushDoor(host.cf,host.length,host.height or h,door.boundsCf,door.size,door.cf) then return mount.reason end
            end
            -- Do not infer clearance from a missing or unstreamed candidate.
            for _,j in ipairs(mount.checkWalls) do
                local other=objects[links[j]]
                if not other then return "waiting for wall #"..j end
                local _,_,separate=wallFit(other.cf,other.length,other.height or h,box,mount.size,target,other)
                if not separate then return mount.reason end
            end
        end
        for _,wall in ipairs(walls) do
            if wall.lv and wall.lv~=tonumber(p.lv) then continue end
            local fits,close,separate=wallFit(wall.cf,wall.length,wall.height or tonumber(bp.storeyHeight) or 15,
                box,mount.size,target,host and wall~=host and wall)
            local fit=p.category=="Doors" and flushDoor or repair.windowFit
            if mount.recovered and fit(wall.cf,wall.length,wall.height or
                tonumber(bp.storeyHeight) or 15,box,mount.size,target) then
                if wall~=host then return "multiple live walls fit this opening" end
                fits=true
            elseif mount.recovered and wall==host then
                return "recovered wall no longer fits"
            end
            if wall==host and not fits then return "wall no longer fits" end
            -- The ordinary center test misses the far edge of deep bays.
            if mount.recovered and wall~=host and wall.boundsCf and wall.size and
                (wall.boundsCf.Position-box.Position).Magnitude<=(wall.size.Magnitude+mount.size.Magnitude)*.5 then
                close,separate=true,false
            end
            if wall~=host and close and not separate then
                -- Check actual window bounds against short returns and end
                -- walls. Allow flush edges within coordinate rounding error.
                local clear,penetration=false,math.huge
                if host and p.category=="Windows" and wall.boundsCf and wall.size then
                    local frame=wall.boundsCf
                    local delta=frame.Position-box.Position
                    for _,axis in ipairs({box.RightVector,box.LookVector,box.UpVector,
                        frame.RightVector,frame.LookVector,frame.UpVector}) do
                        local radii=box:VectorToObjectSpace(axis):Abs():Dot(mount.size)
                            +frame:VectorToObjectSpace(axis):Abs():Dot(wall.size)
                        penetration=math.min(penetration,radii*.5-math.abs(delta:Dot(axis)))
                        if penetration<=.002 then clear=true;break end
                    end
                end
                if not clear and penetration<=.42 and savedJoint(p,mount,host,wall,box) then
                    clear=true
                end
                if not clear then
                    if penetration<math.huge then
                        return string.format("another wall overlaps this opening | wall at %s | overlap %.3f | length %s | axis %s | saved host %s",
                            tostring(origin:ToObjectSpace(wall.cf).Position),penetration,tostring(wall.length),
                            tostring(origin:VectorToObjectSpace(wall.cf.RightVector)),tostring(p.wallIndex))
                    end
                    return "another wall overlaps this opening"
                end
            end
        end
        if obj then
            local ref=wallReference(obj)
            if ref and (not host or ref~=host.guid) then return "attached to a different wall" end
            if host and solidAtOpening(mount.panel and {object=host.object,cf=host.boundsCf} or host,box.Position) then
                return "solid wall behind existing "..p.category.." #"..i..". Clear that opening before repair"
            end
        elseif issues[i] and issues[i].kind=="missing" then
            for _,row in ipairs(physical) do
                if (openingCategory(row.category) or row.id==tostring(p.id)) and
                    (row.cf.Position-target.Position).Magnitude<.5 then
                    return "opening already occupied"
                end
            end
            if host then
                if not host.guid or not byGuid[host.guid] then return "wall ID missing or duplicated" end
                -- A lone wall cannot explain the old ambiguity. Ask for a
                -- manual placement only after verifying that wall is usable.
                if mount.checkWalls and #mount.checkWalls==0 then
                    return "unconfirmed link. Install the closed door on wall #"..index.." and check spots, or recapture"
                end
                issues[i].wall=host
            end
        end
    end
    for i,mount in pairs(plan.openings) do
        local reason=opening(i,mount)
        if reason then block(i,reason) end
    end
    return removed
end
-- In a slab's own X/Z frame, subtract a rectangle without filling any
-- area outside the original. Each remaining rectangle is an actual gap.
local FLOOR_SEAM=.01
-- A generic Ceilings item can have the same catalog ID and center X/Z as
-- a thin panel. Project all three axes, including the width of a tilted
-- object. A positive gap measures the air between the two nearest faces.
local function panelGap(p,goal,row)
    local normal=goal.UpVector
    local box,size=row.cf,row.size
    local half=(math.abs(normal:Dot(box.RightVector))*size.X+
        math.abs(normal:Dot(box.UpVector))*size.Y+math.abs(normal:Dot(box.LookVector))*size.Z)*.5
    return math.abs(normal:Dot(box.Position-goal.Position))-half-tonumber(p.size[2])*.5
end
local function separatePanel(p,goal,row)
    if not isCeiling(p) or p.ceilingStorey==nil or not isCeiling(row) or
        row.ceilingStorey~=nil or row.size.Y<=.15 or goal.UpVector.Y<.99999 then return end
    local gap=panelGap(p,goal,row)
    -- Keep a 0.02-stud clearance margin. An actual thin panel near its
    -- target still needs review even when someone nudged it vertically.
    if gap>.02 then return gap end
end
local function subtractFloor(gaps,x1,x2,z1,z2)
    local out,removed={},0
    local function add(a,b,c,d)
        if b-a>FLOOR_SEAM and d-c>FLOOR_SEAM then
            out[#out+1]={a,b,c,d}
        end
    end
    for _,g in ipairs(gaps) do
        local a,b=math.max(x1,g[1]),math.min(x2,g[2])
        local c,d=math.max(z1,g[3]),math.min(z2,g[4])
        if b>a and d>c then
            removed+=(b-a)*(d-c)
            add(g[1],a,g[3],g[4])
            add(b,g[2],g[3],g[4])
            add(a,b,g[3],c)
            add(a,b,d,g[4])
        else
            out[#out+1]=g
        end
    end
    return out,removed
end
-- Rectangles with the same footprint can have swapped width/depth, or
-- several smaller tiles. Only use whole, unclaimed, non-overlapping tiles.
local function floorCoverage(p,goal,rows,claimed,separated)
    if goal.UpVector.Y<.99999 then return end
    local x,y,z=tonumber(p.size[1])*.5,tonumber(p.size[2]),tonumber(p.size[3])*.5
    local gaps,tiles={{-x,x,-z,z}},{}
    local function conflict(row)
        return nil,nil,isCeiling(p) and "ceiling overlap or shift" or "overlapping or shifted floor",row
    end
    local ceiling=isCeiling(p)
    for _,row in ipairs(rows) do
        -- A floor and its finished underside can share an X/Z footprint.
        if ceiling~=isCeiling(row) then continue end
        local s=row.size
        local offset=goal:PointToObjectSpace(row.cf.Position)
        if math.abs(offset.X)>x+s.X+s.Y+s.Z or math.abs(offset.Z)>z+s.X+s.Y+s.Z then continue end
        local right=goal:VectorToObjectSpace(row.cf.RightVector):Abs()
        local forward=goal:VectorToObjectSpace(row.cf.LookVector):Abs()
        local up=goal:VectorToObjectSpace(row.cf.UpVector):Abs()
        local dy=(right.Y*s.X+up.Y*s.Y+forward.Y*s.Z)*.5
        if math.abs(offset.Y)>math.max(1,dy+y*.5) then continue end
        local dx=(right.X*s.X+up.X*s.Y+forward.X*s.Z)*.5
        local dz=(right.Z*s.X+up.Z*s.Y+forward.Z*s.Z)*.5
        if math.abs(offset.X)>=x+dx-FLOOR_SEAM or math.abs(offset.Z)>=z+dz-FLOOR_SEAM then continue end
        local gap=separatePanel(p,goal,row)
        if gap then
            if separated and row.object then separated[row.object]={row=row,gap=gap} end
            continue
        end
        -- Without a claim map the caller only needs an intersection test.
        if not claimed or claimed[row.object] or not sameType(p,row) or (ceiling and not row.ceilingStorey) or
            (row.lv and row.lv~=tonumber(p.lv)) or math.abs(offset.Y)>POSITION_EPS or
            math.abs(s.Y-y)>SIZE_EPS or row.cf.UpVector.Y<.99999 or
            math.min(right.X,right.Z)*math.max(s.X,s.Z)>FLOOR_SEAM or
            math.abs(offset.X)+dx>x+FLOOR_SEAM or math.abs(offset.Z)+dz>z+FLOOR_SEAM then
            return conflict(row)
        end
        local remaining,removed=subtractFloor(gaps,offset.X-dx,offset.X+dx,offset.Z-dz,offset.Z+dz)
        if removed<=0 or 4*dx*dz-removed>FLOOR_SEAM*(s.X+s.Z) or #remaining>128 then
            return conflict(row)
        end
        tiles[#tiles+1]=row.object
        gaps=remaining
    end
    if #tiles>0 then return tiles,gaps end
end
-- The two-stud search can put one displaced square in range of three
-- successive layers. Narrow the claims only for a unique pairing at the
-- layer's own height. This never turns a near miss into an exact match.
function repair.guestLayerClaims(bp,origin,physical,matched,assigned,reserved,near,byGuid,holds)
    local layers,choices={},{}
    for i,neighbors in pairs(near) do
        local p=bp.parts[i]
        if matched[i] or not repair.isPodium(p) or p.legacyBounds or
            (holds and holds[tostring(i)]) or #neighbors==0 then continue end
        local cf=expectedCf(p,origin)
        for _,j in ipairs(neighbors) do
            local row=physical[j]
            if assigned[j] or reserved[j] or row.category~="Shelves" or row.grouped or
                not row.guid or byGuid[row.guid]~=j or (row.lv or 0)~=levelOf(p) or
                wallReference(row.object) or not sameGeometry(p,row) then continue end
            local d=cf.Position-row.cf.Position
            if math.abs(d.Y)>.1 or d.X*d.X+d.Z*d.Z>.72^2 or rotationError(cf,row.cf)>.15 then continue end
            layers[j]=layers[j]==nil and i or false
            choices[i]=choices[i]==nil and j or false
        end
    end
    for j,i in pairs(layers) do
        if not i or choices[i]~=j then layers[j]=nil end
    end
    return layers
end
-- Grouping in a source save is distinct from grouping on the live plot.
-- The destination must be loose, even when the saved item was grouped.
function repair.looseOffsetTarget(p)
    return p.grouped and p.kind=="Item" and not p.legacyBounds and
        not p.deck and not p.wallIndex and not p.wallUnresolved and
        ((repair.guest and p.category=="Chairs" and tostring(p.id)=="72") or
        (p.category=="Outdoor" and (tostring(p.id)=="205" or tostring(p.id)=="280")))
end
local function reconcile(bp,origin,physical,holds,plan,tick)
    local matched,links,issues={},{},{}
    -- A transfer reuses one immutable blueprint across many scene scans.
    local valid=plan and plan.valid or {}
    if plan then plan.valid=valid end
    local function supported(i,p)
        if valid[i]==nil then valid[i]=canPlace(p) end
        return valid[i]
    end
    -- No nearest-neighbor matching, sorting or tile coverage is needed
    -- without any destination pieces. Preserve interrupted-placement holds.
    if #physical==0 then
        for i,p in ipairs(bp.parts) do
            if tick and i%256==0 and not tick("Reading save",i) then return end
            if plan and plan.ignored and plan.ignored[i] then continue end
            local held=holds and holds[tostring(i)]
            issues[i]={kind=not supported(i,p) and "unsupported" or held and "pending" or "missing"}
        end
        checkSupport(bp,plan or supportPlan(bp),origin,physical,{},matched,links,issues)
        return matched,0,links,issues,{},{}
    end
    local buckets,byGuid,kinds,itemIds,roofs={},{},{},{},{}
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
        kinds[row.kind]=true
        if row.kind=="Roof" then roofs[#roofs+1]=j end
        if row.kind=="Item" and row.id then itemIds[tostring(row.id)]=true end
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
    local candidates,near,order,none={},{},{},{}
    -- Outdoor items may snap down onto the plot. Look up to half a storey
    -- vertically, but only in the same footprint. The bidirectional claims
    -- below must still resolve one saved spot to one unique destination.
    local outdoorReach=math.min(7.5,(tonumber(bp.storeyHeight) or 15)*.5)
    for i,p in ipairs(bp.parts) do
        if tick and i%128==0 and not tick("Matching pieces",i) then return end
        if plan and plan.ignored and plan.ignored[i] then continue end
        if not kinds[p.kind] or (p.kind=="Item" and not itemIds[tostring(p.id)]) then continue end
        local edges,neighbors,seen={},{},{}
        local desired=expectedCf(p,origin)
        if desired then
            local x,y,z=bucketCoord(desired.Position)
            local outdoor=p.category=="Outdoor" and p.kind=="Item" and not p.legacyBounds and
                (not p.grouped or repair.looseOffsetTarget(p))
            local vertical=outdoor and 2 or 1
            for dx=-1,1 do for dy=-vertical,vertical do for dz=-1,1 do
                local list=buckets[bucketKey(x+dx,y+dy,z+dz)]
                if list then
                    for _,j in ipairs(list) do
                        local real=physical[j]
                        if not seen[j] and sameType(p,real) then
                            local observed=observedCf(p,real)
                            local distance=(desired.Position-observed.Position).Magnitude
                            if distance<=(p.kind=="Roof" and 3 or 2) or
                                (p.category=="Outdoor" and (desired.X-observed.X)^2+(desired.Z-observed.Z)^2<=.2^2 and
                                (distance<=3 or (outdoor and math.abs(desired.Y-observed.Y)<=outdoorReach and
                                    real.category==p.category and real.lv==tonumber(p.lv) and not real.grouped and
                                    real.guid and byGuid[real.guid]==j and sameGeometry(p,real) and
                                    rotationError(desired,observed)<=ANGLE_EPS))) or
                                (p.legacyBounds and (desired.Position-real.cf.Position).Magnitude<=POSITION_EPS) then
                                seen[j]=true
                                if not mismatch(p,desired,real) then
                                    edges[#edges+1]={index=j,distance=distance}
                                elseif not separatePanel(p,desired,real) then
                                    neighbors[#neighbors+1]=j
                                end
                            end
                        end
                    end
                end
            end end end
        end
        -- An earlier paste may have dropped a prop a full floor below.
        -- Flag it as a conflict even if the original tracking file is gone.
        if desired and p.category=="Outdoor" and tostring(p.id)=="280" and levelOf(p)>0 then
            local x,y,z=bucketCoord(desired.Position-Vector3.new(0,tonumber(bp.storeyHeight) or 15,0))
            for dx=-1,1 do for dy=-1,1 do for dz=-1,1 do
                for _,j in ipairs(buckets[bucketKey(x+dx,y+dy,z+dz)] or none) do
                    local row=physical[j]
                    if not seen[j] and row.lv==levelOf(p)-1 and sameType(p,row) then
                        local delta=desired.Position-observedCf(p,row).Position
                        if delta.X^2+delta.Z^2<=.2^2 and math.abs(delta.Y-(tonumber(bp.storeyHeight) or 15))<=3 then
                            neighbors[#neighbors+1]=j
                            seen[j]=true
                        end
                    end
                end
            end end end
        end
        -- Curved roof bounds can shift vertically farther than the normal
        -- search radius. Never buy another at the same center just for that.
        if desired and repair.guidedStyle(p) then
            for _,j in ipairs(roofs) do
                local row=physical[j]
                local delta=row.cf.Position-desired.Position
                if sameType(p,row) and delta.Magnitude>3 and
                    math.abs(delta.Y)<(tonumber(bp.storeyHeight) or 15)*.75 and
                    delta.X^2+delta.Z^2<=1.5^2 and
                    (row.lv==nil or row.lv==tonumber(p.lv)) then
                    neighbors[#neighbors+1]=j
                end
            end
        end
        table.sort(edges,function(a,b)
            if a.distance==b.distance then return a.index<b.index end
            return a.distance<b.distance
        end)
        candidates[i],near[i]=edges,neighbors
        if #edges>0 then order[#order+1]=i end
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
    local layers=repair.guest and repair.guestLayerClaims(bp,origin,physical,matched,assigned,reserved,near,byGuid,holds)
    for i,p in ipairs(bp.parts) do
        if plan and plan.ignored and plan.ignored[i] then continue end
        if not matched[i] then
            local hold=holds and holds[tostring(i)]
            local issue={kind="missing"}
            if not supported(i,p) then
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
                local nearby=near[i] or none
                -- In a tight cluster, report a size mismatch against the
                -- one cylinder at this exact saved pose. Keep competing
                -- claims ambiguous and never count this as a match.
                if #nearby>1 and p.category=="Shapes" and tostring(p.id)=="260" and not p.legacyBounds then
                    local desired=expectedCf(p,origin)
                    local unique
                    for _,j in ipairs(nearby) do
                        local row=physical[j]
                        if not assigned[j] and not reserved[j] and row.category=="Shapes" and
                            (desired.Position-row.cf.Position).Magnitude<=.01 and
                            rotationError(desired,row.cf)<=.15 then
                            if unique then unique=nil;break end
                            unique=j
                        end
                    end
                    local row=unique and physical[unique]
                    if row and row.guid and byGuid[row.guid]==unique and mismatch(p,desired,row)=="size" then
                        nearby={unique}
                    end
                end
                for _,j in ipairs(nearby) do
                    if layers and layers[j] and layers[j]~=i then continue end
                    if not assigned[j] and not reserved[j] then
                        if issue.index then issue.kind="ambiguous" end
                        issue.index=j
                        if p.category=="Outdoor" and tostring(p.id)=="205" then
                            issue.candidateCount=(issue.candidateCount or 0)+1
                            -- Read-only guide samples. Never select one of
                            -- the competing models for a move or a purchase.
                            issue.palmRows=issue.palmRows or {}
                            if #issue.palmRows<6 then table.insert(issue.palmRows,physical[j]) end
                        end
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
                if issue.candidateCount then
                    issue.reason=issue.candidateCount>1 and (issue.candidateCount.." possible palms") or
                        "one palm claimed by multiple spots"
                end
            else
                local p,row=bp.parts[i],physical[j]
                local desired=expectedCf(p,origin)
                local actual=observedCf(p,row)
                issue.kind="off"
                issue.row=row
                issue.reason=mismatch(p,desired,row)
                issue.distance=(desired.Position-actual.Position).Magnitude
                if p.category=="Chairs" then
                    issue.horizontal=math.sqrt((desired.X-actual.X)^2+(desired.Z-actual.Z)^2)
                end
                issue.angle=rotationError(desired,actual,p.kind=="Wall")
                if p.category=="Outdoor" and math.abs(desired.Y-actual.Y)>POSITION_EPS then
                    issue.vertical=desired.Y-actual.Y
                end
                if issue.reason=="podium box position" or issue.reason=="podium box rotation" then
                    local box=desired*unpackCf(p.boundsOffset)
                    issue.distance=(box.Position-row.boundsCf.Position).Magnitude
                    issue.angle=rotationError(box,row.boundsCf)
                end
                issue.uniqueGuid=row.guid and byGuid[row.guid]==j
                if p.kind=="Item" and issue.reason=="position" and issue.angle<=ANGLE_EPS then
                    local goal,got=unpackCf(p.cf),origin:ToObjectSpace(actual)
                    issue.gridSnap=math.abs(got.Y-goal.Y)<.001 and
                        math.abs(math.round(goal.X*4)/4-got.X)<.001 and
                        math.abs(math.round(goal.Z*4)/4-got.Z)<.001
                end
            end
        end
    end
    local floors,claimed,composite,unassigned,separated={},{},{},{},{}
    for j,row in ipairs(physical) do
        if row.kind=="Floor" then
            floors[#floors+1]=row
            if assigned[j] then claimed[row.object]=true else unassigned[#unassigned+1]=row end
        end
    end
    for i,p in ipairs(bp.parts) do
        local issue=issues[i]
        if #floors==0 then break end
        if tick and i%128==0 and not tick("Checking slabs",i) then return end
        if p.kind~="Floor" then continue end
        if not issue then
            -- A delayed full slab and its fallback tile can coexist. Exclude
            -- the tile from paint and do not call that an exact success.
            if #unassigned>0 then
                local _,_,overlap,blocker=floorCoverage(p,expectedCf(p,origin),unassigned,nil,separated)
                if overlap then
                    matched[i],links[i]=nil,nil
                    count-=1
                    issues[i]={kind="blocked",reason=isCeiling(p) and "extra ceiling overlaps panel" or "extra floor overlaps this slab",blocker=blocker}
                end
            end
            continue
        end
        if issue.kind=="unsupported" or (isCeiling(p) and (issue.tracked or issue.kind=="pending")) then continue end
        local tiles,gaps,reason,blocker=floorCoverage(p,expectedCf(p,origin),floors,claimed,separated)
        if tiles then
            for _,tile in ipairs(tiles) do claimed[tile]=true end
            if #gaps==0 then
                links[i],matched[i],issues[i]=tiles[1],true,nil
                composite[i]=tiles
                count+=1
            else
                issues[i]={kind="partial",gaps=gaps,tiles=tiles}
            end
        elseif reason then
            if issue.kind=="missing" then issue.kind="blocked";issue.reason=reason end
            issue.blocker=blocker
        end
    end
    count-=checkSupport(bp,plan or supportPlan(bp),origin,physical,byGuid,matched,links,issues)
    return matched,count,links,issues,composite,separated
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
-- A saved pivot can sit between quarter-stud steps. Use only steps exposed
-- by the editor or present in the player's verified move sample. Never
-- change the saved target or the match tolerance to accommodate a snap.
local function gridError(cf,step)
    local dx=math.round(cf.X/step)*step-cf.X
    local dz=math.round(cf.Z/step)*step-cf.Z
    return math.sqrt(dx*dx+dz*dz)
end
local function editorSteps()
    local steps={}
    pcall(function()
        local cfg=plotConfig()
        local sizes=cfg.GridSteps or cfg.GRID_STEPS
        if type(sizes)=="table" then
            for _,step in ipairs(sizes) do
                if type(step)=="number" and step>=.001 and step<.25 then table.insert(steps,step) end
            end
        end
    end)
    table.sort(steps,function(a,b) return a>b end)
    return steps
end
local function bestGrid(cf,initial,steps)
    local step,miss=initial,gridError(cf,initial)
    if miss>POSITION_EPS then
        for _,other in ipairs(steps or {}) do
            local d=gridError(cf,other)
            if d+.001<miss then step,miss=other,d end
            if miss<.001 then break end
        end
    end
    return step,miss
end
-- Preserve the saved frame. A one-stud step cannot represent a half-stud
-- footprint. Use the normal quarter grid or a finer editor step as needed.
function repair.guestGrid(cf,steps)
    local step,miss=1,gridError(cf,1)
    if miss<=.001 then return step,miss end
    step,miss=.25,gridError(cf,.25)
    for _,candidate in ipairs(steps) do
        if miss<=.001 then break end
        local d=gridError(cf,candidate)
        if d<miss then step,miss=candidate,d end
    end
    return step,miss
end
-- Do not send 0.049999993 for a 0.05-stud cube or inflate a nominal
-- 14 x 60 x 14 cylinder. Keep the original bounds for verification.
local function shapeSize(p)
    local id=tostring(p.id)
    local function dimension(value)
        local n=tonumber(value)
        local nominal=math.round(n*20)/20
        local tolerance=id=="260" and .0045 or id=="258" and .00001 or 0
        if nominal>0 and math.abs(nominal-n)<=tolerance then return nominal end
        return n
    end
    local x,y,z=dimension(p.size[1]),dimension(p.size[2]),dimension(p.size[3])
    -- A single cylinder child measures its length on X. Only change the
    -- editor dimensions when its saved pose maps that axis to model Y.
    -- Keep the original child geometry and pivot for arrival checks.
    if id=="260" and not p.legacyBounds and y==z and x~=y then
        local offset=unpackCf(p.boundsOffset)
        if offset and math.abs(offset.RightVector.Y)>.9999 then
            return Vector3.new(y,x,z)
        end
    end
    return Vector3.new(x,y,z)
end
function repair.guidedStyle(p)
    if p.kind~="Roof" then return end
    local style=p.style or tostring(p.id):match("^Roof_(.+)")
    if style=="Barrel" or style=="Gable" or style=="Gambrel" then return style end
end
-- Roof bounds are measured along a generated segment. The other two
-- axes can be tilted across the arch. Fit only the observed five-stud
-- roof families, never use a low-confidence estimate as a verified match.
local function roofPlan(p)
    local a=type(p.roofSettings)=="table" and p.roofSettings or {}
    local cf=unpackCf(p.cf)
    if not cf or not validSize(p.size) then return end
    local w,d=tonumber(a.RoofWidth),tonumber(a.RoofDepth or a.RoofLength)
    local style=repair.guidedStyle(p)
    local function option(key,default)
        local value=tonumber(a[key])
        if value and value>=0 and value<10000 then return value end
        return default
    end
    local plan={x=cf.X,z=cf.Z,height=option("RoofHeight",.6),overhang=option("RoofOverhang",.8),
        rotation=option("RoofRotation",style and 0 or .4),source="footprint"}
    if w and d and w>0 and d>0 and w<10000 and d<10000 then
        plan.w,plan.d=w,d
        return plan
    end
    plan.source="bounds only"
    plan.w,plan.d=tonumber(p.size[1]),tonumber(p.size[3])
    if not style or not tonumber(a.RoofHeight) or not tonumber(a.RoofOverhang) then return plan end
    local along=cf.RightVector:Abs()
    local trim=2*plan.overhang+.5
    local length=plan.w-trim
    -- The logged gable cross-section diagonal includes roughly one rise.
    -- Barrel envelopes fit a smaller correction. Both estimates require
    -- agreement with grid-aligned edges and a nearly horizontal ridge.
    local rise=style=="Gable" and 1 or .4
    local span=math.sqrt(tonumber(p.size[2])^2+plan.d^2)-trim-rise*plan.height
    if style=="Gambrel" then
        -- Generated end caps widen the measured box. Only infer the grid
        -- when both edges agree with a centered, unrotated footprint.
        if plan.rotation~=0 or plan.overhang~=0 or along.X<.9999 then return plan end
        span=plan.d-1
        if math.abs(span-math.round(span/5)*5)>.05 then return plan end
    end
    local l,b=math.round(length/5)*5,math.round(span/5)*5
    if math.abs(length-l)>.03 or math.abs(span-b)>.5 or math.min(l,b)<5 or
        math.max(along.X,along.Z)<.9999 then return plan end
    if along.X>along.Z then w,d=l,b else w,d=b,l end
    local x=math.round((cf.X-w/2)/5)*5+w/2
    local z=math.round((cf.Z-d/2)/5)*5+d/2
    if math.abs(x-cf.X)>1.1 or math.abs(z-cf.Z)>1.1 then return plan end
    if style=="Gambrel" and (math.abs(x-cf.X)>.1 or math.abs(z-cf.Z)>.1) then return plan end
    plan.x,plan.z,plan.w,plan.d,plan.source=x,z,w,d,"estimated footprint"
    return plan
end
local function roofDescription(plan)
    return string.format("%s %.3f x %.3f at %.3f, %.3f | height %.4f overhang %.4f rotation %g",
        plan.source,plan.w,plan.d,plan.x,plan.z,plan.height,plan.overhang,plan.rotation)
end
local function placeOne(part,origin,storey,stagingCf,wall,steps)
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
        repair.fireBuild(r,part.id,"Walls",a,b,length,
            math.atan2(-d.Z,d.X),refY,nil,nil,nil,lv)
    elseif part.kind=="Floor" then
        local r=remote("PlaceFloor")
        if not r then return false,"PlaceFloor remote unavailable" end
        local ceiling=isCeiling(part)
        if ceiling and not part.ceilingStorey then return false,"Unrecognized ceiling geometry" end
        repair.fireBuild(r,ceiling and "40" or part.id or "32",ceiling and "Ceilings" or "Floors",cf,
            tonumber(part.size[1]),tonumber(part.size[3]),nil,nil,ceiling and part.ceilingStorey or lv)
    elseif part.kind=="Item" then
        -- The editor uses PlaceWindow for both categories when snapped.
        -- Only forward explicit paint, never a sampled color from one handle.
        local rgb=part.customColor and part.color
        local color=type(rgb)=="table" and Color3.new(rgb[1],rgb[2],rgb[3]) or nil
        local material=part.customMaterial and part.material or nil
        if openingCategory(part.category) and wall then
            local r=remote("PlaceWindow")
            if not r then return false,"PlaceWindow unavailable" end
            repair.fireBuild(r,part.id,part.category,cf,wall.guid,color,material,lv)
            return true
        end
        if part.wallIndex or part.wallUnresolved then return false,"Unconfirmed wall" end
        local r=remote("Item")
        if not r then return false,"PlaceItem remote unavailable" end
        local optionalSize=part.category=="Shapes" and shapeSize(part) or nil
        -- Preserve actual item ID and category instead of replacing it
        -- with a guessed generic item.
        local step=.25
        if not stagingCf and not part.deck and not part.legacyBounds and
            (part.category=="Outdoor" or part.category=="Lights" or
                (part.category=="Shapes" and tostring(part.id)=="260")) then
            step=bestGrid(unpackCf(part.cf),step,steps)
        end
        repair.fireBuild(r,part.id,part.category,cf,color,material,step,optionalSize,lv)
    elseif part.kind=="Roof" then
        local r=remote("Roof")
        if not r then return false,"PlaceRoof remote unavailable" end
        local roofStyle=part.style or
            tostring(part.id or ""):match("^Roof_(.+)") or "Hip"
        local rgb=part.color
        local color=type(rgb)=="table" and Color3.new(
            tonumber(rgb[1]) or .5,tonumber(rgb[2]) or .5,
            tonumber(rgb[3]) or .5) or Color3.fromRGB(90,90,90)
        local plan=roofPlan(part)
        if not plan then return false,"Invalid roof geometry" end
        log("F"..(lv+1).." "..roofStyle.." | "..roofDescription(plan))
        repair.fireBuild(r,roofStyle,plan.x,plan.z,plan.w,plan.d,
            plan.height,plan.overhang,plan.rotation,color,tostring(part.material or "Slate"),nil,lv)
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
local function sameDestination(plot,origin)
    if not alive or not plot or not plot.Parent or plot.Parent~=workspace:FindFirstChild("_Plots")
        or repair.destination()~=plot then return false end
    local cf=plotFrame(plot)
    return cf and (cf.Position-origin.Position).Magnitude<.01 and rotationError(cf,origin)<.1
end
local function syncFinishes()
    if busy then inform("Stop the active build before syncing finishes",true);return end
    local bp=chooseBase()
    if not bp then inform("Select a saved base",true);return end
    disarm()
    local hasFinishes=0
    for _,piece in ipairs(bp.parts) do
        if piece.color or piece.material then hasFinishes=hasFinishes+1 end
    end
    if hasFinishes==0 then
        inform("This save has no color data. Copy the original plot again.",true)
        return
    end
    local plot,why=repair.destination()
    if why then inform(why,true);return end
    local origin=plot and plotFrame(plot)
    if not origin then inform("Your owned plot is unavailable",true);return end
    if repair.guest then
        local allowed,reason=repair.allowed(plot)
        if not allowed then inform(reason or "Guest build unavailable",true);return end
    end
    local physical=scene(plot)
    local effective,goals,index=repair.salePlan(bp,plot,origin,physical,{})
    local matched,confirmed,links,issues,composite=reconcile(effective,origin,physical)
    confirmed-=repair.sales(effective,goals,index,origin,matched,links,issues)
    local colorRemote=remote("ColorItem")
    local materialRemote=remote("MaterialItem")
    log("Finish remotes available: "..finishRemotes())
    log("Finish data: "..hasFinishes.."/"..#bp.parts..
        " source pieces; "..confirmed.." matched to destination.")
    -- A rejected wall finish must not disable every floor and furniture job.
    local groups,lookup,ids={},{},{}
    for _,row in ipairs(physical) do
        if row.guid then ids[row.guid]=(ids[row.guid] or 0)+1 end
    end
    local total,withoutGuid=0,0
    local function queue(field,p,index,obj,guid)
        local key=(isCeiling(p) and "Ceilings" or p.kind).." "..field
        if not lookup[key] then
            lookup[key]={field=field,key=key}
            groups[#groups+1]=lookup[key]
        end
        local group=lookup[key]
        group[#group+1]={object=obj,guid=guid,value=p[field],index=index}
        total+=1
    end
    for i,p in ipairs(bp.parts) do
        for _,obj in ipairs(composite[i] or {links[i]}) do
            local guid=tostring(obj:GetAttribute("GUID") or "")
            if ids[guid]~=1 then
                withoutGuid+=1
            else
                local color,material=extractFinish(obj)
                if p.color and finishDistance(p.color,color)>.08 then queue("color",p,i,obj,guid) end
                if p.material and material~=p.material then queue("material",p,i,obj,guid) end
            end
        end
    end
    log("Finish work: "..total.." differences, "..withoutGuid.." objects without a unique ID.")
    if total==0 then
        inform("No verifiable color/material changes needed for matched objects.")
        return
    end
    disarm()
    busy=true;cancel=false
    task.spawn(function()
        local runOk,problem=pcall(function()
            local confirmedChanges=0
            local function active()
                return not cancel and sameDestination(plot,origin) and repair.allowed(plot)
            end
            local function present(job)
                return job.object:IsDescendantOf(plot) and
                    tostring(job.object:GetAttribute("GUID"))==job.guid
            end
            local function apply(group)
                local isColor=group.field=="color"
                local r=if isColor then colorRemote else materialRemote
                if not r then
                    log(group.key.." unavailable")
                    return
                end
                local function check(job)
                    if not present(job) then return false end
                    local color,material=extractFinish(job.object)
                    if isColor then return finishDistance(job.value,color)<.065 end
                    return job.value==material
                end
                local function send(job)
                    if not active() or not present(job) then return false end
                    local v=job.value
                    return pcall(function()
                        if isColor then v=Color3.new(tonumber(v[1]) or 1,tonumber(v[2]) or 1,tonumber(v[3]) or 1) end
                        repair.fireBuild(r,job.guid,v)
                    end)
                end
                local probe=group[1]
                local passed=false
                if send(probe) then
                    for attempt=1,10 do
                        if not active() then return end
                        if check(probe) then passed=true;break end
                        task.wait(.2)
                    end
                end
                if not passed then
                    log(group.key.." unconfirmed on #"..probe.index..". Skipped this group.")
                    return
                end
                local verified=1
                for first=2,#group,10 do
                    local last=math.min(first+9,#group)
                    for j=first,last do
                        if not active() then return end
                        send(group[j])
                        task.wait(.10)
                    end
                    task.wait(.35)
                    for j=first,last do
                        if check(group[j]) then verified+=1 end
                    end
                end
                confirmedChanges+=verified
                log(group.key..": "..verified.."/"..#group.." changes verified.")
            end
            for _,group in ipairs(groups) do
                if not active() then break end
                apply(group)
            end
            if not alive then return end
            inform((active() and "FINISH SYNC" or "FINISH STOPPED").." | "..confirmedChanges.."/"..
                total.." changes verified. See COPY LOG.",confirmedChanges<total)
        end)
        busy=false
        if not runOk then inform("Finish sync error: "..tostring(problem),true) end
    end)
end

local function progressPath(bp,plot)
    local identity=safeName(bp.name or "SavedBase")
    return folder.."/_progress_"..identity.."_"..
        tostring(bp.created or 0).."_"..safeName(plot.Name)..(repair.guest and "_guest_"..repair.guest.owner.UserId or "")..".json"
end
-- Only free-standing items use this path. Structural, wall-mounted, stock
-- and grouped objects have different placement rules.
local freeStanding={Furniture=true,Shelves=true,Decorations=true,Decor=true,
    Outdoor=true,Shapes=true}
function repair.looseFurniture(p)
    return p.kind=="Item" and (p.category=="Chairs" or p.category=="Tables") and
        not p.grouped and not p.deck and not p.wallIndex and not p.wallUnresolved
end
local function movable(p)
    return p.kind=="Item" and freeStanding[p.category] and not p.grouped and not p.deck
end
local function pivotTarget(p,origin,row,goal)
    if goal and goal.pivot then return goal.pivot end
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
-- Compare model-relative samples using full rotations. A square has the
-- same outline after a quarter turn but its selling direction has changed.
do
    local function sameFrame(a,b)
        return (a.Position-b.Position).Magnitude<=.01 and rotationError(a,b)<=.15
    end
    local function project(pivot,points)
        if type(points)~="table" or #points<1 or #points>32 then return end
        local slots,names={},{}
        for _,entry in ipairs(points) do
            if type(entry)~="table" or type(entry.name)~="string" or not entry.name:match("^SnapPoint")
                or names[entry.name] then return end
            local offset=unpackCf(entry.cf)
            if not offset then return end
            local w,d=entry.width,entry.depth
            if w~=nil or d~=nil then
                if type(w)~="number" or type(d)~="number" or not (w>0 and d>0 and w<=64 and d<=64) then return end
            end
            names[entry.name]=true
            slots[#slots+1]={cf=pivot*offset,name=entry.name,width=w,depth=d}
        end
        return slots
    end
    local function difference(a,b)
        if not b or #a~=#b then return "selling point count" end
        for i,slot in ipairs(a) do
            local other=b[i]
            if slot.name~=other.name then return "selling point name" end
            local distance=(slot.cf.Position-other.cf.Position).Magnitude
            local angle=rotationError(slot.cf,other.cf)
            if distance>.01 or angle>.15 then
                return distance>.01 and "selling point position" or "selling point rotation",distance,angle
            end
            if slot.width and (not other.width or math.abs(slot.width-other.width)>.01 or
                math.abs(slot.depth-other.depth)>.01) then return "selling area dimensions" end
        end
    end
    local function alike(a,b)
        return (a.size-b.size).Magnitude<.02 and sameFrame(a.offset,b.offset) and
            not difference(a.slots,b.slots) and not difference(b.slots,a.slots)
    end
    -- Old files have no selling measurements. Only fit a template when
    -- multiple live podiums agree in their own local coordinate systems.
    local function measure(physical)
        local byId,objects={},{}
        for _,row in ipairs(physical) do
            if row.kind~="Item" then continue end
            objects[row.object]=row
            if row.category~="Shelves" and not repair.podiumNames[row.id] then continue end
            local points=repair.salePoints(row)
            if not points then continue end
            row.slots=project(row.cf,points)
            if not repair.podiumNames[row.id] or row.grouped or not row.slots or
                not sameType({kind="Item",category="Shelves",id=row.id},row) then continue end
            -- Modern and Wooden podiums can have identical exterior sizes
            -- without sharing a pivot or selling-point layout.
            local examples=byId[row.id] or {}
            byId[row.id]=examples
            local sample={offset=row.cf:ToObjectSpace(row.boundsCf),size=row.size,
                points=points,slots=project(CFrame.identity,points),row=row}
            examples[#examples+1]=sample
        end
        for _,examples in pairs(byId) do
            local choice,votes=nil,0
            for _,sample in ipairs(examples) do
                if votes==0 then choice=sample end
                votes+=alike(choice,sample) and 1 or -1
            end
            local n=0
            for _,sample in ipairs(examples) do if alike(choice,sample) then n+=1 end end
            if n>=2 and n*2>#examples then examples.choice=choice end
        end
        return objects,byId
    end
    -- Flat rectangles intersect only when they overlap on all four axes.
    -- Edge contact, surface height differences, and housing overhang are
    -- separate from selling space. Never guess a size from the model box.
    local function overlap(a,b)
        local d=a.cf.Position-b.cf.Position
        if math.abs(d.Y)>.25 then return false end
        if not a.width or not b.width then return d.X*d.X+d.Z*d.Z<.0001 end
        if math.abs(a.cf.UpVector.Y)<.9999 or math.abs(b.cf.UpVector.Y)<.9999 then return false end
        local function radius(s,axis)
            return (math.abs(s.cf.RightVector:Dot(axis))*s.width+math.abs(s.cf.LookVector:Dot(axis))*s.depth)*.5
        end
        for _,axis in ipairs({a.cf.RightVector,a.cf.LookVector,b.cf.RightVector,b.cf.LookVector}) do
            if math.abs(d:Dot(axis))>=radius(a,axis)+radius(b,axis)-.01 then return false end
        end
        return true
    end
    -- Only compare nearby slots, even when a full plot is being restored.
    local function add(index,slots,owner)
        for _,s in ipairs(slots or {}) do
            local r=s.width and (s.width+s.depth)*.5 or .01
            for x=math.floor((s.cf.X-r)/16),math.floor((s.cf.X+r)/16) do
                for z=math.floor((s.cf.Z-r)/16),math.floor((s.cf.Z+r)/16) do
                    local key=x.."/"..z
                    local list=index[key] or {}
                    index[key]=list
                    list[#list+1]={slot=s,owner=owner}
                end
            end
        end
    end
    local function conflict(index,slots,exclude,level)
        for _,s in ipairs(slots or {}) do
            local r=s.width and (s.width+s.depth)*.5 or .01
            for x=math.floor((s.cf.X-r)/16),math.floor((s.cf.X+r)/16) do
                for z=math.floor((s.cf.Z-r)/16),math.floor((s.cf.Z+r)/16) do
                    for _,entry in ipairs(index[x.."/"..z] or {}) do
                        local other=entry.owner
                        if other~=exclude and (not other.lv or other.lv==level) and overlap(s,entry.slot) then
                            return other
                        end
                    end
                end
            end
        end
    end
    -- If the original plot is still visible, use only the same saved
    -- object at the same local pose. Never substitute a different plot's
    -- contents, resave the blueprint, or rescan the source on every batch.
    local function originalPoints(bp,plot,targets)
        local result={}
        if not bp.creator or bp.creator=="Unknown" then return result end
        local wanted={}
        for i in pairs(targets) do
            local p=bp.parts[i]
            if not p.salePoints and p.finishGuid and not p.legacyBounds then wanted[tostring(p.finishGuid)]=i end
        end
        if not next(wanted) then return result end
        for _,other in ipairs(plots()) do
            if other==plot then continue end
            local owner=ownerInfo(other)
            local origin=plotFrame(other)
            if not owner or owner.Name~=bp.creator or not origin then continue end
            local seen={}
            for _,row in ipairs(scene(other,false)) do
                local i=wanted[row.guid]
                if not i then continue end
                local p=bp.parts[i]
                local cf=expectedCf(p,origin)
                if seen[i] then result[i]=nil
                elseif cf and not mismatch(p,cf,row) then result[i]=repair.salePoints(row) end
                seen[i]=true
            end
            break
        end
        return result
    end
    function repair.salePlan(bp,plot,origin,physical,plan)
        local targets,live,reserved={},{},{}
        for i,p in ipairs(bp.parts) do
            if repair.isPodium(p) and unpackCf(p.cf) then
                targets[i]={i=i,lv=levelOf(p),pivot=expectedCf(p,origin)}
            end
        end
        if not next(targets) then return bp,targets end
        plan.sourceSlots=plan.sourceSlots or originalPoints(bp,plot,targets)
        local objects,byId=measure(physical)
        for _,row in pairs(objects) do if row.slots then add(live,row.slots,row) end end
        local effective=bp
        for i,goal in pairs(targets) do
            local p=bp.parts[i]
            local examples=byId[tostring(p.id)]
            local sample=examples and examples.choice
            local offset=unpackCf(p.boundsOffset)
            local compatible=sample and sameGeometry(p,sample.row)
            if p.slotError or (p.boundsOffset and not offset) then
                goal.error="invalid podium reference"
            elseif p.legacyBounds then
                -- Very old files saved the center of the housing as cf.
                if compatible then goal.pivot=goal.pivot*sample.offset:Inverse()
                else goal.error="box-only save needs a measured pivot" end
            end
            local points=p.salePoints or plan.sourceSlots[i]
            if points then
                goal.source=p.salePoints and "saved" or "original"
            elseif compatible and (p.legacyBounds or offset and sameFrame(offset,sample.offset)) then
                points=sample.points
                goal.source="inferred"
            elseif examples and #examples>=2 and not sample then
                goal.error="inconsistent selling points"
            elseif compatible and offset then
                goal.error="podium reference changed"
            end
            if points then
                goal.slots=project(goal.pivot,points)
                if not goal.slots then goal.error="invalid selling point data" end
            end
            -- If the model's pivot convention changed, solve for the pivot
            -- that reproduces BOTH the original housing and every slot.
            -- Never rotate a shelf on the evidence of a square outline alone.
            if compatible and goal.slots and not goal.error and not p.legacyBounds then
                local candidate=goal.slots[1].cf*sample.slots[1].cf:Inverse()
                if difference(goal.slots,project(candidate,sample.points)) or
                    (offset and not sameFrame(goal.pivot*offset,candidate*sample.offset)) then
                    goal.incompatible=true
                elseif not sameFrame(candidate,goal.pivot) then
                    if not offset then goal.incompatible=true
                    else
                        if effective==bp then
                            effective=table.clone(bp)
                            effective.parts=table.clone(bp.parts)
                        end
                        local adjusted=table.clone(p)
                        adjusted.cf=packCf(origin:ToObjectSpace(candidate))
                        adjusted.boundsOffset=packCf(sample.offset)
                        effective.parts[i]=adjusted
                        goal.pivot,goal.adjusted=expectedCf(adjusted,origin),true
                    end
                end
            end
            add(reserved,goal.slots,goal)
        end
        return effective,targets,{live=live,reserved=reserved,objects=objects}
    end
    function repair.sales(bp,targets,index,origin,matched,links,issues)
        if not index then return 0 end
        local removed=0
        for i,goal in pairs(targets) do
            local issue=issues[i]
            local row=index.objects[links[i]] or issue and issue.row
            goal.row=row
            if matched[i] and goal.slots then
                local why,dist,angle=difference(goal.slots,row and row.slots)
                if why then
                    removed+=1
                    matched[i],links[i]=nil,nil
                    issues[i]={kind="off",row=row,reason=why,distance=dist or 0,angle=angle or 0}
                end
            end
            if row and row.slotError then goal.error=row.slotError end
            issue=issues[i]
            if issue and issue.kind~="missing" and issue.kind~="off" then continue end
            if issue and issue.kind=="missing" and goal.incompatible then
                goal.error="live podium shape and selling points disagree with save"
            elseif issue and issue.kind=="off" and row and
                (issue.reason=="position" or issue.reason=="rotation") then
                issue.podiumPivot=origin:ToObjectSpace(goal.pivot)
                local offset=unpackCf(bp.parts[i].boundsOffset)
                if offset and not sameFrame(offset,row.cf:ToObjectSpace(row.boundsCf)) then
                    goal.error="move would misalign podium housing"
                elseif goal.slots and difference(goal.slots,project(goal.pivot,row.salePoints)) then
                    goal.error="move would misalign selling points"
                end
                if repair.guest and issue.distance and issue.distance<=POSITION_EPS and row.slots then
                    goal.clearLanding=not conflict(index.live,row.slots,row,goal.lv)
                        and not conflict(index.reserved,row.slots,goal,goal.lv)
                end
            end
            local other=conflict(index.live,goal.slots or (matched[i] and row and row.slots),row,goal.lv)
            local planned=not matched[i] and conflict(index.reserved,goal.slots,goal,goal.lv)
            local why=goal.error
            if other then
                why="selling area overlaps live shelf "..tostring(other.id).." at "..tostring(origin:ToObjectSpace(other.cf).Position)
            elseif planned then why="selling area overlaps target #"..planned.i end
            if why then
                if matched[i] then
                    matched[i],links[i]=nil,nil
                    removed+=1
                end
                issues[i]={kind="blocked",reason=why,blocker=other,podium=true}
            end
        end
        return removed
    end

    local function sameSurface(a,b)
        if not a or not b then return a==b end
        return a.guid==b.guid and a.object==b.object and a.lv==b.lv and
            (a.size-b.size).Magnitude<=.01 and sameFrame(a.boundsCf,b.boundsCf)
    end
    -- Only the highlighted sources from a confirmed preview can move. Never
    -- use a blueprint's original GUID or infer a podium from its size alone.
    function repair.sameMoveJob(a,b)
        return a and b and a.i==b.i and a.offset==b.offset and a.heightOnly==b.heightOnly and
            a.step==b.step and a.row.object==b.row.object and sameSurface(a.guide,b.guide) and sameSurface(a.anchor,b.anchor) and
            a.row.guid==b.row.guid and sameFrame(a.row.cf,b.row.cf) and sameFrame(a.pivot,b.pivot)
    end
    -- A slightly irregular layer can land exactly on the editor grid over
    -- an already verified square. This is usable support, never an exact
    -- match. Recheck the actual item, slots and support on every scan.
    function repair.onStackGrid(bp,state,i,guid,step)
        local goal,issue=state.goals[i],state.issues[i]
        if not goal or not goal.clearLanding or not goal.slots or goal.incompatible or
            not issue or issue.kind~="off" or issue.reason~="position" or not issue.uniqueGuid then return false end
        local row=issue.row
        if row.guid~=guid or row.grouped or row.slotError or row.lv~=goal.lv or
            wallReference(row.object) or not sameGeometry(bp.parts[i],row) then return false end
        for _,s in ipairs(row.slots) do if not s.width or not s.depth then return false end end
        local cf=state.origin:ToObjectSpace(goal.pivot)
        local miss=gridError(cf,step)
        if miss<=.01 or miss>POSITION_EPS then return false end
        local grid=state.origin*CFrame.new(math.round(cf.X/step)*step,cf.Y,math.round(cf.Z/step)*step)*cf.Rotation
        if not sameFrame(grid,row.cf) then return false end
        for j,lower in pairs(state.goals) do
            if not state.matched[j] or lower.lv~=goal.lv or not lower.row or lower.row.id~=row.id then continue end
            local rise=grid.Y-lower.row.cf.Y
            if rise>=row.size.Y and rise<=1 and sameFrame(lower.row.cf+Vector3.new(0,rise,0),grid) then
                return true
            end
        end
        return false
    end
    -- Group by saved footprint, never by height. Use the measured selling
    -- center to line up one upright guide with the whole column.
    local function columnKey(p)
        local cf=repair.podiumPose(p)
        return p.id.."/"..levelOf(p).."/"..math.round(cf.X*4).."/"..math.round(cf.Z*4)
    end
    local function guideBox(row)
        local cf,size=platformBounds(row.boundsCf,row.size)
        if math.abs(cf.UpVector.Y)>.99999 and math.min(size.X,size.Z)>=.049 and
            size.Y>math.max(size.X,size.Z) and math.max(size.X,size.Z)<=3.25 then
            return cf,size
        end
    end
    local function atGuide(pt,size)
        local x,z=math.abs(pt.X),math.abs(pt.Z)
        -- An existing post may be centered. A new guide aligns one face.
        return x*x+z*z<=.10^2 or (x<=size.X*.5+.10 and z<=size.Z*.5+.10 and
            (math.abs(x-size.X*.5)<=.10 or math.abs(z-size.Z*.5)<=.10))
    end
    function repair.guideColumns(bp,state)
        if state.columns then return state.columns end
        local columns={}
        state.columns=columns
        for i,goal in pairs(state.goals) do
            local key=columnKey(bp.parts[i])
            local c=columns[key] or {key=key,lv=goal.lv}
            columns[key]=c
            c[#c+1]=goal
        end
        if not next(columns) then return columns end
        local guides={}
        for _,row in ipairs(state.physical) do
            if row.kind~="Item" or row.category~="Shapes" or row.id~="258" then continue end
            local cf,size=guideBox(row)
            if cf then guides[#guides+1]={row=row,cf=cf,size=size} end
        end
        for _,c in pairs(columns) do
            if #c<2 then continue end
            table.sort(c,function(a,b) return a.pivot.Y<b.pivot.Y end)
            local base=c[1]
            local row=base.row
            if not state.matched[base.i] or not row or not row.guid or state.ids[row.guid]~=1
                or row.boundsCf.UpVector.Y<.99999 or not base.slots or #base.slots~=1 then
                c.reason="verify the bottom square first"
                continue
            end
            c.anchor=row
            c.center=base.slots[1].cf
            c.bottom=row.boundsCf.Y-row.size.Y*.5
            c.top=row.boundsCf.Y+row.size.Y*.5+c[#c].pivot.Y-base.pivot.Y
            c.reason="no tall center guide"
            for _,s in ipairs(guides) do
                local pt=s.cf:PointToObjectSpace(c.center.Position)
                if math.abs(pt.X)>s.size.X*.5+.10 or math.abs(pt.Z)>s.size.Z*.5+.10 or
                    s.cf.Y+s.size.Y*.5<=c.bottom or s.cf.Y-s.size.Y*.5>=c.top then continue end
                local g=s.row
                if c.present then
                    c.guide,c.reason=nil,"multiple center guides"
                    break
                end
                c.present=true
                if not atGuide(pt,s.size) then
                    c.reason="guide misses the selling center"
                elseif g.lv~=c.lv or not g.guid or state.ids[g.guid]~=1 or wallReference(g.object)
                    or s.cf.Y-s.size.Y*.5>base.pivot.Y+.01 then
                    c.reason="check guide floor, base and identity"
                else
                    c.guide,c.post,c.reason=g,s,nil
                end
            end
        end
        return columns
    end
    local function reaches(c,goal)
        if not c or not c.guide or not goal.slots or #goal.slots~=1 then return false end
        local cf,size=c.post.cf,c.post.size
        local pt=cf:PointToObjectSpace(goal.slots[1].cf.Position)
        return atGuide(pt,size) and cf.Y+size.Y*.5>=goal.pivot.Y-.01
    end
    function repair.stillGuided(bp,state,job)
        if not job.guide then return true end
        local c=repair.guideColumns(bp,state)[job.column]
        return c and sameSurface(c.anchor,job.anchor) and sameSurface(c.guide,job.guide)
            and reaches(c,state.goals[job.i])
    end
    -- Keep the ordinary floor tolerance unless that column has a verified
    -- guide spanning the proposed side snap. The editor decides acceptance.
    function repair.samePodiumHeight(a,b)
        return math.abs(a.Y-b.Y)<=POSITION_EPS
    end
    repair.sell.columnKey=columnKey
    function repair.sell.columns(bp)
        local grouped,list={},{}
        if not bp then return list end
        for i,p in ipairs(bp.parts) do
            if p.kind~="Item" or p.category~="Shelves" or not repair.podiumNames[tostring(p.id)]
                or not unpackCf(p.cf) or p.legacyBounds then continue end
            local key=columnKey(p)
            grouped[key]=grouped[key] or {}
            table.insert(grouped[key],i)
        end
        local function pose(i) return repair.podiumPose(bp.parts[i]) end
        for _,col in pairs(grouped) do
            if #col~=15 then continue end
            table.sort(col,function(a,b) return pose(a).Y<pose(b).Y end)
            table.insert(list,col)
        end
        table.sort(list,function(a,b)
            local x,y=pose(a[1]),pose(b[1])
            if x.Y~=y.Y then return x.Y<y.Y end
            if x.X~=y.X then return x.X<y.X end
            if x.Z~=y.Z then return x.Z<y.Z end
            return a[1]<b[1]
        end)
        return list
    end
    function repair.guestPodiums(bp,state,previewGuides,selection)
        local jobs,remaining={visible=0,available=0,targets=0,vehicles=0,reasons={},heightHeld=0,firstLayers={}},0
        local guest=repair.guest
        if not guest then return jobs,remaining end
        local function exclude(reason)
            jobs.excluded=(jobs.excluded or 0)+1
            jobs.reasons[reason]=(jobs.reasons[reason] or 0)+1
            return false
        end
        local columns=repair.guideColumns(bp,state)
        local targets,claimed,pools={},{},{}
        for i,issue in pairs(state.issues) do
            if repair.ownerSupplies(bp.parts[i]) then remaining+=1 end
            if repair.isVehicle(bp.parts[i]) then jobs.vehicles+=1 end
            if issue.row then claimed[issue.row.object]=true end
            if issue.blocker then claimed[issue.blocker.object]=true end
        end
        if remaining==0 then return jobs,remaining end
        for _,obj in pairs(state.links) do claimed[obj]=true end
        for i,goal in pairs(state.goals) do
            if goal.row then claimed[goal.row.object]=true end
            if state.matched[i] then continue end
            local p=bp.parts[i]
            if selection and not selection.keys[columnKey(p)] then continue end
            jobs.targets+=1
            local key=p.id.."/"..goal.lv
            local pool=pools[key] or {rows={}}
            pools[key]=pool
            local issue=state.issues[i]
            local free=issue and (issue.kind=="missing" or issue.unassigned)
            local column=columnKey(p)
            targets[#targets+1]={i=i,goal=goal,pool=pool,column=column,free=free,
                guided=not p.legacyBounds and (reaches(columns[column],goal) or
                    (selection and selection.planning and selection.posts[column] and i~=columns[column][1].i))}
        end
        local function sourceLevel(row)
            if row.lv~=nil then return row.lv end
            -- Some ground-floor items have no Storey attribute. Only infer
            -- F1 when the upright housing actually rests on the plot base.
            local box=row.boundsCf
            if box.UpVector.Y>.9999 and math.abs(box.Y-row.size.Y*.5-state.origin.Y)<=.25 then return 0 end
        end
        -- A custom layout has no links to the original blueprint. Keep its
        -- occupied positions and any existing vertical stacks out of the
        -- loose spare pool, even after the selection or plot has changed.
        local protected,seen,saved={},{},{}
        local function footprint(cf)
            return math.round(cf.X*4).."/"..math.round(cf.Z*4)
        end
        if selection and selection.custom and selection.original then
            for _,p in ipairs(selection.original.parts) do
                if p.category=="Shelves" and repair.podiumNames[tostring(p.id)] and unpackCf(p.cf) then
                    saved[footprint(repair.podiumPose(p))]=true
                end
            end
        end
        for _,row in ipairs(state.physical) do
            if row.category~="Shelves" or not repair.podiumNames[row.id] then continue end
            local key=footprint(state.origin:ToObjectSpace(row.cf))
            local first=seen[key]
            if first then
                protected[first.object],protected[row.object]=true,true
            else seen[key]=row end
            if saved[key] then protected[row.object]=true end
        end
        local function eligible(row)
            if not row or row.kind~="Item" or row.category~="Shelves" or not repair.podiumNames[row.id] then
                return false
            end
            if row.grouped then return exclude("live group") end
            if not row.guid or state.ids[row.guid]~=1 then return exclude("missing or repeated item ID") end
            if row.slotError then return exclude("unclear selling points") end
            if wallReference(row.object) then return exclude("wall attachment") end
            if sourceLevel(row)==nil then return exclude("unknown floor") end
            return true
        end
        local function fits(t,row)
            local p,goal=bp.parts[t.i],t.goal
            if goal.error or goal.incompatible or p.wallIndex or p.wallUnresolved or
                row.id~=tostring(p.id) or sourceLevel(row)~=goal.lv or not sameGeometry(p,row) then return false end
            if selection and selection.custom and not repair.stack.finishMatches(p,row.object) then return false end
            local offset=unpackCf(p.boundsOffset)
            if offset and not sameFrame(offset,row.cf:ToObjectSpace(row.boundsCf)) then return false end
            if goal.slots and difference(goal.slots,project(goal.pivot,row.salePoints)) then return false end
            if not repair.samePodiumHeight(goal.pivot,row.cf) then
                local c=columns[t.column]
                if goal.pivot.Y>row.cf.Y and t.guided then
                    return true,nil,c.guide
                end
                t.why=c.reason or (c.guide and "guide does not reach this layer")
                t.heightMismatch=true
                return false,"height"
            end
            return true
        end
        for _,row in ipairs(state.physical) do
            if row.category=="Shelves" and repair.podiumNames[row.id] then jobs.visible+=1 end
            if claimed[row.object] or not eligible(row) then continue end
            if protected[row.object] then exclude("existing stack or saved location");continue end
            local pool=pools[row.id.."/"..sourceLevel(row)]
            if not pool then exclude("no matching type on this floor");continue end
            -- A nearby ambiguous piece can be claimed by several saved
            -- layers. Never recycle it as a spare for a different layer.
            local near,usable,wrongHeight=false,false,false
            local potential=previewGuides and {}
            for _,t in ipairs(targets) do
                if t.pool~=pool then continue end
                if (row.cf.Position-t.goal.pivot.Position).Magnitude<=2 then near=true;break end
                if t.free then
                    local ok,reason=fits(t,row)
                    if ok then usable=true
                    elseif reason=="height" then
                        wrongHeight=true
                        if potential and t.goal.pivot.Y>row.cf.Y then potential[t.i]=true end
                    end
                end
            end
            if potential and not near then
                jobs.guideSpares=jobs.guideSpares or {}
                for i in pairs(potential) do jobs.guideSpares[i]=true end
            end
            if near then exclude("too close to a target")
            elseif not usable then exclude(wrongHeight and "different height" or "no compatible open target")
            else table.insert(pool.rows,row) end
        end
        -- A new preview, never an automatic retry, can start with a
        -- different column if the last move did not verify. Preserve the
        -- bottom-up order within each column and re-confirm every source.
        local deferred=guest.deferredPodium
        if deferred and deferred.bp~=bp then deferred=nil end
        for _,pool in pairs(pools) do
            jobs.available+=#pool.rows
            table.sort(pool.rows,function(a,b)
                if deferred and (a.guid==deferred.guid)~=(b.guid==deferred.guid) then
                    return b.guid==deferred.guid
                end
                return a.guid<b.guid
            end)
        end
        table.sort(targets,function(a,b)
            if selection and a.column~=b.column then return selection.keys[a.column]<selection.keys[b.column] end
            if deferred and (a.column==deferred.column)~=(b.column==deferred.column) then
                return b.column==deferred.column
            end
            if a.goal.pivot.Y==b.goal.pivot.Y then return a.i<b.i end
            return a.goal.pivot.Y<b.goal.pivot.Y
        end)
        local held,steps={},nil
        for _,t in ipairs(targets) do
            if held[t.column] then
                if held[t.column]=="height" then jobs.heightHeld+=1 end
                continue
            end
            local issue,row,guide=state.issues[t.i],nil,nil
            if t.free then
                local selected
                for j,candidate in ipairs(t.pool.rows) do
                    local ok,_,contact=fits(t,candidate)
                    if ok and (not selected or not contact) then
                        selected,guide=j,contact
                        if not contact then break end
                    end
                end
                if selected then row=table.remove(t.pool.rows,selected) end
            elseif issue and issue.kind=="off" and issue.uniqueGuid and
                (issue.reason=="position" or issue.reason=="rotation") and
                eligible(issue.row) and (not protected[issue.row.object] or not (selection and selection.custom))
                and fits(t,issue.row) then
                row=issue.row
                guide=not repair.samePodiumHeight(t.goal.pivot,row.cf) and columns[t.column].guide or nil
                -- Derive support from the current scan even after reselecting
                -- the plot. A finer editor grid can make a correction possible.
                if issue.reason=="position" and t.goal.clearLanding then
                    steps=steps or editorSteps()
                    local step=repair.guestGrid(state.origin:ToObjectSpace(t.goal.pivot),steps)
                    if repair.onStackGrid(bp,state,t.i,row.guid,step) then
                        jobs.onGrid=(jobs.onGrid or 0)+1
                        continue
                    end
                end
            end
            if row then
                jobs[#jobs+1]={i=t.i,row=row,pivot=t.goal.pivot,column=t.column,
                    guide=guide,anchor=guide and columns[t.column].anchor}
                if guide then jobs.guided=(jobs.guided or 0)+1 end
                if #jobs>=(selection and selection.count*15 or repair.guestMoveLimit) then break end
            else
                held[t.column]=t.heightMismatch and "height" or true
                if t.heightMismatch then
                    jobs.heightHeld+=1
                    table.insert(jobs.firstLayers,t.i)
                end
                if not jobs.firstHold then
                    local why=t.heightMismatch and (t.why or "no verified guide at this height") or
                        not t.free and issue and (issue.reason or issue.kind) or "no compatible loose spare"
                    jobs.firstHold="Held column at #"..t.i.." | "..why
                end
            end
        end
        -- A spare at floor height cannot be spent on the remaining raised
        -- targets. Count surplus only after assigning compatible sources.
        for _,pool in pairs(pools) do
            if #pool.rows>0 then jobs.surplus=true;break end
        end
        return jobs,remaining
    end
    function repair.logGuestPodiums(jobs,remaining)
        log(string.format("Guest podiums | %d unresolved | %d target poses | %d visible | %d compatible spares | %d excluded | moves planned %d",
            remaining,jobs.targets,jobs.visible,jobs.available,jobs.excluded or 0,jobs.podiumCount or #jobs))
        for reason,count in pairs(jobs.reasons) do log("Podiums excluded | "..reason.." x"..count) end
        if jobs.firstHold then log(jobs.firstHold) end
        if jobs.heightHeld>0 then
            log("Podium targets held by height | "..jobs.heightHeld.." | Check the bottom squares and tall guides.")
            for _,i in ipairs(jobs.firstLayers) do log("First held layer #"..i) end
        end
        if jobs.guided then log("Moves along verified guides | "..jobs.guided) end
        if jobs.onGrid then log("Podiums aligned to grid but off target | "..jobs.onGrid) end
    end
end
-- A podium's visible box can be offset from the editor pivot. Use that
-- box only to rank crowded spots. The request still uses the saved pivot.
function repair.crowding(p,boxes)
    local cf=unpackCf(p.cf)*(unpackCf(p.boundsOffset) or CFrame.identity)
    local half=halfExtent(cf,Vector3.new(tonumber(p.size[1]),tonumber(p.size[2]),tonumber(p.size[3])))
    local overlaps,area,nearest=0,0,nil
    for _,box in ipairs(boxes) do
        local d=(box.center-cf.Position):Abs()
        local span=half+box.half
        if d.Y<span.Y-.02 and d.X<span.X-.02 and d.Z<span.Z-.02 then
            overlaps+=1
            area+=(span.X-d.X)*(span.Z-d.Z)
            nearest=nearest or (tostring(box.row.category).." "..tostring(box.row.id))
        end
    end
    return overlaps,math.round(area*1000),nearest
end
function repair.podiumGroups(bp,state,origin)
    local levels,groups,indexed={},{},{}
    -- A saved column needs its own order from the first paste. Include
    -- existing and blocked layers so a gap cannot be skipped. Never derive
    -- the spacing from housing thickness or change any saved height.
    local columns={}
    for i,p in ipairs(bp.parts) do
        if not repair.isPodium(p) then continue end
        local cf=repair.podiumPose(p)
        if not cf then continue end
        local lv=levelOf(p)
        local key=table.concat({p.id,lv,math.round(cf.X*100),math.round(cf.Z*100)},"/")
        local column=columns[key] or {level=lv,column=true}
        columns[key]=column
        local issue=state.issues[i]
        if issue and issue.kind=="missing" then column.pending=true end
        column[#column+1]={i=i,y=cf.Y,attempts=issue and issue.attempts or 0}
    end
    for _,column in pairs(columns) do
        if #column<2 or not column.pending then continue end
        table.sort(column,function(a,b) return a.y<b.y end)
        if column[#column].y-column[1].y<.01 then continue end
        for _,entry in ipairs(column) do indexed[entry.i]=column end
        groups[#groups+1]=column
        log(string.format("F%d podium column | %d layers | saved Y %.4f to %.4f | bottom up",
            column.level+1,#column,column[1].y,column[#column].y))
    end
    if state.total-state.count>64 then return groups,indexed end
    for i,p in ipairs(bp.parts) do
        local issue=state.issues[i]
        if indexed[i] or not issue or issue.kind~="missing" or (issue.attempts or 0)<3 or not repair.isPodium(p) then continue end
        local lv,y=levelOf(p),unpackCf(p.cf).Y
        local set=levels[lv]
        if not set then set={low=y,high=y};levels[lv]=set end
        set.low,set.high=math.min(set.low,y),math.max(set.high,y)
        table.insert(set,{i=i,y=y,attempts=issue.attempts})
    end
    if not next(levels) then return groups,indexed end
    local boxes={}
    for _,row in ipairs(state.physical) do
        if row.kind~="Floor" then
            local box=origin:ToObjectSpace(row.boundsCf)
            boxes[#boxes+1]={row=row,center=box.Position,half=halfExtent(box,row.size)}
        end
    end
    for lv=0,4 do
        local set=levels[lv]
        if not set then continue end
        -- Split only two distinct, tight clusters. Tiny capture errors
        -- and scattered elevations cannot produce extra requests.
        local split=set.high-set.low>=.035
        for _,row in ipairs(set) do
            if math.min(row.y-set.low,set.high-row.y)>.01 then split=false;break end
        end
        local byHeight={}
        for _,row in ipairs(set) do
            local height=split and set.high-row.y<=.01 and set.high or set.low
            local key=tostring(bp.parts[row.i].id).."/"..height
            local group=byHeight[key]
            if not group then
                group={level=lv,height=height}
                byHeight[key]=group
                table.insert(groups,group)
            end
            row.overlaps,row.area,row.neighbor=repair.crowding(bp.parts[row.i],boxes)
            indexed[row.i]=group
            table.insert(group,row)
        end
    end
    for _,group in ipairs(groups) do
        if group.column then continue end
        table.sort(group,function(a,b)
            if a.attempts~=b.attempts then return a.attempts<b.attempts end
            if a.overlaps~=b.overlaps then return a.overlaps<b.overlaps end
            if a.area~=b.area then return a.area<b.area end
            return a.i<b.i
        end)
        local first=group[1]
        log(string.format("F%d podiums | %d missing | first #%d at Y %.4f | %d nearby model boxes%s",
            group.level+1,#group,first.i,first.y,first.overlaps,first.neighbor and (" including "..first.neighbor) or ""))
    end
    return groups,indexed
end
function repair.podiumReport(bp,state)
    local saved,matched,visible=0,0,0
    local styles={}
    local sources={saved=0,original=0,inferred=0}
    local verified,measured=0,0
    local grouped,groupedMatched=0,0
    for i,p in ipairs(bp.parts) do
        if not repair.guest and p.grouped and p.kind=="Item" and p.category=="Shelves"
            and repair.podiumNames[tostring(p.id)] then
            grouped+=1
            if state.matched[i] then groupedMatched+=1 end
        elseif repair.isPodium(p) then
            saved+=1
            styles[tostring(p.id)]=true
            if state.matched[i] then matched+=1 end
            local goal=state.goals[i]
            if goal and goal.slots then
                sources[goal.source]+=1
                if state.matched[i] then verified+=1 end
                local full=true
                for _,s in ipairs(goal.slots) do if not s.width then full=false end end
                if full then measured+=1 end
            end
        end
    end
    if grouped>0 then
        log(string.format("Grouped podiums | %d/%d matched separately | excluded from loose spares",groupedMatched,grouped))
    end
    if saved==0 then return end
    for _,row in ipairs(state.physical) do
        if row.category=="Shelves" and styles[row.id] then visible+=1 end
    end
    local label=styles["114"] and styles["124"] and "Wooden and Modern Large Floor Podiums" or repair.podiumNames[next(styles)]
    log(string.format("%s | %d/%d matched | %d visible | %d selling poses checked and matched",
        label,matched,saved,visible,verified))
    log(string.format("Selling targets | %d saved | %d from original plot | %d inferred | %d model only | %d with dimensions",
        sources.saved,sources.original,sources.inferred,saved-sources.saved-sources.original-sources.inferred,measured))
    if not repair.guest then
        log("Visible includes stacked squares. Stand on a base and tap MOVE PODIUMS to check loose spares.")
    end
    if measured<saved then log("Small cyan markers show centers only. Missing slot sizes cannot establish clearance.") end
    return saved-matched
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
    local function grid(n) return math.round(n*4)*.25 end
    local delta=box.Position-target.Position
    -- Try each supporting surface before spending the budget on wider rings.
    -- Align the final temporary pivot, including the captured bounds offset.
    for ring=0,5 do
        for _,surface in ipairs(supports) do
            local dx=surface.half.X-half.X-.5
            local dz=surface.half.Z-half.Z-.5
            if dx>0 and dz>0 then
                local y=surface.center.Y+surface.half.Y+half.Y
                if not offset and not p.legacyBounds then y=box.Position.Y end
                for x=-ring,ring do for z=-ring,ring do
                    if math.max(math.abs(x),math.abs(z))==ring then
                        local shift=Vector3.new(grid(surface.center.X+dx*x/5-delta.X)-target.X,
                            y-box.Position.Y,grid(surface.center.Z+dz*z/5-delta.Z)-target.Z)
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
local function fileMayExist(path)
    if type(isfile)~="function" then return true end
    local ok,exists=pcall(isfile,path)
    return not ok or exists~=false
end
local function moveProfile()
    if not remote("MoveItem") then return nil,"MoveItem unavailable" end
    local reason="Run PlotStudio_Diagnostic, cancel a chair move, then move the same chair and finish the report."
    if type(readfile)~="function" then return nil,"No local diagnostic file access" end
    local path=folder.."/plotstudio_diagnostic.json"
    if not fileMayExist(path) then return nil,"No report. "..reason end
    local ok,report=pcall(function()
        return Http:JSONDecode(readfile(path))
    end)
    if not ok or type(report)~="table" or report.schema~="plotstudio-diagnostic-1" or
        type(report.capturedRemoteCalls)~="table" then return nil,"Unreadable report. Run PlotStudio_Diagnostic again." end
    if report.placeId~=game.PlaceId or not report.player or report.player.userId~=player.UserId then
        return nil,"Report is from a different place or player."
    end
    local target=report.targetPlot
    if not target or not target.objects or report.ownTargetVerified~=true then return nil,"Report did not verify your plot." end
    local begin,undo,move
    for _,call in ipairs(report.capturedRemoteCalls) do
        if call.remote=="BeginMoveItem" then begin=call.args
        elseif call.remote=="CancelMoveItem" then undo=call.args;begin=nil
        elseif call.remote=="MoveItem" then move=call.args;break end
    end
    if not move then
        if report.hookInstalled==false then return nil,"Snapshot only. No editor move was recorded." end
        return nil,reason
    end
    local unknown="Unrecognized move arguments. Keep the diagnostic for review."
    local function arg(args,i)
        return args.values[i] and args.values[i].value
    end
    local n=move.argumentCount
    if type(n)~="number" or n<2 or n>10 or move.truncated then return nil,unknown end
    local guid,cf
    local profile={n=n,steps=editorSteps()}
    -- Preserve the observed 0,true pair as opaque editor arguments.
    -- Zero is not a numeric grid interval.
    local function empty(i)
        local v=arg(move,i)
        return type(v)=="table" and v.type=="nil"
    end
    local paired=n==7 and empty(3) and arg(move,4)==0 and arg(move,5)==true and empty(6)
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
        elseif paired and (i==4 or i==5) then
            profile.paired=true
        elseif not profile.grid and (value==.25 or (i==4 and (n==5 or n==7) and
            type(value)=="number" and (value==.05 or value==.1 or value==.125 or
                value==.5 or value==1 or table.find(profile.steps,value)))) then
            profile.grid,profile.step=i,value
        elseif n==7 and i==5 and value==false then
            -- Only the ordinary, ungrouped form with empty optional slots.
            profile.plain=true
        elseif i==n and type(value)=="number" and value%1==0 and value>=0 and value<=4 then
            profile.level=i
        else return nil,unknown end
    end
    if not cf or not guid then return nil,unknown end
    if paired and (profile.guid~=1 or profile.frame~=2 or profile.level~=7 or profile.grid) then return nil,unknown end
    if profile.plain or (profile.grid and profile.step~=.25) then
        if profile.guid~=1 or profile.frame~=2 or profile.grid~=4 or profile.level~=n or
            (n==7 and not profile.plain) then return nil,unknown end
    end
    local sample
    for _,row in ipairs(target.objects) do
        if row.attributes and row.attributes.GUID==guid and (movable(row) or repair.looseFurniture(row)) then
            local actual=row.cframe and unpackCf(row.cframe.components)
            if not actual or (cf.Position-actual.Position).Magnitude>POSITION_EPS or
                rotationError(cf,actual)>ANGLE_EPS or sample then return nil,unknown end
            sample=row
        end
    end
    if not sample then return nil,"Move sample could not be verified on the destination plot" end
    if paired and (sample.attributes.GroupId~=nil or sample.attributes.GroupGUID~=nil) then return nil,unknown end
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
        if not profile.undo then return nil,"No verified cancel step. "..reason end
    end
    return profile
end
local function getProfile()
    if repair.guest then return nil,"Check the highlighted guest moves in the preview." end
    local ok,profile,reason=pcall(moveProfile)
    if not ok then return nil,"Invalid local movement diagnostic" end
    return profile,reason
end
local function sendMove(profile,guid,cf,level,step)
    local event=remote("MoveItem")
    if not event then error("MoveItem unavailable") end
    local args={[profile.guid]=guid,[profile.frame]=cf}
    if profile.grid then args[profile.grid]=step or profile.step end
    if profile.plain then args[5]=false end
    if profile.paired then args[4],args[5]=0,true end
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
        owner=player.UserId,partCount=#bp.parts,attempts={},held={},lastMissing={},updated=os.time()}
    local path=progressPath(bp,plot)
    local old=sessionProgress[path]
    if not old and type(readfile)=="function" and fileMayExist(path) then
        local valid,data=pcall(function()return Http:JSONDecode(readfile(path))end)
        if valid then old=data end
    end
    if type(old)=="table" and old.format==p.format and old.name==p.name and
        old.created==p.created and old.plot==p.plot and old.owner==p.owner then
        if type(old.attempts)=="table" then p.attempts=old.attempts end
        if repair.guest and type(old.guideOrders)=="table" then p.guideOrders=old.guideOrders end
        -- A prior completed scan can flag unexpectedly missing pieces, but
        -- cannot establish whether the owner removed them or they are loading.
        if repair.guest and p.created~=0 and type(old.lastMissing)=="table" and
            ((old.hasScan==true and old.partCount==p.partCount) or (old.partCount==nil and #old.lastMissing>0)) then
            p.lastMissing=old.lastMissing
            p.hasScan=true
        end
        if type(old.held)=="table" then
            for key,record in pairs(old.held) do
                local piece=bp.parts[tonumber(key)]
                if type(record)=="table" and piece and record.id==piece.id and
                    record.category==piece.category and (record.lv==piece.lv or
                        (piece.category=="Outdoor" and tostring(piece.id)=="280" and
                        tonumber(record.lv)==levelOf(piece)-1)) and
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
local function floorReport(bp,issues,verbose,scope)
    local levels={}
    local h=tonumber(bp.storeyHeight) or 15
    if h<6 or h>30 then h=15 end
    for i,p in ipairs(bp.parts) do
        if scope and scope.ignored[i] then continue end
        local lv=levelOf(p)
        local y=type(p.cf)=="table" and tonumber(p.cf[2])
        local level=levels[lv] or {parts=0,verified=0,total=0,ok=0,items=0,shapes=0,rails=0,platforms=0,ceilings=0,locked=false,categories={}}
        levels[lv]=level
        local issue=issues[i]
        level.parts+=1
        if not issue then level.verified+=1 end
        if issue and issue.kind=="blocked" and issue.reason:find("locked",1,true) then level.locked=true end
        if isDeck(p) then
            level.total+=1
            if p.deck then level.platforms+=1 end
            if isCeiling(p) then level.ceilings+=1 end
            if not issue then level.ok+=1 end
            if verbose and not isCeiling(p) and not p.deck and y and math.abs(y-h*lv)>h*.5 then
                log("Slab #"..i.." has F"..(lv+1).." but local Y "..y..". Check the saved level.")
            end
        elseif p.kind=="Item" then
            level.items+=1
            local category=tostring(p.category)
            level.categories[category]=(level.categories[category] or 0)+1
            if p.category=="Shapes" then level.shapes+=1 end
            if p.category=="Railings" or p.category=="Fences" then level.rails+=1 end
        end
    end
    local note,info
    for lv=0,4 do
        local level=levels[lv]
        if not level then continue end
        local label="F"..(lv+1)
        if verbose then
            log(string.format("%s | %d/%d deck verified (%d floors, %d ceilings, %d platforms) | %d other items, %d shapes, %d rails%s",
                label,level.ok,level.total,level.total-level.platforms-level.ceilings,level.ceilings,level.platforms,
                level.items,level.shapes,level.rails,level.locked and " | LOCKED" or ""))
            if lv>0 and level.total==0 and level.items>0 then
                local labels={}
                for cat,n in pairs(level.categories) do table.insert(labels,cat.." "..n) end
                table.sort(labels)
                log(label.." items without a saved deck: "..table.concat(labels,", "))
            end
        end
        if lv>0 and not note then
            if level.locked then note=label.." is locked. No repairs on that level."
            elseif level.total==0 and level.items>0 then
                if level.verified==level.parts then
                    info=label.." | "..level.verified.."/"..level.parts.." parts verified, no saved floor slabs."
                    if verbose then log(info) end
                else
                    note=label.." has items but no saved floor slabs. Check the source."
                end
            elseif level.total>level.ok then
                note=label.." deck: "..level.ok.."/"..level.total.." verified. See COPY LOG."
            end
        end
    end
    if verbose and note then log(note) end
    return note,info
end
local function panelInfo(row,origin,gap)
    local pos=origin:ToObjectSpace(row.cf).Position
    local s=row.size
    return string.format("%s %s at (%.3f, %.3f, %.3f) | size %.3f x %.3f x %.3f | vertical gap %.4f",
        row.category,tostring(row.id),pos.X,pos.Y,pos.Z,s.X,s.Y,s.Z,gap)
end
local function issueSummary(bp,issues,origin,separated,scope)
    local counts={snapped=0,off=0,missing=0,pending=0,ambiguous=0,unsupported=0,blocked=0,partial=0}
    local shown,structural,total=0,0,0
    local missingByType={}
    local waiting={}
    for _,issue in pairs(issues) do
        total+=1
        if issue.support then waiting[issue.support]=(waiting[issue.support] or 0)+1 end
    end
    for i,p in ipairs(bp.parts) do
        local issue=issues[i]
        if issue then
            counts[issue.kind]=counts[issue.kind]+1
            if issue.kind=="missing" then
                local label=tostring(p.category or p.kind).." "..tostring(p.id or p.style or "")
                missingByType[label]=(missingByType[label] or 0)+1
            end
            if issue.gridSnap then counts.snapped+=1 end
            local priority=openingCategory(p.category) or isDeck(p) or p.kind=="Roof"
            if total<=64 or priority and structural<18 or not priority and shown<12 then
                local desired=unpackCf(p.cf)
                local description="#"..i.." "..tostring((p.kind=="Item" or isCeiling(p)) and p.category or p.kind)..
                    " "..tostring(p.id or p.style or "").." F"..(levelOf(p)+1)..
                    " "..issue.kind.." | target "..tostring(desired and desired.Position)
                if issue.kind=="blocked" or (issue.kind=="ambiguous" and issue.reason) then
                    description=description.." | "..issue.reason
                end
                if desired and repair.isPodium(p) then
                    description..=string.format(" | pivot yaw %.2f deg",math.deg(math.atan2(-desired.RightVector.Z,desired.RightVector.X)))
                end
                if issue.kind=="missing" and p.kind=="Item" then
                    if type(p.name)=="string" and p.name~="Item" then
                        description..=" | model "..p.name:gsub("%c"," "):sub(1,45)
                    end
                    if issue.attempts then description..=" | prior attempts "..issue.attempts end
                end
                if waiting[i] then description=description.." | waiting on this piece: "..waiting[i] end
                if p.kind=="Roof" and validSize(p.size) then
                    local plan=roofPlan(p)
                    local fields={}
                    if type(p.roofSettings)=="table" then
                        for key,value in pairs(p.roofSettings) do
                            if type(value)=="number" then table.insert(fields,tostring(key).."="..value) end
                        end
                    end
                    table.sort(fields)
                    description..=" | "..(plan and roofDescription(plan) or "invalid roof")..
                        " | ridge "..tostring(desired and desired.RightVector).." | settings "..(#fields>0 and table.concat(fields,", ") or "none")
                end
                if (isDeck(p) or issue.kind=="missing" or p.kind=="Roof" or openingCategory(p.category)) and validSize(p.size) then
                    description=description.." | size "..table.concat(p.size," x ")
                    if issue.gaps then description=description.." | "..#issue.gaps.." uncovered rectangles" end
                end
                if issue.row then
                    local actual=origin:ToObjectSpace(observedCf(p,issue.row))
                    description=description..string.format(" | got %s | %s, %.3f studs, %.2f deg",
                        tostring(actual.Position),issue.reason,issue.distance,issue.angle)
                    if issue.vertical then
                        description..=string.format(" | vertical adjustment %+.3f studs",issue.vertical)
                    end
                    if issue.reason=="size" and p.category=="Shapes" and tostring(p.id)=="260" and validSize(p.size) then
                        local request,actualSize=shapeSize(p),issue.row.size
                        description..=string.format(" | saved %.3f x %.3f x %.3f | editor %.3f x %.3f x %.3f | actual %.3f x %.3f x %.3f",
                            tonumber(p.size[1]),tonumber(p.size[2]),tonumber(p.size[3]),
                            request.X,request.Y,request.Z,actualSize.X,actualSize.Y,actualSize.Z)
                    end
                    if p.kind=="Roof" then
                        description..=" | live ridge "..tostring(actual.RightVector)
                        local fields={}
                        for key,value in pairs(roofSettings(issue.row.object)) do
                            table.insert(fields,key.."="..value)
                        end
                        table.sort(fields)
                        if #fields>0 then description..=" | live settings "..table.concat(fields,", ") end
                    end
                    if isCeiling(p) or p.kind=="Roof" then
                        local size=issue.row.size
                        description..=string.format(" | actual %.3f x %.3f x %.3f",size.X,size.Y,size.Z)
                    elseif issue.gridSnap then
                        description..=" | snapped to 0.25 grid"
                        if desired then
                            description..=string.format(" | plot-local correction X %+.3f Z %+.3f",
                                desired.X-actual.X,desired.Z-actual.Z)
                        end
                    end
                end
                if isCeiling(p) and issue.blocker and desired then
                    local blocker=issue.blocker
                    description..=" | blocker "..panelInfo(blocker,origin,panelGap(p,origin*desired,blocker))
                end
                log(description)
                if priority then structural+=1 else shown+=1 end
            end
        end
    end
    if total>shown+structural then log("Showing "..(shown+structural).." of "..total.." unresolved entries.") end
    counts.separate=0
    for _,entry in pairs(separated or {}) do
        counts.separate+=1
        if counts.separate<=12 then log("Separate layer | "..panelInfo(entry.row,origin,entry.gap)) end
    end
    if counts.missing>0 and total<=64 then
        local labels={}
        for key,n in pairs(missingByType) do labels[#labels+1]=key.." x"..n end
        table.sort(labels)
        log("Missing by type | "..table.concat(labels,", "))
    end
    counts.floorNote,counts.floorInfo=floorReport(bp,issues,true,scope)
    log(string.format("Spots: %d off, %d missing, %d partial, %d blocked, %d ambiguous, %d pending, %d unsupported",
        counts.off,counts.missing,counts.partial,counts.blocked,counts.ambiguous,counts.pending,counts.unsupported))
    if repair.guest and total>0 then
        local podiums,vehicles,chairs,outdoor=0,0,0,0
        for i in pairs(issues) do
            local p=bp.parts[i]
            if repair.ownerSupplies(p) then podiums+=1
            elseif repair.isVehicle(p) then vehicles+=1
            elseif p.category=="Chairs" then chairs+=1
            elseif p.category=="Outdoor" then outdoor+=1 end
        end
        local vehicleText=scope and "" or (vehicles.." vehicles | ")
        counts.guestSummary=string.format("%d podiums | %s%d chairs | %d outdoor | %d other",
            podiums,vehicleText,chairs,outdoor,total-podiums-vehicles-chairs-outdoor)
        log("Guest spots left | "..counts.guestSummary)
    end
    return counts
end
-- Some builds do not expose a unique ID. Count only the matching
-- objects at the observed point so a pre-existing object there does not
-- indefinitely hold a repair after a failed arrival has been cleared.
local function panelCount(physical,spot)
    local n,last=0,nil
    for _,row in ipairs(physical) do
        if isCeiling(row) and (spot.Position-row.cf.Position).Magnitude<=.02 then
            n+=1
            last=row
        end
    end
    return n,last
end
-- A palm under a saved spot may be a late or ambiguous arrival. Never
-- order over it, or treat a distant, known upstairs palm as a spare on F1.
function repair.palmHolds(bp,origin,physical,links,issues,attempts)
    local palms,used,missing={},{},{}
    for i,issue in pairs(issues) do
        local p=bp.parts[i]
        if issue.kind=="missing" and p.category=="Outdoor" and tostring(p.id)=="205" then
            missing[#missing+1]=i
        end
    end
    if #missing==0 then return end
    for _,obj in pairs(links) do used[obj]=true end
    for _,issue in pairs(issues) do
        if issue.row then used[issue.row.object]=true end
    end
    for _,row in ipairs(physical) do
        if row.kind=="Item" and row.id=="205" and row.category=="Outdoor" and not used[row.object] then
            palms[#palms+1]=row
        end
    end
    if #palms==0 then return end
    for _,i in ipairs(missing) do
        local p=bp.parts[i]
        local target=expectedCf(p,origin)
        if not target then continue end
        local prior=(tonumber(attempts[tostring(i)]) or 0)>0
        for _,row in ipairs(palms) do
            local d=target.Position-row.cf.Position
            local storey=tonumber(row.object:GetAttribute("Storey"))
            local otherFloor=storey and storey==row.lv and storey>=0 and storey<=4 and
                storey%1==0 and storey~=levelOf(p)
            if d.X^2+d.Z^2<=.2^2 or (prior and not otherFloor) then
                issues[i]={kind="blocked",unassigned=true,reason="unassigned palm at "..
                    tostring(origin:ToObjectSpace(row.cf).Position)..". Check before reordering"}
                break
            end
        end
    end
end
local function snapshot(bp,plot,origin,progress,plan,preview,scope)
    local tick=type(preview)=="function" and preview or nil
    local physical=scene(plot,false,tick)
    if not physical then return end
    if tick and not tick("Destination scanned",#physical) then return end
    if not plan and preview and #physical==0 then
        -- Empty previews need deck budgets and lock checks only. Do not
        -- reuse this placeholder for a transfer or a full CHECK SPOTS.
        plan={openings={},supports={},deferred=true}
    end
    plan=plan or supportPlan(bp,nil,tick)
    if not plan then return end
    if scope then plan.ignored=scope.ignored end
    local ids,objects,vehicles,vehicleCount={},{},{},0
    for _,row in ipairs(physical) do
        objects[row.object]=true
        if row.guid then ids[row.guid]=(ids[row.guid] or 0)+1 end
        if row.guid and repair.isVehicle(row) then vehicles[row.guid]=row.object end
    end
    -- A known vehicle may leave the plot during any repair.
    -- Count the rest separately so a returning vehicle cannot hide a loss.
    for guid in pairs(vehicles) do
        if ids[guid]==1 then vehicleCount+=1 else vehicles[guid]=nil end
    end
    -- STOP can land between PlaceItem and replication of its GUID. Recover
    -- by the saved temporary pivot only if just one matching piece exists.
    local holds,empty={},{}
    for key,record in pairs(progress.held) do
        local i=tonumber(key)
        if scope and scope.ignored[i] then continue end
        local p=bp.parts[i]
        -- Track a bad arrival even when a pre-existing object at that
        -- height would have had enough clearance for a separate panel.
        if p and isCeiling(p) and record.guid and not ids[record.guid] then continue end
        local spot=unpackCf(record.spot)
        if p and isCeiling(p) and spot and not record.guid then
            local n,row=panelCount(physical,origin*spot)
            if n>(tonumber(record.prior) or 0) then holds[key]={panel=row} end
            continue
        end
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
    -- While a confirmed move settles, reserve its exact item even when
    -- the game leaves it at the source. Never persist this as a match.
    local check=plan.guestCheck
    if check and repair.guest and ids[check.guid]==1 and not holds[tostring(check.i)] then
        holds[tostring(check.i)]={guid=check.guid}
    end
    local effective,goals,index=repair.salePlan(bp,plot,origin,physical,plan)
    local matched,count,links,issues,_,separated=reconcile(effective,origin,physical,holds,plan,tick)
    if not matched then return end
    count-=repair.sales(effective,goals,index,origin,matched,links,issues)
    local attempts=progress.attempts or {}
    repair.palmHolds(bp,origin,physical,links,issues,attempts)
    -- Before retrying a previously ordered item, look for an unclaimed copy
    -- beyond the normal two-stud search. Do not guess its identity or buy
    -- another. Freeze the decision per preview so new arrivals still go
    -- through the normal batch and temporary-spot checks.
    if not plan.priorHolds and next(attempts) then
        plan.priorHolds={}
        local used,unused={},{}
        for _,obj in pairs(links) do used[obj]=true end
        for _,goal in pairs(goals) do
            if goal.row then used[goal.row.object]=true end
        end
        for _,issue in pairs(issues) do
            if issue.row then used[issue.row.object]=true end
        end
        for _,row in ipairs(physical) do
            if row.kind=="Item" and not used[row.object] then
                unused[tostring(row.category).."/"..tostring(row.id)]=row
            end
        end
        for i,issue in pairs(issues) do
            local p=bp.parts[i]
            if issue.kind~="missing" or not movable(p) or
                (p.category=="Outdoor" and tostring(p.id)=="205") then continue end
            local row=unused[p.category.."/"..tostring(p.id)]
            if row and (tonumber(attempts[tostring(i)]) or 0)>0 then
                plan.priorHolds[i]="unassigned "..p.category.." "..p.id.." at "..
                    tostring(origin:ToObjectSpace(row.cf).Position)..". Check before reordering"
            end
        end
    end
    plan.priorHolds=plan.priorHolds or {}
    if tick and not tick("Floor access",0) then return end
    local locked=levelChecks(plot,issues,bp)
    if preview then
        for lv,reason in pairs(locked) do log("F"..(lv+1).." | "..reason.." | level held") end
    end
    for i,issue in pairs(issues) do
        local p=bp.parts[i]
        local level=tonumber(p.lv)
        local hold=holds[tostring(i)]
        if issue.kind=="missing" then
            issue.attempts=tonumber(attempts[tostring(i)])
            if plan.priorHolds[i] then
                issues[i]={kind="blocked",reason=plan.priorHolds[i],unassigned=true}
            elseif not repair.guest and repair.heightItem(p) and (issue.attempts or 0)>=3 then
                -- Prevent direct retries and temporary orders. A late arrival
                -- is still matched normally on every subsequent scan.
                issues[i]={kind="blocked",retryHeld=true,reason="unconfirmed after "..issue.attempts..
                    " orders. Check the spot in Build before placing manually."}
            end
        end
        if hold and hold.panel then
            issues[i]={kind="blocked",reason="unexpected ceiling from prior request",blocker=hold.panel}
            separated[hold.panel.object]=nil
        elseif issue.tracked and issue.row then
            separated[issue.row.object]=nil
        end
        if isCeiling(p) and locked[p.ceilingStorey] then level=p.ceilingStorey end
        if locked[level] then issues[i]={kind="blocked",reason="F"..(level+1).." "..locked[level]} end
    end
    local extras={}
    for key,record in pairs(holds) do
        local i=tonumber(key)
        if links[i] and record.guid and ids[record.guid] and
            links[i]:GetAttribute("GUID")~=record.guid then extras[i]=true end
    end
    return {origin=origin,physical=physical,matched=matched,count=count,links=links,issues=issues,goals=goals,
        ids=ids,objects=objects,empty=empty,extras=extras,plan=plan,separated=separated,
        vehicles=vehicles,buildCount=#physical-vehicleCount,scope=scope,total=scope and scope.total or #bp.parts}
end
-- A local box is only a visual aid. It has no collision or inventory ID.
-- Limit previews to the tail of a repair, never a whole fresh blueprint.
function repair.poseText(cf)
    return string.format("%.3f, %.4f, %.3f | yaw %.2f deg",cf.X,cf.Y,cf.Z,
        math.deg(math.atan2(-cf.RightVector.Z,cf.RightVector.X)))
end
-- Inspect only the confirmed source. A different item appearing at a
-- target cannot prove that the selected one moved.
function repair.guestLanding(own,origin,state,job,step,guide)
    local i,id=job.i,job.row.guid
    local row
    if state.ids[id]==1 then
        for _,candidate in ipairs(state.physical) do
            if candidate.guid==id then row=candidate;break end
        end
    end
    local target=origin:ToObjectSpace(job.pivot)
    local reason=state.ids[id] and "item ID is ambiguous" or "item no longer visible"
    local measured="unavailable"
    if row then
        local actual=origin:ToObjectSpace(row.cf)
        local d=actual.Position-target.Position
        local angle=rotationError(row.cf,job.pivot)
        local issue=state.issues[i]
        if not sameType(job.row,row) or (job.row.size-row.size).Magnitude>SIZE_EPS then
            reason="item geometry changed"
        elseif (job.row.cf.Position-row.cf.Position).Magnitude<=.01 and rotationError(job.row.cf,row.cf)<=.15 then
            reason="stayed at source"
        elseif d.Magnitude>.01 or angle>.15 then
            reason=string.format("landed %.3f studs off, %.2f deg",d.Magnitude,angle)
        else
            reason=issue and (issue.reason or issue.kind) or "different item at target"
        end
        measured=repair.poseText(actual)..string.format(" | delta %.4f, %.4f, %.4f",d.X,d.Y,d.Z)
    end
    log(string.format("Guest result #%d | %s | grid %g | wanted %s | actual %s",
        i,reason,step,repair.poseText(target),measured))
    if guide and row and row.object:IsDescendantOf(own) then
        local base=own:FindFirstChild("Base")
        local floor=base and base:FindFirstChild("Floor")
        local red=repair.highlight(own,row,COLORS.red)
        if floor and floor:IsA("BasePart") and state.goals[i] then
            repair.showSale(i,state.goals[i],floor,origin)
        end
        marksExpire=os.clock()+30
        if red then log("Red marks the selected item for 30s. Cyan shows the intended selling position when available.") end
    end
    return reason
end
-- One entry per target. Sub-marks are destroyed with their parent.
function repair.showSale(i,goal,floor,origin)
    local root
    for j,s in ipairs(goal.slots or {{cf=goal.pivot}}) do
        local width,depth=s.width or .55,s.depth or .55
        local localPose=floor.CFrame:ToObjectSpace(s.cf)
        local ok,mark=pcall(make,"BoxHandleAdornment",{Name="PlotStudioTarget"..i,Adornee=floor,
            CFrame=localPose,Size=Vector3.new(width,.075,depth),Color3=Color3.fromRGB(66,220,255),
            Transparency=s.width and .65 or .12,AlwaysOnTop=true,ZIndex=1},root or workspace)
        if not ok then continue end
        if not root then root=mark;table.insert(targetMarks,mark) end
        -- A bright bar traces the attachment's own local -Z direction.
        local length=s.width and math.min(1.5,depth*.45) or 1
        pcall(make,"BoxHandleAdornment",{Name="Facing",Adornee=floor,
            CFrame=localPose*CFrame.new(0,.055,-length*.5),Size=Vector3.new(.14,.09,length),
            Color3=Color3.fromRGB(236,254,255),Transparency=.05,AlwaysOnTop=true,ZIndex=2},mark)
        if j==1 then
            local size=s.width and string.format(" | %.2f x %.2f",width,depth) or " | center only"
            log("Cyan #"..i.." | "..(goal.source or "model pivot").." | "..
                repair.poseText(origin:ToObjectSpace(s.cf))..size)
        end
    end
end
local function showTargets(own,origin,bp,state,only)
    local remaining=#bp.parts-state.count
    local base=own:FindFirstChild("Base")
    local floor=base and base:FindFirstChild("Floor")
    if not floor or not floor:IsA("BasePart") then return end
    -- A stack of overlapping markers obscures the first held selling square.
    -- Keep this guide available even while many other items are missing.
    if not only and state.guestJobs and state.guestJobs.heightHeld>0 then
        for _,i in ipairs(state.guestJobs.firstLayers) do
            if #targetMarks>=24 then break end
            repair.showSale(i,state.goals[i],floor,origin)
        end
    end
    if remaining>64 then return end
    for i,p in ipairs(bp.parts) do
        local issue=state.issues[i]
        if not issue then continue end
        if only and i~=only then continue end
        if not only and remaining>12 and (p.category~="Shelves" or #targetMarks>=(repair.isPodium(p) and 24 or 12)) then continue end
        local goal=state.goals[i]
        if goal and not only and state.guestJobs and state.guestJobs.heightHeld>0 then continue end
        if goal and (issue.kind=="missing" or issue.kind=="off" or issue.podium or issue.unassigned) then
            repair.showSale(i,goal,floor,origin)
            continue
        end
        if not only and issue.kind~="missing" and not issue.vertical and not issue.unassigned and
            not (issue.kind=="blocked" and openingCategory(p.category)) then continue end
        local cf=unpackCf(p.cf)
        if p.kind~="Item" or p.deck or not cf or not validSize(p.size) then continue end
        local box=cf*(unpackCf(p.boundsOffset) or CFrame.identity)
        local ok,mark=pcall(make,"BoxHandleAdornment",{Name="PlotStudioTarget"..i,Adornee=floor,
            CFrame=floor.CFrame:ToObjectSpace(origin*box),Size=Vector3.new(tonumber(p.size[1]),
                tonumber(p.size[2]),tonumber(p.size[3])),Color3=Color3.fromRGB(66,220,255),
            Transparency=.67,AlwaysOnTop=true,ZIndex=1},workspace)
        if ok then
            table.insert(targetMarks,mark)
            log("Cyan target #"..i.." | "..p.category.." "..tostring(p.id).." | box center "..tostring(box.Position))
        end
    end
end
-- A previously observed direct move can be tried only on already
-- identified loose furniture. Never stage, buy, or move unrelated items.
function repair.furnitureProfile(bp,state,reason)
    if repair.guest or not reason or not reason:find("No report.",1,true) or
        not remote("MoveItem") or next(state.extras) then return end
    local found,mixed=false,false
    for i,issue in pairs(state.issues) do
        if issue.kind=="missing" or issue.kind=="partial" then mixed=true end
        if issue.kind=="off" and repair.looseFurniture(bp.parts[i]) then found=true end
    end
    if found and (not mixed or state.count>0) then
        return {n=7,guid=1,frame=2,level=7,paired=true,furnitureOnly=true,mixed=mixed}
    end
end
local function moveNote(profile,bp,state,reason)
    local snapped,coarse=0,0
    for i,issue in pairs(state.issues) do
        if not issue.gridSnap then continue end
        snapped+=1
        if profile and profile.grid then
            local _,miss=bestGrid(unpackCf(bp.parts[i].cf),profile.step,profile.steps)
            if miss>POSITION_EPS then coarse+=1 end
        end
    end
    if snapped==0 then return end
    if profile and profile.furnitureOnly then return "Chair/table trial only. Verify results after repair." end
    if not profile then
        if repair.guest then return "Review highlighted guest moves before confirming." end
        if reason and reason:find("No report",1,true) then return "Moves off. Run PlotStudio_Diagnostic and finish the report." end
        return "Moves off. "..(reason or "See COPY LOG for the diagnostic result.")
    end
    if coarse>0 then
        return "Move sample verified. Grid too coarse for "..coarse.."."
    end
    return "Move sample verified. "..snapped.." grid offsets."
end
function repair.highlight(own,row,color,limit)
    if not row or #panelMarks>=(limit or 12) or not row.object:IsDescendantOf(own) then return false end
    local ok,highlight=pcall(make,"Highlight",{Name="PlotStudioPanel"..(#panelMarks+1),Adornee=row.object,
        FillColor=color,FillTransparency=.7,OutlineColor=color,
        OutlineTransparency=0,DepthMode=Enum.HighlightDepthMode.AlwaysOnTop},workspace)
    if ok then table.insert(panelMarks,highlight) end
    return ok
end
-- A low, old barrel can be many studs below its target yet still occupy
-- that footprint. Point out one conflict. Never remove or overbuild it.
function repair.guideRoof(bp,own,origin,state)
    for i,p in ipairs(bp.parts) do
        local issue=state.issues[i]
        if not repair.guidedStyle(p) or not issue or issue.kind~="off" or not issue.row then continue end
        local row,plan=issue.row,roofPlan(p)
        local actual=origin:ToObjectSpace(row.cf)
        local wanted=unpackCf(p.cf)
        if not plan or not wanted or not row.guid or state.ids[row.guid]~=1 or
            (row.lv and row.lv~=levelOf(p)) or
            (actual.X-wanted.X)^2+(actual.Z-wanted.Z)^2>1.5^2 or
            not repair.highlight(own,row,COLORS.red) then continue end
        marksExpire=os.clock()+30
        repair.guide={index=i,bp=bp,plot=own,origin=origin,guid=row.guid,matched=state.matched}
        local label="Roof #"..i.." | F"..(levelOf(p)+1)
        local live=roofSettings(row.object)
        log(label.." | red for 30s | "..roofDescription(plan))
        log(label.." | existing height "..tostring(live.RoofHeight).." overhang "..tostring(live.RoofOverhang)..
            " rotation "..tostring(live.RoofRotation).." | "..tostring(issue.reason).." differs")
        log("Review just this red roof in the editor. If you clear it yourself, retest before confirming a replacement.")

        detail.Text=string.format("Saved H %.4g  |  Overhang %.4g  |  Rotation %g  |  COPY LOG",plan.height,plan.overhang,plan.rotation)
        inform(label.." is red. No change made.",true)
        return true
    end
    return false
end
-- Show the Next Spot control when every outstanding spot is a
-- displaced outdoor item. Keep indices, never live model references.
function repair.outdoors(bp,state)
    local count=state.total-state.count
    if count<1 or count>12 or next(state.extras) then return end
    local list={}
    for i,issue in pairs(state.issues) do
        if issue.kind~="off" or not issue.vertical or not issue.row then return end
        table.insert(list,i)
    end
    if #list~=count then return end
    table.sort(list)
    return list
end
-- Mixed guest repairs can include owner-only vehicles and stacked podiums.
-- Cycle saved positions independently of move and purchase eligibility.
function repair.guideSpots(bp,state)
    if not repair.guest then return repair.outdoors(bp,state) end
    if #bp.parts-state.count>64 or next(state.extras) then return end
    local list={}
    for i in pairs(state.issues) do
        local p=bp.parts[i]
        if p.kind=="Roof" then return end
        if p.kind=="Item" and not p.deck and (p.category=="Chairs" or p.category=="Outdoor")
            and validSize(p.size) and unpackCf(p.cf) then table.insert(list,i) end
    end
    if #list==0 then return end
    table.sort(list)
    return list
end
function repair.focusSpot(bp,own,origin,state,list,previous)
    local i=list[1]
    for _,index in ipairs(list) do
        if index>previous then i=index;break end
    end
    local issue=state.issues[i]
    local p=bp.parts[i]
    clearMarks()
    local row=issue.row
    local marked=row and (not repair.guest or (issue.kind=="off" and issue.uniqueGuid and state.ids[row.guid]==1))
        and repair.highlight(own,row,COLORS.red)
    if not marked and not repair.guest then
        inform("Spot changed. Check again.",true)
        return
    end
    showTargets(own,origin,bp,state,i)
    marksExpire=os.clock()+30
    repair.focus={bp=bp,plot=own,origin=origin,index=i}
    spotButton.Visible=true
    local target=unpackCf(p.cf)
    if repair.guest then
        local label=repair.isVehicle(p) and "Owner vehicle" or p.category
        detail.Text=string.format("%s X %.2f   Y %.2f   Z %.2f%s%s",
            p.legacyBounds and "Saved center" or "Saved pivot",target.X,target.Y,target.Z,
            #targetMarks>0 and " | Cyan target" or "",marked and " | Red item" or "")
        if issue.kind=="ambiguous" and issue.palmRows then
            detail.Text..=" | "..issue.reason..". See COPY LOG."
            for j,candidate in ipairs(issue.palmRows) do
                log(string.format("Palm #%d candidate %d/%d | %s | %s",i,j,issue.candidateCount,
                    candidate.lv and "F"..(candidate.lv+1) or "floor unknown",
                    repair.poseText(origin:ToObjectSpace(candidate.cf))))
            end
        end
        log(detail.Text)
        inform(string.format("Guide only | #%d F%d | %s %s | %s",i,levelOf(p)+1,label,tostring(p.id),issue.kind))
        return
    end
    local actual=origin:ToObjectSpace(observedCf(p,issue.row))
    local delta=target.Position-actual.Position
    detail.Text=string.format("Local X %+.2f   Y %+.2f   Z %+.2f  |  %.1f° apart",
        delta.X,delta.Y,delta.Z,issue.angle)
    local msg=string.format("Guide only | #%d F%d | Target %.2f studs %s",i,levelOf(p)+1,
        math.abs(delta.Y),delta.Y>0 and "higher" or "lower")
    log(msg.." | "..detail.Text)
    inform(msg)
end
function repair.nextSpot()
    if busy or checking then return end
    local last=repair.focus
    disarm()
    detail.Text=""
    if not last or chooseBase()~=last.bp or not sameDestination(last.plot,last.origin) then
        inform("Selection or destination changed. Check again.",true)
        return
    end
    local progress=readProgress(last.bp,last.plot)
    local state=snapshot(last.bp,last.plot,last.origin,progress)
    local list=repair.guideSpots(last.bp,state)
    if state.count==#last.bp.parts and not next(state.extras) and chooseBase()==last.bp and sameDestination(last.plot,last.origin) then
        inform("All "..state.count.." spots verified.")
        return
    end
    if not list or chooseBase()~=last.bp or not sameDestination(last.plot,last.origin) then
        inform("Spot list changed. Tap CHECK SPOTS to verify.")
        return
    end
    repair.focusSpot(last.bp,last.plot,last.origin,state,list,last.index)
end
local function checkSpots()
    if busy then inform("Stop the active transfer first",true);return end
    disarm()
    local bp=chooseBase()
    if not bp then inform("Select a saved base",true);return end
    local own,why=repair.destination()
    if not own and why then disarm();inform(why,true);return end
    local origin=plotFrame(own)
    if not origin then inform("Your owned plot is unavailable",true);return end
    local progress=readProgress(bp,own)
    local state=snapshot(bp,own,origin,progress)
    showFloors(bp,state)
    log("CHECK SPOTS | "..own.Name.." | "..tostring(bp.name).." | plot-local coordinates")
    local c=issueSummary(bp,state.issues,origin,state.separated)
    repair.podiumReport(bp,state)
    repair.podiumGroups(bp,state,origin)
    local profile,reason=getProfile()
    local heights,editorIssue
    if not profile then heights,editorIssue=repair.ownerHeights(bp,own,state,reason) end
    profile=profile or repair.furnitureProfile(bp,state,reason)
    local held=c.ambiguous+c.pending+c.unsupported+c.blocked+c.partial
    detail.Text=profile and "Move sample verified. See COPY LOG for details." or
        "Moves off. See COPY LOG for setup and spot details."
    if repair.guest then
        local jobs,remaining=repair.guestPodiums(bp,state)
        state.guestJobs=jobs
        if remaining>0 then repair.logGuestPodiums(jobs,remaining) end
        if jobs.vehicles>0 then log(jobs.vehicles.." vehicle spots left for the owner.") end
        detail.Text="Use MOVE PODIUMS to review selling squares."
    elseif heights then log("Owner outdoor preview available | "..#heights.." height corrections")
    elseif editorIssue then log("Outdoor corrections need your Build menu. "..editorIssue)
    elseif profile and profile.furnitureOnly then detail.Text="Direct furniture trial available. Preview with PASTE / REPAIR."
    elseif not profile and c.off>0 then log("Paste / Repair moves off: "..reason) end
    if c.blocked>0 then detail.Text=c.blocked.." blocked. See COPY LOG for walls, slabs and levels." end
    if c.floorNote then detail.Text=c.floorNote
    elseif state.count==#bp.parts and c.floorInfo then detail.Text=c.floorInfo end
    -- Deduplicate shared blockers. Intersections take priority over
    -- separate objects when one object spans multiple panel footprints.
    if sameDestination(own,origin) then
        local marked={}
        local function mark(row,color)
            if row and not marked[row.object] and repair.highlight(own,row,color) then marked[row.object]=true end
        end
        for i,issue in pairs(state.issues) do
            if (bp.parts[i].kind=="Roof" or issue.vertical) and issue.kind=="off"
                and (not repair.guest or issue.uniqueGuid) then mark(issue.row,COLORS.red) end
            local goal=state.goals[i]
            if goal and (issue.kind=="off" or issue.podium) then
                mark(issue.blocker,COLORS.red)
                mark(goal.row,COLORS.red)
                local slot=goal.row and goal.row.slots and goal.row.slots[1]
                if slot then log("Live selling point #"..i.." | "..repair.poseText(origin:ToObjectSpace(slot.cf))) end
            end
            if isCeiling(bp.parts[i]) then
                mark(issue.blocker,COLORS.red)
                if issue.kind=="off" then mark(issue.row,COLORS.red) end
            end
        end
        local red=#panelMarks
        local amber=Color3.fromRGB(255,192,70)
        for _,entry in pairs(state.separated) do mark(entry.row,amber) end
        showTargets(own,origin,bp,state)
        if #panelMarks>0 or #targetMarks>0 then
            marksExpire=os.clock()+30
            detail.Text=string.format("30s | Red %d conflicts | Amber %d clear | Cyan %d targets",
                red,#panelMarks-red,#targetMarks)
            log(detail.Text)
        end
    end
    if next(state.extras) then
        inform("A temporary item remains alongside a correct copy. Review the plot.",true)
        return state
    end
    if repair.guideSpots(bp,state) and sameDestination(own,origin) then
        repair.focus={bp=bp,plot=own,origin=origin,index=0}
        spotButton.Visible=true
        detail.Text=repair.guest and "NEXT SPOT shows one saved target. No changes made." or
            (profile and "Move sample verified" or "Moves off").." | NEXT SPOT shows one correction at a time."
    end
    local hint=not heights and not editorIssue and moveNote(profile,bp,state,reason)
    if heights then detail.Text=#heights.." outdoor height moves available. Preview with PASTE / REPAIR."
    elseif editorIssue then detail.Text="Open Build on your plot for outdoor height moves." end
    if hint then
        log(hint)
        if not (repair.guest and repair.focus) then
            detail.Text=hint..((#panelMarks>0 or #targetMarks>0) and ("  "..detail.Text) or "")
        end
    end
    local label=c.snapped>0 and c.snapped==c.off and "grid offsets" or "off"
    if state.guestJobs and state.guestJobs.heightHeld>0 then
        detail.Text=state.guestJobs.heightHeld.." held by height. Check GUIDE SHAPE."..
            (repair.focus and " NEXT SPOT for other items." or "")..
            (#targetMarks>0 and " Cyan marks the next layers." or "")
    end
    local scope=repair.buildScope(bp)
    local prefix=""
    if scope.total<#bp.parts then
        prefix="Full save | "
        local built=state.count
        for i in pairs(scope.ignored) do
            if state.matched[i] then built-=1 end
        end
        if built==scope.total then detail.Text="Main build verified. Vehicles are excluded." end
        log(string.format("Main build | %d/%d correct | %d unresolved | %d vehicles excluded",
            built,scope.total,scope.total-built,#bp.parts-scope.total))
    end
    inform(prefix..string.format("%d/%d correct | %d %s | %d missing | %d held",
        state.count,#bp.parts,c.off,label,c.missing,held),state.count<#bp.parts)
    return state
end
local function canMove(p,issue,profile)
    if repair.isVehicle(p) then return false end
    if not issue or issue.kind~="off" or not issue.uniqueGuid then return false end
    local row=issue.row
    if repair.guest and not profile and not row.grouped and repair.looseOffsetTarget(p) then
        p=table.clone(p)
        p.grouped=nil
    end
    if profile and profile.furnitureOnly and not repair.looseFurniture(p) then return false end
    if repair.looseFurniture(p) then
        local alignedChair=p.category=="Chairs" and issue.horizontal and issue.horizontal<=.01
            and issue.angle<=.15
        if p.legacyBounds or not sameGeometry(p,row) or row.lv~=tonumber(p.lv) or
            not issue.distance or issue.distance>(alignedChair and .81 or .51) or issue.reason~="position" or
            issue.angle>ANGLE_EPS or wallReference(row.object) then return false end
    elseif not movable(p) then
        -- A ground light can be nudged horizontally. Do not stage lights,
        -- move suspended fixtures, or infer attachment from the pivot alone.
        if p.kind~="Item" or p.category~="Lights" or p.grouped or p.deck or
            p.wallIndex or p.wallUnresolved or not issue.gridSnap or p.legacyBounds or
            tonumber(p.lv)~=0 then return false end
        local offset=unpackCf(p.boundsOffset)
        if not offset then return false end
        local target=unpackCf(p.cf)
        local box=target*offset
        local baseY=row.cf.Y-target.Y
        if math.abs(box.Y-halfExtent(box,row.size).Y)>.15 or
            math.abs(row.boundsCf.Y-halfExtent(row.boundsCf,row.size).Y-baseY)>.15 then
            return false
        end
    end
    if profile and profile.grid and not p.legacyBounds then
        local _,miss=bestGrid(issue.podiumPivot or unpackCf(p.cf),profile.step,profile.steps)
        if miss>(repair.isPodium(p) and .01 or POSITION_EPS) then return false end
    end
    local previousLevel=issue.reason=="storey" and issue.tracked and p.category=="Outdoor"
        and tostring(p.id)=="280" and row.lv==levelOf(p)-1 and sameGeometry(p,row)
    local id=row.object:GetAttribute("GUID")
    return (previousLevel or issue.reason=="position" or issue.reason=="rotation") and
        row.category==p.category and not row.grouped and id~=nil and
        (id==row.guid or (repair.guest and type(id)=="number" and tostring(id)==row.guid))
end
-- Normalize only the review copy. A loosely labelled chair must have
-- independent evidence of identity and, if untagged, ground contact.
function repair.offsetSource(p,issue,state,chair)
    local row=issue.row
    if not row or not issue.uniqueGuid or state.ids[row.guid]~=1 then return nil,"missing or repeated item ID" end
    if tostring(row.object:GetAttribute("GUID"))~=row.guid then return nil,"live item ID changed" end
    if row.grouped then return nil,"live group" end
    if p.grouped and not repair.looseOffsetTarget(p) then return nil,"saved group requires review" end
    if p.wallIndex or p.wallUnresolved or wallReference(row.object) then return nil,"wall attachment" end
    if p.legacyBounds or not sameGeometry(p,row) then return nil,"unverified geometry" end
    if not issue.angle or issue.angle>.15 then return nil,"different rotation" end
    if row.category~=p.category then
        local name=p.name
        if not chair or row.category~="Furniture" or type(name)~="string" or
            name~=row.object.Name or not name:lower():find("chair",1,true) then
            return nil,"unconfirmed category "..tostring(row.category)
        end
        row=table.clone(row)
        row.category="Chairs"
    end
    if row.lv==nil and chair and tonumber(p.lv)==0 and row.object:GetAttribute("Storey")==nil then
        local box=row.boundsCf
        if box.UpVector.Y>.9999 and math.abs(box.Y-halfExtent(box,row.size).Y-state.origin.Y)<=.25 and
            issue.horizontal and issue.horizontal<=.01 then
            row=table.clone(row)
            row.lv=0
        end
    end
    if row.lv~=levelOf(p) then return nil,"different or unknown floor" end
    if row~=issue.row then
        issue=table.clone(issue)
        issue.row=row
    end
    if not canMove(p,issue,nil) then return nil,"item or offset outside move limits" end
    return row
end
-- The owner's successful outdoor example uses the editor's 0,true
-- option pair. It is not a grid size or a report for arbitrary items.
function repair.heightJob(bp,state,i)
    local p,issue=bp.parts[i],state.issues[i]
    if not repair.heightItem(p) or p.deck or not issue or issue.kind~="off" or
        issue.reason~="position" or not issue.vertical then return end
    -- Only normalize the saved group for this preview. Neither the original
    -- part nor the general movement policy can inherit this exception.
    if repair.looseOffsetTarget(p) then
        p=table.clone(p)
        p.grouped=nil
    end
    local row=repair.offsetSource(p,issue,state,false)
    if not row or not sameType(p,row) or tonumber(p.lv)~=levelOf(p) or
        tonumber(row.object:GetAttribute("Storey"))~=levelOf(p) then return end
    local pivot=expectedCf(p,state.origin)
    if not pivot then return end
    local d=pivot.Position-row.cf.Position
    local gap=d.X*d.X+d.Z*d.Z
    if gap>.2^2 or math.abs(d.Y)<=POSITION_EPS or
        math.abs(d.Y)>math.min(7.5,(tonumber(bp.storeyHeight) or 15)*.5) then return end
    return {i=i,row=row,pivot=pivot,lv=levelOf(p),gap=gap}
end
function repair.ownerHeights(bp,plot,state,reason)
    if repair.guest or next(state.extras) or not reason or
        not (reason:find("No report.",1,true) or reason=="No local diagnostic file access") then return end
    local plan={orders={},plot=plot}
    for i,issue in pairs(state.issues) do
        local job=repair.heightJob(bp,state,i)
        if job then
            table.insert(plan,job)
        elseif (issue.kind=="missing" or issue.kind=="partial" or issue.support) and not repair.isVehicle(bp.parts[i]) then
            plan.orders[i]=true
        end
    end
    if #plan==0 or not remote("MoveItem") then return end
    local editor,why=repair.ownerEditor(plot)
    if not editor then return nil,why end
    -- Give independent corrections a turn on the next confirmed preview.
    -- Keep failed requests local to this save and plot, never in the save.
    local history=repair.heightHistory
    if not history or history.bp~=bp or history.plot~=plot then
        history={bp=bp,plot=plot,failed={}}
        repair.heightHistory=history
    end
    for i in pairs(history.failed) do if state.matched[i] then history.failed[i]=nil end end
    plan.failed=history.failed
    table.sort(plan,function(a,b)
        local x,y=plan.failed[a.i] or 0,plan.failed[b.i] or 0
        if x~=y then return x<y end
        if a.gap~=b.gap then return a.gap<b.gap end
        return a.i<b.i
    end)
    while #plan>12 do table.remove(plan) end
    plan.editor=editor
    return plan
end
function repair.sameHeightJob(a,b)
    return repair.sameMoveJob(a,b) and a.lv==b.lv and a.row.id==b.row.id and
        (a.row.size-b.row.size).Magnitude<=.01
end
function repair.sameHeights(a,b)
    if not a or not b then return a==b end
    if a.editor~=b.editor or a.plot~=b.plot or #a~=#b or os.clock()>=marksExpire or #panelMarks~=#a then return false end
    for j,job in ipairs(a) do if not repair.sameHeightJob(job,b[j]) then return false end end
    for i in pairs(a.orders) do if not b.orders[i] then return false end end
    for i in pairs(b.orders) do if not a.orders[i] then return false end end
    return true
end
function repair.sendHeight(plan,job)
    local event=remote("MoveItem")
    local editor,why=repair.ownerEditor(plan.plot)
    if not event or not editor or editor~=plan.editor then error(why or "Build editor changed.",0) end
    repair.editorEvent(editor,event,job.row.guid,job.pivot,nil,0,true,nil,job.lv)
end
-- Guest height corrections require an explicitly highlighted, unique source.
function repair.guestMoves(bp,state,podiumOnly)
    local jobs,remaining=repair.guestPodiums(bp,state)
    jobs.podiumCount=#jobs
    if podiumOnly or not repair.guest then return jobs,remaining end
    -- Extra spares need their own confirmation. They must not use up the
    -- regular repair's highlights or turn a mixed build into a move-only run.
    if jobs.surplus and #jobs>0 then
        jobs.reviewPodiums=#jobs
        for j=#jobs,1,-1 do jobs[j]=nil end
        jobs.podiumCount=0
    end
    local offsets,steps={},editorSteps()
    local failed=repair.guest.failedOffsets
    if failed and failed.bp~=bp then
        repair.guest.failedOffsets=nil
        failed=nil
    end
    for i,p in ipairs(bp.parts) do
        if #jobs>=repair.guestMoveLimit then break end
        local issue=state.issues[i]
        if failed and state.matched[i] then failed[i]=nil end
        local chair=p.category=="Chairs" and tostring(p.id)=="72"
        local outdoor=p.category=="Outdoor" and not repair.isVehicle(p)
        if not (chair or outdoor) or not issue or issue.kind~="off" or issue.reason~="position" then continue end
        local row,reason=repair.offsetSource(p,issue,state,chair)
        if not row then
            jobs.offsetHolds=jobs.offsetHolds or {}
            table.insert(jobs.offsetHolds,p.category.." #"..i.." held | "..reason)
            continue
        end
        local pivot=expectedCf(p,state.origin)
        local d=pivot.Position-row.cf.Position
        local radius=chair and .01 or .2
        if d.X^2+d.Z^2>radius^2 or math.abs(d.Y)<=POSITION_EPS or
            math.abs(d.Y)>(chair and .81 or math.min(7.5,(tonumber(bp.storeyHeight) or 15)*.5)) then
            jobs.offsetHolds=jobs.offsetHolds or {}
            local why=math.abs(d.Y)<=POSITION_EPS and "height aligned, horizontal mismatch" or "outside height correction limits"
            table.insert(jobs.offsetHolds,p.category.." #"..i.." held | "..why)
            continue
        end
        local step,miss=repair.guestGrid(state.origin:ToObjectSpace(pivot),steps)
        -- Prefer an editor grid within tolerance for elevators. If none
        -- fits, preview only the height change at the current grid point.
        -- The final scan still compares all three axes against the save.
        local elevator=outdoor and tostring(p.id)=="280"
        local heightOnly
        if (outdoor and tostring(p.id)=="205" and miss>.001) or (elevator and miss>POSITION_EPS) then
            local sourceStep,sourceMiss=repair.guestGrid(state.origin:ToObjectSpace(row.cf),steps)
            if sourceMiss<=.001 then
                heightOnly=true
                pivot=row.cf+Vector3.new(0,d.Y,0)
                step=sourceStep
            end
        end
        if not heightOnly and miss>POSITION_EPS then
            jobs.gridHolds=jobs.gridHolds or {}
            table.insert(jobs.gridHolds,string.format("%s #%d held | nearest grid %g misses by %.4f studs",
                p.category,i,step,miss))
            continue
        end
        local job={i=i,row=row,pivot=pivot,offset=true,heightOnly=heightOnly,step=step,
            residual=heightOnly and math.sqrt(d.X^2+d.Z^2) or 0,
            rank=0,approximate=miss>.001}
        local prior=failed and failed[i]
        if prior and repair.sameMoveJob(prior.job,job) then
            job.rank=prior.count
            if outdoor and prior.count>=2 then
                jobs.offsetHolds=jobs.offsetHolds or {}
                table.insert(jobs.offsetHolds,"Outdoor #"..i.." held | stayed at source twice. "..
                    "Check the item in Build or reselect BUILD FOR to retry.")
                continue
            end
        elseif prior then
            failed[i]=nil
        end
        offsets[#offsets+1]=job
    end
    -- Try independent corrections before an item that already stayed behind.
    table.sort(offsets,function(a,b)
        if a.rank~=b.rank then return a.rank<b.rank end
        if a.approximate~=b.approximate then return b.approximate end
        if a.residual~=b.residual then return a.residual<b.residual end
        return a.i<b.i
    end)
    for _,job in ipairs(offsets) do
        if #jobs>=repair.guestMoveLimit then break end
        jobs[#jobs+1]=job
        if job.heightOnly then
            jobs.heightOnly=(jobs.heightOnly or 0)+1
            if tostring(job.row.id)=="280" then jobs.elevatorHeight=true end
        end
    end
    return jobs,remaining
end
local function orderedTargets(bp,onlyLevel)
    local list,phases={},{}
    local function phase(kind,lv,openings,shapes)
        local batch={}
        for i,p in ipairs(bp.parts) do
            local phaseKind=isDeck(p) and "Floor" or p.kind
            if phaseKind==kind and levelOf(p)==lv and not repair.ownerSupplies(p) and not repair.isVehicle(p) and
                (shapes==nil or (p.category=="Shapes")==shapes) and
                (kind~="Item" or openingCategory(p.category)==openings) then
                list[#list+1]=i
                batch[#batch+1]=i
            end
        end
        if #batch>0 then
            batch.kind=kind
            batch.level=lv
            phases[#phases+1]=batch
        end
    end
    -- Rescan between stages. The next storey's deck also supports the
    -- preceding storey's ceiling lamps. No insert shares a batch with its wall.
    for lv=0,4 do
        if onlyLevel==nil or onlyLevel==lv then phase("Floor",lv) end
        if onlyLevel==nil then phase("Wall",lv) end
    end
    if onlyLevel~=nil then return list,phases end
    for lv=0,4 do phase("Roof",lv) end
    for lv=0,4 do phase("Item",lv,true) end
    if repair.guest then
        -- Finish the shape framework across storeys before loose props.
        for lv=0,4 do phase("Item",lv,false,true) end
        for lv=0,4 do phase("Item",lv,false,false) end
    else
        for lv=0,4 do phase("Item",lv,false) end
    end
    return list,phases
end
-- 40 is the older builder's tile size, not an assumed server limit. Try
-- the exact saved slab first. Only tile empty, horizontal upper floor areas.
local function deckTile(p,issue)
    if p.kind~="Floor" or not issue or (issue.kind~="partial" and issue.kind~="missing") or
        (tonumber(p.lv) or 0)<1 or not validSize(p.size) then return end
    local cf=unpackCf(p.cf)
    if not cf or cf.UpVector.Y<.99999 then return end
    local w,d=tonumber(p.size[1]),tonumber(p.size[3])
    if not issue.gaps and math.max(w,d)<=40 then return end
    local function span(n)
        if n<=40 then return n end
        return n<45 and 35 or 40
    end
    local estimate,tile=0,nil
    for _,gap in ipairs(issue.gaps or {{-w*.5,w*.5,-d*.5,d*.5}}) do
        local x,z=gap[2]-gap[1],gap[4]-gap[3]
        if x<2.25 or z<2.25 then continue end
        estimate+=math.ceil(x/40)*math.ceil(z/40)
        if not tile then
            local sx,sz=span(x),span(z)
            tile={kind="Floor",category=isCeiling(p) and "Ceilings" or "Floors",id=p.id,lv=p.lv,
                ceilingStorey=p.ceilingStorey,
                size={sx,p.size[2],sz},
                cf=packCf(cf*CFrame.new(gap[1]+sx*.5,0,gap[3]+sz*.5))}
        end
    end
    if estimate<=64 then return tile,estimate end
end
local function transfer(bp,own,origin,state,progress,path,profile,approved,tileBudget,onlyLevel)
    local baseline=state
    local moveOnly=baseline.podiumOnly or (baseline.heights and not next(baseline.heights.orders))
        or (profile and profile.furnitureOnly and not profile.mixed)
        or (not repair.guest and onlyLevel==nil and repair.outdoors(bp,state))
    local order,phases=orderedTargets(bp,onlyLevel)
    local roofIndex=onlyLevel=="roof" and approved.roofIndex
    if roofIndex then
        order={roofIndex}
        phases={{roofIndex,kind="Roof",level=levelOf(bp.parts[roofIndex])}}
    end
    local pausedRoofs={}
    local floorSends,heldLevels={ [0]=0,0,0,0,0 },{}
    local activeFloor
    local sent,moved,staged,total=0,0,0,baseline.total
    local tileCount=0
    local attempted={}
    local steps=profile and profile.steps or editorSteps()
    local stopped
    local function active()
        if not alive or cancel or stopped then return false end
        if GUI.Parent~=playerGui or GUI.Enabled==false then
            stopped="Plot Studio controls unavailable. Reopen the menu before continuing."
            return false
        end
        if baseline.heights then
            local editor,why=repair.ownerEditor(own)
            if not editor or editor~=baseline.heights.editor then
                stopped=why or "Build editor changed. Preview again."
                return false
            end
        elseif repair.guest then
            local ok,reason=repair.allowed(own)
            if not ok then stopped=reason or "Build target changed";return false end
        end
        if not sameDestination(own,origin) then
            stopped="Destination or ownership changed"
            return false
        end
        return true
    end
    local function checkpoint()
        if baseline.podiumOnly then return end
        local remaining={}
        for i=1,#bp.parts do
            if not baseline.scope.ignored[i] and not state.matched[i] then remaining[#remaining+1]=i end
        end
        progress.hasScan=true
        writeProgress(progress,path,remaining)
    end
    local function hold(i,guid,spot,prior)
        local p=bp.parts[i]
        progress.held[tostring(i)]={id=p.id,category=p.category,lv=p.lv,cf=p.cf,
            guid=guid,spot=spot and packCf(origin:ToObjectSpace(spot)) or nil,prior=prior}
        checkpoint()
    end
    local function complete(nextState)
        if not nextState then return false,"no snapshot" end
        if baseline.podiumOnly then
            -- This run cannot order anything. A disappearing vehicle must
            -- not block a podium move, but every podium must stay visible.
            for i in pairs(state.matched) do
                if repair.ownerSupplies(bp.parts[i]) and not nextState.matched[i] then
                    return false,"podium #"..i.." missing"
                end
            end
            for _,row in ipairs(state.physical) do
                if repair.ownerSupplies(row) and row.guid and not nextState.ids[row.guid] then
                    return false,"podium left the plot"
                end
            end
            return true
        end
        if nextState.buildCount<state.buildCount then
            return false,string.format("%d of %d objects visible",nextState.buildCount,state.buildCount)
        end
        for i in pairs(state.matched) do
            if not nextState.matched[i] then
                local issue=nextState.issues[i]
                return false,"#"..i.." "..tostring(issue and (issue.reason or issue.kind) or "unverified")
            end
        end
        local oldWalls,newWalls,changes
        for id in pairs(state.ids) do
            if nextState.ids[id] or state.vehicles[id] then continue end
            -- A cut may regenerate a wall. Only accept a new unique ID
            -- at the same verified wall slot, never an unrelated arrival.
            if not oldWalls then
                oldWalls,newWalls,changes={},{},{}
                for _,row in ipairs(state.physical) do
                    if row.kind=="Wall" then oldWalls[row.object]=row end
                end
                for _,row in ipairs(nextState.physical) do
                    if row.kind=="Wall" then newWalls[row.object]=row end
                end
                for i in pairs(state.matched) do
                    local old,new=oldWalls[state.links[i]],newWalls[nextState.links[i]]
                    if old and new and old.guid and new.guid and old.id==new.id and old.lv==new.lv and
                        state.ids[old.guid]==1 and not state.ids[new.guid] and nextState.ids[new.guid]==1 then
                        changes[old.guid]=new.guid
                    end
                end
            end
            if not changes[id] then return false,"missing GUID "..id end
        end
        return true,nil,changes
    end
    local function scan()
        local reason,recovering,priorChanges
        for attempt=1,17 do
            if not active() then return false end
            local nextState=snapshot(bp,own,origin,progress,baseline.plan,nil,baseline.scope)
            if not active() then return false end
            local ok,why,changes=complete(nextState)
            if changes then
                for id,value in pairs(changes) do
                    if not priorChanges or priorChanges[id]~=value then
                        ok,why=false,"verifying rebuilt wall"
                        break
                    end
                end
            end
            priorChanges=changes
            if ok and (not reason or recovering) then
                if reason then log("Plot recovered | "..nextState.count.."/"..total.." verified | resuming") end
                state=nextState
                if activeFloor~=nil then showFloors(bp,state,activeFloor) end
                for i in pairs(state.matched) do
                    local key=tostring(i)
                    if not state.extras[i] and progress.held[key] and
                        progress.held[key].guid==state.links[i]:GetAttribute("GUID") then
                        progress.held[key]=nil
                    end
                end
                return true
            end
            recovering=ok
            reason=why or reason
            if attempt==1 or attempt%5==0 then
                inform("Waiting for plot | "..reason.." | scan "..attempt.."/17")
            end
            if attempt<17 then task.wait(ok and .25 or math.min(.3*attempt,1.5)) end
        end
        stopped="Plot scan lost objects | "..reason.." | paused to prevent duplicates"
        return false
    end
    -- V4.4 lost all panel dimensions in PlaceItem. Send one sized
    -- ceiling at a time. Verify a real result before trusting this route
    -- for another panel or allowing a large panel to split into tiles.
    local ceilingVerified=false
    local function verifyCeiling(i,tile)
        local before=state
        local piece=tile or bp.parts[i]
        local target=expectedCf(piece,origin)
        local unexpected,arrival,arrivals=nil,nil,0
        for _,delay in ipairs({.25,.45,.8,1.5}) do
            task.wait(delay)
            if not scan() then return false end
            local pending=state.issues[i]
            local verified=state.matched[i]
            for _,row in ipairs(state.physical) do
                if before.objects[row.object] or (row.kind~="Floor" and row.id~="40") then continue end
                if not mismatch(piece,target,row) then
                    if tile and pending and pending.kind=="partial" and table.find(pending.tiles,row.object) then
                        verified=true
                    end
                else
                    arrivals+=1
                    arrival=row
                    unexpected=string.format("%s %s at %s (%.3f x %.3f x %.3f)",
                        row.category,tostring(row.id),tostring(origin:ToObjectSpace(row.cf).Position),
                        row.size.X,row.size.Y,row.size.Z)
                end
            end
            if verified then
                ceilingVerified=true
                log("Ceiling #"..i..(tile and " tile" or "").." verified on F"..(levelOf(piece)+1))
                return true
            end
            if unexpected or (pending and pending.kind~="missing" and pending.kind~="partial") then break end
        end
        -- Only use the approved tile budget if a sized request has already
        -- worked and this whole rectangle is still completely empty.
        if ceilingVerified and not unexpected and not tile and tileBudget[i]
            and state.issues[i] and state.issues[i].kind=="missing" then
            log("Large ceiling #"..i.." did not arrive. Rechecking before smaller tiles.")
            return true
        end
        if arrivals==1 and isCeiling(arrival) then
            local delta=target:PointToObjectSpace(arrival.cf.Position)
            if math.abs(delta.X)<=tonumber(piece.size[1])*.5+.2 and
                math.abs(delta.Z)<=tonumber(piece.size[3])*.5+.2 then
                if arrival.guid and state.ids[arrival.guid]==1 and not before.ids[arrival.guid] then
                    hold(i,arrival.guid)
                else
                    local prior=panelCount(before.physical,arrival.cf)
                    hold(i,nil,arrival.cf,prior)
                end
                log("Holding ceiling #"..i.." while the displaced panel remains on the plot.")
                if not scan() then return false end
            end
        end
        log("Ceiling #"..i.." unconfirmed. "..(unexpected and "Observed "..unexpected or
            "No matching panel appeared at the requested height and size."))
        stopped="Paused at ceiling #"..i..". Check the panel and COPY LOG."
        return false
    end
    local skipped,quietCatalog,verifiedShelf={},{},{}
    local waitingForProof
    local function looseCatalog(p)
        if p.kind=="Item" and not isDeck(p) and not openingCategory(p.category)
            and not p.wallIndex and not p.wallUnresolved and p.id then
            return tostring(p.category).."/"..tostring(p.id)
        end
    end
    local function place(i,spot,tile)
        local piece=bp.parts[i]
        if skipped[i] or repair.ownerSupplies(piece) or repair.isVehicle(piece) or not active() then return false end
        -- A height preview never authorizes a replacement for an existing item.
        if baseline.heights and not baseline.heights.orders[i] then return false end
        if attempted[i] and piece.category=="Outdoor" and
            (repair.guest or (not spot and repair.heightItem(piece))) then return false end
        local catalog=repair.guest and looseCatalog(piece)
        if quietCatalog[catalog] or (waitingForProof and not catalog) then return false end
        if baseline.guestOrders and not baseline.guestOrders[i] then
            log("Held #"..i.." outside the confirmed guest order list. Preview again.")
            return false
        end
        local key=tostring(i)
        local wall=state.issues[i] and state.issues[i].wall
        local panel=state.issues[i] and state.issues[i].panel
        if panel then
            if repair.guest or not wall or not wall.object:IsDescendantOf(own) then return false end
            local ok,box,size=pcall(function()
                local obj=wall.object
                if obj:IsA("BasePart") then return obj.CFrame,obj.Size end
                local children=obj:GetChildren()
                if #children==1 and children[1]:IsA("BasePart") then
                    return children[1].CFrame,children[1].Size
                end
                return obj:GetBoundingBox()
            end)
            if not ok or (box.Position-wall.boundsCf.Position).Magnitude>.01 or
                rotationError(box,wall.boundsCf)>.1 or (size-wall.size).Magnitude>.01 then return false end
            log("Trying opening #"..i.." on verified shape #"..panel)
        end
        if wall and (not wall.object:IsDescendantOf(own) or
            wall.object:GetAttribute("GUID")==nil or
            tostring(wall.object:GetAttribute("GUID"))~=wall.guid or
            (not panel and (wall.object:GetAttribute("WallCFrame")~=wall.cf or
            wall.object:GetAttribute("WallLength")~=wall.length))) then
            log("Held opening #"..i..". The destination wall changed.")
            return false
        end
        local goal=state.goals[i]
        if goal then
            local original=baseline.goals[i]
            if spot or not state.issues[i] or state.issues[i].kind~="missing" then return false end
            if not original or not baseline.issues[i] or baseline.issues[i].kind~="missing" or
                (original.pivot.Position-goal.pivot.Position).Magnitude>.01 or
                rotationError(original.pivot,goal.pivot)>.15 or (original.slots and not goal.slots) then
                log("Held podium #"..i..". Selling target changed. Preview again.")
                return false
            end
        end
        if goal and goal.adjusted then
            log("Aligned podium #"..i.." to saved selling points and housing | pivot "..repair.poseText(origin:ToObjectSpace(goal.pivot)))
        end
        local pose=spot or (goal and goal.pivot)
        local before=state
        local ok,sentOK,reason=pcall(placeOne,tile or piece,origin,tonumber(bp.storeyHeight) or 15,pose,wall,steps)
        if repair.guest and ok and not sentOK then
            -- placeOne rejected this piece locally, before any editor call.
            skipped[i]=true
            log("Held #"..i.." before sending | "..tostring(reason))
            return false
        end
        progress.attempts[key]=(tonumber(progress.attempts[key]) or 0)+1
        if not ok or not sentOK then
            log("Placement #"..i.." failed: "..tostring(ok and reason or sentOK))
            if repair.guest then stopped="Guest placement failed. See COPY LOG."
            elseif isCeiling(bp.parts[i]) then stopped="Ceiling request failed. See COPY LOG." end
            return false
        end
        sent=sent+1
        if repair.guest and piece.category=="Outdoor" then
            log(string.format("Outdoor %s #%d F%d | placement sent | attempt %d on %s",
                tostring(piece.id),i,levelOf(piece)+1,progress.attempts[key],own.Name))
        end
        if isDeck(bp.parts[i]) then
            local lv=levelOf(bp.parts[i])
            floorSends[lv]+=1
            local p=tile or bp.parts[i]
            if isCeiling(p) then
                log(string.format("F%d PlaceFloor Ceilings 40 #%d | storey %d, local Y %.4f, %.2f x %.2f%s",
                    lv+1,i,p.ceilingStorey,p.cf[2],p.size[1],p.size[3],tile and " tile" or ""))
            elseif floorSends[lv]<=3 then
                log(string.format("F%d %s #%d | storey %d, local Y %.3f, %.2f x %.2f%s",
                    lv+1,p.deck and "PlaceItem (deck)" or "PlaceFloor",i,lv,p.cf[2],tonumber(p.size[1]),tonumber(p.size[3]),tile and " tile" or ""))
            end
        end
        if not spot and not tile and not isDeck(bp.parts[i]) and
            (tonumber(progress.attempts[key]) or 0)>=3 then
            local p=bp.parts[i]
            if p.category=="Shapes" then
                log("Retry shape #"..i.." F"..(levelOf(p)+1).." | requested size "..tostring(shapeSize(p)))
            elseif p.category=="Shelves" or p.kind=="Roof" then
                log("Retry #"..i.." "..tostring(p.id).." F"..(levelOf(p)+1).." | checking arrival")
            end
        end
        attempted[i]=true
        if isCeiling(bp.parts[i]) then return verifyCeiling(i,tile) end
        -- Before a guest batch, verify the first order. Also check the
        -- first loose shelf of each type before ordering copies in bulk.
        local shelf=catalog and piece.category=="Shelves" and not verifiedShelf[catalog]
        if repair.guest and not tile and (sent==1 or waitingForProof or shelf) then
            inform((sent==1 and "Checking first guest placement #" or "Checking guest placement #")..i.." on "..own.Name.."...")
            for _,delay in ipairs({.35,.65,1,1.5}) do
                task.wait(delay)
                if not scan() then return false end
                if state.matched[i] then
                    waitingForProof=nil
                    if shelf then verifiedShelf[catalog]=true end
                    log("Guest placement #"..i.." verified on "..own.Name)
                    return true
                end
            end
            -- On a stable, partly verified plot, one silent catalog entry
            -- can be isolated. Require a different, individually verified
            -- order before batching. Never order another copy of this type.
            if baseline.guestOrders and before.count>0 and before.buildCount>0 and state.count>0
                and not waitingForProof and catalog and
                state.issues[i] and state.issues[i].kind=="missing" and state.buildCount==before.buildCount then
                quietCatalog[catalog]=true
                waitingForProof=i
                log("Guest placement #"..i.." unconfirmed. Holding "..catalog.." for this run. Checking other types.")
                return false
            end
            stopped="Guest placement #"..i.." unconfirmed. Check Build and the allowance."
            return false
        end
        return true
    end
    local function fromThisRun(row)
        return not baseline.objects[row.object] and not baseline.ids[row.guid]
    end
    local function repairDeck(phase)
        local failed=0
        for _,i in ipairs(phase) do
            if tileBudget[i] and attempted[i] and state.issues[i] and state.issues[i].kind=="missing" then
                inform("Waiting for large floor slabs before using smaller tiles...")
                for _=1,5 do
                    task.wait(.5)
                    if not active() then return end
                end
                if not scan() then return end
                break
            end
        end
        for _,i in ipairs(phase) do
            if not tileBudget[i] then continue end
            for attempt=1,tileBudget[i] do
                if not active() or not scan() then return end
                local issue=state.issues[i]
                if not issue or (issue.kind=="missing" and not attempted[i]) then break end
                local tile=deckTile(bp.parts[i],issue)
                if not tile then break end
                -- A delayed slab can cover this entire area. Never send the
                -- next tile until we see the expected rectangle or full cover.
                local before=state
                if not place(i,nil,tile) then return end
                tileCount+=1
                local confirmed=false
                local cf=expectedCf(tile,origin)
                for _,delay in ipairs({.28,.47,.75,1.1}) do
                    task.wait(delay)
                    if not scan() then return end
                    if state.matched[i] then confirmed=true;break end
                    local pending=state.issues[i]
                    if pending and pending.kind=="partial" then
                        for _,row in ipairs(state.physical) do
                            if row.kind=="Floor" and not before.objects[row.object] and
                                not mismatch(tile,cf,row) then confirmed=true;break end
                        end
                    end
                    if confirmed then break end
                end
                checkpoint()
                if not confirmed then
                    log("No verified tile for slab #"..i..". Paused this slab.")
                    if repair.guest then stopped="Guest tile #"..i.." unconfirmed. Check Build.";return end
                    failed+=1
                    if failed>=2 then log("Deck repair paused after two unconfirmed tiles.");return end
                    break
                end
                failed=0
                inform("UPPER FLOOR | slab #"..i.." | "..tileCount.." tile requests | "..state.count.."/"..total.." correct")
                if state.matched[i] then break end
            end
        end
    end
    local function unknownArrival(p,includePrior)
        -- The floor scan has already checked this exact footprint. A different
        -- slab elsewhere with the same catalog ID is not an arrival here.
        if p.kind=="Floor" then return false end
        -- A late or unexpectedly distant copy of the same model might be the
        -- original placement. Don't pay for another while that is unresolved.
        local used={}
        for _,obj in pairs(state.links) do used[obj]=true end
        if includePrior then
            for _,goal in pairs(state.goals) do
                if goal.row and baseline.objects[goal.row.object] then used[goal.row.object]=true end
            end
        end
        for _,row in ipairs(state.physical) do
            if not used[row.object] and (includePrior or fromThisRun(row)) and sameType(p,row) then return true,row end
        end
        return false
    end
    local requestedFloors={}
    local function reserveFloor(i,p)
        if p.kind~="Floor" then return true end
        if attempted[i] then return true end
        local cf=unpackCf(p.cf)
        local _,_,overlap=floorCoverage(p,cf,requestedFloors)
        if overlap then return false end
        requestedFloors[#requestedFloors+1]={cf=cf,id=p.id,category=p.category,size=Vector3.new(tonumber(p.size[1]),
            tonumber(p.size[2]),tonumber(p.size[3]))}
        return true
    end
    -- If several shelves or curved roofs have failed repeatedly, try the
    -- least-attempted spot first. Only release the others after a fresh
    -- scan proves that one worked. This never applies to deck pieces.
    local podiumGroups,podiumFor={},{}
    if onlyLevel==nil and not repair.guest then podiumGroups,podiumFor=repair.podiumGroups(bp,baseline,origin) end
    local probes,probeFor={},{}
    for i,p in ipairs(bp.parts) do
        local issue=baseline.issues[i]
        if podiumFor[i] or not issue or issue.kind~="missing" or (issue.attempts or 0)<3 then continue end
        if not ((p.kind=="Item" and p.category=="Shelves" and not p.deck) or
            repair.guidedStyle(p)) then continue end
        if roofIndex then continue end
        local key=p.kind.."/"..tostring(p.id).."/"..levelOf(p)
        local probe=probes[key]
        if not probe then
            probe={first=i,count=0}
            probes[key]=probe
        end
        if issue.attempts<baseline.issues[probe.first].attempts then probe.first=i end
        probe.count+=1
        probeFor[i]=probe
    end
    local guestMisses=0
    local function directPhase(pass,phase)
        local targets={}
        for _,i in ipairs(phase) do
            if skipped[i] or podiumFor[i] or (state.goals[i] and attempted[i]) then continue end
            if baseline.heights and not baseline.heights.orders[i] then continue end
            if (repair.guest and quietCatalog[looseCatalog(bp.parts[i])]) or
                (attempted[i] and bp.parts[i].category=="Outdoor" and
                (repair.guest or repair.heightItem(bp.parts[i]))) then continue end
            local issue=state.issues[i]
            if repair.holdGuestOutdoor(bp.parts[i],issue) then continue end
            local probe=probeFor[i]
            if probe then
                if i==probe.first then
                    if attempted[i] then continue end
                elseif not state.matched[probe.first] then
                    if pass==2 and not probe.reported then
                        log("No verified result for #"..probe.first..". Held "..(probe.count-1)..
                            " similar requests on F"..(phase.level+1)..".")
                        probe.reported=true
                    end
                    continue
                end
            end
            -- A movable item that got no response takes the staging path
            -- after settling. An off-target item is never placed a second time.
            local p=bp.parts[i]
            if pass==2 and attempted[i] and phase.kind=="Item" and issue and issue.kind=="missing"
                and (issue.attempts or 0)>=2 and (p.category=="Outdoor" or
                    (p.category=="Shapes" and tostring(p.id)=="260")) then
                -- Earlier runs plus this pass already tried the exact same
                -- spot. A later preview may retry after a change in the editor.
                continue
            end
            if issue and issue.kind=="missing" and
                (pass==1 or not attempted[i] or (not tileBudget[i] and
                    (phase.kind=="Floor" or state.count>baseline.count) and
                    not openingCategory(p.category) and not (profile and not profile.furnitureOnly and movable(p)))) then
                targets[#targets+1]=i
            end
        end
        if phase.kind=="Floor" then
            -- Start with a small missing ceiling. Leave all other requests
            -- in their original order, including the custom shape platforms.
            table.sort(targets,function(a,b)
                local pa,pb=bp.parts[a],bp.parts[b]
                if isCeiling(pa)~=isCeiling(pb) then return isCeiling(pa) end
                if isCeiling(pa) then
                    local aa,ab=pa.size[1]*pa.size[3],pb.size[1]*pb.size[3]
                    if aa~=ab then return aa<ab end
                end
                return a<b
            end)
        end
        local batch=phase.kind=="Floor" and 3 or
            (phase.kind=="Roof" or openingCategory(bp.parts[phase[1]].category)) and 1 or (pass==1 and 7 or 4)
        for first=1,#targets,batch do
            local before,priorSent=state,sent
            local index=targets[first]
            local style=repair.guidedStyle(bp.parts[index])
            if style and (pausedRoofs[style] or attempted[index]) then continue end
            local last=math.min(first+batch-1,#targets)
            for j=first,last do
                if not active() then return end
                local i=targets[j]
                local issue=state.issues[i]
                if issue and issue.kind=="missing" and
                    (pass==1 or not unknownArrival(bp.parts[i])) and reserveFloor(i,bp.parts[i]) then
                    place(i)
                    task.wait(phase.kind=="Floor" and .15 or (pass==1 and .075 or .13))
                end
            end
            if not active() then return end
            task.wait(pass==1 and .4 or .7)
            if not scan() then return end
            if repair.guest and sent>priorSent then
                local function madeProgress()
                    for j=first,last do
                        local i=targets[j]
                        if attempted[i] and state.matched[i] and not before.matched[i] then return true end
                    end
                    return false
                end
                guestMisses=madeProgress() and 0 or guestMisses+sent-priorSent
                if guestMisses>=7 then
                    for _,delay in ipairs({.6,1,1.5}) do
                        task.wait(delay)
                        if not scan() then return end
                        if madeProgress() then guestMisses=0;break end
                    end
                    if guestMisses>0 then
                        stopped="Guest placements stopped verifying. Check Build and the allowance."
                        return
                    end
                end
            end
            if before.issues[index] and before.issues[index].panel and attempted[index] and not state.matched[index] then
                for _,delay in ipairs({.5,1,1.5}) do
                    task.wait(delay)
                    if not scan() then return end
                    if state.matched[index] then break end
                end
                if not state.matched[index] then
                    stopped="Panel attachment #"..index.." unconfirmed. Check this opening in Build."
                    return
                end
            end
            if style and not state.matched[index] then
                for _,delay in ipairs({.5,1,1.5}) do
                    if not active() or state.matched[index] then break end
                    task.wait(delay)
                    if not scan() then return end
                end
                if not state.matched[index] then
                    pausedRoofs[style]=true
                    log(style.." roof #"..index.." did not verify. Paused further "..style.." requests.")
                end
            end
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
                if phase.kind=="Floor" then
                    inform("F"..(phase.level+1).." | "..floorSends[phase.level].." floor requests sent | checking placement")
                else
                    inform("PASS "..pass.." | "..state.count.."/"..total.." correct | "..sent.." placements sent")
                end
                checkpoint()
            end
        end
    end
    local function floorPhase(phase)
        local lv=phase.level
        activeFloor=lv
        local row=showFloors(bp,state,lv)[lv]
        if row.verified<#phase then
            inform("F"..(lv+1).." | "..row.verified.."/"..#phase.." deck pieces verified | building floor")
            directPhase(1,phase)
            if not active() then return end
            local pending=false
            for _,i in ipairs(phase) do
                if attempted[i] and not state.matched[i] then pending=true;break end
            end
            if pending then
                -- Check for delayed slabs on this storey before any retry,
                -- even if this was the only missing piece in the whole save.
                task.wait(1.5)
                if not scan() then return end
                directPhase(2,phase)
            end
            if not active() then return end
            repairDeck(phase)
            if not active() then return end
        end
        activeFloor=nil
        row=showFloors(bp,state)[lv]
        if lv>0 and row.verified==0 then
            heldLevels[lv]=phase
            log("F"..(lv+1).." | no saved deck confirmed. Holding this floor's other pieces.")
        end
        log("F"..(lv+1).." | "..floorSends[lv].." floor requests | "..row.verified.."/"..row.saved.." verified")
    end
    local function levelReady(lv)
        if not heldLevels[lv] then return true end
        for _,i in ipairs(heldLevels[lv]) do
            if state.matched[i] then heldLevels[lv]=nil;return true end
        end
        return false
    end
    -- Independent first attempts for distinct podium heights. A missing
    -- result pauses only its own group. An unclaimed arrival pauses both.
    local function retryPodiums(pass)
        for _,group in ipairs(podiumGroups) do
            if not active() then return end
            if not levelReady(group.level) then continue end
            if group.column and pass==2 then continue end
            if pass==2 and not state.matched[group[1].i] then
                log(string.format("Podium #%d unconfirmed at Y %.4f | %d others held at this height",
                    group[1].i,group[1].y,#group-1))
                continue
            end
            local first,last=pass==1 and 1 or 2,pass==1 and 1 or #group
            if group.column then last=#group end
            for j=first,last do
                local entry=group[j]
                local i=entry.i
                local p=bp.parts[i]
                if attempted[i] or state.matched[i] then continue end
                if not scan() then return end
                if state.matched[i] then continue end
                local issue=state.issues[i]
                if not issue or issue.kind~="missing" then
                    if group.column then log("Held upper podiums at unresolved layer #"..i) end
                    break
                end
                local extra,row=unknownArrival(p,true)
                if extra then
                    log("Podium requests paused. Unmatched item "..tostring(row.id).." at "..
                        tostring(origin:ToObjectSpace(row.cf).Position)..". Review before reordering.")
                    return
                end
                inform(string.format("Checking podium #%d | F%d | Y %.4f",i,group.level+1,entry.y))
                local goal=state.goals[i]
                log("Podium #"..i.." | pivot "..repair.poseText(origin:ToObjectSpace(goal.pivot))..
                    " | "..(goal.source or "model only").." | "..entry.attempts.." prior attempts")
                if not place(i) then return end
                checkpoint()
                for _,delay in ipairs({.35,.65,1,1.5}) do
                    if not active() then return end
                    task.wait(delay)
                    if not scan() then return end
                    if state.matched[i] then break end
                end
                checkpoint()
                local displaced,other=unknownArrival(p,true)
                if displaced then
                    log("Podium #"..i.." | unmatched item at "..tostring(origin:ToObjectSpace(other.cf).Position)..
                        ". Held remaining podiums for review.")
                    return
                end
                if not state.matched[i] then
                    log("Podium #"..i.." | no verified arrival after 3.5s. Check this spot in the editor.")
                    if pass==2 then log("Podium #"..i.." did not verify. Held "..(#group-j).." at this height.") end
                    break
                end
                log("Verified podium #"..i.." at saved pivot | "..state.count.."/"..total)
            end
        end
    end
    local function direct(pass)
        -- Shape-only saves sometimes have just one upper decorative piece
        -- classified as a platform. Test a real F1 shape before that platform.
        if repair.guest and pass==1 and onlyLevel==nil and phases[1] and phases[1].level>0 then
            for i,p in ipairs(bp.parts) do
                if p.kind=="Item" and p.category=="Shapes" and levelOf(p)==0 and not isDeck(p)
                    and state.issues[i] and state.issues[i].kind=="missing" and not p.wallIndex
                    and not p.wallUnresolved and not state.goals[i] then
                    place(i)
                    if not active() then return end
                    break
                end
            end
        end
        for _,phase in ipairs(phases) do
            if not active() then return end
            if phase.kind=="Floor" then
                if pass==1 then floorPhase(phase) end
            elseif levelReady(phase.level) then
                directPhase(pass,phase)
            end
        end
        retryPodiums(pass)
    end
    local moveRequests,moveFailure,gridLandings=0,nil,0
    local function moveGuestItems()
        local heldColumns={}
        -- Each successful scan consumes the bottom layer and its source.
        -- A new or changed source requires another explicit preview.
        for _,job in ipairs(baseline.guestJobs or {}) do
            if not active() or not repair.guest then return end
            if job.column and heldColumns[job.column] then continue end
            local stacks=baseline.stacks
            if stacks and job.post then
                local post=stacks.posts[job.column]
                if not post.delivered then
                    local function currentState() return state end
                    local ok,why=repair.sell.ensureGuide(bp,own,origin,progress,path,post,job,active,scan,currentState,stacks)
                    if not ok then moveFailure=why;log(why);return end
                end
                job.guide,job.anchor=post.delivered,post.anchor
            end
            if stacks and not active() then return end
            local current=stacks and repair.guestPodiums(bp,state,false,stacks) or repair.guestMoves(bp,state,baseline.podiumOnly)
            local i,row=job.i,job.row
            local label=(job.offset and row.category or "Podium").." #"..i
            local event=remote("MoveItem")
            -- Held columns and unchanged props may now lead the queue.
            -- Only the lowest job in each column can be considered.
            local candidate
            for _,other in ipairs(current) do
                if other.i==i or (job.column and other.column==job.column) then candidate=other;break end
            end
            if not event or event.Name~="MoveItem" then
                moveFailure="Move tool unavailable. Preview again."
                log(moveFailure)
                return
            end
            local step,miss=repair.guestGrid(origin:ToObjectSpace(job.pivot),steps)
            if not repair.sameMoveJob(job,candidate) or (job.step and step~=job.step)
                or (job.column and not repair.samePodiumHeight(row.cf,job.pivot) and
                    not (job.guide and repair.stillGuided(bp,state,job)))
                or not row.object:IsDescendantOf(own) or tostring(row.object:GetAttribute("GUID"))~=row.guid then
                if not baseline.podiumOnly then
                    if job.column then heldColumns[job.column]=true end
                    log(label.." changed. Skipping it and any dependent moves.")
                    continue
                end
                moveFailure=label.." changed or unavailable. Preview again."
                log(moveFailure)
                return
            end
            -- The normal ungrouped editor action. BuildState supplies the
            -- current guest context and the server decides whether to move.
            log(string.format("Guest request #%d | grid %g | nearest grid error %.4f",i,step,miss))
            local ok=pcall(repair.fireBuild,event,row.guid,job.pivot,nil,step,false,nil,levelOf(bp.parts[i]))
            local verified=false
            if ok then
                moveRequests+=1
                baseline.plan.guestCheck={i=i,guid=row.guid}
                inform("Checking "..label.." | "..moved.."/"..#baseline.guestJobs.." moved")
                for _,delay in ipairs({.35,.65,1,1.5}) do
                    task.wait(delay)
                    if not scan() then baseline.plan.guestCheck=nil;return end
                    if job.guide and not repair.stillGuided(bp,state,job) then
                        baseline.plan.guestCheck=nil
                        moveFailure=label.." guide changed. Check the stack before continuing."
                        log(moveFailure)
                        return
                    end
                    -- Replication can replace the model during a move.
                    -- Require a full target match with the same unique ID.
                    local linked=state.links[i]
                    if linked and state.ids[row.guid]==1 and
                        tostring(linked:GetAttribute("GUID"))==row.guid then
                        verified=true
                        moved+=1
                        checkpoint()
                        log("Verified "..label..(job.heightOnly and " within saved pose tolerance. X/Z kept." or
                            " at saved position and rotation."))
                        break
                    end
                end
                baseline.plan.guestCheck=nil
            end
            if not verified then
                if ok and job.heightOnly then
                    local result=state.issues[i]
                    local actual=result and result.row
                    if actual and result.kind=="off" and result.reason=="position" and
                        result.uniqueGuid and actual.guid==row.guid and actual.lv==row.lv and
                        actual.category==row.category and not actual.grouped and sameGeometry(bp.parts[i],actual) and
                        (actual.cf.Position-job.pivot.Position).Magnitude<=.01 and rotationError(actual.cf,job.pivot)<=.15 then
                        log(string.format("%s height verified | %.4f studs off horizontally | still unresolved",
                            label,result.distance))
                        continue
                    end
                end
                if ok and job.column and repair.guest and repair.onStackGrid(bp,state,i,row.guid,step)
                    and (state.issues[i].row.cf.Position-row.cf.Position).Magnitude>.01 then
                    gridLandings+=1
                    log(string.format("%s aligned with the layer below | %.4f studs off | still unresolved",
                        label,state.issues[i].distance))
                    continue
                end
                local reason=ok and repair.guestLanding(own,origin,state,job,step,baseline.podiumOnly) or "editor did not send move"
                if ok and job.column and repair.guest then
                    repair.guest.deferredPodium={bp=bp,column=job.column,guid=row.guid}
                    if baseline.podiumOnly then log("Next confirmed preview will prioritize other available columns.") end
                elseif job.offset and repair.guest and reason=="stayed at source" then
                    local failed=repair.guest.failedOffsets
                    if not failed or failed.bp~=bp then
                        failed={bp=bp}
                        repair.guest.failedOffsets=failed
                    end
                    failed[i]={job=job,count=candidate.rank+1}
                elseif job.offset and repair.guest and repair.guest.failedOffsets then
                    repair.guest.failedOffsets[i]=nil
                end
                if not baseline.podiumOnly and reason=="stayed at source" then
                    if job.column then heldColumns[job.column]=true end
                    log(label.." stayed at source. Skipping dependent moves. No replacement ordered.")
                    -- Drop the temporary tracking reservation, then recheck
                    -- the next approved item's current identity and pose.
                    if not scan() then return end
                    continue
                end
                moveFailure=label.." | "..reason..". Moves paused."
                log(moveFailure.." No replacement ordered.")
                return
            end
        end
    end
    local function fix(i,issue,job)
        local p,row=bp.parts[i],issue.row
        local guid=row.guid
        if not active() or not row.object:IsDescendantOf(own) then return false end
        if not job and not canMove(p,issue,profile) then return false end
        if not job and not issue.tracked and approved[i]~=guid and not (attempted[i] and fromThisRun(row)) then
            log("Held #" ..i.." because the destination item changed")
            return false
        end
        hold(i,guid)
        if not active() then return false end
        local target=job and job.pivot or pivotTarget(p,origin,row,state.goals[i])
        local fromY=origin:ToObjectSpace(row.cf).Y
        local toY=origin:ToObjectSpace(target).Y
        local ok,err
        if job then
            ok,err=pcall(repair.sendHeight,baseline.heights,job)
        else
            local step=profile.grid and bestGrid(origin:ToObjectSpace(target),profile.step,steps)
            ok,err=pcall(sendMove,profile,guid,target,tonumber(p.lv) or 0,step)
        end
        if ok then
            moveRequests+=1
            inform(string.format("Move #%d sent | F%d | Y %.3f to %.3f | Checking",i,levelOf(p)+1,fromY,toY))
            for _,delay in ipairs({.25,.4,.7,1.2}) do
                task.wait(delay)
                if not scan() then break end
                local linked=state.links[i]
                if linked and (job and state.ids[guid]==1 and tostring(linked:GetAttribute("GUID"))==guid
                    or not job and linked:GetAttribute("GUID")==guid) then
                    moved=moved+1
                    checkpoint()
                    log("Verified move #"..i.." on "..own.Name)
                    return true
                end
            end
        end
        if not job and sameDestination(own,origin) then cancelMove(profile,guid) end
        moveFailure=ok and ("#"..i.." unconfirmed") or ("#"..i.." send failed")
        local latest=state.issues[i]
        if ok and latest and latest.row and latest.row.guid==guid and latest.uniqueGuid then
            local y=origin:ToObjectSpace(latest.row.cf).Y
            if math.abs(toY-y)>POSITION_EPS then
                moveFailure=string.format("#%d Y %s %.3f | Target %.3f",i,
                    math.abs(y-fromY)<.001 and "stayed at" or "ended at",y,toY)
            end
        end
        log("Move #"..i.." not confirmed. No replacement ordered. "..moveFailure.." "..tostring(err or ""))
        return false
    end
    local function stage(i)
        local p=bp.parts[i]
        if unknownArrival(p) then log("Held #"..i.." due to an unidentified arrival");return true end
        if profile.grid and not p.legacyBounds then
            local _,miss=bestGrid(unpackCf(p.cf),profile.step,steps)
            if miss>POSITION_EPS then
                log("No temporary purchase for #"..i..". Choose a finer grid for the move sample.")
                return true
            end
        end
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
                if issue and issue.tracked and canMove(p,issue,profile) then return fix(i,issue) end
                break
            end
        end
        log("Could not identify one new item at the temporary spot for #"..i)
        -- With no arrival and no move started it is safe to adjust already
        -- identified items. Keep this hold and stop placing temporary copies.
        return false,state.empty[i] and not unknownArrival(p)
    end
    log("Starting "..tostring(bp.name).." on "..own.Name..". "..state.count.."/"..total.." already correct.")
    if baseline.plan.deferred then
        -- Always rebuild real dependencies before any placement. The scan
        -- below also refreshes ownership, locks, holds and late arrivals.
        local last,stage,displayWarning=os.clock(),nil,false
        local function tick(label,i)
            if i%1024==0 or os.clock()-last>=.012 then
                if label~=stage then
                    stage=label
                    log("Transfer | "..own.Name.." | "..label)
                end
                if not displayWarning and not repair.runNow(repair.renderStatus,
                    own.Name.." | "..label.." "..i.."/"..#bp.parts,COLORS.ink) then
                    displayWarning=true
                    log("Transfer progress label unavailable. Continuing plot checks.")
                end
                task.wait()
                last=os.clock()
                return active()
            end
            return true
        end
        local valid=baseline.plan.valid
        baseline.plan=supportPlan(bp,nil,tick)
        if baseline.plan then baseline.plan.valid=valid end
        if not baseline.plan then
            inform(stopped or "STOPPED | No placements sent.",true)
            return
        end
        log("Transfer | "..own.Name.." | Supports indexed. Rechecking destination.")
    end
    if not baseline.podiumOnly and onlyLevel==nil and next(baseline.empty) then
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
    if scan() then
        if baseline.buildCount==0 and state.buildCount>0 and state.count==0 then
            stopped="Plot changed during setup. Preview again before building."
        else
            if baseline.guestJobs then moveGuestItems() end
            if not moveOnly and active() then direct(1) end
        end
    end
    if not moveOnly and onlyLevel==nil and active() and state.count<total then
        -- Even a single blocked piece gets a recovery attempt. Give replication
        -- time to catch up before deciding that anything is missing.
        task.wait(1.5)
        if scan() then direct(2) end
    end
    if baseline.heights then
        for _,job in ipairs(baseline.heights) do
            if not scan() then break end
            local i=job.i
            if state.matched[i] then continue end
            if not levelReady(job.lv) then
                log("Outdoor #"..i.." held until F"..(job.lv+1).." has a verified deck.")
                continue
            end
            local live=repair.heightJob(bp,state,i)
            if not repair.sameHeightJob(job,live) then
                moveFailure="Outdoor #"..i.." changed. Check the item and preview again."
                log(moveFailure)
                break
            end
            if not fix(i,state.issues[i],live) then
                if moveFailure and not stopped and not cancel then
                    local failed=baseline.heights.failed
                    failed[i]=(failed[i] or 0)+1
                    if #baseline.heights>1 then log("Next outdoor preview will prioritize other corrections.") end
                end
                break
            end
            baseline.heights.failed[i]=nil
        end
    end
    if profile and not moveFailure and active() and state.count<total and scan() then
        -- Recover tracked placements first. Leave small quarter-grid misses
        -- until after staging so a refused nudge cannot strand a missing item.
        local function moveExisting(snaps)
            for _,i in ipairs(order) do
                if not active() then return false end
                local issue=state.issues[i]
                if (moveOnly or profile.furnitureOnly) and
                    (not issue or not issue.row or not approved[i] or approved[i]~=issue.row.guid) then continue end
                if issue and (issue.gridSnap==true)==snaps and levelReady(levelOf(bp.parts[i])) and
                    canMove(bp.parts[i],issue,profile) and not fix(i,issue) then return false end
            end
            return true
        end
        if profile.furnitureOnly then
            if moveExisting(true) and active() then moveExisting(false) end
        elseif moveExisting(false) and active() then
            local allowOffsets=true
            for _,i in ipairs(order) do
                if not active() then break end
                local issue=state.issues[i]
                if issue and issue.kind=="missing" and attempted[i] and movable(bp.parts[i]) and not state.goals[i] then
                    task.wait(.05)
                    if not scan() then break end
                    issue=state.issues[i]
                    if issue and issue.kind=="missing" then
                        local ok,empty=stage(i)
                        if not ok then
                            log("Further staging paused to avoid stranded items.")
                            allowOffsets=empty==true
                            break
                        end
                    end
                end
            end
            if allowOffsets and active() then moveExisting(true) end
        end
    end
    if active() then task.wait(.45);scan() end
    if waitingForProof and not stopped and not cancel and not state.matched[waitingForProof] then
        log("Guest placement #"..waitingForProof.." unconfirmed. No other independent order verified.")
    end
    checkpoint()
    local review=issueSummary(bp,state.issues,origin,state.separated,state.scope)
    if not alive then return end
    local floors=showFloors(bp,state)
    for lv=0,4 do
        local row=floors[lv]
        log("F"..(lv+1).." | "..row.saved.." saved deck pieces | "..floorSends[lv].." requests | "..row.verified.." verified")
    end
    log(moveRequests.." move requests sent | "..moved.." verified")
    log(sent.." placements sent including "..tileCount.." deck tiles, "..staged.." staged, "..moved.." moves verified.")
    if stopped then
        detail.Text="Use CHECK SPOTS before continuing. See COPY LOG for the last request."
        inform(stopped,true)
        return
    end
    if baseline.stacks then
        local stacks=baseline.stacks
        local verified=0
        for _,indices in ipairs(stacks.chosen) do
            for _,i in ipairs(indices) do if state.matched[i] then verified+=1 end end
        end
        detail.Text=moveFailure or ("Verified "..moved.." moves and "..stacks.bought.." new guides. No podium purchases.")
        inform(string.format("%s%d stacks × 15 | %d/%d squares matched",cancel and "STOPPED | " or "",
            stacks.count,verified,stacks.count*15),cancel or verified<stacks.count*15)
        if stacks.custom then showFloors(chooseBase()) end
        return
    end
    if baseline.podiumOnly then
        local remaining=repair.podiumReport(bp,state) or 0
        detail.Text=moveFailure or (gridLandings>0 and (gridLandings.." on grid but off target. See CHECK SPOTS.") or
            "No purchases. Use PASTE / REPAIR for the rest of the build.")
        inform((cancel and "STOPPED | " or "").."Podiums | "..moved.."/"..#baseline.guestJobs..
            " verified | "..remaining.." unresolved",cancel or moved<#baseline.guestJobs)
        return
    end
    if roofIndex then
        local verified=state.matched[roofIndex]
        detail.Text="Only this roof was checked for placement. See COPY LOG for dimensions."
        inform((cancel and "STOPPED | " or "").."Roof #"..roofIndex..
            (verified and " verified" or " unconfirmed").." | "..sent.." requests",not verified)
        return
    end
    if onlyLevel~=nil then
        local row=floors[onlyLevel]
        detail.Text=row.reason or (row.verified<row.saved and "Floor still incomplete. COPY LOG shows the requests and missing areas." or
            "Tap another floor to check it, or PASTE / REPAIR for the full build.")
        if review.separate>0 and row.verified==row.saved then
            detail.Text="Deck verified. CHECK SPOTS marks separate objects in amber for review."
        end
        inform((cancel and "STOPPED | " or "").."F"..(onlyLevel+1).." | "..row.verified.."/"..row.saved..
            " deck pieces verified | "..floorSends[onlyLevel].." requests",cancel or row.verified<row.saved)
        return
    end
    if next(state.extras) then inform("An extra item remains. Review temporary spots.",true);return end
    local title=cancel and "STOPPED" or (state.count==total and "VERIFIED" or "INCOMPLETE")
    detail.Text=review.blocked>0 and (review.blocked.." blocked. See COPY LOG for reasons.") or
        "Use SYNC FINISHES to check paint and materials on matched pieces."
    local remainingPodiums=repair.podiumReport(bp,state)
    if remainingPodiums and remainingPodiums>0 then
        detail.Text=remainingPodiums.." podiums unresolved. CHECK SPOTS shows targets. See COPY LOG."
    end
    for i,issue in pairs(state.issues) do
        if issue.kind=="off" and repair.guidedStyle(bp.parts[i]) then
            detail.Text="CHECK SPOTS shows missing pieces and roof conflicts."
            break
        end
    end
    if review.separate>0 then
        detail.Text=review.separate.." separate ceiling objects remain. CHECK SPOTS marks them in amber."
    end
    if review.snapped>0 then detail.Text=moveNote(profile,bp,state) end
    if review.floorNote then
        detail.Text=review.floorNote
        if title=="VERIFIED" then
            inform("Saved pieces match. Check the missing floor data.",true)
            return
        end
    end
    if not repair.guest and not baseline.heights and (not profile or profile.furnitureOnly) and not cancel then
        local outdoor=0
        for i,issue in pairs(state.issues) do
            if issue.kind=="off" and bp.parts[i].category=="Outdoor" then outdoor+=1 end
        end
        if outdoor>0 then
            detail.Text=outdoor.." outdoor offsets. Open Build and preview with PASTE / REPAIR."
            log(detail.Text.." Only unique, loose items at the same floor and footprint can use the height trial.")
        end
    end
    if review.guestSummary then detail.Text=review.guestSummary end
    if moveFailure then detail.Text=moveFailure end
    if moveOnly and not cancel and state.count<total then
        detail.Text=moveFailure or "Review unresolved items with CHECK SPOTS."
        inform(string.format("Move requests %d | %d verified | %d left",moveRequests,moved,total-state.count),true)
        return
    end
    inform(title.." | "..state.count.."/"..total.." correct | "..moved.." moved | "..
        (total-state.count).." unresolved",cancel or state.count<total)
end
-- Keep the preview clock independent of the owner-list refresh. A late
-- callback belongs to its original request and cannot reset a newer one.
local function previewStatus(request,stage,message)
    if not request or checking~=request then return end
    if request.message~=message then
        request.idle=0
        request.message=message
        request.stage=stage
        log("Preview "..stage.."/5 | "..message)
        local rendered=repair.runNow(function()
            status.Text=message
            status.TextColor3=COLORS.ink
            detail.Text=string.format("Step %d/5   |   %ds elapsed   |   STOP cancels",stage,request.seconds)
        end)
        if not rendered and not request.displayWarning then
            request.displayWarning=true
            log("Preview progress display unavailable. Continuing checks.")
        end
    end
end
local function previewClock(request)
    if not alive or checking~=request then return end
    request.idle+=1
    request.seconds+=1
    if request.idle>=20 then
        log("Preview stalled at "..tostring(request.message))
        disarm()
        inform("Check timed out. No order sent. Tap to retry.",true)
        detail.Text="Stopped at "..tostring(request.message)
        return
    end
    detail.Text=string.format("Step %d/5   |   %ds elapsed   |   STOP cancels",request.stage,request.seconds)
    task.delay(1,previewClock,request)
end
-- Optional guest purchase. One yellow guide per confirmation, independent
-- of the blueprint, Paste / Repair and the purchase-free Move Podiums tool.
do
    local function guidePlan(bp,state,c,progress,jobs)
        local first
        for _,goal in ipairs(c) do
            if not state.matched[goal.i] then first=goal;break end
        end
        if not first or #c<2 then return end
        if not c.anchor and not c.expected then return nil,c.reason end
        if c.present then return nil,c.reason or "guide already present. Use MOVE PODIUMS" end
        if progress.guideOrders and progress.guideOrders[c.key] then
            return nil,"prior guide order. Check the column before placing one manually"
        end
        if jobs and (not jobs.guideSpares or not jobs.guideSpares[first.i]) then
            return nil,"check the next target and loose spares first"
        end
        local h=tonumber(bp.storeyHeight) or 15
        local y=c.bottom-state.origin.Y
        local height=math.ceil((c.top-c.bottom-.001)*20)/20
        if height<=1 or y<c.lv*h-.15 or y+height>(c.lv+1)*h+.15 then
            return nil,"guide outside the current storey"
        end
        local center=state.origin:ToObjectSpace(c.center)
        if center.UpVector.Y<.99999 then return nil,"tilted selling surface" end
        local ignore={}
        for _,goal in ipairs(c) do
            local slot=goal.slots and #goal.slots==1 and goal.slots[1]
            if not slot or not slot.width or not slot.depth or math.min(slot.width,slot.depth)<2 or
                goal.error or goal.incompatible or bp.parts[goal.i].legacyBounds then
                return nil,"need measured selling centers and dimensions"
            end
            local delta=slot.cf.Position-c.center.Position
            if delta.X^2+delta.Z^2>.1^2 then return nil,"selling centers do not line up" end
            if state.matched[goal.i] then ignore[state.links[goal.i]]=true end
        end
        -- A side face, rather than the middle of the block, runs through
        -- the measured selling center. Leave saved podium poses untouched.
        local pose=CFrame.new(center.X,y+height*.5,center.Z)*center.Rotation*CFrame.new(.5,0,0)
        if gridError(pose,.25)>.001 then return nil,"guide face is off the quarter grid" end
        local world=state.origin*pose
        local function intersects(box,size)
            local rel=world:ToObjectSpace(box)
            local half=halfExtent(rel,size)
            return math.abs(rel.Y)<height*.5+half.Y-.015 and
                math.abs(rel.X)<.5+half.X-.01 and math.abs(rel.Z)<.5+half.Z-.01
        end
        for _,row in ipairs(state.physical) do
            if not ignore[row.object] and intersects(row.boundsCf,row.size) then
                return nil,"guide blocked by "..tostring(row.category).." "..tostring(row.id)..
                    " at "..tostring(state.origin:ToObjectSpace(row.boundsCf).Position)
            end
        end
        -- Do not order an extra cube where the save already calls for one.
        for i,p in ipairs(bp.parts) do
            if p.category~="Shapes" or state.matched[i] or not validSize(p.size) then continue end
            local cf=unpackCf(p.cf)
            if cf and intersects(state.origin*cf*(p.legacyBounds and CFrame.identity or unpackCf(p.boundsOffset) or CFrame.identity),
                Vector3.new(tonumber(p.size[1]),tonumber(p.size[2]),tonumber(p.size[3]))) then
                return nil,"saved shape #"..i.." crosses the guide. Check PASTE / REPAIR first"
            end
        end
        return {key=c.key,anchor=c.anchor,first=first.i,pose=pose,height=height,
            part={kind="Item",id="258",category="Shapes",lv=c.lv,cf=packCf(pose),size={1,height,1}}}
    end
    local function guideArrived(bp,state,job,oldIds)
        local c=repair.guideColumns(bp,state)[job.key]
        local row=c and c.guide
        if not row or oldIds[row.guid] or not c.anchor or c.anchor.object~=job.anchor.object then return false end
        local box,size=platformBounds(row.boundsCf,row.size)
        local goal=state.origin*job.pose
        return (goal.Position-box.Position).Magnitude<=.015 and
            (size-Vector3.new(1,job.height,1)).Magnitude<=.015 and rotationError(goal,box)<=.15
    end
    repair.sell.guidePlan,repair.sell.guideArrived=guidePlan,guideArrived
    function repair.previewGuide(bp,own,origin,state,progress,path,request)
        local guest=repair.guest
        if not guest then disarm();inform("Choose a guest plot with BUILD FOR first.");return end
        local jobs=repair.guestPodiums(bp,state,true)
        local job,note
        for _,column in pairs(repair.guideColumns(bp,state)) do
            local plan,reason=guidePlan(bp,state,column,progress,jobs)
            if plan and (not job or plan.first<job.first) then job=plan end
            if reason then
                log("Guide at #"..column[1].i.." | "..reason)
                note=note or reason
            end
        end
        if request and checking~=request then return end
        local previous=armed and armed.onlyLevel=="guide" and armed
        if not job then
            disarm()
            detail.Text=note or "Verify a bottom square and place loose spares first."
            inform("No new guide available. See COPY LOG.")
            log(detail.Text)
            return
        end
        local prior=previous and previous.guideJob
        local confirm=prior and previous.bp==bp and previous.plot==own and previous.guest==guest
            and sameDestination(own,previous.origin) and os.clock()<marksExpire and #targetMarks==1
            and prior.key==job.key and prior.first==job.first and prior.anchor.object==job.anchor.object
            and prior.anchor.guid==job.anchor.guid and math.abs(prior.height-job.height)<.001
            and (prior.pose.Position-job.pose.Position).Magnitude<.001 and rotationError(prior.pose,job.pose)<.1
        if confirm then
            for i in pairs(previous.matched) do if not state.matched[i] then confirm=false;break end end
            for id in pairs(previous.ids) do if not state.ids[id] and not previous.vehicles[id] then confirm=false;break end end
        end
        disarm()
        if not confirm then
            local base=own:FindFirstChild("Base")
            local floor=base and base:FindFirstChild("Floor")
            if not floor or not floor:IsA("BasePart") then inform("Plot floor unavailable. No guide ordered.",true);return end
            local marker=make("BoxHandleAdornment",{Name="PlotStudioGuide",Adornee=floor,
                CFrame=floor.CFrame:ToObjectSpace(origin*job.pose),Size=Vector3.new(1,job.height,1),
                Color3=Color3.fromRGB(255,196,45),Transparency=.42,AlwaysOnTop=true,ZIndex=2},workspace)
            table.insert(targetMarks,marker)
            marksExpire=os.clock()+30
            armed={onlyLevel="guide",guideJob=job,bp=bp,plot=own,guest=guest,origin=origin,
                matched=state.matched,ids=state.ids,vehicles=state.vehicles}
            repair.guideButton.Text="BUY 1 GUIDE?"
            detail.Text="May cost owner's allowance. One yellow cube stays on plot. STOP cancels."
            log(detail.Text)
            log(string.format("Guide preview | #%d | 1 x %.2f x 1 Basic Cube | %s",job.first,job.height,repair.poseText(job.pose)))
            inform((previous and "Preview changed. " or "").."@"..guest.owner.Name.." | "..own.Name.." | Buy 1 guide for #"..job.first.."?")
            return
        end
        busy=true
        cancel=false
        local ok,why=pcall(function()
            if not alive or repair.guest~=guest or chooseBase()~=bp or not GUI.Enabled or
                GUI.Parent~=playerGui or not sameDestination(own,origin) or not repair.allowed(own) then
                inform("Build changed. No guide ordered.",true)
                return
            end
            -- Record the request even if the editor does not answer. Neither
            -- a later tap nor a delayed arrival should buy another copy.
            progress.guideOrders=progress.guideOrders or {}
            progress.guideOrders[job.key]=true
            local success,sent,problem=pcall(placeOne,job.part,origin,bp.storeyHeight or 15)
            if success and not sent then progress.guideOrders[job.key]=nil end
            writeProgress(progress,path,progress.lastMissing)
            if not success or not sent then
                inform("Guide unconfirmed. Check Build and COPY LOG.",true)
                log(tostring(success and problem or sent))
                return
            end
            inform("Checking guide for #"..job.first.."...")
            for _,delay in ipairs({.35,.65,1,1.5}) do
                task.wait(delay)
                if cancel or not alive or guest~=repair.guest or not sameDestination(own,origin) then break end
                local fresh=snapshot(bp,own,origin,progress,nil,nil,state.scope)
                if fresh and guideArrived(bp,fresh,job,state.ids) then
                    detail.Text="Use MOVE PODIUMS to review the stack. The guide stays in place."
                    inform("Guide verified for #"..job.first..". No podiums moved.")
                    return
                end
            end
            detail.Text="Check the position in COPY LOG before placing a guide manually."
            inform("Guide unconfirmed. No repeat order or podium moves.",true)
        end)
        busy=false
        if not ok then inform("Guide check failed. Inspect before retrying.",true);log(tostring(why)) end
    end
end
local function paste(onlyLevel,request)
    if busy then inform("Already transferring. Use STOP if needed.",true);return end
    local podiumButton=request and request.podiumOnly==true or false
    local podiumOnly=podiumButton
    if podiumOnly and not repair.guest then disarm();inform("Select BUILD FOR first.",true);return end
    local bp=chooseBase()
    if onlyLevel=="sell" then
        local problem
        bp,problem=repair.sell.guestBase(bp,request)
        if checking~=request then return end
        if not bp then disarm();inform(problem,true);return end
    end
    if not bp then disarm();inform("Select a saved base on the right or use COPY PLOT.",true);return end
    local scope=repair.buildScope(bp)
    if scope.total==0 and #bp.parts>0 then
        disarm()
        inform("Only vehicles saved. Nothing to build.")
        detail.Text="Use CHECK SPOTS to review vehicle positions."
        return
    end
    if scope.total<#bp.parts then
        log(string.format("Main build | %d targets | %d vehicles excluded",scope.total,#bp.parts-scope.total))
    end
    local own,why=repair.destination()
    if not own and why then disarm();inform(why,true);return end
    local origin=plotFrame(own)
    if not origin then disarm();inform("Your owned plot is unavailable",true);return end
    previewStatus(request,1,own.Name.." | Reading saved progress")
    local progress,path=readProgress(bp,own)
    if repair.guest and not podiumOnly and onlyLevel==nil then
        log("Guest placement history | @"..repair.guest.owner.Name.." | "..own.Name..
            " only | "..(next(progress.attempts) and "prior attempts loaded" or "no prior attempts here"))
    end
    if request and checking~=request then return end
    previewStatus(request,2,own.Name.." | Scanning destination")
    local last=os.clock()
    local function previewTick(label,i)
        if not alive or checking~=request then return false end
        if os.clock()-last>=.012 or i%1024==0 or label=="Destination scanned" then
            local stage,info=3,label.." "..i.."/"..#bp.parts
            if label=="Scanning plot" or label=="Reading models" then
                stage,info=2,label.." | "..i.." nodes"
            elseif label=="Destination scanned" then
                info=i.." on plot | "..scope.total.." build targets | Comparing"
            elseif label=="Floor access" then
                stage,info=4,"Checking floor access"
            end
            previewStatus(request,stage,own.Name.." | "..info)
            task.wait()
            last=os.clock()
        end
        return alive and checking==request
    end
    local state=snapshot(bp,own,origin,progress,nil,request and previewTick or true,scope)
    if not state or (request and checking~=request) then return end
    if not sameDestination(own,origin) then
        disarm()
        inform("Destination changed. Check your plot again.",true)
        return
    end
    local floorRows=onlyLevel~="sell" and showFloors(bp,state)
    if repair.guest then
        previewStatus(request,5,own.Name.." | Checking guest editor")
        local ok,reason=repair.allowed(own)
        if request and checking~=request then return end
        if not ok then disarm();inform(reason or "Build target changed",true);return end
    end
    if onlyLevel=="sell" then return repair.sell.preview(bp,own,origin,state,progress,path,request) end
    if onlyLevel=="guide" then return repair.previewGuide(bp,own,origin,state,progress,path,request) end
    if onlyLevel=="roof" then
        local i
        for index,p in ipairs(bp.parts) do
            local issue=state.issues[index]
            if repair.guidedStyle(p) and issue and issue.kind=="missing" then
                i=index
                break
            end
        end
        if next(state.extras) or state.count==0 and state.buildCount>0 then
            disarm()
            inform("Check the destination before testing a roof.",true)
            return
        end
        local guide=repair.guide
        if guide then
            local changed=guide.bp~=bp or guide.plot~=own or not sameDestination(own,guide.origin)
            for j in pairs(guide.matched) do if not state.matched[j] then changed=true;break end end
            if changed or (i and (i~=guide.index or state.ids[guide.guid])) then
                disarm()
                inform("Plot changed outside roof #"..guide.index..". Use CHECK SPOTS.",true)
                return
            end
        end
        if not i then
            disarm()
            if not repair.guideRoof(bp,own,origin,state) then
                inform("No missing barrel, gable or gambrel roof. Use CHECK SPOTS to review.",true)
            end
            return
        end
        local plan=roofPlan(bp.parts[i])
        if not plan then disarm();inform("Saved roof dimensions unavailable.",true);return end
        local confirmed=armed and armed.onlyLevel=="roof" and armed.bp==bp and armed.plot==own
            and armed.roofIndex==i and sameDestination(own,armed.origin)
        if confirmed then
            for j in pairs(armed.matched) do if not state.matched[j] then confirmed=false;break end end
        end
        disarm()
        if not confirmed then
            armed={onlyLevel="roof",roofIndex=i,bp=bp,plot=own,origin=origin,matched=state.matched}
            repair.guide=guide
            detail.Text=roofDescription(plan)
            log("Roof #"..i.." | "..detail.Text)
            inform(own.Name.." | Test one F"..(levelOf(bp.parts[i])+1).." roof #"..i..". May cost currency.")
            return
        end
        busy=true;cancel=false
        inform("Testing roof #"..i.." on "..own.Name)
        task.spawn(function()
            local ok,problem=pcall(transfer,bp,own,origin,state,progress,path,nil,{roofIndex=i},{},"roof")
            busy=false
            if not ok then inform("Roof test error: "..tostring(problem),true) end
        end)
        return
    end
    if onlyLevel~=nil then
        local row=floorRows[onlyLevel]
        local prefix="F"..(onlyLevel+1).." | "
        if row.saved==0 or row.available==0 then
            disarm()
            showFloors(bp,state)
            if row.saved==0 then
                if row.parts>0 then
                    detail.Text="No floor slabs in this save. Use PASTE / REPAIR for individual pieces."
                    inform(prefix..row.matchedParts.."/"..row.parts.." parts verified. No floor slabs saved.",row.matchedParts<row.parts)
                else
                    detail.Text="This level is empty in the selected save."
                    inform(prefix.."No floor slabs in this save. Nothing ordered.")
                end
            elseif row.verified==row.saved then
                inform(prefix..row.saved.." deck pieces already verified. Nothing ordered.")
            else
                detail.Text="See COPY LOG for floor dimensions and blockers."
                issueSummary(bp,state.issues,origin,state.separated,scope)
                inform(prefix..(row.reason or "Check blocked slabs")..". Nothing ordered.",true)
            end
            return
        end
    end
    if next(state.extras) then
        disarm()
        inform("Extra item at a temporary spot. Review it before repairing.",true)
        return
    end
    if state.count==scope.total then
        disarm()
        local note,info=floorReport(bp,state.issues,false,scope)
        if note then inform(note,true);return end
        if next(state.separated) then
            inform("Saved spots match. CHECK SPOTS shows separate ceiling objects in amber.")
            return
        end
        if scope.total<#bp.parts then
            detail.Text="Vehicles excluded. CHECK SPOTS shows the full save."
            inform(state.count.."/"..scope.total.." build spots verified. No changes needed.")
        else
            inform(info or "All "..state.count.." spots match. No changes needed.")
        end
        return
    end
    local profile,reason
    local guestJobs,guestRemaining={},0
    if onlyLevel==nil then
        if repair.guest then
            guestJobs,guestRemaining=repair.guestMoves(bp,state,podiumOnly)
            local orderable,dependent,heldOutdoor,heldType=0,0,0,"elevator"
            state.guestOrders={}
            local earlier={}
            for _,i in ipairs(progress.lastMissing) do if type(i)=="number" then earlier[i]=true end end
            guestJobs.recheck={}
            for i,issue in pairs(state.issues) do
                if repair.holdGuestOutdoor(bp.parts[i],issue) then
                    heldOutdoor+=1
                    local id=tostring(bp.parts[i].id)
                    if id~="280" then heldType="outdoor" end
                    if not podiumOnly then
                        local label=id=="280" and "Elevator" or ("Outdoor "..id)
                        log(label.." #"..i.." held after "..issue.attempts.." attempts. Check the spot with the owner.")
                    end
                elseif not podiumOnly and (issue.kind=="missing" or issue.kind=="partial" or issue.support)
                    and not repair.ownerSupplies(bp.parts[i]) and not repair.isVehicle(bp.parts[i]) then
                    state.guestOrders[i]=true
                    if issue.support then dependent+=1 else orderable+=1 end
                    if progress.hasScan and not earlier[i] then table.insert(guestJobs.recheck,i) end
                end
            end
            -- Offer the separate, purchase-free spare review from Paste
            -- only if there are no other moves or orders to work through.
            if guestJobs.reviewPodiums and #guestJobs==0 and orderable==0 then
                podiumOnly=true
                state.guestOrders={}
                guestJobs,guestRemaining=repair.guestMoves(bp,state,true)
            end
            state.guestJobs=guestJobs
            state.podiumOnly=podiumOnly
            if guestRemaining>0 or podiumOnly then repair.logGuestPodiums(guestJobs,guestRemaining) end
            for _,reason in ipairs(guestJobs.gridHolds or {}) do log(reason) end
            for _,reason in ipairs(guestJobs.offsetHolds or {}) do log(reason) end
            if podiumOnly then
                log("MOVE PODIUMS | Only selling squares selected. No purchases.")
            else
                guestJobs.orderCount=orderable+dependent
                log(string.format("PASTE / REPAIR | %d possible placements | %d waiting for support | %d moves | %d podiums set aside",
                    orderable,dependent,#guestJobs,guestRemaining-guestJobs.podiumCount))
                if guestJobs.reviewPodiums then
                    log("Extra spares | Review "..guestJobs.reviewPodiums.." moves separately with MOVE PODIUMS.")
                end
            end
            if #guestJobs==0 and (podiumOnly or orderable==0) then
                disarm()
                if podiumOnly then
                    detail.Text=guestJobs.heightHeld>0 and "GUIDE SHAPE for stacks. PASTE / REPAIR for other pieces." or
                        "Tap PASTE / REPAIR to check the rest of the build."
                    local why=guestJobs.heightHeld>0 and ("Podiums held by height | "..guestJobs.heightHeld)
                        or (guestRemaining>0 and ("No eligible podium moves | "..guestRemaining.." left") or "No unresolved podiums")
                    inform(why.." | No orders sent.")
                    log(detail.Text)
                elseif guestRemaining>0 then
                    detail.Text=string.format("%d podiums held | %d other spots. See CHECK SPOTS.",
                        guestRemaining,scope.total-state.count-guestRemaining)
                    inform(state.count.."/"..scope.total.." correct | No eligible moves or placements.")
                    log(detail.Text)
                elseif heldOutdoor>0 then
                    detail.Text="Check the "..heldType.." spots with the owner. See COPY LOG."
                    inform(state.count.."/"..scope.total.." correct | "..heldOutdoor.." "..heldType..
                        (heldOutdoor==1 and " spot held." or " spots held.").." No orders sent.")
                elseif guestJobs.gridHolds then
                    detail.Text="The nearest grid point is too far from the saved target. See COPY LOG."
                    inform(state.count.."/"..scope.total.." correct | Grid holds "..#guestJobs.gridHolds.." | No orders sent.")
                else
                    detail.Text="CHECK SPOTS shows remaining mismatches. No replacements ordered."
                    inform(state.count.."/"..scope.total.." correct | No eligible moves or placements.")
                end
                return
            end
        else
            previewStatus(request,5,own.Name.." | Checking move settings")
            profile,reason=getProfile()
            if not profile then
                state.heights,state.editorIssue=repair.ownerHeights(bp,own,state,reason)
                if state.editorIssue then log("Outdoor height moves held | "..state.editorIssue) end
            end
            profile=profile or repair.furnitureProfile(bp,state,reason)
        end
    end
    if request and checking~=request then return end
    previewStatus(request,5,own.Name.." | Preparing confirmation")
    local approved,n={},0
    local podiumJobs,podiumCount,podiumHeld={},0,0
    local tileBudget,tileTotal,ceilingJobs,ceilings={},0,{},0
    for i,issue in pairs(state.issues) do
        if podiumOnly then break end
        if onlyLevel~=nil and (not isDeck(bp.parts[i]) or levelOf(bp.parts[i])~=onlyLevel) then continue end
        if state.goals[i] and not repair.guest then
            if issue.kind=="missing" then
                podiumJobs[i]=state.goals[i].pivot
                podiumCount+=1
            elseif issue.kind=="blocked" then podiumHeld+=1 end
        end
        if isCeiling(bp.parts[i]) and (issue.kind=="missing" or issue.kind=="partial") then
            ceilingJobs[i]=true
            ceilings+=1
        end
        local tile,estimate=deckTile(bp.parts[i],issue)
        if tile then
            tileBudget[i]=estimate
            tileTotal+=estimate
        end
        if profile and canMove(bp.parts[i],issue,profile) then
            approved[i]=issue.row.guid
            n=n+1
        end
    end
    if profile and profile.furnitureOnly and n==0 then profile=nil;reason="No eligible chair/table corrections" end
    local vertical=not repair.guest and onlyLevel==nil and repair.outdoors(bp,state)
    if not repair.guest and onlyLevel==nil and n==0 and not state.heights and not profile then
        local held,remaining=0,false
        for _,issue in pairs(state.issues) do
            if issue.retryHeld then held+=1 end
            if issue.kind=="missing" or issue.kind=="partial" or issue.support then remaining=true end
        end
        if held>0 and not remaining then
            disarm()
            detail.Text=state.editorIssue or "Check unresolved spots in Build. No new orders sent."
            inform(state.count.."/"..scope.total.." correct | "..held.." outdoor orders held after repeated attempts.")
            return
        end
    end
    if armed and armed.heights and not state.heights then
        disarm()
        inform(state.editorIssue or "Outdoor corrections changed. Preview again. No orders sent.",true)
        return
    end
    if vertical and n==0 and not state.heights then
        disarm()
        if not profile then log("Paste / Repair moves off: "..reason) end
        log("No eligible moves. No placements needed. NEXT SPOT is read-only.")
        repair.focusSpot(bp,own,origin,state,vertical,0)
        inform((profile and "No eligible moves" or "Moves off").." | 0 requests sent",true)
        detail.Text=state.editorIssue or (profile and "Check item identity and grid. NEXT SPOT is a guide." or reason)
        return
    end
    local overlap=not podiumOnly and state.buildCount>0 and state.count==0
    local repeatPreview=armed and armed.onlyLevel==onlyLevel and armed.bp==bp
        and armed.podiumOnly==podiumOnly and armed.podiumButton==podiumButton
    -- Streaming another unrelated object should not reset a preview.
    -- Ask again when the destination, possible charges or moves change.
    local valid=repeatPreview and armed.plot==own and sameDestination(own,armed.origin)
        and (not overlap or armed.overlap) and (not profile or armed.moves)
    if valid then
        local oldJobs=armed.guestJobs or {}
        for i in pairs(state.guestOrders or {}) do
            if not armed.guestOrders or not armed.guestOrders[i] then valid=false;break end
        end
        for i in pairs(armed.guestOrders or {}) do
            if not state.guestOrders or not state.guestOrders[i] then valid=false;break end
        end
        if #oldJobs~=#guestJobs or (#guestJobs>0 and os.clock()>=marksExpire) then valid=false end
        for j,job in ipairs(guestJobs) do
            if not repair.sameMoveJob(job,oldJobs[j]) then valid=false;break end
        end
        for i in pairs(armed.matched) do
            if (not podiumOnly or repair.ownerSupplies(bp.parts[i])) and not state.matched[i] then valid=false;break end
        end
        for i,guid in pairs(approved) do if armed.approved[i]~=guid then valid=false;break end end
        for i,limit in pairs(tileBudget) do if limit>(armed.tiles[i] or 0) then valid=false;break end end
        for i in pairs(ceilingJobs) do if not armed.ceilingJobs[i] then valid=false;break end end
        for i,pivot in pairs(podiumJobs) do
            local old=armed.podiumJobs and armed.podiumJobs[i]
            if not old or (old.Position-pivot.Position).Magnitude>.01 or rotationError(old,pivot)>.15 then
                valid=false
                break
            end
        end
    end
    if valid and not repair.sameHeights(armed.heights,state.heights) then valid=false end
    if valid and (armed.trial or false)~=(profile and profile.furnitureOnly or false) then valid=false end
    if valid and profile and profile.furnitureOnly and armed.mixed~=profile.mixed then valid=false end
    if not valid then
        disarm()
        showFloors(bp,state)
        armed={trial=profile and profile.furnitureOnly,mixed=profile and profile.mixed,heights=state.heights,
            bp=bp,plot=own,origin=origin,overlap=overlap,approved=approved,podiumJobs=podiumJobs,
            matched=state.matched,moves=profile~=nil,tiles=tileBudget,onlyLevel=onlyLevel,ceilingJobs=ceilingJobs,
            guestJobs=guestJobs,guestOrders=state.guestOrders,podiumOnly=podiumOnly,podiumButton=podiumButton}
        local warning=(repeatPreview and "Plot changed. " or "")..(overlap and "Overlap risk. " or "")
        local ceilingPreview
        if ceilings>0 then
            ceilingPreview="Ceilings: "..ceilings..". Testing one first. May cost currency."..
                (tileTotal>0 and (" Up to "..tileTotal.." fallback tiles.") or "")
            log(ceilingPreview)
        end
        if onlyLevel~=nil then
            local button=floorButtons[onlyLevel]
            local name="F"..(onlyLevel+1)
            armed.label=button.Text
            button.Text=name.." FIX?"
            local row=floorRows[onlyLevel]
            detail.Text=ceilingPreview or (row.saved-row.platforms).." slabs + "..row.platforms.." platform candidates. May cost currency."..
                (tileTotal>0 and (" Up to "..tileTotal.." fallback tiles.") or "")
            inform(warning..own.Name.." | "..row.available..
                " deck areas. Tap "..name.." again to repair.",overlap)
            return
        end
        pasteButton.Text=overlap and "CONFIRM OVERLAP" or "CONFIRM REPAIR"
        if not profile and not repair.guest and not state.heights then log("Paste / Repair moves off: "..reason) end
        detail.Text=profile and ("Move "..n.." items. Temporary placements may cost currency.") or
            "Moves off. Direct placement may cost currency. See COPY LOG for setup."
        for lv=1,4 do
            local row=floorRows[lv]
            if row.saved==0 and row.parts>row.matchedParts then
                detail.Text="F"..(lv+1).." has "..row.parts.." parts but no deck. Recapture if a floor is missing."
                log(detail.Text)
                break
            end
        end
        if tileTotal>0 then
            detail.Text="Up to "..tileTotal.." smaller deck tiles if needed. May cost currency. Moves: "..n
            log(detail.Text)
        end
        if podiumHeld+podiumCount>0 and scope.total-state.count<=64 and tileTotal==0 then
            detail.Text=string.format("Podiums | %d missing | %d held | %d total moves | May cost currency",podiumCount,podiumHeld,n)
            log(detail.Text)
        end
        if ceilingPreview then detail.Text=ceilingPreview.." Moves: "..n end
        local summary=state.plan.deferred and ("No pieces detected | "..scope.total.." build targets") or
            (state.count.."/"..scope.total.." correct")
        local panels=0
        for _,issue in pairs(state.issues) do if issue.panel and issue.kind=="missing" then panels+=1 end end
        if panels>0 and not repair.guest then
            detail.Text=panels.." panel openings. May cost currency. Stops on first unverified attachment."
            log(detail.Text)
        end
        if guestRemaining>0 or #guestJobs>0 then
            for _,job in ipairs(guestJobs) do
                local color=job.offset and Color3.fromRGB(255,192,70) or COLORS.purple
                if not repair.highlight(own,job.row,color,repair.guestMoveLimit) then
                    disarm()
                    inform("Cannot highlight a move. Check the plot and preview again.",true)
                    return
                end
                log(string.format("Guest move #%d | %s | %s to %s",job.i,repair.podiumNames[job.row.id] or job.row.category,
                    repair.poseText(origin:ToObjectSpace(job.row.cf)),repair.poseText(origin:ToObjectSpace(job.pivot))))
                if job.guide then
                    log(string.format("Podium #%d | center guide | saved Y %.4f",job.i,job.pivot.Y-origin.Y))
                end
                if job.heightOnly then
                    log(string.format("%s #%d height only | keep X/Z | %.4f studs horizontal difference%s",
                        tostring(job.row.id)=="280" and "Elevator" or "Palm",job.i,job.residual,
                        job.residual>POSITION_EPS and " | will remain off target" or ""))
                end
            end
            if #guestJobs>0 then marksExpire=os.clock()+30 end
            if podiumOnly then
                pasteButton.Text=podiumButton and "PASTE / REPAIR" or ("MOVE ONLY "..#guestJobs)
                if podiumButton then repair.stackButton.Text="CONFIRM "..#guestJobs end
                detail.Text=(guestJobs.guided and (guestJobs.guided.." along tall guides. ") or
                    "Only purple podiums move. ").."No purchases. STOP cancels."
                inform(warning.."@"..repair.guest.owner.Name.." | Move "..#guestJobs.." of "..guestRemaining.." podiums?")
                return
            end
            local action=guestJobs.reviewPodiums and "Spare podiums set aside" or
                guestJobs.heightHeld>0 and (guestJobs.heightHeld.." held by height") or
                (guestJobs.podiumCount.." purple podiums")
            local offsets=#guestJobs-guestJobs.podiumCount
            if offsets>0 then action..=" | "..offsets.." amber moves" end
            if guestJobs.heightOnly then
                action..=guestJobs.elevatorHeight and " | Keep X/Z on height fixes" or " | Keep palm X/Z"
            end
            local orders=guestJobs.orderCount
            detail.Text=(orders>0 and (orders.." order targets | May cost currency. ") or "No purchases. ")..action
            log(detail.Text.." No podium purchases.")
            if #guestJobs>0 then pasteButton.Text="CONFIRM + MOVE "..#guestJobs end
        end
        if guestJobs.recheck and #guestJobs.recheck>0 then
            table.sort(guestJobs.recheck)
            log("Previously matched, now missing or incomplete | "..table.concat(guestJobs.recheck,", ",1,math.min(32,#guestJobs.recheck)))
            pasteButton.Text="CONFIRM REPAIR"
            detail.Text=(guestJobs.heightHeld>0 and (guestJobs.heightHeld.." held by height. ") or "")..
                "Check the plot has loaded. Repair may cost currency."
            inform(warning.."@"..repair.guest.owner.Name.." | "..#guestJobs.recheck.." previously matched. Review before ordering.",true)
            return
        end
        if state.heights then
            for _,job in ipairs(state.heights) do
                if not repair.highlight(own,job.row,Color3.fromRGB(255,192,70),12) then
                    disarm()
                    inform("Could not highlight the outdoor item. Check the plot and preview again.",true)
                    return
                end
                log(string.format("Owner Outdoor %s #%d F%d | %s to %s",job.row.id,job.i,job.lv+1,
                    repair.poseText(origin:ToObjectSpace(job.row.cf)),repair.poseText(origin:ToObjectSpace(job.pivot))))
            end
            marksExpire=os.clock()+30
            local mixed=next(state.heights.orders)~=nil
            pasteButton.Text=mixed and "CONFIRM REPAIR" or "CONFIRM MOVES"
            detail.Text=string.format("%d amber outdoor moves%s. %s",#state.heights,
                n>0 and (" + "..n.." chair/table") or "",
                mixed and "Other placements may cost currency." or "No purchases.")
            log(detail.Text)
            inform(warning..own.Name.." | "..summary..(mixed and " | Repair and move?" or " | Move existing items?"),overlap)
            return
        end
        if profile and profile.furnitureOnly then
            if profile.mixed then
                detail.Text="Placements may cost currency. Chair/table moves stop on the first unverified result."
                inform(own.Name.." | "..summary.." | Repair and try "..n.." chair/table moves?",overlap)
                return
            end
            pasteButton.Text="TRY MOVES ("..n..")"
            detail.Text="Own plot only. No purchases. Stops on an unverified move."
            inform(own.Name.." | "..summary.." | Try "..n.." chair/table moves?")
            return
        end
        if vertical then
            detail.Text=string.format("Move %d of %d outdoor items | No new placements",n,#vertical)
            inform(own.Name.." | "..summary..". Tap again to move.")
            return
        end
        inform(warning..(repair.guest and "@"..repair.guest.owner.Name.." " or "")..own.Name.." | "..summary..". Tap again to build.",overlap)
        return
    end
    disarm()
    busy=true;cancel=false
    inform(vertical and ("Checking "..(n+(state.heights and #state.heights or 0)).." moves on "..own.Name)
        or ("Building on "..own.Name.." | verifying saved spots..."))
    task.spawn(function()
        local ok,problem=pcall(transfer,bp,own,origin,state,progress,path,profile,approved,tileBudget,onlyLevel)
        busy=false
        if not ok then inform("Transfer error: "..tostring(problem),true) end
    end)
end
-- Give touch input immediate feedback and yield one frame before scanning.
-- STOP or selecting a different save invalidates the queued check.
local function requestPaste(level,podiumOnly)
    if busy then inform("Already transferring. Use STOP if needed.",true);return end
    if checking then
        if not checking.paste or checking.level==level then return end
        disarm()
    end
    if deletion or (armed and (armed.onlyLevel~=level or (armed.podiumButton==true)~=(podiumOnly==true))) then disarm() end
    local request={paste=true,level=level,podiumOnly=podiumOnly,seconds=0,idle=0}
    checking=request
    previewStatus(request,1,"Checking "..(level=="guide" and "guide shape" or level=="sell" and "selling stacks" or level=="roof" and "roofs" or level and "F"..(level+1) or (repair.guest and "@"..repair.guest.owner.Name or "your plot")).." | Finding destination")
    if task.delay then task.delay(1,previewClock,request) end
    if level==nil then pasteButton.Text="CHECKING..." end
    task.wait()
    if not alive or checking~=request then return end
    local ok,problem=pcall(paste,level,request)
    if not ok and checking==request then
        disarm()
        inform("Check error: "..tostring(problem),true)
        detail.Text="Stopped at "..tostring(request.message)
        return
    end
    if not ok then
        log("Ended check: "..tostring(problem))
        return
    end
    if checking==request then
        checking=nil
        if level==nil then pasteButton.Text="PASTE / REPAIR" end
    end
end
-- Use the square underfoot unless the player explicitly chooses saved positions.
-- The first existing square counts toward its column of fifteen.
repair.stack={pending={}}
do
    (function(stack)
        local POSE_EPS,ANGLE_EPS=.01,.15
        local FOOT_BELOW,FOOT_ABOVE=-.15,.65
        local POLL,VERIFY_SECONDS,LAYERS=.25,4,15

        local function samePose(a,b)
            return (a.Position-b.Position).Magnitude<=POSE_EPS and rotationError(a,b)<=ANGLE_EPS
        end
        local function sameIdentity(p,row)
            return row.kind=="Item" and row.category==p.category and tostring(row.id or "")==tostring(p.id)
        end
        local function topOf(row)
            return row.boundsCf.Position.Y+halfExtent(row.boundsCf,row.size).Y
        end
        local function inside(row,point,padding)
            local at=row.boundsCf:PointToObjectSpace(point)
            return math.abs(at.X)<=row.size.X*.5+(padding or 0) and
                math.abs(at.Z)<=row.size.Z*.5+(padding or 0)
        end
        local function idsIn(physical)
            local ids,objects={},{}
            for _,row in ipairs(physical) do
                objects[row.object]=true
                if row.guid and row.guid~="" then ids[row.guid]=(ids[row.guid] or 0)+1 end
            end
            return ids,objects
        end
        local function preserveUniformFinish(p,object)
            local pieces=object:IsA("BasePart") and {object} or object:GetDescendants()
            local color,material=nil,nil
            local sameColor,sameMaterial=true,true
            for _,part in ipairs(pieces) do
                if not part:IsA("BasePart") or part.Transparency>=.96 then continue end
                local rgb={part.Color.R,part.Color.G,part.Color.B}
                if color and finishDistance(color,rgb)>.00001 then sameColor=false end
                if material and material~=part.Material.Name then sameMaterial=false end
                color=color or rgb
                material=material or part.Material.Name
            end
            -- Confirm uniformity across every visible part, not only capture's
            -- bounded sample. Mixed catalog finishes must keep their own detail.
            if sameColor and color and finishDistance(color,p.color)<=.00001 then p.customColor=true end
            if sameMaterial and material and material==p.material then p.customMaterial=true end
        end

        -- Eligibility is deliberately centralized. Measured selling attachments
        -- identify other flat Shelves styles without guessing their catalog IDs.
        function stack.eligible(row)
            if row.kind~="Item" or row.category~="Shelves" or not row.id or row.deck or row.grouped or
                not row.object or not row.boundsCf or not row.cf or not row.size then return false end
            local size=row.size
            local thickness=halfExtent(row.boundsCf,size).Y*2
            if size.X<=.5 or size.Z<=.5 or thickness<=.01 or thickness~=thickness or
                thickness>math.min(size.X,size.Z)*.35 or row.boundsCf.UpVector.Y<.9995 then return false end
            local points=repair.salePoints(row)
            if row.slotError or wallReference(row.object) then return false end
            return (not points and tostring(row.id)=="114") or (type(points)=="table" and #points==1)
        end

        function stack.feet()
            local character=player.Character
            local root=character and character:FindFirstChild("HumanoidRootPart")
            if not character or not root or not root:IsA("BasePart") then
                return nil,"Wait for your character, then stand on the selling platform."
            end
            local humanoid=character:FindFirstChild("Humanoid")
            if humanoid and tonumber(humanoid.Health) and humanoid.Health<=0 then
                return nil,"Wait until your character respawns."
            end
            if humanoid and humanoid.FloorMaterial==Enum.Material.Air then
                return nil,"Stand still on the selling platform before stacking."
            end
            local bottom,count=nil,0
            for _,name in ipairs({"LeftFoot","RightFoot","Left Leg","Right Leg"}) do
                local part=character:FindFirstChild(name)
                if part and part:IsA("BasePart") then
                    local y=part.Position.Y-halfExtent(part.CFrame,part.Size).Y
                    bottom=bottom and math.min(bottom,y) or y
                    count+=1
                end
            end
            if count==0 then return nil,"Your feet are still loading. Stand on the selling platform and retry." end
            return Vector3.new(root.Position.X,bottom,root.Position.Z),nil,character,root,humanoid
        end

        local function seedFrom(row,own,origin,ids,moveOnly)
            if not stack.eligible(row) then return nil,"Stand on a flat selling platform on the selected plot." end
            if not row.guid or row.guid=="" or ids[row.guid]~=1 then
                return nil,"This platform has no unique loaded ID yet. Let the plot finish loading."
            end
            local bp,problem=capture(own,{row})
            local p=bp and bp.parts[1]
            if not p or not canPlace(p) then return nil,problem or "This platform cannot be copied safely." end
            p.salePoints=repair.salePoints(row)
            if not repair.guest and not moveOnly and (not p.color or not p.material or type(p.finishParts)~="table" or #p.finishParts==0) then
                return nil,"The platform's visible finish is still loading. Wait, then retry."
            end
            if not repair.guest then preserveUniformFinish(p,row.object) end
            local thickness=halfExtent(row.boundsCf,row.size).Y*2
            local step=repair.podiumNames[tostring(p.id)] and .75 or thickness
            if thickness>step+.01 then return nil,"This platform is too thick for the stack spacing." end
            return {row=row,part=p,world=row.cf,origin=origin,plot=own,step=step,storeyHeight=bp.storeyHeight}
        end
        -- For custom rows, never substitute a distant square for the one
        -- the player is actually standing on.
        function stack.selectSeed(physical,own,origin,feet,moveOnly)
            if not sameDestination(own,origin) then return nil,"The selected plot changed." end
            local why
            if not feet then feet,why=stack.feet() end
            if not feet then return nil,why end
            local highest,nearby=nil,{}
            for _,row in ipairs(physical) do
                if not row.object:IsDescendantOf(own) or not row.boundsCf or not row.size then continue end
                if row.boundsCf.UpVector.Y<.9995 or not inside(row,feet,-.02) then continue end
                local top=topOf(row)
                local gap=feet.Y-top
                if gap<FOOT_BELOW or gap>FOOT_ABOVE then continue end
                highest=highest and math.max(highest,top) or top
                nearby[#nearby+1]={row=row,top=top}
            end
            local candidates={}
            for _,entry in ipairs(nearby) do
                if math.abs(entry.top-highest)<=.02 then candidates[#candidates+1]=entry.row end
            end
            if #candidates~=1 then
                return nil,#candidates>1 and "Two platforms are under your feet. Stand clearly on one selling square." or
                    "Stand on the selling square you want to copy, then tap STACK SELL AREA."
            end
            local row=candidates[1]
            if not stack.eligible(row) then return nil,"Stand on a loose selling square on this plot." end
            -- When resuming on the top of a partial stack, count the layers
            -- below the player toward the same 15-square limit.
            local top=row
            if repair.podiumNames[row.id] then
                local height=getStoreyHeight()
                for _,other in ipairs(physical) do
                    if other.category~="Shelves" or other.id~=top.id or other.cf.Y>=row.cf.Y-.01 then continue end
                    local d=top.cf.Position-other.cf.Position
                    if d.Y>=height-.1 or d.X*d.X+d.Z*d.Z>.1^2 or
                        (top.lv~=nil and other.lv~=nil and top.lv~=other.lv) then continue end
                    if math.abs(d.Y-.75*math.round(d.Y/.75))>.01 or rotationError(top.cf,other.cf)>.15 then
                        return nil,"Check the layers under this square before stacking."
                    end
                    row=other
                end
            end
            local result,problem=seedFrom(row,own,origin,idsIn(physical),moveOnly)
            if result then result.standing=top.object end
            return result,problem
        end
        function stack.column(seed,index)
            local axis=seed.world.RightVector
            axis=Vector3.new(axis.X,0,axis.Z).Unit
            local box=seed.world:ToObjectSpace(seed.row.boundsCf)
            local width=halfExtent(box,seed.row.size).X*2
            local slot=seed.part.salePoints and seed.part.salePoints[1]
            if slot and slot.width and slot.depth then
                width=math.max(width,2*halfExtent(unpackCf(slot.cf),Vector3.new(slot.width,0,slot.depth)).X)
            end
            local spacing=math.ceil((width-.001)*4)/4
            return seed.world+axis*((index-1)*spacing),spacing
        end
        function stack.validateFootprint(seed,pivot)
            local base=seed.plot:FindFirstChild("Base")
            local floor=base and base:FindFirstChild("Floor")
            if not floor or not floor:IsA("BasePart") then return nil,"Plot floor unavailable." end
            local box=pivot*unpackCf(seed.part.boundsOffset)
            local rel=floor.CFrame:ToObjectSpace(box)
            local half=halfExtent(rel,seed.row.size)
            if math.abs(rel.X)+half.X>floor.Size.X*.5+.01 or math.abs(rel.Z)+half.Z>floor.Size.Z*.5+.01 then
                return nil,"Stack outside the plot. Use fewer stacks or another starting square."
            end
            local low=seed.origin.Y+levelOf(seed.part)*seed.storeyHeight
            local y=box.Y-low
            if y-half.Y<-.15 or y+half.Y+(seed.rise or seed.step*(LAYERS-1))>seed.storeyHeight+.01 then
                return nil,"The 15 squares would cross a storey boundary."
            end
            return true
        end

        local function finishMatches(p,object)
            local color,material,samples=extractFinish(object)
            if (p.color or color) and finishDistance(p.color,color)>.015 then return false,"color" end
            if material~=p.material then return false,"material" end
            local wanted=p.finishParts or {}
            if #wanted~=#samples then return false,"visible finish parts" end
            local used={}
            for _,part in ipairs(wanted) do
                local found
                for i,other in ipairs(samples) do
                    if not used[i] and part.name==other.name and part.material==other.material and
                        finishDistance(part.color,other.color)<=.015 and
                        math.abs((part.transparency or 0)-(other.transparency or 0))<=.01 then
                        found=i;break
                    end
                end
                if not found then return false,"part finish" end
                used[found]=true
            end
            return true
        end
        stack.finishMatches=finishMatches
        local function pointsMatch(p,row)
            if not p.salePoints then return not repair.salePoints(row) and not row.slotError end
            local points=repair.salePoints(row)
            if not points or #points~=#p.salePoints then return false end
            for i,wanted in ipairs(p.salePoints) do
                local actual=points[i]
                local a,b=unpackCf(wanted.cf),actual and unpackCf(actual.cf)
                if not actual or wanted.name~=actual.name or not a or not b or not samePose(a,b) then return false end
                if wanted.width and (not actual.width or not actual.depth or
                    math.abs(wanted.width-actual.width)>.01 or math.abs(wanted.depth-actual.depth)>.01) then return false end
            end
            return true
        end
        local function matches(p,target,row,ids)
            if not sameIdentity(p,row) then return false,"type" end
            if row.grouped or (row.lv~=nil and row.lv~=p.lv) or wallReference(row.object) then
                return false,"group, floor or attachment"
            end
            if not row.guid or row.guid=="" or ids[row.guid]~=1 then return false,"unique item ID" end
            if not samePose(target,row.cf) then return false,"position or facing" end
            local size=row.size
            if math.abs(p.size[1]-size.X)>.02 or math.abs(p.size[2]-size.Y)>.02 or
                math.abs(p.size[3]-size.Z)>.02 then return false,"dimensions" end
            local offset=unpackCf(p.boundsOffset)
            if not offset or not samePose(target*offset,row.boundsCf) then return false,"model offset" end
            local finish,reason=finishMatches(p,row.object)
            if not finish then return false,reason end
            if not pointsMatch(p,row) then return false,"selling points" end
            return true
        end

        local function boxesOverlap(a,as,b,bs)
            local delta=b.Position-a.Position
            local aa={a.RightVector,a.UpVector,a.LookVector}
            local ba={b.RightVector,b.UpVector,b.LookVector}
            local axes={aa[1],aa[2],aa[3],ba[1],ba[2],ba[3]}
            for _,x in ipairs(aa) do for _,y in ipairs(ba) do axes[#axes+1]=x:Cross(y) end end
            for _,axis in ipairs(axes) do
                local length=axis.Magnitude
                if length<.00001 then continue end
                local ar=(math.abs(axis:Dot(aa[1]))*as.X+math.abs(axis:Dot(aa[2]))*as.Y+
                    math.abs(axis:Dot(aa[3]))*as.Z)*.5
                local br=(math.abs(axis:Dot(ba[1]))*bs.X+math.abs(axis:Dot(ba[2]))*bs.Y+
                    math.abs(axis:Dot(ba[3]))*bs.Z)*.5
                if math.abs(delta:Dot(axis))>=ar+br-.02*length then return false end
            end
            return true
        end
        local function nearTarget(p,target,row)
            local offset=unpackCf(p.boundsOffset)
            if not offset then return true end
            local box=target*offset
            local size=Vector3.new(p.size[1],p.size[2],p.size[3])
            if (box.Position-row.boundsCf.Position).Magnitude>(size.Magnitude+row.size.Magnitude)*.5 or
                not boxesOverlap(box,size,row.boundsCf,row.size) then return false end
            if row.category=="Shelves" then
                -- Adjacent selling squares may have overlapping decorative trim.
                -- A shelf whose center is outside this column is not an arrival.
                local pos=box:PointToObjectSpace(row.boundsCf.Position)
                return math.abs(pos.X)<size.X*.5-.02 and math.abs(pos.Z)<size.Z*.5-.02
            end
            return true
        end
        local function inspect(p,target,physical,ids,record,guide)
            local found,reason,near=nil,nil,0
            for _,row in ipairs(physical) do
                if guide and row.object==guide.object then continue end
                local close=(row.cf.Position-target.Position).Magnitude<=POSE_EPS or nearTarget(p,target,row)
                if not close then continue end
                near+=1
                local ok,why=matches(p,target,row,ids)
                if ok and record and (record.beforeObjects[row.object] or record.beforeIds[row.guid]) then
                    ok=false;why="an existing item was moved here"
                end
                if not ok then reason=why or "another object occupies this layer"
                elseif found then reason="more than one matching platform"
                else found=row end
            end
            if near>1 then return nil,"ambiguous or overlapping items at this layer" end
            if found and not reason then return found end
            return nil,reason
        end
        local function inventory(physical)
            local ids,objects=idsIn(physical)
            local rows={}
            for _,row in ipairs(physical) do rows[row.object]=row end
            return {physical=physical,ids=ids,objects=objects,rows=rows}
        end
        local function guideJob(seed,pivot)
            local point=seed.part.salePoints and seed.part.salePoints[1]
            local center=point and pivot*unpackCf(point.cf) or pivot
            local box=pivot*unpackCf(seed.part.boundsOffset)
            local half=halfExtent(box,seed.row.size).Y
            local height=math.ceil((half*2+(seed.rise or seed.step*(LAYERS-1))-.001)*20)/20
            local y=box.Y-half+height*.5
            local yaw=math.atan2(-center.RightVector.Z,center.RightVector.X)
            local target=CFrame.new(center.X,y,center.Z)*CFrame.Angles(0,yaw,0)*CFrame.new(.5,0,0)
            local p={kind="Item",category="Shapes",id="258",lv=seed.part.lv,size={1,height,1},
                cf=packCf(seed.origin:ToObjectSpace(target)),boundsOffset=packCf(CFrame.identity)}
            return {post=true,target=target,part=p,center=center,base=pivot}
        end
        -- A single upright Basic Cube may already be centered or have a face
        -- through the selling point. Require its whole vertical span.
        local function findGuide(job,state)
            local found
            for _,row in ipairs(state.physical) do
                if row.kind~="Item" or row.category~="Shapes" or row.id~="258" then continue end
                local box,size=platformBounds(row.boundsCf,row.size)
                if math.abs(box.UpVector.Y)<.99999 or size.Y<=math.max(size.X,size.Z) or
                    math.min(size.X,size.Z)<.049 or math.max(size.X,size.Z)>3.25 then continue end
                local pt=box:PointToObjectSpace(job.center.Position)
                local x,z=math.abs(pt.X),math.abs(pt.Z)
                if x>size.X*.5+.1 or z>size.Z*.5+.1 or box.Y+size.Y*.5<job.base.Y-.01 or
                    box.Y-size.Y*.5>job.target.Y+job.part.size[2]*.5 then continue end
                if found then return nil,"Multiple guides at the same selling center." end
                if (x*x+z*z>.1^2 and math.abs(x-size.X*.5)>.1 and math.abs(z-size.Z*.5)>.1)
                    or (row.lv~=nil and row.lv~=job.part.lv) or not row.guid or state.ids[row.guid]~=1
                    or row.grouped or wallReference(row.object) or box.Y-size.Y*.5>job.base.Y+.01
                    or box.Y+size.Y*.5<job.target.Y+job.part.size[2]*.5-.01 then
                    return nil,"Check the center guide's height, position and floor."
                end
                found=row
            end
            return found
        end
        local function sameGuide(a,b)
            return a and b and a.guid==b.guid and a.object==b.object and a.lv==b.lv and
                samePose(a.boundsCf,b.boundsCf) and (a.size-b.size).Magnitude<=.015
        end
        local function arrival(job,state,pending)
            if not job.post then
                return inspect(job.part,job.target,state.physical,state.ids,pending,job.column.guide.row)
            end
            local row,reason=findGuide(job,state)
            if not row or not pending then return row,reason end
            local cf,size=platformBounds(row.boundsCf,row.size)
            if pending.beforeIds[row.guid] or pending.beforeObjects[row.object] or not samePose(job.target,cf) or
                (size-Vector3.new(1,job.part.size[2],1)).Magnitude>.015 then
                return nil,"Guide differs from the approved position or size."
            end
            return row
        end
        local function release(plot,record)
            local rows=stack.pending[plot]
            local i=rows and table.find(rows,record)
            if i then table.remove(rows,i) end
            if rows and #rows==0 then stack.pending[plot]=nil end
        end
        local function available(seed,job,state)
            local pending
            for _,record in ipairs(stack.pending[seed.plot] or {}) do
                local p=record.part
                local target=seed.origin*unpackCf(p.cf)
                if record.post~=job.post then continue end
                if samePose(target,job.target) and sameIdentity(p,job.part) then
                    pending=record
                    break
                end
                if nearTarget(job.part,job.target,{boundsCf=target*unpackCf(p.boundsOffset),
                    size=Vector3.new(table.unpack(p.size)),category=p.category}) then
                    return nil,"An earlier unconfirmed order overlaps this spot."
                end
            end
            local row,why=arrival(job,state,pending)
            if pending then
                if not row then return nil,"Earlier order unconfirmed. No repeat sent." end
                release(seed.plot,pending)
            end
            return row,why
        end
        local function savedSeeds(bp,columns,count,plot,origin,state,moveOnly)
            if count>#columns then
                return nil,"Save has "..#columns.." stacks of 15. Choose fewer or start a custom row."
            end
            local seeds={}
            for n=1,count do
                local indices=columns[n]
                local base=bp.parts[indices[1]]
                local pivot=expectedCf(base,origin)
                local anchor
                for _,row in ipairs(state.physical) do
                    if sameIdentity(base,row) and pivot and samePose(pivot,row.cf) then
                        if anchor then return nil,"Two bottom squares at #"..indices[1]..". Check the plot." end
                        anchor=row
                    end
                end
                if not anchor then
                    return nil,"Place the bottom square for #"..indices[1].." first. Use CHECK SPOTS."
                end
                local seed,why=seedFrom(anchor,plot,origin,state.ids,moveOnly)
                if not seed then return nil,why end
                local targets,thickness={},halfExtent(anchor.boundsCf,anchor.size).Y*2
                for layer=1,LAYERS do
                    local i=indices[layer]
                    local p=bp.parts[i]
                    local target=expectedCf(p,origin)
                    local offset=unpackCf(p.boundsOffset)
                    if not target or p.legacyBounds or p.wallIndex or p.wallUnresolved or
                        not sameIdentity(p,anchor) or levelOf(p)~=seed.part.lv or not sameGeometry(p,anchor)
                        or (p.boundsOffset and (not offset or not samePose(offset,unpackCf(seed.part.boundsOffset))))
                        or (p.salePoints and not pointsMatch(p,anchor)) or rotationError(target,pivot)>ANGLE_EPS
                        or (target.X-pivot.X)^2+(target.Z-pivot.Z)^2>.1^2
                        or (layer>1 and target.Y-targets[layer-1].Y<thickness-.01) then
                        return nil,"Saved square #"..i.." does not fit this stack. Use CHECK SPOTS."
                    end
                    targets[layer]=target
                end
                seed.targets,seed.rise=targets,targets[LAYERS].Y-pivot.Y
                seeds[n]=seed
            end
            return seeds
        end
        local function planStack(first,count,state,seeds,bp)
            local run={seed=first,bp=bp,plot=first.plot,origin=first.origin,count=count,columns={},
                planned=0,posts=0,placed=0,guides=0,reused=0,sent=0,confirmed={},orders={}}
            local function include(job)
                if job.row then
                    run.confirmed[#run.confirmed+1]=job
                    if not job.post and job.row.object~=first.row.object then run.reused+=1 end
                else
                    run.orders[#run.orders+1]=job
                    if job.post then run.posts+=1 else run.planned+=1 end
                end
            end
            for j=1,count do
                local seed=seeds and seeds[j] or first
                local pivot=seed.targets and seed.targets[1] or stack.column(seed,j)
                local ok,why=stack.validateFootprint(seed,pivot)
                if not ok then return nil,why end
                local col={index=j,seed=seed,guide=guideJob(seed,pivot)}
                run.columns[j]=col
                local guide=col.guide
                guide.column=col
                guide.row,why=available(seed,guide,state)
                if why then return nil,"Stack "..j.." | "..why end
                local present,missing={},false
                for layer=1,LAYERS do
                    local target=seed.targets and seed.targets[layer] or pivot+Vector3.new(0,seed.step*(layer-1),0)
                    local p=table.clone(seed.part)
                    p.cf=packCf(seed.origin:ToObjectSpace(target))
                    local job={column=col,layer=layer,part=p,target=target}
                    col[layer]=job
                    job.row,why=available(seed,job,state)
                    if why then return nil,"Stack "..j.." layer "..layer.." | "..why end
                    if job.row then present[job.row.object]=true else missing=true end
                end
                -- Only the matching platforms of this one column can cross
                -- the proposed guide. Check gaps between layers as well.
                if missing and not guide.row then
                    for _,row in ipairs(state.physical) do
                        if not present[row.object] and nearTarget(guide.part,guide.target,row) then
                            return nil,"Stack "..j.." guide path occupied."
                        end
                    end
                end
                include(col[1])
                if missing or guide.row then include(guide) end
                for layer=2,LAYERS do include(col[layer]) end
            end
            return run
        end
        -- Only loose squares on this storey may be used. Reserve existing
        -- columns (including their bases) and the selected save's footprint.
        local function reservedSquares(run,state)
            local protected,seen,reserved={},{},{}
            for _,job in ipairs(run.confirmed) do protected[job.row.object]=true end
            local function key(localCf)
                return math.round(localCf.X*4).."/"..math.round(localCf.Z*4)
            end
            local bp=chooseBase()
            if bp then
                for _,piece in ipairs(bp.parts) do
                    if piece.category=="Shelves" and unpackCf(piece.cf) then
                        reserved[key(unpackCf(piece.cf))]=true
                    end
                end
            end
            for _,row in ipairs(state.physical) do
                if row.kind~="Item" or row.category~="Shelves" then continue end
                local k=key(run.origin:ToObjectSpace(row.cf))
                if reserved[k] then protected[row.object]=true end
                if seen[k] then
                    protected[seen[k]],protected[row.object]=true,true
                else
                    seen[k]=row.object
                end
            end
            return protected
        end
        local function readySpare(job,row,state,protected)
            if not row or protected[row.object] or not sameIdentity(job.part,row) or
                not stack.eligible(row) or not repair.samePodiumHeight(job.column[1].target,row.cf) then return false end
            return matches(job.part,row.cf,row,state.ids)
        end
        local function assignSpares(run,state)
            local editor,why=repair.ownerEditor(run.plot)
            if not editor then return nil,why end
            if not remote("MoveItem") then return nil,"Open Build first. Move tool unavailable." end
            if run.posts>0 and not remote("Item") then return nil,"Open Build first. Guide tool unavailable." end
            run.editor,run.steps=editor,editorSteps()
            local protected=reservedSquares(run,state)
            local loose={}
            for _,row in ipairs(state.physical) do
                if row.category=="Shelves" and not protected[row.object] and row.guid and state.ids[row.guid]==1 then
                    table.insert(loose,row)
                end
            end
            table.sort(loose,function(a,b) return a.guid<b.guid end)
            local found=0
            for _,job in ipairs(run.orders) do
                if job.post then continue end
                for _,row in ipairs(loose) do
                    if readySpare(job,row,state,protected) then
                        job.source=row
                        protected[row.object]=true
                        found+=1
                        break
                    end
                end
                job.step=repair.guestGrid(run.origin:ToObjectSpace(job.target),run.steps)
            end
            if found~=run.planned then
                return nil,string.format("%d/%d matching loose squares. Need %d more on this floor. No orders sent.",
                    found,run.planned,run.planned-found)
            end
            return true
        end
        local function sourcesReady(run,state)
            local protected=reservedSquares(run,state)
            for _,job in ipairs(run.orders) do
                if job.post or job.row then continue end
                local row=state.rows[job.source.object]
                if not row or row.guid~=job.source.guid or not samePose(row.cf,job.source.cf)
                    or not readySpare(job,row,state,protected) then return false end
            end
            return true
        end
        local function samePlan(a,b,state)
            if not a or a.moveOnly~=b.moveOnly or a.editor~=b.editor or a.seed.standing~=b.seed.standing or
                a.bp~=b.bp or a.count~=b.count or a.plot~=b.plot or not samePose(a.origin,b.origin)
                or a.character~=b.character or a.root~=b.root or a.seed.row.object~=b.seed.row.object or
                not matches(a.seed.part,a.seed.world,b.seed.row,state.ids)
                or #a.orders~=#b.orders or #a.confirmed~=#b.confirmed then return false end
            for i,old in ipairs(a.orders) do
                local new=b.orders[i]
                if old.source and (not new.source or old.source.object~=new.source.object or old.source.guid~=new.source.guid or
                    not matches(old.part,old.source.cf,new.source,state.ids)) then return false end
                if old.post~=new.post or old.layer~=new.layer or old.column.index~=new.column.index or
                    not samePose(old.target,new.target) or math.abs(old.part.size[2]-new.part.size[2])>.001 then
                    return false
                end
            end
            for i,old in ipairs(a.confirmed) do
                local new=b.confirmed[i]
                if old.row.object~=new.row.object or old.row.guid~=new.row.guid or old.post~=new.post or
                    not samePose(old.target,new.target) or (old.post and not sameGuide(old.row,new.row))
                    or (not old.post and not matches(old.part,old.target,new.row,state.ids)) then
                    return false
                end
            end
            return true
        end
        local function stillHere(run)
            if cancel or not alive then return false,"Stopped." end
            if stack.active~=run or repair.guest or not sameDestination(run.plot,run.origin) or ownPlot()~=run.plot then
                return false,"Your plot or its ownership changed."
            end
            if run.moveOnly then
                local editor,why=repair.ownerEditor(run.plot)
                if not editor or editor~=run.editor then return false,why or "Build editor changed." end
            end
            if run.bp and chooseBase()~=run.bp then return false,"Selected save changed." end
            if not run.bp and (player.Character~=run.character or not run.root:IsDescendantOf(run.character) or
                (run.humanoid and tonumber(run.humanoid.Health) and run.humanoid.Health<=0)) then
                return false,"Your character changed. Stand on a platform to resume."
            end
            return true
        end
        local function scan(run)
            local active,reason=stillHere(run)
            if not active then return nil,reason end
            local state=inventory(scene(run.plot))
            for _,known in ipairs(run.confirmed) do
                local row=state.rows[known.row.object]
                if known.post then
                    if not sameGuide(known.row,findGuide(known,state)) then
                        return nil,"A verified guide changed. Check the column before resuming."
                    end
                elseif not row or row.guid~=known.row.guid or not matches(known.part,known.target,row,state.ids) then
                    return nil,"A verified platform changed or stopped loading. Check the column before resuming."
                end
            end
            return state
        end
        local function verify(run,job,pending)
            local reason
            for _=1,math.ceil(VERIFY_SECONDS/POLL) do
                task.wait(POLL)
                local state,problem=scan(run)
                if not state then return nil,problem end
                local row,why=arrival(job,state,pending)
                reason=why or reason
                local displaced=false
                for _,other in ipairs(state.physical) do
                    if sameIdentity(job.part,other) and not pending.beforeObjects[other.object] and
                        (not other.guid or not pending.beforeIds[other.guid]) and
                        not samePose(job.target,job.post and other.boundsCf or other.cf) then
                        displaced=true
                        reason="a new item appeared away from the requested spot"
                    end
                end
                if row and not displaced then return row end
            end
            return nil,reason and ("Placement unconfirmed: "..reason..". Check the item before continuing.") or
                "Placement unconfirmed. The game may have rejected it, reached a limit, or still be loading. No repeat was sent."
        end
        local function moveSpare(run,job)
            local source=job.source
            local event=remote("MoveItem")
            if not source or not event then return nil,"Move tool unavailable. Check Build." end
            local ok=pcall(repair.fireBuild,event,source.guid,job.target,nil,job.step,false,nil,job.part.lv)
            if not ok then return nil,"Move unconfirmed. Check Build and the highlighted square." end
            run.sent+=1
            for _=1,math.ceil(VERIFY_SECONDS/POLL) do
                task.wait(POLL)
                local state,why=scan(run)
                if not state then return nil,why end
                local landed,problem=arrival(job,state)
                if landed then
                    if landed.guid~=source.guid or state.ids[source.guid]~=1 then
                        return nil,"Another square reached the target. Check the column."
                    end
                    return landed
                end
                if problem then return nil,"Check this layer. "..problem end
            end
            return nil,"Move unconfirmed. Check the guide and floor in Build. No replacement ordered."
        end
        local function execute(run)
            for _,job in ipairs(run.orders) do
                local state,why=scan(run)
                if not state then return why end
                local col=job.column
                local ok,problem=stack.validateFootprint(col.seed,col[1].target)
                if not ok then return problem end
                if job.layer and job.layer>1 and not col.guide.row then return "Verify the center guide first." end
                local found,blocked=arrival(job,state)
                if found or blocked then return "Stack changed. Preview again before ordering." end
                if job.post then
                    local present={}
                    for _,layer in ipairs(col) do if layer.row then present[layer.row.object]=true end end
                    for _,row in ipairs(state.physical) do
                        if not present[row.object] and nearTarget(job.part,job.target,row) then
                            return "Guide path occupied. Check the column."
                        end
                    end
                end
                if run.moveOnly and not sourcesReady(run,state) then
                    return "Loose squares changed. Preview again before continuing."
                end
                local pending={part=job.part,post=job.post,beforeIds=state.ids,beforeObjects=state.objects}
                local active,reason=stillHere(run)
                if not active then return reason end
                inform(string.format("Stack %d/%d | %s",col.index,run.count,job.post and "checking guide" or
                    ((run.moveOnly and "moving square " or "checking square ")..job.layer.."/15")))
                if run.moveOnly and not job.post then
                    job.row,why=moveSpare(run,job)
                    if not job.row then return why end
                else
                    stack.pending[run.plot]=stack.pending[run.plot] or {}
                    table.insert(stack.pending[run.plot],pending)
                    local success,sent,issue=pcall(placeOne,job.part,run.origin,col.seed.storeyHeight,job.target)
                    if not success then return "Order unconfirmed. Check the target before retrying." end
                    if not sent then release(run.plot,pending);return issue or "Placement was not sent." end
                    run.sent+=1
                    job.row,why=verify(run,job,pending)
                    if not job.row then return why end
                    release(run.plot,pending)
                end
                run.confirmed[#run.confirmed+1]=job
                if job.post then run.guides+=1 else run.placed+=1 end
            end
            run.complete=true
            return "All requested squares verified."
        end
        function stack.start(moveOnly)
            if busy or checking then inform("Finish the active operation first.",true);return false end
            if not alive then return false end
            moveOnly=moveOnly==true
            local previous=armed and armed.onlyLevel=="sell" and armed.ownerRun
            local fresh=previous and previous.moveOnly==moveOnly and os.clock()<marksExpire
                and #targetMarks==previous.count and #panelMarks==(moveOnly and previous.planned or 0)
            disarm()
            if repair.guest then inform("Choose your own plot first.",true);return false end
            local count,quantityIssue=repair.sell.quantity()
            if not count then inform(quantityIssue,true);return false end
            local own,issue=repair.destination()
            local origin=own and plotFrame(own)
            if not origin or issue then inform(issue or "Your owned plot is unavailable.",true);return false end
            local state=inventory(scene(own))
            local bp=chooseBase()
            local columns=bp and not repair.sell.custom and repair.sell.columns(bp)
            local seeds,seed,reason,character,root,humanoid
            if columns and #columns>0 then
                seeds,reason=savedSeeds(bp,columns,count,own,origin,state,moveOnly)
                seed=seeds and seeds[1]
            else
                bp=nil
                local feet
                feet,reason,character,root,humanoid=stack.feet()
                if feet then seed,reason=stack.selectSeed(state.physical,own,origin,feet,moveOnly) end
            end
            if not seed then inform(reason,true);return false end
            local run,err=planStack(seed,count,state,seeds,bp)
            if not run then inform(err,true);return false end
            run.character,run.root,run.humanoid=character,root,humanoid
            if #run.orders==0 then inform(count.." stacks of 15 already complete. No orders sent.");return true end
            run.moveOnly=moveOnly
            if moveOnly then
                local ready,problem=assignSpares(run,state)
                if not ready then inform(problem,true);return false end
            end
            if not fresh or not samePlan(previous,run,state) then
                local floor=own.Base.Floor
                for _,col in ipairs(run.columns) do
                    local g=col.guide
                    local cf=g.row and g.row.boundsCf or g.target
                    local size=g.row and g.row.size or Vector3.new(1,g.part.size[2],1)
                    table.insert(targetMarks,make("BoxHandleAdornment",{Name="PlotStudioStackGuide",Adornee=floor,
                        CFrame=floor.CFrame:ToObjectSpace(cf),Size=size,Color3=g.row and COLORS.green or Color3.fromRGB(255,196,45),
                        Transparency=.42,AlwaysOnTop=true,ZIndex=2},workspace))
                end
                marksExpire=os.clock()+30
                armed={onlyLevel="sell",ownerRun=run}
                if moveOnly then
                    for _,job in ipairs(run.orders) do
                        if job.post then continue end
                        if not repair.highlight(own,job.source,COLORS.purple,run.planned) then
                            disarm();inform("Cannot show all spares. Preview fewer stacks.",true);return false
                        end
                        log(string.format("Stack %d square %d | %s to %s",job.column.index,job.layer,
                            repair.poseText(origin:ToObjectSpace(job.source.cf)),repair.poseText(origin:ToObjectSpace(job.target))))
                    end
                    repair.stackButton.Text="CONFIRM MOVES"
                    detail.Text=string.format("Move %d purple squares. %s",run.planned,run.posts>0 and
                        (run.posts.." yellow guides may cost currency.") or "No purchases.")
                else
                    repair.sell.button.Text="CONFIRM STACKS"
                    detail.Text=string.format("May cost currency. Up to %d guides + %d squares. STOP cancels.",run.posts,run.planned)
                end
                log(detail.Text)
                inform((previous and "Preview changed. " or "")..(bp and "Saved" or "Underfoot")..
                    " | "..count.." × 15 | "..(moveOnly and "Move existing squares?" or "Build squares?"))
                return true
            end
            cancel=false;busy=true
            stack.active=run
            task.spawn(function()
                local ok,result=pcall(execute,run)
                run.reason=ok and result or ("Stack error: "..tostring(result))
                stack.last=run
                if stack.active==run then stack.active=nil;busy=false end
                if alive then
                    if run.complete then inform("Verified "..run.count.." stacks of 15.")
                    else inform("STACK STOPPED | "..run.reason,not cancel) end
                    detail.Text=string.format("%d %s, %d existing squares, %d new guides.",
                        run.placed,run.moveOnly and "moved" or "purchased",run.reused+1,run.guides)
                    log(detail.Text)
                end
            end)
            return true
        end
        function stack.stop()
            if stack.active then cancel=true end
        end
    end)(repair.stack)
end

-- The saved layout is read-only. A custom row is a temporary plan based on
-- the single live square under the player's feet, with no file or save edits.
do
 (function(sell)
    function sell.guestBase(bp,request)
        local count,why=sell.quantity()
        if not count then return nil,why end
        request.stackCount=count
        request.original=bp
        local columns=not sell.custom and sell.columns(bp) or {}
        if #columns>0 then
            if #columns<count then return nil,"Save has "..#columns.." stacks of 15. Choose fewer or switch to STAND HERE." end
            request.stackColumns=columns
            return bp
        end
        local plot,problem=repair.destination()
        if not plot or problem then return nil,problem or "Open the selected owner's Build menu first." end
        local origin=plotFrame(plot)
        if not origin then return nil,"Plot floor unavailable." end
        local seed,reason=repair.stack.selectSeed(scene(plot),plot,origin)
        if not seed then return nil,reason end
        if not repair.isPodium(seed.part) or not seed.part.salePoints or #seed.part.salePoints~=1 then
            return nil,"Stand on one loose Modern or Wooden Large Floor Podium with a selling point."
        end
        local temp={name="CustomSellRow",created=441,format="plotcopier-1",parts={},storeyHeight=seed.storeyHeight}
        for j=1,count do
            local pivot=repair.stack.column(seed,j)
            local ok,note=repair.stack.validateFootprint(seed,pivot)
            if not ok then return nil,note end
            columns[j]={}
            for layer=1,15 do
                local part=table.clone(seed.part)
                part.cf=packCf(origin:ToObjectSpace(pivot+Vector3.new(0,seed.step*(layer-1),0)))
                part.finishGuid=nil
                temp.parts[#temp.parts+1]=part
                columns[j][layer]=#temp.parts
            end
        end
        request.seed=seed.standing or seed.row.object
        request.stackColumns=columns
        return temp
    end
    local function samePost(a,b)
        return a and b and a.key==b.key and math.abs(a.height-b.height)<.001 and
            (a.pose.Position-b.pose.Position).Magnitude<.01 and rotationError(a.pose,b.pose)<.15
    end
    local function sameSource(a,b)
        return a and b and a.guid==b.guid and a.object==b.object and
            (a.cf.Position-b.cf.Position).Magnitude<.01 and rotationError(a.cf,b.cf)<.15
    end
    local function samePreview(a,b)
        if not a or a.count~=b.count or a.original~=b.original or a.guest~=b.guest or a.seed~=b.seed or
            a.plot~=b.plot or not sameDestination(b.plot,a.origin) or a.cost~=b.cost or
            #a.jobs~=#b.jobs or os.clock()>=marksExpire or #targetMarks~=a.markers or #panelMarks~=#a.jobs then return false end
        for key,post in pairs(b.posts) do if not samePost(a.posts[key],post) then return false end end
        for i,job in ipairs(b.jobs) do
            if not repair.sameMoveJob(a.jobs[i],job) or job.post~=a.jobs[i].post then return false end
        end
        for i,obj in pairs(a.bases) do if b.bases[i]~=obj then return false end end
        for id,k in pairs(a.ids) do if not a.vehicles[id] and b.ids[id]~=k then return false end end
        return true
    end
    -- A missing base may be moved into place from a loose floor spare.
    -- Preview its geometry now, then measure it again before paying for a post.
    local function proposedColumn(bp,c)
        if c.anchor then return c end
        local base=c[1]
        local p=bp.parts[base.i]
        local offset=unpackCf(p.boundsOffset)
        if not offset or not validSize(p.size) or not base.slots or #base.slots~=1 then return end
        local box=base.pivot*offset
        if box.UpVector.Y<.99999 then return end
        local pending=table.clone(c)
        pending.anchor=false
        pending.center=base.slots[1].cf
        pending.bottom=box.Y-p.size[2]*.5
        pending.top=box.Y+p.size[2]*.5+c[#c].pivot.Y-base.pivot.Y
        pending.expected=true
        return pending
    end
    local function stackPlan(bp,own,origin,state,progress,req)
        local all=repair.guideColumns(bp,state)
        local run={count=req.stackCount,seed=req.seed,original=req.original,custom=req.seed~=nil,
            keys={},chosen={},posts={},guides={},bases={},cost=0,bought=0,planning=true,ids=state.ids,
            vehicles=state.vehicles,plot=own,origin=origin,guest=repair.guest,markers=0}
        local missing=0
        for n=1,run.count do
            local indices=req.stackColumns[n]
            local key=sell.columnKey(bp.parts[indices[1]])
            local c=all[key]
            if not c or #c~=15 then return nil,"Check the 15 saved layers in stack "..n.."." end
            run.chosen[n]=indices
            run.keys[key]=n
            local open=0
            for layer,i in ipairs(indices) do
                local g=c[layer]
                if g.i~=i or g.error or g.incompatible or not g.slots or #g.slots~=1 or
                    (layer>1 and (g.pivot.Y-c[layer-1].pivot.Y<bp.parts[i].size[2]-.01 or
                        rotationError(g.pivot,c[1].pivot)>.15)) then
                    return nil,"Stack "..n.." | Check dimensions and facing at #"..i
                end
                if not state.matched[i] then
                    local issue=state.issues[i]
                    if not issue or (issue.kind~="missing" and not issue.unassigned and issue.kind~="off") then
                        return nil,"Stack "..n.." | #"..i.." "..(issue and (issue.reason or issue.kind) or "unavailable")
                    end
                    open+=1
                else
                    run.bases[i]=state.links[i]
                end
            end
            if open==0 then continue end
            missing+=open
            if not c.anchor and state.matched[indices[1]] then return nil,c.reason end
            if c.guide then
                run.guides[key]=c.guide
            else
                local projected=proposedColumn(bp,c)
                if not projected then return nil,"Check the bottom selling square for stack "..n.."." end
                local post,why=sell.guidePlan(bp,state,projected,progress)
                if not post then return nil,"Stack "..n.." | "..(why or "check the center guide") end
                run.cost+=1
                run.posts[key]=post
            end
        end
        if missing==0 then return nil,"All "..run.count.." stacks of 15 already match. No orders sent." end
        local jobs=repair.guestPodiums(bp,state,false,run)
        run.jobs=jobs
        run.planning=false
        if #jobs+(jobs.onGrid or 0)~=missing or #jobs==0 then
            return nil,string.format("%d/%d moves ready. %s",#jobs,missing,jobs.firstHold or "Check loose spares on this floor.")
        end
        for _,job in ipairs(jobs) do
            local c=all[job.column]
            if run.posts[job.column] and job.i~=c[1].i then
                job.post=true
                job.anchor=c.anchor
            end
        end
        for key in pairs(run.posts) do
            local needed=false
            for _,job in ipairs(jobs) do if job.column==key and job.post then needed=true;break end end
            if not needed then run.posts[key]=nil;run.cost-=1 end
        end
        return run
    end
    -- Called only inside the confirmed move loop, immediately before the
    -- column's first upper square. A rejected first move never buys a second post.
    function sell.ensureGuide(bp,own,origin,progress,path,post,job,active,scan,currentState,run)
        if not active() or repair.guest~=run.guest or chooseBase()~=run.original then
            return false,"Build changed. No guide ordered."
        end
        local state=currentState()
        local c=repair.guideColumns(bp,state)[post.key]
        if not c or not c.anchor or (post.anchor and not sameSource(c.anchor,post.anchor)) then
            return false,"The base changed. Preview stacks again."
        end
        local fresh,why=sell.guidePlan(bp,state,c,progress)
        if not samePost(post,fresh) then return false,why or "Guide changed. Preview stacks again." end
        for id,k in pairs(run.ids) do
            if not run.vehicles[id] and state.ids[id]~=k then return false,"Plot changed. Check the stack first." end
        end
        run.planning=true
        local selected=repair.guestPodiums(bp,state,false,run)
        run.planning=false
        local wanted={}
        for _,item in ipairs(run.jobs) do if item.column==job.column and item.post then wanted[item.i]=item end end
        for _,item in ipairs(selected) do
            local prior=wanted[item.i]
            if prior and sameSource(prior.row,item.row) and (prior.pivot.Position-item.pivot.Position).Magnitude<.01 then
                wanted[item.i]=nil
            end
        end
        if next(wanted) or not active() then return false,"Spares changed. Review the stack before ordering a guide." end
        post.anchor=c.anchor
        progress.guideOrders=progress.guideOrders or {}
        progress.guideOrders[post.key]=true
        local ok,sent=pcall(placeOne,post.part,origin,bp.storeyHeight or 15)
        if ok and not sent then progress.guideOrders[post.key]=nil end
        writeProgress(progress,path,progress.lastMissing)
        if not ok or not sent then return false,"Guide order unconfirmed. Check the editor." end
        inform("Checking center guide for stack "..run.keys[post.key].."/"..run.count)
        for _,delay in ipairs({.35,.65,1,1.5}) do
            task.wait(delay)
            if not scan() then break end
            local now=currentState()
            if sell.guideArrived(bp,now,post,state.ids) then
                post.delivered=repair.guideColumns(bp,now)[post.key].guide
                run.bought+=1
                log("Center guide verified for stack "..run.keys[post.key])
                return true
            end
        end
        return false,"Guide unconfirmed. No repeat order. Check the post before resuming."
    end
    function sell.preview(bp,own,origin,state,progress,path,request)
        local last=armed and armed.stacks
        local run,why=stackPlan(bp,own,origin,state,progress,request)
        if checking~=request then return end
        local confirm=run and samePreview(last,run)
        disarm()
        if not run then inform(why,true);return end
        if confirm then
            state.guestJobs,state.podiumOnly,state.stacks=run.jobs,true,run
            busy,cancel=true,false
            task.spawn(function()
                local ok,err=pcall(transfer,bp,own,origin,state,progress,path,nil,{},{},nil)
                busy=false
                if not ok then inform("Stack error: "..tostring(err),true) end
            end)
            return
        end
        local base=own:FindFirstChild("Base")
        local floor=base and base:FindFirstChild("Floor")
        if not floor or not floor:IsA("BasePart") then inform("Plot floor unavailable.",true);return end
        for key,n in pairs(run.keys) do
            local post,guide=run.posts[key],run.guides[key]
            if not post and not guide then continue end
            local cf=post and origin*post.pose or guide.boundsCf
            table.insert(targetMarks,make("BoxHandleAdornment",{Name="PlotStudioStackGuide",Adornee=floor,
                CFrame=floor.CFrame:ToObjectSpace(cf),Size=post and Vector3.new(1,post.height,1) or guide.size,
                Color3=post and Color3.fromRGB(255,196,45) or COLORS.green,Transparency=.42,AlwaysOnTop=true,ZIndex=2},workspace))
            log("Stack "..n.." | "..(post and "New" or "Existing").." guide | "..repair.poseText(origin:ToObjectSpace(cf)))
        end
        for _,job in ipairs(run.jobs) do
            if not repair.highlight(own,job.row,COLORS.purple,#run.jobs) then
                disarm();inform("Cannot show all spares. Preview fewer stacks.",true);return
            end
            log("Stack "..run.keys[job.column].." | spare at "..repair.poseText(origin:ToObjectSpace(job.row.cf)).." to #"..job.i)
        end
        marksExpire=os.clock()+30
        run.markers=#targetMarks
        armed={onlyLevel="sell",stacks=run,podiumButton=request.podiumOnly==true}
        if armed.podiumButton then repair.stackButton.Text="CONFIRM MOVES"
        else sell.button.Text="CONFIRM STACKS" end
        detail.Text=run.cost>0 and ("May cost owner's allowance. Buy "..run.cost.." yellow guides. STOP cancels.") or
            "Using existing guides. No purchases. STOP cancels."
        log(detail.Text)
        inform((last and "Changed. " or "").."@"..run.guest.owner.Name.." | "..(run.custom and "Custom" or "Saved")..
            " | "..run.count.." × 15 | Move "..#run.jobs.." purple squares?")
    end
 end)(repair.sell)
end

local floorWidth=math.floor((W-44)/5)
for level=0,4 do
    local button=btn(win,"F"..(level+1),14+level*(floorWidth+4),64,floorWidth,36,
        function() requestPaste(level) end,false)
    button.TextSize=W<460 and 9 or 11
    floorButtons[level]=button
end
action(1,1,"COPY PLOT",function()
    if busy then inform("Stop the current paste first",true);return end
    disarm()
    local p=getSelectedPlot()
    if not p then inform("Select a visible player plot first",true);return end
    -- Copy from one stable snapshot. Never combine views from different
    -- owners or silently replace a selected base while its source streams.
    local request,owner={},plotOwnerLabel(p)
    checking=request
    inform("Reading "..p.Name.." | waiting for all visible levels to load...")
    local items,ignored=scene(p,true)
    local stable=0
    for _=1,5 do
        task.wait(.3)
        if not alive or checking~=request then return end
        if p~=getSelectedPlot() or plotOwnerLabel(p)~=owner then
            disarm()
            inform("Source plot changed. Copy cancelled.",true)
            return
        end
        local nextItems,skipped=scene(p,true)
        local same=#items>0 and #items==#nextItems
        if same then
            local seen={}
            for _,row in ipairs(items) do seen[row.object]=row.kind end
            for _,row in ipairs(nextItems) do
                if seen[row.object]~=row.kind then same=false;break end
            end
        end
        stable=same and stable+1 or 0
        items,ignored=nextItems,skipped
        if stable>=2 then break end
    end
    if not alive or checking~=request then return end
    checking=nil
    if stable<2 then inform("Source still loading. Move closer and tap COPY PLOT again.",true);return end
    local bp,skipped=capture(p,items,ignored)
    if not bp then inform(skipped,true);return end
    current=bp
    selectedBase=nil
    nameEntry.Text=bp.name
    disarm()
    refresh()
    local note=floorReport(bp,{},false)
    if note then detail.Text=note;log(note) end
    inform("Captured "..#bp.parts.." objects from "..p.Name..
        " ("..skipped.." skipped). Press SAVE BASE.")
end,true)
action(2,1,"SAVE BASE",saveCurrent,true)
deleteButton=action(3,1,"DELETE BASE",deleteSelected)
deleteButton.TextColor3=COLORS.red
pasteButton=btn(win,"PASTE / REPAIR",14,buttonY+37,bw,35,
    function() requestPaste(nil) end,true)
-- Build may hide other player screens in one pass. Restore only our own
-- controls afterwards. The current preview still requires a second tap.
do
    local queued,lastRestore=false,-math.huge
    function repair.restoreControls()
        if not alive or GUI.Parent~=playerGui then return end
        if GUI.Enabled and win.Visible==(not minimized) and bubble.Visible==minimized
            and pasteButton.Visible~=false then return end
        lastRestore=os.clock()
        GUI.Enabled=true
        win.Visible=not minimized
        bubble.Visible=minimized
        pasteButton.Visible=true
    end
    local function queueRestore()
        if not alive or queued or os.clock()-lastRestore<.1 then return end
        queued=true
        task.defer(function()
            queued=false
            repair.restoreControls()
        end)
    end
    connect(GUI:GetPropertyChangedSignal("Enabled"),queueRestore)
    for _,control in ipairs({win,bubble,pasteButton}) do
        connect(control:GetPropertyChangedSignal("Visible"),queueRestore)
    end
    queueRestore()
end
repair.uploadLabel="UPLOAD GITHUB\nPUBLIC"
repair.uploadButton=btn(win,repair.uploadLabel,14+bw+9,buttonY+37,bw,35,repair.uploadSelected)
repair.uploadButton.TextSize=W<460 and 9 or 11
repair.uploadButton.TextColor3=COLORS.green
if W<460 then pasteButton.TextSize=10 end
spotButton=btn(right,"NEXT SPOT",panelW-81,4,75,25,function()
    if repair.focus then repair.nextSpot() end
end,true)
spotButton.Visible=false
spotButton.TextSize=10
action(3,2,"STOP",function()
    local preview=armed or deletion or checking or repair.guide
    cancel=true
    disarm()
    if busy then inform("Stopping after current verification...")
    elseif preview then
        refresh()
        inform("Preview cancelled. No changes made.")
    elseif status.Text:sub(1,6)~="Idle |" then
        -- Keep the last result visible and avoid burying the panel log.
        status.Text="Idle | "..status.Text
    end
end)
local extraY=buttonY+81
do
  (function()
    local width=math.floor((W-46)/4)
    local tools={}
    local function tool(slot,label,callback,primary)
        local button=btn(win,label,14+(slot-1)*(width+6),extraY+1,width,31,callback,primary)
        button.TextSize=W<460 and 9 or 11
        button.TextWrapped=true
        tools[slot]=button
        return button
    end
    tool(1,"SYNC FINISHES",syncFinishes,true)
    tool(2,"CHECK SPOTS",checkSpots,true)
    repair.sell.button=tool(3,"STACK SELL AREA",function()
        if repair.guest then requestPaste("sell") else repair.stack.start() end
    end,true)
    tool(4,"COPY LOG",function()
        local payload=table.concat(logs,"\n")
        local clip=setclipboard or toclipboard
        if type(clip)=="function" then pcall(clip,payload) end
        print(payload)
        inform("Diagnostic log copied or printed")
    end)
    repair.stackButton=tool(5,"MOVE PODIUMS",function()
        if repair.guest then requestPaste(repair.sell.custom and "sell" or nil,true)
        else repair.stack.start(true) end
    end,true)
    repair.guideButton=tool(6,"GUIDE SHAPE",function() requestPaste("guide") end,true)
    function repair.layoutTools()
        local guest=repair.guest~=nil
        if guest==repair.toolsForGuest then return end
        repair.toolsForGuest=guest
        local w=guest and math.floor((W-58)/6) or math.floor((W-52)/5)
        repair.guideButton.Visible=guest
        repair.stackButton.Visible=true
        for i,button in ipairs(tools) do
            button.TextSize=guest and (W<500 and 8 or 10) or (W<460 and 9 or 11)
            button.Position=UDim2.fromOffset(14+(i-1)*(w+6),extraY+1)
            button.Size=UDim2.fromOffset(w,31)
        end
    end
    repair.layoutTools()
  end)()
end
loadLocal()
refresh()
-- Refresh plot-owner display while the GUI is open, without rebuilding
-- the saved-base list or disturbing the selected plot.
task.spawn(function()
    while alive do
        task.wait(1.5)
        if (#panelMarks>0 or #targetMarks>0) and os.clock()>=marksExpire then clearMarks() end
        if alive and deletion and os.clock()>deletion.untilTime then
            disarm()
            detail.Text="No save was removed."
            inform("Delete confirmation expired.")
        end
        -- Recover a second hide during the same transition without an
        -- unbounded loop of property-change callbacks.
        if alive then repair.restoreControls() end
        if alive and win.Visible then
            local ok,err=pcall(function() updatePlotRows(false) end)
            if not ok then log("Plot list refresh failed: "..tostring(err)) end
        end
    end
end)
inform("Plot Copier V"..VERSION.." ready. Plot usernames refresh automatically.")
print("[Plot Copier] V"..VERSION.." | Local storage "..folder.." | Plot Studio legacy archived.")
