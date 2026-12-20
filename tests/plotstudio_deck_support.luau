-- A missing deck must hold both the fountain above and lamps attached below.
do
    local deckSize=Vector3.new(18,.5,12)
    local center=CFrame.new(0,14.75,0)
    local function slab(cf,guid,size)
        local obj=mock.item("32",cf,guid,"Floors",size or deckSize,"Structures")
        obj:SetAttribute("Storey",1)
        return obj
    end
    local function fixtures(prefix)
        local fountain=mock.item("501",CFrame.new(-3,16,0),prefix.."pool","Outdoor",Vector3.new(8,2,8))
        local lamp=mock.item("502",CFrame.new(4,13.5,0),prefix.."lamp","Lights",Vector3.new(2,2,2))
        fountain:SetAttribute("Storey",1)
        lamp:SetAttribute("Storey",1)
    end
    local function loadDestination()
        current=assert(getBPfromText(Http:JSONEncode(assert(capture(mock.plot)))))
        mock.clear()
        sessionProgress={}
        selectedBase=nil
        disarm()
    end
    local function repair()
        paste()
        assert(armed,"first press must preview the repair")
        paste()
        assert(not armed and not busy and not status.Text:find("error"),status.Text)
    end
    local function checkHeld()
        local result=checkSpots()
        assert(result.count==0,"floating fixtures must not count as correct")
        for i,p in ipairs(current.parts) do
            if p.kind=="Item" then
                assert(result.issues[i].kind=="blocked",p.category.." must wait for its deck")
            end
        end
    end

    mock.clear()
    slab(center,"source-deck")
    fixtures("source-")
    loadDestination()
    assert(#current.parts==3)
    local refused=mock.remote("PlaceFloor")
    local items=mock.remote("PlaceItem")
    repair()
    assert(#refused.calls>0 and #items.calls==0,"do not buy fixtures after an unconfirmed floor")
    checkHeld()
    fixtures("existing-")
    checkHeld()
    slab(center,"restored-deck")
    assert(checkSpots().count==3,"existing fixtures become valid once their support arrives")
    paste()
    assert(not armed and #items.calls==0,"never stack replacements on existing fixtures")

    -- A quarter turn with swapped width and depth describes the same rectangle.
    mock.clear()
    slab(center,"source")
    loadDestination()
    local rotated=slab(center*CFrame.Angles(0,math.pi/2,0),"rotated",
        Vector3.new(deckSize.Z,deckSize.Y,deckSize.X))
    local floors=mock.remote("PlaceFloor")
    assert(checkSpots().count==1,"equivalent horizontal slab should match")
    paste()
    assert(not armed and #floors.calls==0,"do not stack a second slab")
    rotated.Size=deckSize
    assert(checkSpots().count==0,"a quarter turn without swapping dimensions changes the footprint")

    -- A snapped slab must not suppress a retry for a separate empty rectangle.
    mock.clear()
    for _,x in ipairs({-30,0,30}) do slab(center*CFrame.new(x,0,0),"source"..x) end
    loadDestination()
    local tries={[-30]=0,[0]=0,[30]=0}
    local floorEvent=mock.remote("PlaceFloor",function(id,category,cf)
        local x=cf.Position.X
        tries[x]+=1
        if x==-30 then
            slab(cf*CFrame.new(.25,0,0),"snapped")
        elseif x==0 then
            slab(cf,"confirmed")
        elseif tries[x]==2 then
            slab(cf,"retry")
        end
    end)
    repair()
    assert(tries[-30]==1 and tries[0]==1,"do not stack on a shifted or confirmed slab")
    assert(tries[30]==2 and #floorEvent.calls==4,"give the unrelated missing slab a second attempt")
    assert(checkSpots().count==2,"only the quarter-stud shift should remain unresolved")
    print("Plot Studio deck support checks passed")
end
