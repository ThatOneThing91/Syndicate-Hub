-- Synthetic editor examples exercise the adapter, not a live server contract.
do
    local function setup()
        mock.clear()
        disarm()
        selectedBase=nil
        cancel=false
        sessionProgress={}
        game.PlaceId=123
        local p={kind="Item",category="Furniture",id="101",lv=0,
            cf=packCf(CFrame.new(14,1,7)),boundsOffset=packCf(CFrame.identity),
            size={2,2,2},finishGuid="source"}
        current={format="plotcopier-1",name="test",created=1234,parts={p}}
        return p
    end
    local function sample()
        local function event(name,...)
            local values={}
            for i,v in ipairs({...}) do values[i]={index=i,value=v} end
            return {remote=name,args={argumentCount=#values,values=values}}
        end
        local cf={type="CFrame",components=packCf(CFrame.new(-4,1,0))}
        return {schema="plotstudio-diagnostic-1",player={userId=42},placeId=123,ownTargetVerified=true,
            targetPlot={objects={{kind="Item",category="Furniture",cframe=cf,
                attributes={GUID="example",Storey=0}}}},
            capturedRemoteCalls={event("BeginMoveItem","example"),event("CancelMoveItem","example"),
                event("BeginMoveItem","example"),event("MoveItem","example",cf,{type="nil"},.25,0)}}
    end
    local function enable(fn)
        local report=sample()
        writefile(folder.."/plotstudio_diagnostic.json",Http:JSONEncode(report))
        local begin=mock.remote("BeginMoveItem")
        local cancelEvent=mock.remote("CancelMoveItem")
        local move=mock.remote("MoveItem",fn)
        assert(getProfile())
        return move,begin,cancelEvent
    end
    local function run()
        paste()
        assert(armed,"first press must preview")
        paste()
        assert(not armed and not busy and not status.Text:find("error"),status.Text)
    end
    local p=setup()
    local target=unpackCf(p.cf)
    local obj=mock.item(p.id,target+Vector3.new(.25,0,0),"destination")
    local event=mock.remote("PlaceItem")
    local movement,begin=enable(function(id,cf,empty,grid,level)
        assert(id=="destination" and empty==nil and grid==.25 and level==0)
        obj:PivotTo(cf)
    end)
    assert(checkSpots().issues[1].kind=="off")
    assert(#event.calls+#movement.calls+#begin.calls==0 and not armed)
    run()
    assert(#event.calls==0 and #movement.calls==1 and begin.calls[1][1]=="destination")
    assert(obj.CFrame==target and checkSpots().count==1)
    obj:SetAttribute("Color",Color3.new(.3,.6,.9))
    p.color={.3,.6,.9}
    syncFinishes()
    assert(status.Text:find("No verifiable color/material changes"))
    paste()
    assert(not armed and #movement.calls==1 and #event.calls==0)

    -- A solitary rejected request still gets a temporary placement, then a
    -- move of that exact new destination GUID. Preserve rotation and offset.
    p=setup()
    mock.plot:SetAttribute("RotationY",90)
    mock.floor.CFrame=mock.floor.CFrame*CFrame.Angles(0,math.pi/2,0)
    p.cf=packCf(CFrame.new(15,0,10)*CFrame.Angles(0,.8,0))
    p.boundsOffset=packCf(CFrame.new(0,1,0))
    target=plotFrame(mock.plot)*unpackCf(p.cf)
    local obstacle=mock.item("202",CFrame.new(0,1,0),"old")
    event=mock.remote("PlaceItem",function(id,cat,cf)
        if cf==target then return end
        obj=mock.item(id,cf,"staged",cat)
        obj.boundsCf=cf*unpackCf(p.boundsOffset)
    end)
    movement=enable(function(id,cf) if id=="staged" then obj:PivotTo(cf) end end)
    run()
    assert(#event.calls==2 and #movement.calls==1 and obj.CFrame==target,status.Text)
    assert((event.calls[2][3].Position-obstacle.CFrame.Position).Magnitude>2)
    assert(checkSpots().count==1 and #scene(mock.plot)==2)

    -- A direct placement which lands a grid step off must move, never re-buy.
    p=setup()
    event=mock.remote("PlaceItem",function(id,cat,cf) obj=mock.item(id,cf*CFrame.new(.25,0,0),"new") end)
    movement=enable(function(id,cf) obj:PivotTo(cf) end)
    run()
    assert(#event.calls==1 and #movement.calls==1 and checkSpots().count==1)

    -- A unique new item can snap well beyond the normal search radius.
    p=setup()
    event=mock.remote("PlaceItem",function(id,cat,cf)
        obj=mock.item(id,cf*CFrame.new(-9,0,0),"snapped")
    end)
    movement=enable(function(id,cf) if id=="snapped" then obj:PivotTo(cf) end end)
    run()
    assert(#event.calls==1 and #movement.calls==1 and checkSpots().count==1)

    -- Stage accepted, move refused. Re-read the saved checkpoint and repair
    -- the stranded piece without submitting a third placement request.
    p=setup()
    local accept=false
    local undo
    event=mock.remote("PlaceItem",function(id,cat,cf)
        if cf~=unpackCf(p.cf) then obj=mock.item(id,cf,"retry") end
    end)
    movement,begin,undo=enable(function(id,cf)
        if accept and id=="retry" then obj:PivotTo(cf) end
    end)
    run()
    assert(#event.calls==2 and #movement.calls==1 and #undo.calls==1 and checkSpots().count==0)
    sessionProgress={}
    accept=true
    run()
    assert(#event.calls==2 and #movement.calls==2 and checkSpots().count==1)

    -- STOP before the first staged scan. The new session has only the spot,
    -- not the destination GUID. Recover the one matching piece there.
    p=setup()
    event=mock.remote("PlaceItem",function(id,cat,cf)
        if cf~=unpackCf(p.cf) then
            obj=mock.item(id,cf,"interrupted")
            cancel=true
        end
    end)
    movement=enable(function(id,cf) if id=="interrupted" then obj:PivotTo(cf) end end)
    run()
    assert(#event.calls==2 and #movement.calls==0 and status.Text:find("STOPPED"))
    sessionProgress={}
    run()
    assert(#event.calls==2 and #movement.calls==1 and checkSpots().count==1)

    -- Neither placement appeared. A later explicit repair can proceed after
    -- waiting for the missing temporary copy, without an infinite hold.
    p=setup()
    accept=false
    event=mock.remote("PlaceItem",function(id,cat,cf)
        if accept then mock.item(id,cf,"finally") end
    end)
    movement=enable()
    run()
    assert(#event.calls==2 and checkSpots().issues[1].kind=="pending")
    accept=true
    run()
    assert(#event.calls==3 and checkSpots().count==1 and #movement.calls==0)

    -- Late success and a second copy must be called out, never both moved.
    p=setup()
    event=mock.remote("PlaceItem",function(id,cat,cf)
        if cf~=unpackCf(p.cf) then
            mock.item(id,cf,"surplus")
            mock.item(id,unpackCf(p.cf),"late")
        end
    end)
    movement=enable()
    run()
    assert(status.Text:find("Unexpected arrival") and #movement.calls==0)
    assert(checkSpots().extras[1])

    -- Old shelf captures used the center of the box, not the pivot.
    p=setup()
    p.boundsOffset=nil
    p.legacyBounds=true
    event=mock.remote("PlaceItem",function(id,cat,cf)
        obj=mock.item(id,cf,"legacy")
        obj.boundsCf=cf*CFrame.new(3,0,0)
    end)
    movement=enable(function(id,cf) obj:PivotTo(cf) end)
    run()
    assert(#event.calls==1 and #movement.calls==1 and obj.boundsCf==unpackCf(p.cf))

    -- Delayed replication and loss of ownership during a wait.
    p=setup()
    event=mock.remote("PlaceItem")
    movement=enable()
    mock.onWait=function()
        if mock.time>=1 and #scene(mock.plot)==0 then mock.item(p.id,unpackCf(p.cf),"late") end
    end
    run()
    assert(#event.calls==1 and #movement.calls==0 and checkSpots().count==1)
    p=setup()
    event=mock.remote("PlaceItem")
    movement=enable()
    mock.onWait=function() mock.plot:SetAttribute("OwnerUserId",999) end
    run()
    assert(#event.calls==1 and #movement.calls==0 and status.Text:find("ownership"))
    p=setup()
    event=mock.remote("PlaceItem")
    movement=enable()
    mock.onWait=function() cancel=true end
    run()
    assert(#event.calls==1 and #movement.calls==0 and status.Text:find("STOPPED"))

    -- A temporarily empty small plot must not cause duplicate orders.
    p=setup()
    local verified=table.clone(p)
    verified.cf=packCf(CFrame.new(-10,1,4))
    table.insert(current.parts,verified)
    obj=mock.item(p.id,unpackCf(verified.cf),"already")
    event=mock.remote("PlaceItem")
    movement=enable()
    mock.onWait=function() obj:Destroy() end
    run()
    assert(#event.calls==1 and #movement.calls==0 and status.Text:find("lost objects"))

    -- A later batch should skip an item already filled by the previous batch.
    p=setup()
    for i=2,8 do
        local part=table.clone(p)
        part.id=tostring(i)
        part.cf=packCf(CFrame.new(i*4,1,-5))
        table.insert(current.parts,part)
    end
    event=mock.remote("PlaceItem",function(id,cat,cf)
        mock.item(id,cf,"placed"..id)
        if id=="7" then mock.item("8",unpackCf(current.parts[8].cf),"early") end
    end)
    run()
    assert(#event.calls==7 and checkSpots().count==8)

    -- Two indistinguishable neighbors, wrong size, and non-movable categories.
    p=setup()
    mock.item(p.id,CFrame.new(13,1,7),"left")
    mock.item(p.id,CFrame.new(15,1,7),"right")
    event=mock.remote("PlaceItem")
    movement=enable()
    run()
    assert(#event.calls+#movement.calls==0 and checkSpots().issues[1].kind=="ambiguous")
    p=setup()
    mock.item(p.id,unpackCf(p.cf),"large",p.category,Vector3.new(2,4,2))
    event=mock.remote("PlaceItem")
    movement=enable()
    run()
    assert(#event.calls+#movement.calls==0)
    p=setup()
    p.category="Windows"
    event=mock.remote("PlaceItem")
    movement=enable()
    run()
    assert(#event.calls==1 and #movement.calls==0 and not stageSpot(mock.plot,CFrame.identity,p,{}))
    p=setup()
    mock.floor.Size=Vector3.new(1,1,1)
    event=mock.remote("PlaceItem")
    movement=enable()
    run()
    assert(#event.calls==1 and #movement.calls==0)
    p=setup()
    local car=mock.new("Part","Vehicle",workspace)
    mock.query=function() return {car} end
    assert(not stageSpot(mock.plot,CFrame.identity,p,{}))
    car:Destroy()

    -- Missing or unsupported movement evidence keeps direct paste available.
    p=setup()
    movement=mock.remote("MoveItem")
    event=mock.remote("PlaceItem")
    run()
    assert(#event.calls==1 and #movement.calls==0)
    local report=sample()
    report.capturedRemoteCalls[4].args.values[3].value="unrecognized"
    writefile(folder.."/plotstudio_diagnostic.json",Http:JSONEncode(report))
    assert(not getProfile())
    print("Plot Studio repair checks passed")
end
