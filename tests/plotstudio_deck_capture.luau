-- Mixed structural folders and a pivot offset on a rotated plot.
do
    mock.clear()
    mock.plot:SetAttribute("RotationY",35)
    mock.plot:SetAttribute("OriginX",120)
    local origin=plotFrame(mock.plot)
    local root=mock.new("Folder","Structures",mock.plot)
    local group=mock.new("Model","Upper deck",root,{GUID="group"})
    local size=Vector3.new(12,.5,8)
    local pivot=CFrame.new(-8,14.75,2)*CFrame.Angles(0,math.pi/2,0)
    local offset=CFrame.new(2,0,-4)*CFrame.Angles(0,-math.pi/2,0)
    local slab=mock.item("32",origin*pivot,"deck","Structural",size,"Structures")
    slab.boundsCf=origin*pivot*offset
    slab.Parent=group
    mock.item(32,origin*CFrame.new(0,14.75,0),"ceiling","Ceilings",size,"Structures").Parent=group
    local floor=mock.new("Part","Floor",root,{GUID="floor"})
    floor.CFrame,floor.Size=origin*CFrame.new(12,14.75,0),size
    mock.item("32",origin*CFrame.new(20,1,0),"shelf","Shelves",nil,"Shelves")
    mock.item("88",origin*CFrame.new(0,13,0),"trim","Ceilings",nil,"Ceilings")
    mock.item("90",origin*CFrame.new(0,16,4),"rail","Railings",nil,"Railings")

    local bp=assert(getBPfromText(Http:JSONEncode(assert(capture(mock.plot)))))
    local rows={}
    for _,p in ipairs(bp.parts) do rows[p.finishGuid]=p end
    assert(#bp.parts==6 and not rows.group,"keep each slab, skip the parent and retain railings")
    for _,key in ipairs({"deck","ceiling","floor"}) do
        assert(rows[key].kind=="Floor" and rows[key].lv==1,key)
    end
    for _,key in ipairs({"shelf","trim","rail"}) do assert(rows[key].kind=="Item",key) end
    local _,count=reconcile(bp,origin,scene(mock.plot))
    assert(count==6,"all reloaded pieces must still match")

    -- V4.1 saved this slab as a Structural item. Recover its box once.
    local old=rows.deck
    old.kind,old.category,old.cf,old.boundsOffset="Item","Structural",packCf(pivot),packCf(offset)
    local migrated=assert(getBPfromText(Http:JSONEncode(bp)))
    migrated=assert(getBPfromText(Http:JSONEncode(migrated)))
    local _,matched=reconcile(migrated,origin,scene(mock.plot))
    assert(matched==6,"migration must preserve slab center and orientation on reload")
    current={format="plotcopier-1",name="no-slabs",parts={rows.rail}}
    selectedBase=nil
    assert(checkSpots().count==1 and detail.Text:find("no saved floor slabs"),detail.Text)
    paste()
    assert(not armed and status.Text:find("no saved floor slabs"),status.Text)
    print("Plot Studio deck capture checks passed")
end
