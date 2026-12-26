-- A metadata child must not turn the same one-part cylinder into a
-- different box. Only measured axis agreement can justify an X/Y swap.
do
    mock.clear()
    local angle=CFrame.Angles(0,0,math.pi/2)
    local function placed(i,cf,length,diameter)
        local model=mock.item("260",cf,"c"..i,"Shapes",Vector3.new(diameter,length,diameter),"Shapes")
        model:SetAttribute("Storey",1)
        local child=mock.new("Part","Cylinder",model)
        child.CFrame,child.Size=cf*angle,Vector3.new(length,diameter,diameter)
        mock.new("StringValue","Details",model)
        return child
    end
    local cf=CFrame.new(3,24,10)*CFrame.Angles(.25,.5,.75)
    local first=placed(1,cf,2,13)
    current=assert(capture(mock.plot))
    local spec=current.parts[1]
    assert(spec.size[1]==2 and spec.size[2]==13 and checkSpots().count==1)
    -- Earlier model-frame capture versus directly measured part.
    spec.size={13,2,13}
    spec.boundsOffset=packCf(CFrame.identity)
    assert(checkSpots().count==1)
    first.CFrame=cf
    assert(checkSpots().count==0,"permutation alone should not pass")
    first.CFrame=cf*angle+CFrame.new(.4,0,0).Position
    assert(checkSpots().count==0,"different cylinder center")
    first.CFrame=cf*angle

    -- Two bad arrivals inside each other's two-stud search area. Both
    -- must remain unresolved and report their distinct measured sizes.
    local other=cf+Vector3.new(.02,.25,.06)
    local second=placed(2,other,.5,13.4)
    current=assert(capture(mock.plot))
    first.Size=Vector3.new(3,13,13)
    second.Size=Vector3.new(1,13.4,13.4)
    local state=checkSpots()
    assert(state.count==0 and state.issues[1].reason=="size" and state.issues[2].reason=="size")
    assert(state.issues[1].row.guid=="c1" and state.issues[2].row.guid=="c2")
    assert(table.concat(logs,"\n"):find("saved 2.000 x 13.000 x 13.000 | editor 13.000 x 2.000 x 13.000 | actual 3.000 x 13.000 x 13.000",1,true))
    local orders=mock.remote("PlaceItem")
    paste()
    if armed then paste() end
    assert(#orders.calls==0,"wrong-size cylinders were purchased again")
    placed(3,cf,4,13)
    assert(checkSpots().issues[1].kind=="ambiguous","duplicate at the same pose")
    print("Cylinder geometry checks passed")
end
