-- One exact podium and 59 loose copies, with 29 saved positions left.
-- The regular repair button must isolate the surplus selection from props.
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
    local outdoor=mock.new("Folder","Outdoor",plot)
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
    current={name="SurplusRepair",format="plotcopier-1",storeyHeight=15,parts=parts}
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
    local palmSize={8.11092,7.54553,8.04399}
    parts[31]={kind="Item",category="Outdoor",id="205",lv=0,size=palmSize,
        cf=packCf(CFrame.new(62.364,7.8843,-55.298))}
    parts[32]={kind="Item",category="Outdoor",id="205",lv=3,size=palmSize,
        cf=packCf(CFrame.new(-20.5,49.125,59))}
    parts[33]={kind="Item",category="Outdoor",id="205",lv=0,size=palmSize,
        cf=packCf(CFrame.new(62.846,3.8843,-19))}
    parts[34]={kind="Item",category="Outdoor",id="280",lv=3,size={10,12,10.15},
        cf=packCf(CFrame.new(35,49.125,66))}
    local progress,path=readProgress(current,plot)
    progress.attempts={["14"]=1,["32"]=3}
    writeProgress(progress,path,{})
    local palm=mock.new("Model","Bottle Palm Tree",outdoor,
        {Category="Outdoor",ItemId="205",Storey=0,GUID="outside"})
    -- Neither endpoint is on the available grid. The palm stays held.
    palm.Size,palm.CFrame=Vector3.new(table.unpack(palmSize)),origin*CFrame.new(62.26,2.8844,-55.25)
    local second=mock.new("Model","Bottle Palm Tree",outdoor,
        {Category="Outdoor",ItemId="205",Storey=0,GUID="second"})
    second.Size,second.CFrame=palm.Size,origin*CFrame.new(62.75,2.8843,-19)
    local lift=mock.new("Model","Elevator",outdoor,{Category="Outdoor",ItemId="280",Storey=3,GUID="lift"})
    lift.Size,lift.CFrame=Vector3.new(10,12,10.15),origin*CFrame.new(35,45.125,66)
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
        mock.new("Attachment","SnapPoint1",obj,{SlotWidth=6,SlotDepth=6})
        -- Supply each layer twice so the reviewed subset still matters.
        local height=unpackCf(parts[(i-1)%30+1].cf).Y
        local pos=CFrame.new(-72+15*((i-1)%10),height,-78+12*math.floor((i-1)/10))
        if i==1 then pos=unpackCf(parts[1].cf) end
        setPose(obj,origin*pos)
        podiums[guid]=obj
    end
    local place=mock.remote("PlaceItem")
    local move=mock.remote("MoveItem",function(guid,cf)
        if podiums[guid] then setPose(podiums[guid],cf) end
        if guid=="second" then second:PivotTo(cf) end
    end)
    local before=checkSpots()
    assert(before.count==1 and before.links[1]==podiums.unit1 and before.goals[14].source=="inferred")
    assert(before.issues[31].kind=="off" and before.issues[32].kind=="missing")
    tap()
    assert(armed and not armed.podiumOnly and #panelMarks==2 and armed.guestJobs.reviewPodiums==29,
        "Spare review must not preempt two independent corrections")
    local function podiumTap() repair.stackButton.Activated.Fire() end
    podiumTap()
    assert(armed and armed.podiumOnly and repair.stackButton.Text=="CONFIRM 29" and #panelMarks==29
        and #move.calls==0 and #place.calls==0,status.Text)
    -- A source changed after preview. The second press must refresh,
    -- never approve a move from a position the user has not reviewed.
    local changed=panelMarks[1].Adornee
    setPose(changed,changed:GetPivot()+Vector3.new(3,0,0))
    podiumTap()
    assert(armed and #panelMarks==29 and #move.calls==0 and #place.calls==0,status.Text)
    local selected,prior={},{}
    for guid,obj in pairs(podiums) do prior[guid]=obj:GetPivot() end
    for _,mark in ipairs(panelMarks) do
        local guid=mark.Adornee:GetAttribute("GUID")
        assert(mark.FillColor==COLORS.purple and podiums[guid] and guid~="unit1" and not selected[guid])
        selected[guid]=true
    end
    podiumTap()
    assert(not armed and not busy and #move.calls==29 and #place.calls==0,status.Text)
    local used={}
    for _,args in ipairs(move.calls) do
        local guid=args[1]
        assert(selected[guid] and not used[guid] and args[8]==marker,"Moved an unapproved or repeated item")
        assert(math.abs(prior[guid].Y-args[2].Y)<=.10,"Moved a spare to a different layer")
        used[guid]=true
    end
    local untouched=0
    for guid,obj in pairs(podiums) do
        if not selected[guid] and guid~="unit1" then
            assert(obj:GetPivot()==prior[guid],"Unselected spare changed")
            untouched+=1
        end
    end
    local after=checkSpots()
    assert(untouched==30 and after.count==30 and after.links[1]==podiums.unit1,status.Text)
    for i=1,30 do
        local actual=after.links[i]:GetPivot()
        local wanted=origin*unpackCf(parts[i].cf)
        assert((actual.Position-wanted.Position).Magnitude<.001 and rotationError(actual,wanted)<.01)
    end
    assert(after.issues[31].kind=="off" and after.issues[32].kind=="missing")
    tap()
    assert(armed and not armed.podiumOnly and #panelMarks==2 and armed.guestJobs[1].i==34,status.Text)
    assert(table.concat(logs,"\n"):find("Outdoor #31 held | nearest grid",1,true),"Off-grid palm not held")
    tap()
    assert(#move.calls==31 and move.calls[30][1]=="lift" and move.calls[31][1]=="second"
        and #place.calls==0,"An unchanged elevator must not hold the unrelated palm")
    tap()
    assert(armed and #panelMarks==1 and armed.guestJobs[1].i==34,status.Text)
    tap()
    assert(#move.calls==32 and move.calls[31][1]=="second" and move.calls[32][1]=="lift",status.Text)
    assert(checkSpots().matched[33] and #place.calls==0,"Stalled palm was reordered")
    print("Guest surplus repair checks passed")
end
