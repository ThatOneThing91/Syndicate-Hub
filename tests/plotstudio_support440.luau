-- Three floor podiums on a rotated guest plot can share a single upright
-- guide. Its side must reach each raised square at the saved footprint.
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
    mock.new("Part","Floor",mock.new("Folder","Base",plot))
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
    local function tap() repair.stackButton.Activated.Fire() end
    local box=CFrame.new(0,0,-1.225)
    local slot=CFrame.new(0,.3,0)
    local facing=CFrame.Angles(0,-math.pi/2,0)
    local parts,objects={},{}
    current={name="Supported",created=440,format="plotcopier-1",storeyHeight=15,parts=parts}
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
    local function guide(guid,height,shift)
        local obj=mock.new("Model","Basic Cube",shapes,
            {Category="Shapes",ItemId="258",GUID=guid,Storey=0})
        obj.Size=Vector3.new(1,height,1)
        obj.CFrame=origin*CFrame.new(43+(shift or 0),.1251708984375+height*.5,67.5)*facing
        return obj
    end
    local place=mock.remote("PlaceItem")
    local removeDuringMove
    local move=mock.remote("MoveItem",function(guid,cf)
        setPose(objects[guid],cf)
        if removeDuringMove then removeDuringMove:Destroy() end
    end)
    local function held(reason)
        tap()
        assert(not armed and #move.calls==0 and #place.calls==0,reason.." | "..status.Text)
    end
    local function preview(count)
        tap()
        assert(armed and armed.podiumOnly and #armed.guestJobs==count,status.Text)
        for j,job in ipairs(armed.guestJobs) do assert(job.i==j+1,"Incorrect order of stack layers") end
        assert(#place.calls==0 and #move.calls==0,"Preview made a change")
        return armed.guestJobs
    end
    held("No guide")
    local flat=guide("flat",.15)
    flat.Size=Vector3.new(6.5,.15,6.5)
    flat.CFrame=origin*CFrame.new(43,.8001708984375,67.5)*facing
    held("Slab under the second layer is not an upright guide")
    flat:Destroy()
    local short=guide("short",1.5)
    preview(1)
    disarm()
    short:Destroy()
    local column=guide("shape1",3)
    local pose=column.CFrame
    column:SetAttribute("Storey",1)
    held("Wrong floor")
    column:SetAttribute("Storey",0)
    column.CFrame=pose*CFrame.Angles(math.pi/2,0,0)
    held("Guide lying on its side")
    column.CFrame=pose+Vector3.new(0,4,0)
    held("Guide begins above both raised squares")
    column.CFrame=origin*CFrame.new(45,1.6251708984375,67.5)*facing
    held("Neighboring upright shape misses the center")
    column.CFrame=pose
    local duplicate=guide("shape1",3)
    duplicate.CFrame=pose+Vector3.new(20,0,0)
    held("Duplicate shape identity")
    duplicate:SetAttribute("GUID","other")
    duplicate.CFrame=pose
    held("Competing guides")
    duplicate:Destroy()
    preview(2)
    column:Destroy()
    column=guide("shape2",3)
    -- The replacement has the same size and pose but invalidates confirmation.
    local jobs=preview(2)
    local selected,last=jobs[1].row.object,jobs[2].row.object
    tap()
    local state=checkSpots()
    assert(#move.calls==2 and #place.calls==0 and state.count==3,status.Text)
    assert(state.links[1]==objects.unit1 and state.links[2]==selected and state.links[3]==last and selected~=last)
    assert(column.Parent==shapes and column:GetPivot()==pose,"Guide changed during moves")

    -- This time one face of the guide lies on the center of the stack.
    -- The first spare appears at its exact destination, but the guide
    -- vanishes while the move settles. Do not consume the next spare.
    setPose(selected,origin*CFrame.new(-24,.375,-70))
    setPose(last,origin*CFrame.new(-36,.375,-70))
    column:Destroy()
    column=guide("edge",3,.5)
    tap()
    assert(armed and armed.podiumOnly and #armed.guestJobs==2,status.Text)
    assert(armed.guestJobs[1].i==2 and armed.guestJobs[2].i==3)
    local heldSpare=armed.guestJobs[2].row.object
    local prior=heldSpare:GetPivot()
    removeDuringMove=column
    tap()
    assert(column.Parent==nil and #move.calls==3 and #place.calls==0,status.Text)
    assert(heldSpare:GetPivot()==prior and table.concat(logs,"\n"):find("guide changed",1,true),
        "Lost guide must stop the next layer")
    print("Guest supported podium checks passed")
end
