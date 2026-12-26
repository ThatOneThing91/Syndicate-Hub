-- Buying one vertical guide needs its own preview. Use a rotated plot
-- and an offset podium housing to distinguish the selling center.
do
    mock.clear()
    local owner=mock.new("Player","OwnerAccount",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.OriginZ,attrs.RotationY=owner.UserId,250,120,35
    attrs.SizeX,attrs.SizeZ=180,180
    local plot=mock.new("Model","Plot7",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local shelves=mock.new("Folder","Shelves",plot)
    local shapes=mock.new("Folder","Shapes",plot)
    local floor=mock.new("Part","Floor",mock.new("Folder","Base",plot))
    floor.CFrame,floor.Size=origin*CFrame.new(0,-.5,0),Vector3.new(180,1,180)
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    banner.Text="Building on Owner's plot · $1,000 left"
    local editor=mock.new("ModuleScript","BuildState",RS.Modules)
    local originalRequire=require
    require=function(module)
        if module==editor then
            return {isOpen=true,GetBuildOwner=function() return owner end,
                FireBuildEvent=function(event,...) event:FireServer(...) end}
        end
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,GridSteps={1,.5,.25},IsStoreyUnlocked=function(p) return p==owner end}
        end
        return originalRequire(module)
    end
    repair.guest={owner=owner,plot=plot}
    repair.sell.mode.Activated.Fire() -- repair the saved positions, without a standing anchor
    assert(not repair.sell.custom)
    local function tap() repair.guideButton.Activated.Fire() end
    local box=CFrame.new(0,0,-1.225)
    local slot=CFrame.new(0,.3,0)
    local facing=CFrame.Angles(0,-math.pi/2,0)
    local parts,objects={},{}
    current={name="GuideCost",created=440,format="plotcopier-1",storeyHeight=15,parts=parts}
    local function setPose(obj,cf)
        obj:PivotTo(cf)
        obj.SnapPoint1.WorldCFrame=cf*slot
    end
    for i=1,3 do
        local target=CFrame.new(43,.4251708984375+(i-1)*.75,67.5)*facing
        parts[i]={kind="Item",category="Shelves",id="124",lv=0,
            name="Modern Large Floor Podium",cf=packCf(target),
            size={7.6,.6,10.05},boundsOffset=packCf(box)}
        local guid="unit"..i
        local obj=mock.new("Model","Modern Large Floor Podium",shelves,
            {Category="Shelves",ItemId="124",GUID=guid,Storey=0})
        obj.Size,obj.boundsCf=Vector3.new(7.6,.6,10.05),box
        mock.new("Attachment","SnapPoint1",obj,{SlotWidth=6.5,SlotDepth=6.5})
        setPose(obj,origin*(i==1 and target or CFrame.new(-12*i,.375,-70)))
        objects[guid]=obj
    end
    local function stop()
        for _,v in ipairs(win:GetChildren()) do
            if v.Text=="STOP" then v.Activated.Fire();return end
        end
        error("Missing STOP")
    end
    local function arrive(guid,cf,size)
        local cube=mock.new("Model","Basic Cube",shapes,
            {Category="Shapes",ItemId="258",GUID=guid,Storey=0})
        cube.CFrame,cube.Size=cf,size
        return cube
    end
    local move=mock.remote("MoveItem",function(guid,cf) setPose(objects[guid],cf) end)
    local place=mock.remote("PlaceItem")
    local function preview()
        tap()
        local warning=(status.Text.." "..detail.Text):lower()
        assert(armed and (warning:find("cost") or warning:find("allowance")),warning)
        assert(#place.calls==0 and #move.calls==0,"The guide preview must be free")
        assert(#targetMarks==1 and targetMarks[1].Adornee==floor,"Missing projected guide")
    end

    preview()
    mock.time+=31
    preview() -- the old marker is no longer an approval
    stop()
    assert(not armed and #targetMarks==0,"STOP left an active purchase")
    preview()
    repair.stackButton.Activated.Fire()
    assert(not armed and #place.calls==0 and #move.calls==0,"Move Podiums confirmed a guide order")
    preview()
    local text=banner.Text
    banner.Text="Building on Owner's plot · $0 left"
    tap()
    assert(not armed and #place.calls==0 and #move.calls==0,"Allowance was not rechecked")
    banner.Text=text

    -- A guide supplied by the owner between taps cancels the charge.
    preview()
    local existing=arrive("manual",origin*CFrame.new(43.5,1.6251708984375,67.5),Vector3.new(1,3,1))
    tap()
    assert(not armed and #place.calls==0 and #move.calls==0,"Existing guide was reordered")
    existing:Destroy()

    -- Reserve a missing saved shape under the proposed guide before it
    -- arrives. A physically present obstruction must also prevent an order.
    parts[4]={kind="Item",category="Shapes",id="258",lv=0,size={3,.25,3},
        cf=packCf(CFrame.new(43,1.5,67.5))}
    tap()
    assert(not armed and #place.calls==0,"A saved shape in the guide path was overlooked")
    parts[4]=nil
    local block=arrive("block",origin*CFrame.new(43,1.5,67.5),Vector3.new(3,.25,3))
    tap()
    assert(not armed and #place.calls==0,"Guide would intersect the live plot")
    block:Destroy()

    -- Simulate a server arrival after one polling interval.
    preview()
    local markedPose,markedSize=floor.CFrame*targetMarks[1].CFrame,targetMarks[1].Size
    local delivered,waits=nil,0
    mock.onWait=function()
        if #place.calls==0 or delivered then return end
        waits+=1
        if waits==2 then
            local a=place.calls[1]
            delivered=arrive("ordered",a[3],a[7])
        end
    end
    tap()
    mock.onWait=nil
    assert(#place.calls==1 and #move.calls==0 and delivered and not busy,status.Text)
    local args=place.calls[1]
    assert(args[1]=="258" and args[2]=="Shapes" and args[8]==0,"Expected one F1 Basic Cube")
    assert((args[3].Position-markedPose.Position).Magnitude<.001 and rotationError(args[3],markedPose)<.01
        and (args[7]-markedSize).Magnitude<.001,"The actual guide differs from its preview")
    local cf,size=origin:ToObjectSpace(args[3]),args[7]
    assert(math.abs(size.X-1)<.001 and math.abs(size.Z-1)<.001 and math.abs(cf.UpVector.Y-1)<.001)
    assert(math.abs(cf.Y-size.Y*.5-.1251708984375)<.01 and cf.Y+size.Y*.5>=2.2251708984375-.001,
        "The guide must span the column from the bottom of the verified housing")
    local at=cf:PointToObjectSpace(Vector3.new(43,cf.Y,67.5))
    assert(math.abs(math.max(math.abs(at.X),math.abs(at.Z))-.5)<.01,
        "Expected a guide side through the selling center")
    tap()
    tap()
    assert(not armed and #place.calls==1 and #move.calls==0,"A later tap repeated the purchase")
    repair.stackButton.Activated.Fire()
    assert(armed and armed.podiumOnly and #armed.guestJobs==2 and #move.calls==0,status.Text)
    repair.stackButton.Activated.Fire()
    assert(#move.calls==2 and #place.calls==1 and checkSpots().count==3,status.Text)
    assert(#parts==3 and delivered.Parent==shapes,"Guide modified the blueprint or was deleted")

    -- Another saved column receives no answer. A fresh confirmation
    -- must not order a second copy of a possibly delayed shape.
    local nextParts={}
    for i,p in ipairs(parts) do
        nextParts[i]=table.clone(p)
        local cf=unpackCf(p.cf)+Vector3.new(-30,0,0)
        nextParts[i].cf=packCf(cf)
        setPose(objects["unit"..i],origin*(i==1 and cf or CFrame.new(-12*i,.375,-70)))
    end
    current={name="DelayedGuide",created=441,format="plotcopier-1",storeyHeight=15,parts=nextParts}
    tap()
    assert(armed and #place.calls==1,status.Text)
    tap()
    assert(#place.calls==2 and not busy,status.Text)
    tap()
    tap()
    assert(#place.calls==2 and #move.calls==2,"Repeated an unconfirmed guide purchase")
    print("Guest guide purchase checks passed")
end
