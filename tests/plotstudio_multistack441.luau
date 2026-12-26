-- Save 17 on a rotated guest plot. Both bottom squares are already in place.
-- Simulate owner-supplied spares with the housing offset from the selling point.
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
    local allowance="Building on Owner's plot · $1,000 left"
    banner.Text=allowance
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
    updatePlotRows(true)
    local housing,slot=CFrame.new(0,0,-1.225),CFrame.new(0,.3,0)
    local rotation=CFrame.Angles(0,-math.pi/2,0)
    local baseY=.4251708984375
    local function target(col,layer)
        if col==2 and layer==7 then -- save 17's slightly off-grid #1933
            return CFrame.new(53.02777099609375,baseY+4.5,67.55270385742188)*rotation
        end
        return CFrame.new(33+10*col,baseY+(layer-1)*.75,67.5)*rotation
    end
    local parts,objects,start={},{},{}
    current={name="17",created=441,format="plotcopier-1",storeyHeight=15,parts=parts}
    for layer=1,15 do
        for col=1,2 do
            parts[#parts+1]={kind="Item",id="124",category="Shelves",lv=0,
                name="Modern Large Floor Podium",size={7.6,.6,10.05},
                cf=packCf(target(col,layer)),boundsOffset=packCf(housing)}
        end
    end
    local function pose(obj,cf)
        obj:PivotTo(cf)
        obj.SnapPoint1.WorldCFrame=cf*slot
    end
    for i=1,60 do
        local guid="unit"..i
        local obj=mock.new("Model","Modern Large Floor Podium",shelves,
            {ItemId="124",Category="Shelves",GUID=guid,Storey=0})
        obj.Size,obj.boundsCf=Vector3.new(7.6,.6,10.05),housing
        mock.new("Attachment","SnapPoint1",obj,{SlotWidth=6.5,SlotDepth=6.5})
        local cf=i<=2 and target(i,1) or CFrame.new(-72+15*((i-1)%10),.375,-78+12*math.floor((i-1)/10))
        objects[guid],start[guid]=obj,origin*cf
        pose(obj,start[guid])
    end
    local function guide(guid,cf,size)
        local cube=mock.new("Model","Basic Cube",shapes,
            {Category="Shapes",ItemId="258",GUID=guid,Storey=0})
        cube.CFrame,cube.Size=cf,size
        return cube
    end
    local function stop()
        for _,button in ipairs(win:GetChildren()) do
            if button.Text=="STOP" then button.Activated.Fire();return end
        end
        error("STOP unavailable")
    end

    local decline=false
    local arrivals,moved,order={},{},{}
    local place=mock.remote("PlaceItem",function(id,category,cf,_,_,_,size,level)
        if id~="258" or category~="Shapes" or level~=0 then return end
        local cube=guide("post"..(#arrivals+1),cf,size)
        arrivals[#arrivals+1]=cube
    end)
    local move=mock.remote("MoveItem",function(guid,cf)
        if decline then return end
        order[#order+1]={guid=guid,cf=origin:ToObjectSpace(cf),posts=#arrivals}
        moved[guid]=(moved[guid] or 0)+1
        pose(objects[guid],cf)
    end)
    local action=repair.sell.button
    local function tap(count)
        local entry=repair.sell.count
        if count and entry.Text~=tostring(count) then
            entry.Text=tostring(count)
            local signal=entry:GetPropertyChangedSignal("Text")
            if signal.Fire then signal.Fire() end
        end
        action.Activated.Fire()
        assert(not busy,"Stack tool did not release the build lock")
    end
    local function preview(n,buy)
        local orders,moves=#place.calls,#move.calls
        tap(n)
        assert(#place.calls==orders and #move.calls==moves,"Preview sent a request")
        local label=action==repair.stackButton and "CONFIRM MOVES" or "CONFIRM STACKS"
        assert(armed and armed.stacks and action.Text==label,status.Text.." | "..detail.Text)
        if buy then
            local warning=(status.Text.." "..detail.Text):lower()
            assert(warning:find("cost") or warning:find("allowance"),warning)
        end
    end

    -- A selected save must not override the default standing mode.
    assert(repair.sell.custom,"Expected a standing start")
    tap(1)
    assert(not armed and #place.calls==0 and #move.calls==0,"Missing seed fell back to saved positions")
    repair.sell.mode.Activated.Fire()
    assert(not repair.sell.custom,"Saved mode unavailable")

    -- Changing the requested count, STOP and a lost allowance all cancel
    -- the earlier confirmation. The visible preview must survive refresh.
    preview(1,true)
    updatePlotRows(true)
    assert(repair.sell.button.Text=="CONFIRM STACKS","Owner refresh broke confirmation")
    preview(2,true)
    stop()
    assert(not armed and #targetMarks==0 and #panelMarks==0 and repair.sell.button.Text=="STACK SELL AREA")
    preview(2,true)
    banner.Text="Building on Owner's plot · $0 left"
    tap()
    assert(#place.calls==0 and #move.calls==0,"Confirmation ignored the new allowance")
    banner.Text=allowance
    stop()

    -- The owner adds the post between preview and confirmation. That changes
    -- the price and requires a fresh preview even though the targets match.
    preview(1,true)
    local post=guide("owner",origin*CFrame.new(43.5,baseY-.3+5.55,67.5),Vector3.new(1,11.1,1))
    tap()
    assert(#place.calls==0 and #move.calls==0,"Owner-supplied guide did not invalidate the preview")
    stop()
    preview(1,false)
    decline=true
    tap()
    assert(#place.calls==0 and #move.calls==1 and checkSpots().count==2,
        "Refused first layer should hold the rest of its stack")
    decline=false
    preview(1,false)
    tap()
    assert(post.Parent==shapes and #place.calls==0 and #move.calls==15,status.Text.." | "..detail.Text)
    local state=checkSpots()
    assert(state.count==16,"One complete column plus the other base should match")
    for i=1,15 do
        assert(state.matched[2*i-1] and (i==1 or not state.matched[2*i]),"Count 1 crossed into another stack")
    end

    -- Repeat from a clean copy. A single confirmation buys exactly one post
    -- per column, then consumes only the 28 loose spares needed above the bases.
    for guid,obj in pairs(objects) do pose(obj,start[guid]) end
    post:Destroy()
    table.clear(order)
    table.clear(moved)
    current=table.clone(current)
    current.name,current.created="17b",442
    preview(2,true)
    tap()
    assert(#place.calls==2 and #arrivals==2 and #order==28 and #move.calls==43,status.Text.." | "..detail.Text)
    local guideAt={}
    for i,cube in ipairs(arrivals) do
        local cf=origin:ToObjectSpace(cube:GetPivot())
        local col=math.round((cf.X-33)/10)
        assert(col>=1 and col<=2 and not guideAt[col] and cube.Parent==shapes,"Missing or repeated center guide")
        guideAt[col]=i
        local point=cf:PointToObjectSpace(target(col,1).Position)
        assert(math.abs(point.X)<=.501 and math.abs(point.Z)<=.501,"Guide misses the selling center")
        assert((cube.Size-Vector3.new(1,11.1,1)).Magnitude<.01 and cf.UpVector.Y>.999
            and math.abs(cf.Y-cube.Size.Y*.5-(baseY-.3))<.01,"Guide does not span all 15 layers")
    end
    local layers={1,1}
    for _,job in ipairs(order) do
        local col=math.round((job.cf.X-33)/10)
        assert(guideAt[col] and guideAt[col]<=job.posts,"Moved a square without its guide")
        layers[col]+=1
        local goal=target(col,layers[col])
        assert((job.cf.Position-goal.Position).Magnitude<.001 and rotationError(job.cf,goal)<.01,
            "Stack skipped a layer or changed the saved orientation")
        assert(moved[job.guid]==1 and job.guid~="unit1" and job.guid~="unit2","Reused a spare or moved a base")
    end
    assert(layers[1]==15 and layers[2]==15 and checkSpots().count==30,"Expected two complete stacks of 15")
    for guid,obj in pairs(objects) do
        if not moved[guid] then assert(obj:GetPivot()==start[guid],"An unselected spare moved") end
    end
    tap(2)
    tap()
    assert(#place.calls==2 and #move.calls==43 and #parts==30,"Reordered completed layers or changed the save")

    -- The remaining 30 loose squares can form a new custom row. The owner
    -- supplies its first anchor, so the tool must prepare the second base
    -- before the next guide. Keep the selected saved layout unchanged.
    local seed
    local protected={}
    for guid,obj in pairs(objects) do
        if moved[guid] or guid=="unit1" or guid=="unit2" then protected[guid]=obj:GetPivot()
        else seed=obj end
    end
    local cf=origin*CFrame.new(-25,baseY,30)*rotation
    pose(seed,cf)
    local character=mock.new("Model","Character",workspace)
    player.Character=character
    local humanoid=mock.new("Humanoid","Humanoid",character)
    humanoid.FloorMaterial,humanoid.Health=Enum.Material.WoodPlanks,100
    mock.new("Part","HumanoidRootPart",character).CFrame=cf*CFrame.new(0,3.3,0)
    local foot=mock.new("Part","LeftFoot",character)
    foot.CFrame,foot.Size=cf*CFrame.new(0,.8,0),Vector3.new(1,1,1)
    repair.sell.mode.Activated.Fire()
    assert(repair.sell.custom,"Standing mode unavailable")
    action=repair.stackButton
    assert(action.Visible~=false and action.Text=="MOVE PODIUMS","Guest move control unavailable")
    tap(3)
    assert(not armed and #place.calls==2 and #move.calls==43,"Offered a third column without enough loose spares")
    preview(2,true)
    repair.sell.button.Activated.Fire()
    assert(#place.calls==2 and #move.calls==43,"Stack Sell Area confirmed a Move Podiums preview")
    stop()
    preview(2,true)
    local other=origin*CFrame.new(-22,baseY,-4)
    character.HumanoidRootPart.CFrame=other*CFrame.new(0,3.3,0)
    foot.CFrame=other*CFrame.new(0,.8,0)
    tap()
    assert(not armed and #place.calls==2 and #move.calls==43,"Confirmed a stack after stepping off the seed")
    character.HumanoidRootPart.CFrame=cf*CFrame.new(0,3.3,0)
    foot.CFrame=cf*CFrame.new(0,.8,0)
    preview(2,true)
    local confirmLabel=action.Text
    updatePlotRows(true)
    assert(action.Text==confirmLabel,"Plot refresh cancelled the guest move confirmation")
    assert(#targetMarks==2 and #panelMarks==29,"Expected two guides and 29 spares")
    for _,job in ipairs(armed.stacks.jobs) do
        assert(not protected[job.row.guid] and job.row.object~=seed,"Recycling a completed stack or the new anchor")
    end
    tap()
    assert(#place.calls==4 and #move.calls==72 and #arrivals==4,status.Text.." | "..detail.Text)
    assert(seed:GetPivot()==cf and #parts==30,"Changed the new anchor or the selected blueprint")
    for guid,prior in pairs(protected) do
        assert(objects[guid]:GetPivot()==prior,"Took a spare from the previous stack")
    end
    local counts={1,0}
    for n=29,#order do
        local job=order[n]
        local rel=cf:ToObjectSpace(origin*job.cf)
        local col=1+math.round(rel.X/7.75)
        assert(counts[col] and math.abs(rel.X-(col-1)*7.75)<.001 and math.abs(rel.Z)<.001
            and math.abs(rel.Y-counts[col]*.75)<.001 and rotationError(rel,CFrame.identity)<.01,
            "Custom row did not follow the selected bottom square")
        counts[col]+=1
    end
    assert(counts[1]==15 and counts[2]==15,"Custom row incomplete")
    print("Guest multi-stack checks passed")
end
