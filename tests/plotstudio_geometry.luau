-- Run after plotstudio_mock.luau and PlotStudio.lua in the same Luau chunk.
do
    mock.clear()
    local function check(bp,expected,reason)
        local rows=scene(mock.plot)
        local matched,count,links,issues=reconcile(bp,plotFrame(mock.plot),rows)
        assert(count==expected,("expected %d matches, got %d"):format(expected,count))
        if reason then
            assert(issues[1] and issues[1].kind=="off" and issues[1].reason==reason,reason)
        end
        return links,issues
    end

    -- Capture the pivot relative to a rotated plot and preserve its separate box.
    mock.plot:SetAttribute("RotationY",90)
    mock.plot:SetAttribute("OriginX",100)
    local localCf=CFrame.new(4,1,-3)*CFrame.Angles(0,.4,0)
    local pivot=plotFrame(mock.plot)*localCf
    local shelf=mock.item("114",pivot,"shelf","Shelves",nil,"Shelves")
    shelf.boundsCf=pivot*CFrame.new(12,0,0)
    local saved=assert(capture(mock.plot))
    local piece=saved.parts[1]
    assert(#saved.parts==1 and piece.kind=="Item")
    assert((unpackCf(piece.boundsOffset).Position-Vector3.new(12,0,0)).Magnitude<.001)
    mock.plot:SetAttribute("RotationY",0)
    mock.plot:SetAttribute("OriginX",0)
    shelf:PivotTo(localCf)
    check(saved,1)
    shelf:PivotTo(localCf+Vector3.new(.25,0,0))
    check(saved,0,"position")
    shelf:PivotTo(localCf*CFrame.Angles(math.pi,0,0)) -- same RightVector, upside down
    check(saved,0,"rotation")
    shelf:PivotTo(localCf)
    shelf.Size=Vector3.new(2,2.25,2)
    check(saved,0,"size")
    shelf.Size=Vector3.new(2,2,2)
    shelf:SetAttribute("Storey",1)
    check(saved,0,"storey")
    shelf:SetAttribute("Storey",0)
    piece.kind="Floor"
    piece.cf=packCf(shelf.boundsCf)
    piece.boundsOffset=nil
    assert(normalizeBlueprint(saved)==1 and piece.legacyBounds)
    check(saved,1) -- pivot outside the neighborhood of the legacy box

    mock.clear()
    local wall=mock.item("5",CFrame.identity,"wall","Walls",nil,"Structures")
    wall:SetAttribute("WallCFrame",CFrame.identity)
    wall:SetAttribute("WallLength",80)
    local plan=assert(capture(mock.plot))
    wall:SetAttribute("WallCFrame",CFrame.Angles(0,math.pi,0))
    check(plan,1)
    wall:SetAttribute("WallCFrame",CFrame.Angles(math.pi,0,0))
    check(plan,0,"rotation")
    wall:SetAttribute("WallCFrame",CFrame.Angles(0,math.rad(.5),0))
    check(plan,0,"wall ends")

    mock.clear()
    local a=mock.item("258",CFrame.identity,"a","Shapes")
    local b=mock.item("258",CFrame.new(.15,0,0),"b","Shapes")
    local pair=assert(capture(mock.plot))
    a:PivotTo(CFrame.new(.08,0,0)) -- the only match for the second slot
    b:PivotTo(CFrame.new(-.09,0,0))
    local links=check(pair,2)
    assert(links[1]==b and links[2]==a,"assign distinct objects to overlapping tolerances")
    b:Destroy()
    check(pair,1)
    a:PivotTo(CFrame.new(.5,0,0))
    local _,issues=check(pair,0)
    assert(issues[1].kind=="ambiguous" and issues[2].kind=="ambiguous")
    pair.parts[2]=nil
    mock.item("258",CFrame.new(1,0,0),"c","Shapes")
    _,issues=check(pair,0)
    assert(issues[1].kind=="ambiguous","two nearby items cannot identify one repair")
    mock.clear()
    -- Synthetic large build with repeated item IDs and two distinct fault types.
    local frames={}
    for i=1,595 do
        local cf=CFrame.new((i%28)*3-40,1,math.floor(i/28)*3-35)*CFrame.Angles(0,math.rad(90*(i%4)),0)
        frames[i]=mock.item(tostring(i%8),cf,"guid"..i)
    end
    local bp=capture(mock.plot)
    for i=1,32 do frames[i]:Destroy() end
    for i=33,62 do frames[i]:PivotTo(frames[i].CFrame*CFrame.new(.25,0,0)) end
    local _,n,_,issues=reconcile(bp,plotFrame(mock.plot),scene(mock.plot))
    local missing,off=0,0
    for _,issue in pairs(issues) do
        if issue.kind=="off" then off+=1 end
        if issue.kind=="missing" then missing+=1 end
    end
    print(n,"matches",missing,"missing",off,"off")
    assert(n==533 and missing==32 and off==30)
    mock.clear()
    print("Plot Studio geometry checks passed")
end
