-- V4.4 lost the reason for an unresolved link. Its loose test accepted
-- both of these walls even though the second is well clear of the door.
do
    local target=CFrame.new(-.0001220703125,5.074951171875,-50)
    local function wall(guid,z)
        local cf=plotFrame(mock.plot)*CFrame.new(0,7.5,z)
        local obj=mock.item("5",cf,guid,"Walls",Vector3.new(20,15,.5),"Structures")
        obj:SetAttribute("WallCFrame",cf)
        obj:SetAttribute("WallLength",20)
        return obj
    end
    local function door(cf,guid)
        return mock.item("14",cf,guid,"Doors",Vector3.new(6,10,.6),"Structures")
    end
    mock.clear()
    mock.plot:SetAttribute("RotationY",30)
    wall("src-other",-49.1)
    wall("src-host",-50)
    door(plotFrame(mock.plot)*target,"src-door")
    local bp=assert(capture(mock.plot))
    bp.parts[3].wallIndex=nil
    bp.parts[3].wallUnresolved=true
    mock.clear()
    current=assert(getBPfromText(Http:JSONEncode(bp)))
    local other,_,d=table.unpack(current.parts)
    mock.plot:SetAttribute("RotationY",-45)
    local dst=wall("host",-50)
    local ordinary=mock.remote("PlaceItem")
    local insert=mock.remote("PlaceWindow",function(id,cat,cf,guid)
        assert(id=="14" and cat=="Doors" and guid=="host")
        door(cf,"placed"):SetAttribute("WallGUID",guid)
    end)
    local function blocked()
        local state=checkSpots()
        assert(state.issues[3].kind=="blocked",status.Text)
    end
    blocked() -- second wall has not arrived
    local extra=wall("extra",-49.1)
    extra.Size=Vector3.new(20,15,1.5)
    blocked() -- thickened destination wall
    extra.Size=Vector3.new(20,15,.5)
    extra:SetAttribute("GUID","host")
    blocked() -- duplicate host GUID
    extra:SetAttribute("GUID","extra")
    other.size[3]=1.5
    blocked() -- thick saved wall, even if destination is thinner
    other.size[3]=.5
    d.wallReason="ambiguous source wall"
    blocked()
    d.wallReason="conflicting source wall link"
    blocked()
    d.wallReason=nil
    local offset=d.boundsOffset
    d.boundsOffset=nil
    blocked()
    d.boundsOffset=packCf(CFrame.new(0,0,.08))
    blocked() -- off-plane door
    d.boundsOffset=packCf(CFrame.Angles(0,.1,0))
    blocked() -- swung door
    d.boundsOffset=offset
    local cf=dst:GetAttribute("WallCFrame")
    dst:SetAttribute("WallCFrame",cf*CFrame.new(0,0,.05))
    blocked() -- wall matched the normal tolerance but is no longer flush
    dst:SetAttribute("WallCFrame",cf)
    assert(#insert.calls==0 and #ordinary.calls==0)
    assert(checkSpots().issues[3].wall.object==dst)
    paste()
    paste()
    assert(#insert.calls==1 and #ordinary.calls==0 and checkSpots().count==3,status.Text)
    assert(d.wallUnresolved and not d.wallIndex,"do not overwrite a saved link")
    paste()
    assert(not armed and #insert.calls==1)
    -- One wall by itself cannot explain the old failure. Only accept an
    -- exact, unobstructed manual repair with a confirmed destination link.
    local placed=checkSpots().links[3]
    placed:Destroy()
    extra:Destroy()
    table.remove(current.parts,1)
    assert(checkSpots().issues[2].kind=="blocked")
    paste()
    paste()
    assert(#insert.calls==1 and #ordinary.calls==0)
    local manual=door(plotFrame(mock.plot)*target,"manual")
    manual.Parent=dst
    assert(checkSpots().issues[2].kind=="blocked")
    manual:SetAttribute("WallGUID","src-host")
    assert(checkSpots().issues[2].kind=="blocked")
    manual:SetAttribute("WallGUID","host")
    manual.boundsCf=manual.CFrame*CFrame.new(0,0,.25)
    assert(checkSpots().issues[2].kind=="blocked")
    manual.boundsCf=manual.CFrame
    local solid=mock.new("Part","Wall",dst)
    solid.CFrame=cf
    solid.Size=Vector3.new(8,15,.5)
    assert(checkSpots().issues[2].reason:find("solid wall"))
    solid:Destroy()
    assert(checkSpots().count==2)
    paste()
    assert(not armed and #insert.calls==1 and #ordinary.calls==0)
    print("Plot Studio legacy door checks passed")
end
