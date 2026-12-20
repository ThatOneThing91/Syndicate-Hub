-- Parallel storefronts, including the near-center Doors 14 placement from the report.
do
    local function wall(guid,z)
        local cf=plotFrame(mock.plot)*CFrame.new(0,7.5,z)
        local w=mock.item("5",cf,guid,"Walls",Vector3.new(20,15,.5),"Structures")
        w:SetAttribute("WallCFrame",cf)
        w:SetAttribute("WallLength",20)
        return w
    end
    local function door(cf,guid)
        return mock.item("14",cf,guid,"Doors",Vector3.new(6,10,.6),"Structures")
    end
    local function reload()
        local bp=assert(getBPfromText(Http:JSONEncode(assert(capture(mock.plot)))))
        for i,p in ipairs(bp.parts) do
            if p.category=="Doors" then return bp,i,p end
        end
        error("missing door")
    end

    -- The farther wall is within one stud but has a measurable air gap.
    mock.clear()
    mock.plot:SetAttribute("RotationY",30)
    wall("source-other",-49.1)
    wall("source-host",-50)
    local target=CFrame.new(-.000122,5.075,-50)
    door(plotFrame(mock.plot)*target,"source-door")
    local bp,index,d=reload()
    assert(not d.wallUnresolved and bp.parts[d.wallIndex].finishGuid=="source-host")
    mock.clear()
    current=bp
    mock.plot:SetAttribute("RotationY",-45)
    local other=wall("other",-49.1)
    local host=wall("host",-50)
    local items=mock.remote("PlaceItem")
    local inserts=mock.remote("PlaceWindow",function(id,cat,cf,guid)
        assert(id=="14" and cat=="Doors" and guid=="host")
        door(cf,"placed"):SetAttribute("WallGUID",guid)
    end)
    other.Size=Vector3.new(20,15,1.5)
    assert(checkSpots().issues[index].kind=="blocked","a thickened wall can obstruct the insert")
    other.Size=Vector3.new(20,15,.5)
    paste()
    paste()
    assert(#inserts.calls==1 and #items.calls==0 and checkSpots().count==3,status.Text)

    -- Preserve real ambiguity, swung doors and conflicting references across reloads.
    mock.clear()
    local w=wall("first",-50)
    local second=wall("second",-49.7)
    local opening=door(target,"door")
    bp,index,d=reload()
    assert(d.wallUnresolved and supportPlan(bp).openings[index].reason=="ambiguous source wall")
    second:Destroy()
    opening.Parent=w
    opening.boundsCf=target*CFrame.new(2,0,2)
    bp,index,d=reload()
    assert(d.wallUnresolved and supportPlan(bp).openings[index].reason:find("door closed"))
    opening.boundsCf=target
    opening:SetAttribute("WallGUID","other")
    bp,index,d=reload()
    assert(d.wallUnresolved and supportPlan(bp).openings[index].reason:find("conflicting"))
    d.wallReason=nil -- earlier saves lost the original cause
    assert(supportPlan(bp).openings[index].reason:find("recapture"))
    print("Plot Studio door checks passed")
end
