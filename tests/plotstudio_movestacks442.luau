-- Own plot, no diagnostic. The selected save also contains a valid stack,
-- but the player's feet should select a different anchor for MOVE PODIUMS.
do
    mock.clear()
    local plot=mock.plot
    plot.Name="Plot2"
    plot:SetAttribute("OriginX",230)
    plot:SetAttribute("OriginY",11.5)
    plot:SetAttribute("OriginZ",-100)
    plot:SetAttribute("RotationY",35)
    local origin=plotFrame(plot)
    mock.floor.CFrame=origin*CFrame.new(0,-.5,0)
    mock.gridSteps={1,.5,.25}
    local module=mock.new("ModuleScript","BuildState",RS.Modules)
    local owner=player
    local editorMoves,editorGuides=0,0
    local editor={isOpen=true,GetBuildOwner=function() return owner end}
    function editor.FireBuildEvent(event,...)
        if event.Name=="MoveItem" then editorMoves+=1 end
        if event.Name=="PlaceItem" then editorGuides+=1 end
        event:FireServer(...)
    end
    local originalRequire=require
    require=function(m)
        if m==module then return editor end
        return originalRequire(m)
    end

    local size=Vector3.new(7.6,.6,10.05)
    local box,slot=CFrame.new(0,0,-1.225),CFrame.new(0,.3,0)
    local face=CFrame.Angles(0,-math.pi/2,0)
    local seedCf=origin*CFrame.new(12,.375,28)*face
    local color=Color3.new(.3,.15,.12)
    local function pose(obj,cf)
        obj:PivotTo(cf)
        obj.boundsCf=cf*box
        obj.PlatformTop.CFrame=obj.boundsCf
        obj.SnapPoint1.WorldCFrame=cf*slot
    end
    local function podium(guid,cf,id,rgb)
        local obj=mock.item(id or "124",cf,guid,"Shelves",size,"Shelves")
        obj.Name=id=="114" and "Wooden Large Floor Podium" or "Modern Large Floor Podium"
        obj:SetAttribute("Storey",0)
        local top=mock.new("Part","PlatformTop",obj)
        top.Size,top.Color,top.Material=size,rgb or color,{Name="Metal"}
        mock.new("Attachment","SnapPoint1",obj,{SlotWidth=6.5,SlotDepth=6.5})
        pose(obj,cf)
        return obj
    end
    local seed=podium("anchor",seedCf)
    local protected={}
    local function reserve(obj)
        protected[obj]=obj:GetPivot()
    end
    reserve(seed)
    reserve(podium("a-wood",origin*CFrame.new(-36,.375,0),"114"))
    reserve(podium("a-other-color",origin*CFrame.new(-24,.375,0),"124",Color3.new(.8,.9,.1)))
    -- These have the same appearance and type but are already stacked.
    reserve(podium("a-stack-bottom",origin*CFrame.new(-12,.375,0)))
    reserve(podium("a-stack-top",origin*CFrame.new(-12,1.125,0)))
    local loose={}
    local function sparePosition(i)
        return origin*CFrame.new(-36+12*((i-1)%7),.375,-35+15*math.floor((i-1)/7))
    end
    for i=1,14 do
        local guid="loose-"..i
        loose[guid]=podium(guid,sparePosition(i))
    end
    local saved={name="17",created=442,format="plotcopier-1",storeyHeight=15,parts={}}
    for i=1,15 do
        local cf=CFrame.new(-28,.375+.75*(i-1),28)*face
        saved.parts[i]={kind="Item",category="Shelves",id="124",name=seed.Name,
            cf=packCf(cf),boundsOffset=packCf(box),lv=0,size={7.6,.6,10.05}}
    end
    current,selectedBase=saved,"memory:17"
    library[selectedBase]={bp=saved,label="17"}
    local char=mock.new("Model","Character",workspace)
    player.Character=char
    local root=mock.new("Part","HumanoidRootPart",char)
    local foot=mock.new("Part","LeftFoot",char)
    foot.Size=Vector3.new(.9,1,1)
    local humanoid=mock.new("Humanoid","Humanoid",char)
    humanoid.Health,humanoid.FloorMaterial=100,Enum.Material.Metal
    local function stand(cf)
        root.CFrame=cf*CFrame.new(0,3.3,0)
        foot.CFrame=cf*CFrame.new(0,.8,0)
    end

    local guides={}
    local places=mock.remote("PlaceItem",function(id,cat,cf,_,_,_,dimensions,lv)
        if id~="258" or cat~="Shapes" or lv~=0 then return end
        local cube=mock.item(id,cf,"guide-"..(#guides+1),cat,dimensions,"Shapes")
        cube.Name="Basic Cube"
        cube:SetAttribute("Storey",lv)
        table.insert(guides,cube)
    end)
    local reject=false
    local moves=mock.remote("MoveItem",function(id,cf)
        if not reject and loose[id] then pose(loose[id],cf) end
    end)
    local function tap()
        local b=repair.stackButton
        assert(b and b.Visible~=false and b:IsDescendantOf(win),"MOVE PODIUMS hidden on the owner's plot")
        b.Activated.Fire()
        assert(not busy,"Move tool left the build locked")
    end
    local function preview()
        local p,m=#places.calls,#moves.calls
        tap()
        assert(#places.calls==p and #moves.calls==m,"Preview made an edit")
        assert(armed,status.Text.." | "..detail.Text)
        updatePlotRows(true)
        assert(repair.stackButton.Text:find("CONFIRM"),"Move confirmation was lost on refresh")
    end
    local function stop()
        for _,b in ipairs(win:GetDescendants()) do
            if b.Text=="STOP" then b.Activated.Fire();assert(not armed);return end
        end
        error("Missing STOP")
    end
    repair.sell.count.Text="1"
    updatePlotRows(true)
    stand(origin*CFrame.new(37,0,37))
    tap()
    assert(not armed and #places.calls==0 and #moves.calls==0,"Fell back to the saved stack without an anchor")
    stand(seedCf)
    local last=loose["loose-14"]
    local shelves=last.Parent
    last.Parent=nil
    tap()
    assert(not armed and #places.calls==0 and #moves.calls==0,"Filled a shortage with a mismatched or stacked square")
    last.Parent=shelves
    editor.isOpen=false
    tap()
    assert(not armed and #places.calls==0 and #moves.calls==0,"Armed a move with Build closed")
    editor.isOpen=true
    -- Switching from a purchase preview must start a new move preview.
    repair.sell.button.Activated.Fire()
    assert(armed and repair.sell.button.Text=="CONFIRM STACKS" and #places.calls==0)
    editor.isOpen=false
    tap()
    assert(not armed and #places.calls==0 and #moves.calls==0,"Closed Build allowed moves")
    editor.isOpen=true
    preview()
    assert((detail.Text.." "..status.Text):lower():find("cost"),"Missing guide cost warning")
    repair.sell.button.Activated.Fire()
    assert(#places.calls==0 and #moves.calls==0,"Purchase and move confirmations were mixed up")
    stop()
    preview()
    pose(last,last.CFrame*CFrame.new(1,0,0))
    tap()
    assert(#places.calls==0 and #moves.calls==0,"Stale spare accepted")
    pose(last,sparePosition(14))
    stop()
    preview()
    pose(seed,seedCf*CFrame.new(12,0,0))
    tap()
    assert(#places.calls==0 and #moves.calls==0,"Used a stale bottom square")
    pose(seed,seedCf)
    stop()
    preview()
    owner=mock.new("Player","AnotherBuilder",Players)
    owner.UserId=99
    tap()
    assert(#places.calls==0 and #moves.calls==0,"Editor changed owner before confirmation")
    owner=player
    stop()
    preview()
    tap()
    assert(#places.calls==1 and #guides==1 and #moves.calls==14,status.Text.." | "..detail.Text)
    assert(editorMoves==14 and editorGuides==1,"Orders did not use the active editor")
    local guide=guides[1]
    local at=guide.CFrame:PointToObjectSpace((seedCf*slot).Position)
    assert(math.abs(math.max(math.abs(at.X),math.abs(at.Z))-.5)<.01,"Guide missed the selling center")
    assert(guide.Size.Y>=11.099 and guide.CFrame.Y-guide.Size.Y*.5<=seedCf.Y-.29 and
        guide.CFrame.Y+guide.Size.Y*.5>=seedCf.Y+10.79,"Guide does not cover all 15 layers")
    local moved={}
    for i,call in ipairs(moves.calls) do
        local guid=call[1]
        assert(loose[guid] and not moved[guid],"Moved the anchor, a protected podium or the same spare twice")
        moved[guid]=true
        local cf=loose[guid]:GetPivot()
        local target=seedCf+Vector3.new(0,.75*i,0)
        assert((target.Position-cf.Position).Magnitude<.001 and rotationError(target,cf)<.01,
            "Stack did not follow the square underfoot from bottom to top")
    end
    for obj,prior in pairs(protected) do assert(obj:GetPivot()==prior,"Moved a protected square") end
    assert(current==saved and selectedBase=="memory:17" and #saved.parts==15,"Changed the selected save")
    tap()
    assert(#places.calls==1 and #moves.calls==14,"Repeated a finished stack")

    -- A refused move must not buy another square or continue above the gap.
    stop()
    for i=1,14 do pose(loose["loose-"..i],sparePosition(i)) end
    current,selectedBase=nil,nil
    reject=true
    preview()
    tap()
    assert(#places.calls==1 and #moves.calls==15 and editorMoves==15,status.Text.." | "..detail.Text)
    assert(#guides==1 and guide.Parent,"Replaced or removed an existing guide")
    -- The upper square of a partial stack still belongs to the original
    -- column. Only the twelve empty layers above it may receive moves.
    reject=false
    local second,third=loose["loose-1"],loose["loose-2"]
    pose(second,seedCf+Vector3.new(0,.75,0))
    pose(third,seedCf+Vector3.new(0,1.5,0))
    stand(third.CFrame)
    preview()
    assert(#panelMarks==12,"Already placed squares must stay put")
    tap()
    assert(#places.calls==1 and #moves.calls==27,status.Text.." | "..detail.Text)
    assert((third:GetPivot().Position-seedCf.Position).Y==1.5 and repair.stack.last.complete)
    stand(seedCf+Vector3.new(0,10.5,0)+seedCf.RightVector*2)
    tap()
    assert(not armed and status.Text:find("already complete") and #moves.calls==27 and #places.calls==1,status.Text)
    print("Owner move stack checks passed")
end
