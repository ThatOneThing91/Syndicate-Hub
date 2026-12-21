-- Plot3 logged centers, settings and dimensions. Tilt, prop boxes and
-- GUIDs are synthetic. A simulated arrival tests verification, not server geometry.
local function replayGable()
    mock.clear()
    mock.plot:SetAttribute("RotationY",90)
    local origin=plotFrame(mock.plot)
    local parts={}
    current={name="Gable",format="plotcopier-1",parts=parts,storeyHeight=15}
    local roof={kind="Roof",style="Gable",category="Roofs",id="Roof_Gable",lv=0,
        cf=packCf(CFrame.new(84.999756,19.205688,10)*CFrame.Angles(0,-math.pi/2,0)*CFrame.Angles(.8,0,0)),
        size={36.232834,17.523651,17.325409},roofSettings={RoofHeight=8.41174366,RoofOverhang=2.86606178,RoofPitch=.6,RoofRotation=0}}
    parts[1]=roof
    local plan=roofPlan(roof)
    assert(plan.w==10 and plan.d==30 and plan.x==85 and plan.z==10,roofDescription(plan))
    local function addRoof(cf,size,guid)
        local obj=mock.item(roof.id,origin*cf,guid,roof.category,size,"Roofs")
        for k,v in pairs(roof.roofSettings) do obj:SetAttribute(k,v) end
        obj:SetAttribute("Storey",0)
        return obj
    end
    local bad=addRoof(CFrame.new(85,19.15332,9.9625),Vector3.new(42.466,20.667,24.061),"bad")
    local items=mock.remote("PlaceItem")
    local event=mock.remote("PlaceRoof",function(style,x,z,w,d,height,oh,rot)
        assert(style=="Gable" and x==85 and z==10 and w==10 and d==30)
        assert(height==8.41174366 and oh==2.86606178 and rot==0)
        addRoof(unpackCf(roof.cf),Vector3.new(table.unpack(roof.size)),"new")
    end)
    parts[2]={kind="Item",id="101",category="Furniture",lv=0,size={2,2,2},cf=packCf(CFrame.new(0,1,0))}
    mock.item("101",origin*CFrame.new(0,1,0),"chair")
    for i,r in ipairs({
        {19.5,16.125,17,1,15.125},{40,32.875,-21.5,2,30.125},{19.75,30.625,17,2,30.125},
        {41.75,62.475,20.5,4,60.475},{40,61.125,-21.15,3,45.125},{40,46.375,-21.1,3,45.125}
    }) do
        local p={kind="Item",category="Outdoor",id=i==4 and "102" or "280",lv=r[4],
            size={1,.25,1},cf=packCf(CFrame.new(r[1],r[2],r[3]))}
        parts[i+2]=p
        local cf=CFrame.new(r[1],r[5],i>=5 and -21.25 or r[3])*CFrame.Angles(0,i==6 and math.pi or 0,0)
        mock.item(p.id,origin*cf,"prop"..i,p.category,Vector3.new(1,.25,1)):SetAttribute("Storey",r[4])
    end
    local progress,path=readProgress(current,mock.plot)
    progress.held["7"]={guid="prop5",category="Outdoor",id="280",lv=3,cf=parts[7].cf}
    sessionProgress[path]=progress
    normalizeLevels(current)
    assert(parts[7].lv==4 and parts[8].lv==3)
    local state=checkSpots()
    assert(state.issues[7].tracked and state.issues[7].vertical==16 and state.issues[8].angle>179)
    assert(#targetMarks==6 and #panelMarks==7)
    local function tap() roofButton.Activated.Fire() end
    tap()
    assert(repair.guide and #event.calls==0,status.Text)
    bad:Destroy()
    tap()
    assert(armed and armed.roofIndex==1 and #event.calls==0,status.Text)
    tap()
    assert(#event.calls==1 and #items.calls==0 and checkSpots().matched[1],status.Text)
    sessionProgress[path]=nil;mock.files[path]=nil
    assert(checkSpots().issues[7].kind=="ambiguous")
    paste()
    paste()
    assert(#items.calls==0 and #event.calls==1)
    roof.size[1]+=1
    assert(roofPlan(roof).source=="bounds only")
    roof.roofSettings.RoofWidth,roof.roofSettings.RoofDepth=22,40
    assert(roofPlan(roof).w==22)
    print("Gable and outdoor checks passed")
end
replayGable()
