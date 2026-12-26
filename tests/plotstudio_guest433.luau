-- Simulate a guest editor snapping horizontal coordinates in plot space.
-- The first-layer target is within the search radius of three layers.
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
    mock.gridSteps={1,.5,.25,.05}
    local originalRequire=require
    require=function(module)
        if module==editor then return build end
        return originalRequire(module)
    end
    repair.selector.Activated.Fire()
    for _,button in ipairs(leftScroll:GetChildren()) do
        if button:IsA("TextButton") and button.Text:find("@OwnerAccount",1,true) then
            button.Activated.Fire()
            break
        end
    end
    assert(repair.guest and repair.guest.plot==plot,status.Text)
    repair.sell.mode.Activated.Fire() -- repair the saved positions, without a standing anchor
    assert(not repair.sell.custom)
    local function preview() repair.stackButton.Activated.Fire() end
    local box=CFrame.new(0,0,-1.225)
    local slot=CFrame.new(0,.3,0)
    local facing=CFrame.Angles(0,-math.pi/2,0)
    local parts={}
    local bottom,irregular
    for layer=14,0,-1 do
        for col=1,2 do
            local shift=col==2 and layer==6 and .05 or 0
            local cf=CFrame.new(33+10*col+shift,.4251708984375+layer*.75,67.5+shift)*facing
            parts[#parts+1]={kind="Item",category="Shelves",id="124",lv=0,
                name="Modern Large Floor Podium",grouped=col==1,cf=packCf(cf),
                size={7.6,.6,10.05},boundsOffset=packCf(box)}
            if col==1 and layer==0 then bottom=#parts end
            if col==2 and layer==6 then irregular=#parts end
        end
    end
    local staged={}
    local function setPose(obj,cf)
        obj:PivotTo(cf)
        obj.SnapPoint1.WorldCFrame=cf*slot
    end
    local place=mock.remote("PlaceItem")
    local mode
    local move=mock.remote("MoveItem",function(guid,cf,_,step)
        if not staged[guid] or not table.find(mock.gridSteps,step) then return end
        if mode=="unchanged" then return end
        if mode=="coarse" then step=1 end
        local localPose=origin:ToObjectSpace(cf)
        local x=math.round(localPose.X/step)*step
        local z=math.round(localPose.Z/step)*step
        if mode=="bad-height" and math.abs(localPose.X-53.02777)<.001 then
            localPose=localPose+Vector3.new(0,.04,0)
        end
        setPose(staged[guid],origin*CFrame.new(x,localPose.Y,z)*localPose.Rotation)
    end)
    local function run(resume,behavior)
        mode=behavior
        disarm()
        for _,obj in ipairs(shelves:GetChildren()) do obj:Destroy() end
        table.clear(staged)
        table.clear(move.calls)
        current={name=resume and "AlreadySnapped" or "Fresh",format="plotcopier-1",parts=parts}
        for i=1,60 do
            local guid="unit"..i
            local obj=mock.new("Model","Modern Large Floor Podium",shelves,
                {ItemId="124",Category="Shelves",GUID=guid,Storey=0})
            obj.Size=Vector3.new(7.6,.6,10.05)
            obj.boundsCf=box
            mock.new("Attachment","SnapPoint1",obj,{SlotWidth=6,SlotDepth=6})
            -- Stage two sets at their respective layer heights, away from
            -- the stacks. The resumed base is still 0.05 studs low.
            local height=unpackCf(parts[(i-1)%30+1].cf).Y
            local pos=CFrame.new(-72+15*((i-1)%10),height,-78+12*math.floor((i-1)/10))
            if resume and i==60 then pos=CFrame.new(43,.375,68)*facing end
            setPose(obj,origin*pos)
            staged[guid]=obj
        end
        local before=checkSpots()
        assert(before.count==0 and before.goals[bottom].source=="inferred")
        preview()
        assert(armed and #panelMarks==30 and #move.calls==0 and #place.calls==0,status.Text)
        local approved,used={},{}
        for _,mark in ipairs(panelMarks) do approved[mark.Adornee:GetAttribute("GUID")]=true end
        for _,job in ipairs(armed.guestJobs) do
            assert(math.abs(job.pivot.Y-job.row.cf.Y)<=.10,"Preview chose a spare on a different layer")
        end
        if resume then assert(approved.unit60,"Do not order a spare over a snapped first layer") end
        preview()
        if behavior=="quarter" or behavior=="bad-height" then
            local after=checkSpots()
            assert(not armed and not busy and #place.calls==0,status.Text)
            assert(not after.matched[irregular] and after.issues[irregular].kind=="off",
                "A snapped square cannot count as an exact match")
            if behavior=="quarter" then
                assert(#move.calls==30 and after.count==29,status.Text)
                assert(table.concat(logs,"\n"):find("aligned with the layer below",1,true))
                repair.guest={owner=owner,plot=plot}
                preview()
                assert(not armed and #move.calls==30,"Do not keep sending the same grid-limited move")
                mock.gridSteps={1,.5,.25,.01}
                preview()
                assert(armed and #armed.guestJobs==1 and armed.guestJobs[1].i==irregular,
                    "An available finer grid should enable a fresh correction")
                disarm()
                mock.gridSteps={1,.5,.25}
            else
                assert(#move.calls<30 and after.count==#move.calls-1,"A wrong height must stop the move pass")
            end
            return
        end
        if behavior then
            assert(not busy and not armed and #move.calls==1 and #place.calls==0,status.Text)
            assert(#panelMarks==1 and panelMarks[1].Adornee==staged[move.calls[1][1]])
            assert(detail.Text:find(behavior=="unchanged" and "stayed at source" or "landed 0.500",1,true),detail.Text)
            assert(checkSpots().count==0,"An unconfirmed move must not count")
            local first=move.calls[1]
            mode=nil
            preview()
            assert(armed and #move.calls==1 and #panelMarks==30,"Another move needs a fresh preview")
            assert(armed.guestJobs[1].row.guid~=first[1] and armed.guestJobs[1].i~=bottom,
                "The next preview must prioritize the other stack")
            disarm()
            return
        end
        assert(not busy and not armed and #move.calls==30 and #place.calls==0,status.Text)
        for _,args in ipairs(move.calls) do
            local guid=args[1]
            assert(approved[guid] and not used[guid] and args[8]==marker,"Duplicate or unapproved move")
            used[guid]=true
        end
        local after=checkSpots()
        assert(after.count==30,status.Text)
        if resume then assert(after.links[bottom]==staged.unit60,"First-layer identity changed") end
        for i,p in ipairs(parts) do
            local wanted=origin*unpackCf(p.cf)
            local model=after.links[i]
            assert((model:GetPivot().Position-wanted.Position).Magnitude<.001)
            assert(rotationError(model:GetPivot(),wanted)<.01)
            assert((model.SnapPoint1.WorldCFrame.Position-(wanted*slot).Position).Magnitude<.001)
        end
        preview()
        assert(not armed and #move.calls==30 and #place.calls==0,"Re-running duplicated a move")
    end
    run(false)
    run(true)
    run(false,"unchanged")
    run(false,"coarse")
    mock.gridSteps={1,.5,.25}
    parts[irregular].cf=packCf(CFrame.new(53.02777,4.9251708984375,67.55270)*facing)
    run(true,"quarter")
    run(true,"bad-height")
    local step,miss=repair.guestGrid(CFrame.new(53.02777,4.92517,67.55270),{.1,.05,.01})
    assert(step==.01 and miss<.01)
    print("Guest grid and recovery checks passed")
end
