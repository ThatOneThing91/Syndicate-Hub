-- Replay the three observed 8 x .3 x 8 arrivals. For the five other
-- rectangles the log omitted the blocker positions, so simulate offsets
-- beyond the two-stud search radius while retaining horizontal overlap.
do
    mock.clear()
    mock.plot:SetAttribute("OriginX",122)
    mock.plot:SetAttribute("OriginY",1700)
    mock.plot:SetAttribute("RotationY",35)
    local origin=plotFrame(mock.plot)
    local base={format="plotcopier-1",name="Plot5_20261219_2224",
        plotRelativeFloors=true,storeyHeight=15,parts={}}
    local expected,existing={},{}
    local oldSize=Vector3.new(8,.3,8)
    for _,row in ipairs({
        -- Source index, target X/Z, width, depth, existing X/Z
        {248,40,-40,20,20,40,-39.999939},
        {263,25,17.5000305,10,75,25,25},
        {279,55,-42.499939,10,14.999998,55,-45},
        {280,55,-27.499969,10,15,55,-25},
        {281,44.999878,17.5000305,30,75,40,15},
        {294,-5,2.5,50,105,-10,-5},
        {308,25,-39.999969,10,20,25.000061,-40.000031},
        {312,45,-24.999969,10,10,45,-25},
    }) do
        local n,x,z,w,d,oldX,oldZ=table.unpack(row)
        local target=CFrame.new(x,14.9525146484375,z)
        table.insert(base.parts,{kind="Item",id="40",category="Ceilings",lv=1,
            cf=packCf(target),boundsOffset=packCf(CFrame.identity),size={w,.075,d},deck=true})
        expected[n]={cf=origin*target,w=w,d=d}
        local cf=origin*CFrame.new(oldX,15.22509765625,oldZ)
        local obj=mock.item("40",cf,"old"..n,"Ceilings",oldSize,"Structures")
        obj:SetAttribute("Storey",1)
        existing[obj]=cf
        assert(cf.Y-oldSize.Y/2-(expected[n].cf.Y+.075/2)>.08,"fixture must have vertical clearance")
    end
    current=assert(getBPfromText(Http:JSONEncode(base)))
    local items=mock.remote("PlaceItem")
    local panels=mock.remote("PlaceFloor",function(id,category,cf,w,d,a,b,lv)
        assert(id=="40" and category=="Ceilings" and a==nil and b==nil and lv==0)
        for n,p in pairs(expected) do
            if (cf.Position-p.cf.Position).Magnitude<.002 and cf.RightVector:Dot(p.cf.RightVector)>.99999
                and math.abs(w-p.w)<.002 and math.abs(d-p.d)<.002 then
                mock.item(id,cf,"new"..n,category,Vector3.new(w,.075,d),"Structures"):SetAttribute("Storey",lv)
                expected[n]=nil
                return
            end
        end
        error("unexpected duplicate or incorrect ceiling placement")
    end)
    assert(checkSpots().count==0,"the raised items cannot support the saved deck")
    local function f2() floorButtons[1].Activated.Fire() end
    f2()
    assert(armed and #panels.calls==0,"F2 must preview free space below the raised objects: "..status.Text)
    f2()
    assert(not armed and #panels.calls==8 and not next(expected),status.Text)
    assert(checkSpots().count==8 and #scene(mock.plot)==16)
    f2()
    pasteButton.Activated.Fire()
    assert(not armed and #panels.calls==8 and #items.calls==0,"no repeat orders")
    for obj,cf in pairs(existing) do
        assert(obj:IsDescendantOf(mock.plot) and obj.CFrame==cf and obj.Size==oldSize,
            "the original objects must remain untouched")
    end
    print("Plot Studio clearance checks passed")
end

-- Intersecting geometry still wins over a matching item ID. Exercise
-- centered, off-center, tipped, partly tiled and rejected deliveries.
do
    local y=14.9525146484375
    local raised=15.22509765625
    local function reset()
        mock.clear()
        sessionProgress={}
        selectedBase=nil
        disarm()
        cancel=false
        current=assert(getBPfromText(Http:JSONEncode({
            format="plotcopier-1",name="Locks",plotRelativeFloors=true,storeyHeight=15,
            parts={{kind="Item",category="Ceilings",id="40",size={50,.075,105},
                cf=packCf(CFrame.new(-5,y,2.5)),lv=1}}
        })))
    end
    local function f2() floorButtons[1].Activated.Fire() end
    local function extra(cf,guid)
        local o=mock.item("40",cf,guid,"Ceilings",Vector3.new(8,.3,8),"Structures")
        o:SetAttribute("Storey",1)
        return o
    end
    for _,cf in ipairs({
        CFrame.new(-5,15.1,2.5),                 -- real intersection
        CFrame.new(-1,15.15,2.5),                -- only 0.01 studs of air
        CFrame.new(-1,raised,2.5)*CFrame.Angles(.08,0,0), -- low edge clips
    }) do
        reset()
        local obj=extra(cf,"bad")
        local event=mock.remote("PlaceFloor")
        local state=checkSpots()
        assert(state.count==0 and state.issues[1].blocker.object==obj)
        assert(#panelMarks==1 and panelMarks[1].FillColor==COLORS.red)
        assert(table.concat(logs,"\n"):find("blocker Ceilings 40") and table.concat(logs,"\n"):find("vertical gap"))
        f2()
        assert(not armed and #event.calls==0)
    end

    reset()
    extra(CFrame.new(-5,raised,2.5),"separate")
    mock.item("40",CFrame.new(-17.5,y,2.5),"half","Ceilings",Vector3.new(25,.075,105),"Structures")
    local partial=checkSpots()
    assert(partial.issues[1].kind=="partial" and #panelMarks==1 and panelMarks[1].FillColor~=COLORS.red)
    assert(detail.Text:find("Amber") and table.concat(logs,"\n"):find("vertical gap 0.0851"))
    local event=mock.remote("PlaceFloor",function(id,cat,cf,w,d)
        assert(cf.X-w*.5>=-5.001 and cf.X+w*.5<=20.001,"tiles must remain in the uncovered half")
        mock.item(id,cf,"part"..cf.Z,cat,Vector3.new(w,.075,d),"Structures")
    end)
    -- The rectangle spans X=-30..20. Its uncovered half starts at -5.
    f2()
    f2()
    assert(checkSpots().count==1 and #event.calls==3,status.Text)

    -- A fresh bad panel cannot be silently ignored as pre-existing geometry.
    -- Check again after restarting with a persisted progress file.
    for _,hasGuid in ipairs({true,false}) do
        reset()
        local cf=CFrame.new(-1,raised,2.5)
        local old=extra(cf,"old")
        local bad
        local request=mock.remote("PlaceFloor",function()
            bad=extra(cf,hasGuid and "new" or nil)
        end)
        f2()
        f2()
        assert(#request.calls==1 and status.Text:find("Paused at ceiling"),status.Text)
        sessionProgress={}
        local state=checkSpots()
        assert(state.issues[1].kind=="off" or state.issues[1].kind=="blocked")
        f2()
        assert(not armed and #request.calls==1,"no second order after malformed arrival")
        bad:Destroy()
        assert(checkSpots().issues[1].kind=="missing" and old.Parent,"retained earlier object must not lock repair")
    end
    print("Plot Studio panel guards passed")
end
