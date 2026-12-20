-- The model pivot and the visible footprint are different frames. Apply
-- the measured -1.225 offset along local Z, including across plot rotations.
local function testSellingFrames()
    mock.clear()
    disarm()
    local offset=CFrame.new(0,0,-1.225)
    local size=Vector3.new(7.6,.6,10.05)
    local function yaw(degrees)
        return CFrame.Angles(0,math.rad(degrees),0)
    end
    local function samePose(a,b)
        return (a.Position-b.Position).Magnitude<.001 and
            a.RightVector:Dot(b.RightVector)>.999999 and a.UpVector:Dot(b.UpVector)>.999999
    end
    local function setOrigin(x,y,z,degrees)
        mock.plot:SetAttribute("OriginX",x)
        mock.plot:SetAttribute("OriginY",y-.5)
        mock.plot:SetAttribute("OriginZ",z)
        mock.plot:SetAttribute("RotationY",degrees)
        mock.floor.CFrame=CFrame.new(x,y-.5,z)*yaw(degrees)
        return CFrame.new(x,y,z)*yaw(degrees)
    end
    local function podium(guid,cf)
        local obj=mock.item("114",cf,guid,"Shelves",size,"Shelves")
        obj.Name="Wooden Large Floor Podium"
        obj:SetAttribute("Storey",0)
        obj.boundsCf=cf*offset
        return obj
    end
    local localA=CFrame.new(-27.5,.375,-13.5)*yaw(90)
    local localB=CFrame.new(-30.75,.42517,-28.5)*yaw(180)
    local source=setOrigin(177,1700,-70,35)
    podium("source-A",source*localA)
    podium("source-B",source*localB)
    local bp=assert(capture(mock.plot))
    bp.name="Podium-frames"
    current=assert(getBPfromText(Http:JSONEncode(bp)))
    local ai,bi
    for i,p in ipairs(current.parts) do
        assert(samePose(unpackCf(p.boundsOffset),offset),"capture dropped the local offset")
        if samePose(unpackCf(p.cf),localA) then ai=i end
        if samePose(unpackCf(p.cf),localB) then bi=i end
    end
    assert(ai and bi and ai~=bi and #current.parts==2,"rotated source capture changed the two saved frames")
    mock.clear()
    local dest=setOrigin(-301,88,640,-90)
    local a=podium("dest-A",dest*localA)
    local b=podium("dest-B",dest*localB)
    local remote=mock.remote("PlaceItem",function(id,category,cf)
        assert(id=="114" and category=="Shelves")
        assert(samePose(cf,dest*localB),"request shifted the pivot or lost its saved facing")
        b=podium("replacement-B",cf)
    end)
    local exact=checkSpots()
    assert(exact.count==2 and exact.links[ai]==a and exact.links[bi]==b)
    local function conflict(label)
        local state=checkSpots()
        assert(state.count==1 and state.links[ai]==a and not state.matched[bi],label.." was accepted")
        local issue=assert(state.issues[bi])
        assert(issue.kind=="off" and issue.row.object==b,label.." was mistaken for an empty spot")
        paste()
        paste()
        assert(#remote.calls==0 and b:IsDescendantOf(mock.plot),label.." caused a duplicate purchase")
    end
    b:PivotTo(dest*localB*yaw(90))
    conflict("wrong pivot rotation")
    b:PivotTo(dest*localB)
    b.boundsCf=b.CFrame*CFrame.new(0,0,1.225)
    conflict("matching pivot, reversed box offset")
    b.boundsCf=b.CFrame*offset*yaw(180)
    conflict("matching pivot and center, wrong box facing")
    b.boundsCf=b.CFrame*offset
    assert(checkSpots().count==2)
    b:Destroy()
    assert(checkSpots().issues[bi].kind=="missing")
    paste()
    assert(#remote.calls==0,"preview purchased a podium")
    paste()
    local repaired=checkSpots()
    assert(#remote.calls==1 and repaired.count==2 and repaired.links[ai]==a and repaired.links[bi]==b)
    local boxA=dest:ToObjectSpace(a.boundsCf)
    local boxB=dest:ToObjectSpace(b.boundsCf)
    assert(samePose(boxA,CFrame.new(-28.725,.375,-13.5)*yaw(90)))
    assert(samePose(boxB,CFrame.new(-30.75,.42517,-27.275)*yaw(180)))
    paste()
    paste()
    assert(#remote.calls==1,"a confirmed podium was reordered")
    -- Selling points have their own frame inside the model. A correct
    -- bounding box cannot establish that the attachment still faces forward.
    local slotOffset=CFrame.new(.25,.3,-.75)*yaw(90)
    local function addSlot(guid,cf)
        local obj=podium(guid,cf)
        local body=mock.new("Part","Deck",obj)
        body.CFrame=obj.boundsCf
        body.Size=size
        local point=mock.new("Attachment","SnapPoint1",body,{SlotWidth=6.5,SlotDepth=6.5})
        local function setPoint(localPose)
            point.WorldCFrame=cf*localPose
            point.WorldPosition=point.WorldCFrame.Position
            point.CFrame=body.CFrame:ToObjectSpace(point.WorldCFrame)
        end
        setPoint(slotOffset)
        return obj,setPoint
    end
    mock.clear()
    disarm()
    source=setOrigin(-120,88,-71,35)
    addSlot("source-slot",source*localA)
    local template=assert(capture(mock.plot))
    template.name="Podium-attachment"
    current=assert(getBPfromText(Http:JSONEncode(template)))
    local points=current.parts[1].salePoints
    assert(points and #points==1 and points[1].name=="SnapPoint1","missing captured selling point")
    assert(points[1].width==6.5 and points[1].depth==6.5,"measured selling dimensions lost")
    assert(samePose(unpackCf(points[1].cf),slotOffset),"attachment must be relative to the model pivot")
    mock.clear()
    dest=setOrigin(215,42,390,-90)
    local existing,setPoint=addSlot("dest-slot",dest*localA)
    local attempts=mock.remote("PlaceItem")
    assert(checkSpots().count==1)
    for _,fault in ipairs({slotOffset*CFrame.new(.25,0,0),slotOffset*yaw(90),slotOffset*yaw(180)}) do
        setPoint(fault)
        local wrong=checkSpots()
        assert(wrong.count==0 and wrong.issues[1] and wrong.issues[1].kind~="missing",
            "slot displacement or rotation was ignored despite unchanged model and box")
        paste()
        paste()
        assert(#attempts.calls==0 and existing:IsDescendantOf(mock.plot),"reordered a conflicting slot")
    end
    setPoint(slotOffset)
    assert(checkSpots().count==1,"restoring the attachment should verify")

    local function pair(spacing,shouldFit)
        mock.clear()
        disarm()
        dest=setOrigin(-125,34,90,35)
        current=assert(getBPfromText(Http:JSONEncode(template)))
        current.name="Podium-spacing-"..spacing
        local p=current.parts[1]
        current.parts[2]=Http:JSONDecode(Http:JSONEncode(p))
        for i=1,2 do
            -- The 10.05-stud decorative boxes intersect at both spacings.
            -- Only the 6.5-stud measured squares determine slot overlap.
            current.parts[i].cf=packCf(CFrame.new(-8,.375,(i-1)*spacing))
            current.parts[i].finishGuid="source-"..i
        end
        local arrivals=0
        local event=mock.remote("PlaceItem",function(id,cat,cf)
            assert(id=="114" and cat=="Shelves")
            arrivals+=1
            addSlot("arrival-"..arrivals,cf)
        end)
        paste()
        assert(#event.calls==0,"preview must not place selling areas")
        paste()
        local checked=checkSpots()
        if shouldFit then
            assert(#event.calls==2 and checked.count==2,"adjacent 7.5-stud spacing was blocked by model bounds")
        else
            assert(#event.calls<=1 and checked.count<=1,"overlapping measured selling areas were both requested")
        end
    end
    pair(5.5,false)
    pair(7.5,true)
    pair(6.5,true) -- touching edges are clear

    -- A source with no slot metadata can be supplemented only by the
    -- original model, identified by owner, GUID and unchanged local pose.
    mock.clear()
    disarm()
    dest=setOrigin(175,34,87,-90)
    current=assert(getBPfromText(Http:JSONEncode(template)))
    current.name="Old-source"
    current.creator="SourceOwner"
    current.parts[1].salePoints=nil
    local owner=mock.new("Player","SourceOwner",Players)
    owner.UserId=99
    owner.DisplayName="Source"
    local original=mock.new("Model","Plot2",mock.plot.Parent,{OwnerUsername="SourceOwner",
        OriginX=0,OriginY=-.5,OriginZ=0,SizeY=1,RotationY=0})
    local model=addSlot("source-slot",localA)
    model.Parent=mock.new("Folder","Shelves",original)
    local restored=checkSpots()
    assert(restored.goals[1].source=="original" and not current.parts[1].salePoints)
    assert(#targetMarks==1 and targetMarks[1].Size.X==6.5 and targetMarks[1]:FindFirstChild("Facing"))
    assert(samePose(mock.floor.CFrame*targetMarks[1].CFrame,dest*localA*slotOffset))
    model:PivotTo(localA*yaw(90))
    assert(not checkSpots().goals[1].slots,"changed original podium was accepted as an exact reference")
    owner:Destroy()
    original:Destroy()

    -- The shelf's local origin changed without moving its housing or selling surface.
    -- Two equivalent live examples determine the new pivot. Free angles stay intact.
    mock.clear()
    disarm()
    dest=setOrigin(10,42,390,35)
    current=assert(getBPfromText(Http:JSONEncode(template)))
    current.name="Changed-pivot"
    local wanted=CFrame.new(-8.041,.42517,-7.1)*yaw(29)
    current.parts[1].cf=packCf(wanted)
    local shift=CFrame.new(.5,0,-.25)*yaw(90)
    local function changed(guid,cf)
        local obj,set=addSlot(guid,cf)
        obj.boundsCf=cf*shift:Inverse()*offset
        set(shift:Inverse()*slotOffset)
    end
    for i=2,3 do
        current.parts[i]=Http:JSONDecode(Http:JSONEncode(current.parts[1]))
        local localPose=CFrame.new(14,.375,(i-2)*12)*yaw(30*i)
        current.parts[i].cf=packCf(localPose)
        changed("sample-"..i,dest*localPose*shift)
    end
    local moved=mock.remote("PlaceItem",function(_,_,cf)
        assert(samePose(cf,dest*wanted*shift),"incorrect pivot compensation")
        changed("arrived",cf)
    end)
    local planned=checkSpots()
    assert(planned.count==2 and planned.goals[1].adjusted)
    paste()
    paste()
    assert(#moved.calls==1 and checkSpots().count==3,"corrected placement failed verification")
    assert(samePose(unpackCf(current.parts[1].cf),wanted),"save was modified")

    -- Partial success in a normal batch must not resend a delayed request.
    mock.clear()
    disarm()
    dest=setOrigin(190,32,79,23)
    current=assert(getBPfromText(Http:JSONEncode(template)))
    current.name="Partial-podium-batch"
    current.parts[2]=Http:JSONDecode(Http:JSONEncode(current.parts[1]))
    current.parts[2].cf=packCf(localB)
    local orders=0
    local delayed=mock.remote("PlaceItem",function(_,_,cf)
        orders+=1
        if samePose(cf,dest*localB) then addSlot("arrival",cf) end
    end)
    paste()
    paste()
    assert(orders==2 and #delayed.calls==2 and checkSpots().count==1,"podium sent again in the same run")
    local vacant=current.parts[1]
    vacant.salePoints[1].cf={1,2}
    assert(checkSpots().issues[1].kind=="blocked","malformed slot was used")
    paste()
    paste()
    assert(orders==2,"invalid saved selling area ordered")
    print("Selling frame checks passed")
end
testSellingFrames()
