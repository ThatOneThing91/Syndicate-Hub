-- Copy a rectangular deck without closing the adjacent stair void.
do
    local function reset()
        mock.clear()
        disarm()
        selectedBase=nil
        cancel=false
        sessionProgress={}
        mock.plot:SetAttribute("RotationY",32)
        mock.plot:SetAttribute("OriginX",101)
    end
    local function add(cf,w,d,guid)
        local obj=mock.item("32",cf,guid,"Floors",Vector3.new(w,.5,d),"Floors")
        obj:SetAttribute("Storey",1)
        return obj
    end
    local function run()
        paste()
        assert(armed,"repair requires a preview")
        paste()
        assert(not busy and not armed and not status.Text:find("error"),status.Text)
    end
    reset()
    local origin=plotFrame(mock.plot)
    local target=origin*CFrame.new(0,14.75,0)*CFrame.Angles(0,.28,0)
    add(target,80,60,"source"):SetAttribute("Material","Brick")
    -- No slab saved to the right of this 80 x 60 rectangle.
    current=assert(capture(mock.plot))
    reset()
    local bought={}
    local function receive(id,cat,cf,w,d,_,_,level)
        assert(id=="32" and cat=="Floors" and level==1)
        if w>40 or d>40 then return end
        local pos=target:PointToObjectSpace(cf.Position)
        assert(math.abs(pos.X)+w/2<=40.001 and math.abs(pos.Z)+d/2<=30.001 and math.abs(pos.Y)<.001)
        for _,prev in ipairs(bought) do
            assert(math.abs(prev.x-pos.X)+.01>=(prev.w+w)/2 or
                math.abs(prev.z-pos.Z)+.01>=(prev.d+d)/2,"new tile overlaps previous one")
        end
        table.insert(bought,{x=pos.X,z=pos.Z,w=w,d=d})
        add(cf,w,d,"piece"..#bought)
    end
    local event=mock.remote("PlaceFloor",receive)
    assert(checkSpots().count==0 and #event.calls==0)
    run()
    assert(#event.calls==5 and #bought==4 and checkSpots().count==1,status.Text)
    paste()
    assert(not armed and #event.calls==5,"completed tile set must survive rescan")
    -- Every tile gets its own destination finish.
    local mat=mock.remote("MaterialItem",function(id,material)
        for _,row in ipairs(scene(mock.plot)) do
            if row.guid==id then row.object:SetAttribute("Material",material) end
        end
    end)
    syncFinishes()
    assert(#mat.calls==4 and status.Text:find("4/4"),status.Text)

    -- Existing coverage must survive an interrupted run and a fresh session.
    reset()
    bought={}
    event=mock.remote("PlaceFloor",function(...)
        receive(...)
        if #bought==1 then cancel=true end
    end)
    run()
    assert(#bought==1 and checkSpots().issues[1].kind=="partial")
    sessionProgress={}
    run()
    assert(#bought==4 and #event.calls==5 and checkSpots().count==1)
    -- Whole slab arrives during the settle period. No alternative tile is due.
    reset()
    local waiting
    event=mock.remote("PlaceFloor",function() waiting=true end)
    mock.onWait=function()
        if waiting and mock.time>2.01 then
            add(target,80,60,"delayed")
            waiting=false
        end
    end
    run()
    assert(#event.calls==1 and checkSpots().count==1)
    add(target*CFrame.new(-20,0,-10),40,40,"late-tile")
    local overlapping=checkSpots()
    assert(overlapping.count==0 and overlapping.issues[1].kind=="blocked")
    run()
    assert(#event.calls==1,"a conflicting late tile cannot trigger another purchase")
    reset()
    current.parts[2]=table.clone(current.parts[1])
    event=mock.remote("PlaceFloor",function() add(target,80,60,"whole") end)
    run()
    assert(#event.calls==1 and checkSpots().count==1,"never stack the same requested rectangle")
    current.parts[2]=nil
    -- A rejected first tile must stop that slab, with no false successes.
    reset()
    event=mock.remote("PlaceFloor")
    run()
    assert(#event.calls==2 and checkSpots().count==0)
    -- Keep a pre-existing half. It is offset far beyond the item spot radius.
    reset()
    add(target*CFrame.new(-20,0,0),40,60,"old-half")
    bought={{x=-20,z=0,w=40,d=60}}
    event=mock.remote("PlaceFloor",receive)
    run()
    assert(#event.calls==2 and checkSpots().count==1)
    -- Never build over a shifted, conflicting or differently angled floor.
    reset()
    add(target*CFrame.new(-20.25,0,0),40,60,"shifted")
    event=mock.remote("PlaceFloor")
    run()
    assert(#event.calls==0 and checkSpots().count==0)
    reset()
    add(target*CFrame.Angles(0,.3,0),12,12,"angled")
    event=mock.remote("PlaceFloor")
    run()
    assert(#event.calls==0)
    reset()
    mock.lockedLevel=1
    event=mock.remote("PlaceFloor")
    run()
    assert(#event.calls==0 and checkSpots().issues[1].reason:find("locked"))
    print("Plot Studio deck repair checks passed")
end
