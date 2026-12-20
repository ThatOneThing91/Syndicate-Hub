-- The V4.4 log had five absent panels, three undersized arrivals and a
-- light waiting on #294. Simulate acceptance of sized ceiling requests.
do
    mock.clear()
    mock.plot:SetAttribute("OriginX",122)
    mock.plot:SetAttribute("RotationY",35)
    local origin=plotFrame(mock.plot)
    local y=14.9525146484375
    local saved={format="plotcopier-1",name="Plot5_20261219_2224",
        plotRelativeFloors=true,storeyHeight=15,parts={}}
    local wrong={[248]=true,[308]=true,[312]=true}
    local expected={}
    for _,row in ipairs({
        -- Source index, local X/Z, width/depth
        {248,40,-40,20,20},
        {263,25,17.5000305,10,75},
        {279,55,-42.499939,10,14.999998},
        {280,55,-27.499969,10,15},
        {281,44.999878,17.5000305,30,75},
        {294,-5,2.5,50,105},
        {308,25,-39.999969,10,20},
        {312,45,-24.999969,10,10},
    }) do
        local n,x,z,w,d=table.unpack(row)
        local cf=CFrame.new(x,y,z)
        table.insert(saved.parts,{kind="Item",id="40",category="Ceilings",lv=1,deck=true,
            cf=packCf(cf),boundsOffset=packCf(CFrame.identity),size={w,.075,d}})
        if wrong[n] then
            mock.item("40",origin*CFrame.new(x,15.22509765625,z),"bad"..n,
                "Ceilings",Vector3.new(4,.45,4),"Structures"):SetAttribute("Storey",1)
        else
            expected[n]={cf=origin*cf,w=w,d=d}
        end
    end
    local lamp=CFrame.new(0,12.9454345703125,-26)
    table.insert(saved.parts,{kind="Item",id="214",category="Lights",lv=0,
        cf=packCf(lamp),boundsOffset=packCf(CFrame.identity),size={2,4,2}})
    current=assert(getBPfromText(Http:JSONEncode(saved)))
    local items=mock.remote("PlaceItem",function(id,cat,cf)
        mock.item(id,cf,"fixture",cat,Vector3.new(2,4,2)):SetAttribute("Storey",0)
    end)
    local panels=mock.remote("PlaceFloor",function(id,cat,cf,w,d,a,b,lv)
        for n,p in pairs(expected) do
            if (cf.Position-p.cf.Position).Magnitude<.002 and cf.RightVector:Dot(p.cf.RightVector)>.99999
                and math.abs(w-p.w)<.002 and math.abs(d-p.d)<.002 and id=="40" and cat=="Ceilings"
                and a==nil and b==nil and lv==0 then
                mock.item(id,cf,"fixed"..n,cat,Vector3.new(w,.075,d),"Structures"):SetAttribute("Storey",lv)
                expected[n]=nil
                break
            end
        end
    end)
    local before=checkSpots()
    assert(before.count==0 and before.issues[9].kind=="blocked","lamp needs the large ceiling")
    assert(#panelMarks==3 and table.concat(logs,"\n"):find("waiting on this piece: 1"))
    for _,mark in ipairs(panelMarks) do assert(mark.Adornee:GetAttribute("GUID"):find("bad")) end
    floorButtons[1].Activated.Fire()
    assert(#panelMarks==0)
    assert(armed and #panels.calls==0 and #items.calls==0,"floor preview must be read-only")
    floorButtons[1].Activated.Fire()
    assert(#panels.calls==5 and next(expected)==nil and #items.calls==0,status.Text)
    local repaired=checkSpots()
    assert(repaired.count==5 and repaired.issues[9].kind=="missing","release lamp after #294 verifies")
    pasteButton.Activated.Fire()
    pasteButton.Activated.Fire()
    assert(#items.calls==1 and items.calls[1][1]=="214" and items.calls[1][2]=="Lights")
    assert((items.calls[1][3].Position-(origin*lamp).Position).Magnitude<.002)
    local result=checkSpots()
    assert(result.count==6 and #panels.calls==5,"do not stack replacements over wrong-sized arrivals")
    for _,i in ipairs({1,7,8}) do
        local issue=result.issues[i]
        assert(issue and (issue.kind=="off" or issue.kind=="blocked"),"keep reporting the three conflicts")
    end
    -- Simulate the player clearing just those conflicts in build mode.
    for _,mark in ipairs(panelMarks) do mark.Adornee:Destroy() end
    for _,i in ipairs({1,7,8}) do
        local p=current.parts[i]
        expected[i]={cf=origin*unpackCf(p.cf),w=p.size[1],d=p.size[3]}
    end
    pasteButton.Activated.Fire()
    pasteButton.Activated.Fire()
    assert(#panels.calls==8 and #items.calls==1 and checkSpots().count==9)

    -- Keep grid-snapped positions visible as mismatches, not duplicates.
    mock.clear()
    current={format="plotcopier-1",name="Grid",parts={}}
    for i,s in ipairs({
        {"Outdoor","237",-29.10022,-64.59982,-28.99994,-64.49997},
        {"Lights","218",-57.79993,51.09998,-57.74994,51.00006},
        {"Outdoor","237",-29.09998,-55.14990,-29,-55.25003},
    }) do
        current.parts[i]={kind="Item",category=s[1],id=s[2],lv=0,
            cf=packCf(CFrame.new(s[3],.125,s[4])),size={2,2,2}}
        mock.item(s[2],CFrame.new(s[5],.125,s[6]),"snap"..i,s[1])
    end
    local positions=checkSpots()
    local _,snaps=table.concat(logs,"\n"):gsub("snapped to 0%.25 grid","")
    assert(snaps==3 and positions.count==0 and #panelMarks==0)
    for i=1,3 do assert(positions.issues[i].kind=="off") end
    print("Plot Studio logged panels passed")
end
