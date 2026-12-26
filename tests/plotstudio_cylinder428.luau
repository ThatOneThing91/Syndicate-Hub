-- The nine reported cylinder sizes, with simulated rotations. A single
-- child part may use X for its axis while the item's pivot uses Y.
do
    mock.clear()
    local samples={
        {85,1.0499999523,16.3999996185,1}, {441,2,13,1}, {511,3,16,1},
        {513,.050000000745,7,0}, {832,4,3,1}, {1206,.30000001192,21,0},
        {1243,.050000000745,7,1}, {1433,.050000000745,6,1},
        {1667,.5,13.3999996185,1},
    }
    local function cylinder(i,pivot,raw,lv)
        local model=mock.item("260",pivot,"cylinder"..samples[i][1],"Shapes",raw,"Shapes")
        model:SetAttribute("Storey",lv)
        local part=mock.new("Part","Cylinder",model)
        part.CFrame=pivot*CFrame.Angles(0,0,i%2==0 and math.pi/2 or -math.pi/2)
        part.Size=raw
        return part
    end
    for i,s in ipairs(samples) do
        local pivot=CFrame.new((i-5)*10,s[4]*15+6,0)*CFrame.Angles(.4,.9,.6)
        cylinder(i,pivot,Vector3.new(s[2],s[3],s[3]),s[4])
    end
    current=assert(getBPfromText(Http:JSONEncode(assert(capture(mock.plot)))))
    assert(#current.parts==9)
    for i,p in ipairs(current.parts) do
        local s=samples[i]
        local expected=Vector3.new(s[3],s[2],s[3])
        assert((shapeSize(p)-expected).Magnitude<.00001,"editor dimensions #"..s[1])
        assert(p.size[1]==s[2] and p.size[2]==s[3] and p.size[3]==s[3])
    end

    -- No evidence of an axis change, no remap. The existing Y-axis save
    -- format and unrelated shapes retain their ordinary request dimensions.
    local test={kind="Item",category="Shapes",id="260",size={2,13,13}}
    assert(shapeSize(test)==Vector3.new(2,13,13))
    for _,offset in ipairs({CFrame.identity,CFrame.Angles(0,0,math.pi/4)}) do
        test.boundsOffset=packCf(offset)
        assert(shapeSize(test)==Vector3.new(2,13,13))
    end
    test.boundsOffset=packCf(CFrame.Angles(0,0,math.pi/2))
    test.size={14,60,14}
    assert(shapeSize(test)==Vector3.new(14,60,14))
    test.size={2,13,12}
    assert(shapeSize(test)==Vector3.new(2,13,12))
    test.id,test.size="258",{2,13,13}
    assert(shapeSize(test)==Vector3.new(2,13,13))

    mock.clear()
    mock.plot:SetAttribute("RotationY",35)
    local origin=plotFrame(mock.plot)
    local arrivals={}
    local requests=mock.remote("PlaceItem",function(id,cat,cf,color,material,step,size,lv)
        assert(id=="260" and cat=="Shapes" and size.X==size.Z)
        local localCf=origin:ToObjectSpace(cf)
        local i=math.round(localCf.X/10)+5
        local p=current.parts[i]
        assert(lv==p.lv and not arrivals[i])
        local target=unpackCf(p.cf)
        assert((localCf.Position-target.Position).Magnitude<.001 and rotationError(localCf,target)<.01)
        arrivals[i]=cylinder(i,cf,Vector3.new(size.Y,size.X,size.Z),lv)
    end)
    paste()
    assert(armed and #requests.calls==0)
    paste()
    assert(checkSpots().count==9 and #requests.calls==9,status.Text)
    for i,s in ipairs(samples) do
        assert(current.parts[i].size[1]==s[2] and current.parts[i].size[2]==s[3])
    end
    arrivals[2].Size=Vector3.new(13,2,13)
    local state=checkSpots()
    assert(state.count==8 and not state.matched[2],"incorrect physical geometry accepted")
    print("Cylinder axis checks passed")
end
