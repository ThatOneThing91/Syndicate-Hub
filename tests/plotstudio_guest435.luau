-- Both bottom squares can move at floor height. The regular editor
-- refuses the remaining layers on both columns, even on the same Storey.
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
    local plot=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local shelves=mock.new("Folder","Shelves",plot)
    local shapes=mock.new("Folder","Shapes",plot)
    mock.new("Part","Floor",mock.new("Folder","Base",plot))
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    banner.Text="Building on Owner's plot · $1,000 left"
    local editor=mock.new("ModuleScript","BuildState",RS.Modules)
    local marker={}
    local build={
        isOpen=true,
        GetBuildOwner=function() return owner end,
        FireBuildEvent=function(event,...)
            local args=table.pack(...)
            args[args.n+1]=marker
            event:FireServer(table.unpack(args,1,args.n+1))
        end
    }
    local originalRequire=require
    require=function(module)
        if module==editor then return build end
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,GridSteps={1,.5,.25},IsStoreyUnlocked=function(p) return p==owner end}
        end
        return originalRequire(module)
    end
    repair.guest={owner=owner,plot=plot}
    repair.sell.mode.Activated.Fire() -- repair the saved positions, without a standing anchor
    assert(not repair.sell.custom)
    local function tap() pasteButton.Activated.Fire() end
    local box=CFrame.new(0,0,-1.225)
    local slot=CFrame.new(0,.3,0)
    local facing=CFrame.Angles(0,-math.pi/2,0)
    local parts={}
    current={name="FloorOnly",created=12345,format="plotcopier-1",storeyHeight=15,parts=parts}
    for layer=0,14 do
        for col=1,2 do
            local x,z=33+10*col,67.5
            if col==2 and layer==6 then x,z=53.02777,67.55270 end
            parts[#parts+1]={kind="Item",category="Shelves",id="124",lv=0,
                name="Modern Large Floor Podium",grouped=col==1,
                cf=packCf(CFrame.new(x,.4251708984375+layer*.75,z)*facing),
                size={7.6,.6,10.05},boundsOffset=packCf(box)}
        end
    end
    local podiums={}
    local function setPose(obj,cf)
        obj:PivotTo(cf)
        obj.SnapPoint1.WorldCFrame=cf*slot
    end
    for i=1,60 do
        local guid="unit"..i
        local obj=mock.new("Model","Modern Large Floor Podium",shelves,
            {ItemId="124",Category="Shelves",GUID=guid,Storey=0})
        obj.Size,obj.boundsCf=Vector3.new(7.6,.6,10.05),box
        mock.new("Attachment","SnapPoint1",obj,{SlotWidth=6.5,SlotDepth=6.5})
        local pos=CFrame.new(-72+15*((i-1)%10),.375,-78+12*math.floor((i-1)/10))
        if i==1 then pos=unpackCf(parts[1].cf) end
        setPose(obj,origin*pos)
        podiums[guid]=obj
    end
    local sideSnap=false
    local move=mock.remote("MoveItem",function(guid,cf)
        local obj=assert(podiums[guid])
        if not sideSnap and math.abs(obj:GetPivot().Y-cf.Y)>.1 then return end
        setPose(obj,cf)
    end)
    local place=mock.remote("PlaceItem",function(id,cat,cf,_,_,_,size,level)
        assert(cat=="Shapes" and id=="258" and level==0)
        local obj=mock.new("Model","Basic Cube",shapes,
            {GUID="arrived"..#shapes:GetChildren(),Category=cat,ItemId=id,Storey=level})
        obj.Size,obj.CFrame=size,cf
    end)
    for i=1,46 do
        parts[#parts+1]={kind="Item",id="258",category="Shapes",lv=0,size={1,.05,4},
            cf=packCf(CFrame.new(-37,.15,-72+3*i))}
    end
    local savedY=parts[3].cf[2]
    local prior={}
    for guid,obj in pairs(podiums) do prior[guid]=obj:GetPivot() end
    tap()
    assert(armed and not armed.podiumOnly and armed.guestOrders[31] and armed.guestOrders[76] and
        #panelMarks==0 and armed.guestJobs.reviewPodiums==1,"Surplus must leave regular repairs available")
    repair.stackButton.Activated.Fire()
    assert(armed and armed.podiumOnly and #panelMarks==1 and armed.guestJobs[1].i==2,status.Text)
    local picked=panelMarks[1].Adornee:GetAttribute("GUID")
    repair.stackButton.Activated.Fire()
    assert(#move.calls==1 and move.calls[1][1]==picked and #place.calls==0,status.Text)
    local state=checkSpots()
    assert(state.count==2 and state.matched[1] and state.matched[2])
    assert(state.guestJobs.heightHeld==28 and #state.guestJobs==0 and #targetMarks==2,detail.Text)
    assert(state.guestJobs.firstLayers[1]==3 and state.guestJobs.firstLayers[2]==4)
    for _,mark in ipairs(targetMarks) do
        assert(mark.Name=="PlotStudioTarget3" or mark.Name=="PlotStudioTarget4")
    end
    for n=1,2 do
        repair.stackButton.Activated.Fire()
        assert(not armed and status.Text:find("height | 28",1,true) and #move.calls==1 and #place.calls==0,status.Text)
        assert(detail.Text:find("PASTE / REPAIR",1,true),detail.Text)
    end
    tap()
    assert(armed and not armed.podiumOnly and #armed.guestJobs==0 and #panelMarks==0,status.Text)
    assert(detail.Text:find("28 held by height",1,true) and detail.Text:find("cost"),detail.Text)
    tap()
    assert(#move.calls==1 and #place.calls==46,status.Text)
    assert(checkSpots().count==48 and parts[3].cf[2]==savedY)
    for guid,obj in pairs(podiums) do
        if guid~=picked then assert(prior[guid]==obj:GetPivot(),"Changed an existing square or an extra spare") end
    end
    tap()
    assert(not armed and #move.calls==1 and #place.calls==46,status.Text)
    assert(status.Text:find("No eligible",1,true) and detail.Text:find("28 podiums held",1,true),status.Text)
    -- An earlier repair verified these pieces. Their absence should be
    -- called out, and a change between taps must invalidate the order.
    local first,second=unpack(shapes:GetChildren(),1,2)
    first.Parent=nil
    tap()
    assert(armed and status.Text:find("1 previously matched",1,true) and #place.calls==46,status.Text)
    second.Parent=nil
    tap()
    assert(armed and status.Text:find("2 previously matched",1,true) and #place.calls==46,status.Text)
    first.Parent,second.Parent=shapes,shapes
    tap()
    assert(not armed and #place.calls==46 and #move.calls==1,"Reappearing pieces must not be purchased")
    -- Reopen a bottom position and add one new shape. Regular repair must
    -- reach the shape even with extra compatible podiums on the ground.
    setPose(podiums[picked],prior[picked])
    parts[77]={kind="Item",id="258",category="Shapes",lv=0,size={1,.05,4},
        cf=packCf(CFrame.new(-31,.15,60))}
    tap()
    assert(armed and not armed.podiumOnly and armed.guestOrders[77] and armed.guestJobs.reviewPodiums==1)
    assert(#panelMarks==0 and #place.calls==46 and #move.calls==1)
    tap()
    assert(#place.calls==47 and #move.calls==1 and checkSpots().matched[77],status.Text)
    assert(podiums[picked]:GetPivot()==prior[picked],"A spare was moved without separate review")

    -- Replay both columns with two bottom squares matched and 58 spares.
    -- Each independent guide gets a separate one-cube confirmation.
    setPose(podiums[picked],origin*unpackCf(parts[2].cf))
    local function guide() repair.guideButton.Activated.Fire() end
    local function stack() repair.stackButton.Activated.Fire() end
    for column=1,2 do
        guide()
        assert(armed and armed.onlyLevel=="guide" and #place.calls==46+column,status.Text)
        assert(armed.guideJob.first==column+2 and math.abs(armed.guideJob.height-11.1)<.01)
        guide()
        assert(not armed and #place.calls==47+column and #move.calls==1,status.Text)
        assert(checkSpots().guestJobs.guided==14*column,"Guide must cover exactly one column")
    end
    -- Mock the editor declining the first guided move. The remaining
    -- 27 attempts stay unsent, and neither guide is bought again.
    stack()
    assert(armed and #armed.guestJobs==28 and #panelMarks==28,status.Text)
    stack()
    assert(#move.calls==2 and #place.calls==49 and checkSpots().count==49,status.Text)
    sideSnap=true
    stack()
    assert(armed and #armed.guestJobs==28 and #panelMarks==28,status.Text)
    stack()
    assert(#move.calls==30 and #place.calls==49 and checkSpots().count==77,status.Text)
    assert(parts[3].cf[2]==savedY and #parts==77,"Modified the original save")
    local untouched=0
    for guid,obj in pairs(podiums) do
        if guid~="unit1" and obj:GetPivot()==prior[guid] then untouched+=1 end
    end
    assert(untouched==30,"Surplus podiums changed")
    print("Guest floor height checks passed")
end
