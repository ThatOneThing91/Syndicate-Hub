-- Exercise capture, save/load, destination scanning and the build order together.
do
    local function slab(parent,guid,y)
        local m=mock.new("Model","Floor",parent,{GUID=guid,Category="Floors",ItemId="32",Storey=0})
        m.CFrame=CFrame.new(3,y,-6)
        m.Size=Vector3.new(12,.5,8)
        return m
    end
    local function reload(bp)
        return assert(getBPfromText(Http:JSONEncode(bp)))
    end
    local function check(expected)
        local bp=reload(assert(capture(mock.plot)))
        local byGuid={}
        for i,p in ipairs(bp.parts) do
            assert(p.finishGuid and not byGuid[p.finishGuid],"unexpected trim or duplicate piece")
            byGuid[p.finishGuid]=i
        end
        assert(#bp.parts==expected,"expected "..expected.." pieces, captured "..#bp.parts)
        local _,count=reconcile(bp,plotFrame(mock.plot),scene(mock.plot))
        assert(count==expected,"destination scan disagrees with capture")
        return bp,byGuid
    end

    -- Roblox permits sibling instances with the same name.
    mock.clear()
    slab(mock.new("Folder","Floors",mock.plot),"ground",-.25)
    slab(mock.new("Folder","Floors",mock.plot),"upper",14.75)
    local bp,index=check(2)
    assert(bp.parts[index.ground].lv==0 and bp.parts[index.upper].lv==1)
    local order=orderedTargets(bp,1)
    assert(#order==1 and order[1]==index.upper,"F2 must select the second folder's slab")

    -- A level root can itself carry the only usable identity and transform.
    mock.clear()
    local root=slab(mock.plot,"direct",14.75)
    root.Name="Floor2"
    local tile=mock.new("Part","Tile",root)
    tile.CFrame,tile.Size=root.CFrame,root.Size
    bp,index=check(1)
    assert(index.direct and bp.parts[1].kind=="Floor" and bp.parts[1].lv==1)

    -- The group's aggregate box is not a third placeable object.
    mock.clear()
    local group=mock.item("258",CFrame.new(0,10,0),"group","Shapes",Vector3.new(28,12,22),"Shapes")
    group.Name="ShapeGroup"
    group:SetAttribute("GroupId","group")
    slab(group,"nested",14.75)
    local member=mock.new("Model","Trim",group,{GUID="member",Category="Shapes",ItemId="260",
        GroupId="group",Storey=1})
    member.CFrame=CFrame.new(2,16,-6)
    bp,index=check(2)
    assert(index.nested and index.member and not index.group)
    assert(bp.parts[index.nested].kind=="Floor" and bp.parts[index.nested].lv==1)
    assert(bp.parts[index.member].kind=="Item" and bp.parts[index.member].grouped)

    -- Shape decks use their box to determine elevation but retain the item pivot.
    -- Add the fixture first so raw capture order cannot substitute for build order.
    mock.clear()
    local fixture=mock.item("91",CFrame.new(0,16,0),"fixture","Outdoor")
    fixture:SetAttribute("Storey",1)
    local deck=mock.item("258",CFrame.new(3,7,0),"deck","Shapes",Vector3.new(30,.5,20))
    deck.boundsCf=CFrame.new(0,14.75,0)
    deck:SetAttribute("Storey",0)
    bp,index=check(2)
    local p=bp.parts[index.deck]
    assert(p.kind=="Item" and p.category=="Shapes" and p.id=="258" and p.lv==1)
    assert(unpackCf(p.cf)==deck.CFrame and unpackCf(p.cf)*unpackCf(p.boundsOffset)==deck.boundsCf)
    p.lv=0 -- simulate an existing save with the stale tag
    bp=reload(bp)
    assert(bp.parts[index.deck].lv==1 and bp.parts[index.deck].cf[2]==7)
    order=orderedTargets(bp)
    assert(#order==2 and order[1]==index.deck and order[2]==index.fixture,
        "place the shape deck before its fixture")
    deck.boundsCf=CFrame.new(33,14.75,0)
    local state=snapshot(bp,mock.plot,plotFrame(mock.plot),{held={}})
    assert(state.count==0 and state.issues[index.deck].reason=="deck position"
        and state.issues[index.fixture].kind=="blocked","wrong platform bounds should hold fixtures")

    mock.clear()
    mock.floorFolder="Structures"
    mock.item("Roof_Hip",CFrame.new(0,18,0),"roof","Roofs",Vector3.new(12,6,8),"Structures")
    mock.item("233",CFrame.new(0,10,0),"trim","Structural",nil,"Structures")
    slab(mock.plot.Structures,"deck",14.75)
    bp,index=check(3)
    assert(bp.parts[index.deck].kind=="Floor" and bp.parts[index.roof].kind=="Roof"
        and bp.parts[index.trim].kind=="Item","shared floor folders contain other kinds, too")

    -- A thin floor can sit slightly below or above a storey plane.
    -- Correct only the stale tag. Never move the actual saved geometry.
    mock.clear()
    local floors=mock.new("Folder","Structures",mock.plot)
    local heights={14.69,29,45.45,59.75}
    for level,y in ipairs(heights) do
        local obj=slab(floors,"thin"..level,y)
        obj.Size=Vector3.new(12,.075,8)
    end
    bp,index=check(4)
    for level in ipairs(heights) do
        local part=bp.parts[index["thin"..level]]
        assert(part.lv==level,"stale native floor tag at F"..(level+1))
        part.lv=0
    end
    bp=reload(reload(bp))
    for level,y in ipairs(heights) do
        local part=bp.parts[index["thin"..level]]
        assert(part.lv==level and math.abs(part.cf[2]-y)<.001,"loading changed floor height")
    end
end

-- Delayed streaming during Copy and platform-only repair before fixtures.
do
    mock.clear()
    local function button(text)
        for _,b in ipairs(win:GetChildren()) do
            if b:IsA("TextButton") and b.Text==text then return b end
        end
        error("missing button "..text)
    end
    selectedPlot=mock.plot.Name
    local lamp=mock.item("15",CFrame.new(0,13.5,0),"lamp","Lights")
    lamp:SetAttribute("Storey",0)
    local fixture=mock.item("16",CFrame.new(3,16,0),"chair")
    fixture:SetAttribute("Storey",0)
    local cf=CFrame.new(0,14.75,0)*CFrame.Angles(math.pi/2,0,0)
    local size=Vector3.new(15,20,.5)
    mock.onWait=function()
        if mock.time<.5 then return end
        mock.onWait=nil
        local group=mock.item("40",CFrame.identity,"group","Shapes")
        group:SetAttribute("GroupGUID","group")
        local platform=mock.item("41",cf,"platform","Shapes",size)
        platform.Parent=group
        platform:SetAttribute("Storey",0)
    end
    button("COPY PLOT").Activated.Fire()
    assert(current and #current.parts==3 and not checking,"streamed deck must reach the new copy")
    assert(floorButtons[1].Text:find("Deck 1") and floorButtons[1].Text:find("2 parts"))
    mock.clear()
    local floors=mock.remote("PlaceFloor")
    local items=mock.remote("PlaceItem")
    pasteButton.Activated.Fire()
    pasteButton.Activated.Fire()
    assert(not busy and not armed and #floors.calls==0 and #items.calls==2,status.Text)
    for _,call in ipairs(items.calls) do
        assert(call[1]=="41" and call[7]==size and call[8]==1,"a refused deck must hold both fixtures")
    end
    local state=checkSpots()
    assert(state.count==0 and floorButtons[1].Text:find("0/1"))
    for i,p in ipairs(current.parts) do
        if p.id~="41" then assert(state.issues[i].kind=="blocked") end
    end
    mock.clear()
    local pending
    items=mock.remote("PlaceItem",function(id,category,pivot,a,b,grid,dims,lv)
        if id=="41" then
            assert(lv==1 and dims==size and pivot==cf)
            pending=mock.time+1.1
        else
            assert(not pending and ((id=="16" and lv==1) or (id=="15" and lv==0)))
            mock.item(id,pivot,"d"..id,category):SetAttribute("Storey",0)
        end
    end)
    mock.onWait=function()
        if pending and mock.time>=pending then
            mock.item("41",cf,"newPlatform","Shapes",size):SetAttribute("Storey",0)
            pending=nil
        end
    end
    floorButtons[1].Activated.Fire()
    assert(armed and #items.calls==0 and detail.Text:find("1 platform"))
    floorButtons[1].Activated.Fire()
    assert(#items.calls==1 and floorButtons[1].Text:find("1/1"),status.Text)
    pasteButton.Activated.Fire()
    pasteButton.Activated.Fire()
    assert(#items.calls==3 and checkSpots().count==3,status.Text)
    print("Plot Studio capture 4.4 checks passed")
end
