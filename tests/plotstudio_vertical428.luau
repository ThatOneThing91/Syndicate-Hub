-- Save 17, Plot3. The reported unassigned palm is five studs below
-- #1958, but was also holding #1995 more than 18 studs away.
do
    mock.clear()
    mock.plot.Name="Plot3"
    mock.plot:SetAttribute("RotationY",90)
    mock.plot:SetAttribute("OriginY",0) -- put the five-stud gap across two bucket boundaries
    local origin=plotFrame(mock.plot)
    local size={8.11092,7.54553,8.04399}
    local desired=CFrame.new(62.3642578125,7.88427734375,-55.297943115234375)
    local actual=CFrame.new(62.25006103515625,2.88427734375,-55.250030517578125)
    local other=CFrame.new(63.81689453125,5.31591796875,-36.964202880859375)
    local function palm(cf)
        return {kind="Item",category="Outdoor",id="205",lv=0,size=size,cf=packCf(cf)}
    end
    local function arrive(cf,guid)
        local obj=mock.item("205",origin*cf,guid,"Outdoor",Vector3.new(table.unpack(size)))
        obj:SetAttribute("Storey",0)
        return obj
    end
    local parts={palm(desired),palm(other)}
    local bp={format="plotcopier-1",name="17",storeyHeight=15,parts=parts}
    local progress=readProgress(bp,mock.plot)
    progress.attempts={["1"]=2,["2"]=1}
    local function scan() return snapshot(bp,mock.plot,origin,progress) end
    local tree=arrive(actual,"palm")
    local s=scan()
    assert(s.count==0 and s.issues[1].kind=="off" and s.issues[1].row.object==tree)
    assert(math.abs(s.issues[1].vertical-5)<.001 and s.issues[1].uniqueGuid)
    assert(s.issues[2].kind=="missing","one palm must not hold both spots")
    -- An exact match wins, and does not count twice.
    parts[3]=palm(actual)
    s=scan()
    assert(s.count==1 and s.matched[3] and s.issues[1].kind=="missing")
    parts[3]=palm(desired+Vector3.new(0,1,0))
    s=scan()
    assert(s.issues[1].kind=="ambiguous" and s.issues[3].kind=="ambiguous")
    parts[3]=nil
    local twin=arrive(actual+Vector3.new(0,.5,0),"second")
    assert(scan().issues[1].kind=="ambiguous","do not choose between two candidate palms")
    twin:SetAttribute("GUID","palm")
    local function held()
        local issue=scan().issues[1]
        assert(issue.kind=="blocked" and issue.unassigned and not issue.row,issue.kind)
    end
    held()
    twin:Destroy()
    tree:SetAttribute("GroupId","group")
    held()
    tree:SetAttribute("GroupId",nil)
    tree:SetAttribute("Storey",1)
    held()
    tree:SetAttribute("Storey",0)
    tree.Size=Vector3.new(4,4,4)
    held()
    tree.Size=Vector3.new(table.unpack(size))
    tree:PivotTo(origin*actual*CFrame.Angles(0,math.pi/2,0))
    held()
    tree:PivotTo(origin*(actual+Vector3.new(-.3,0,0)))
    held()
    tree:PivotTo(origin*(actual+Vector3.new(0,-3,0)))
    held()
    tree:PivotTo(origin*actual)
    bp.storeyHeight=8
    held()
    bp.storeyHeight=15
    tree:PivotTo(origin*desired)
    s=scan()
    assert(s.count==1 and s.matched[1] and s.issues[2].kind=="missing")
    print("Vertical outdoor checks passed")
end
