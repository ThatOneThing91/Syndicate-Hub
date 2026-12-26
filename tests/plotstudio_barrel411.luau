-- Saved dimensions and settings from the six reported barrels. The log
-- omitted basis vectors. These synthetic axes test both ridge directions.
local function exerciseRoofs()
    mock.clear()
    mock.plot:SetAttribute("OriginX",105)
    mock.plot:SetAttribute("RotationY",90)
    local origin=plotFrame(mock.plot)
    local parts={}
    current={name="BarrelTest",format="plotcopier-1",parts=parts}
    local wrong={}
    for i,r in ipairs({
        {62.50685,61.14087,30,120.50267,42.53539,39.22005,6.03221052,10,3,3,true,35,100},
        {62.49994,76.76978,-7.20496,45.65386,32.56785,20.4371,6.54458545,5.076657,2,4,false,35,25},
        {-25,83.21179,63.98474,126.23959,46.79216,26.88417,20,2.8694725,0,4,false,120,40},
        {10,80.05884,26.73431,56.54694,41.25853,22.33585,13.50585346,3.02301578,0,4,false,50,35},
        {62.28725,76.57056,55,73.34101,40.94028,30.85871,6.76914248,6.42016,0,4,true,35,60},
        {7.24092,46.85779,17.50006,65.30928,47.12905,35.0317,7.89192765,4.90392,0,2,true,45,55},
    }) do
        local x,y,z,w,h,d,height,overhang,rotation,lv,alongZ,expectedW,expectedD=table.unpack(r)
        local cf=CFrame.new(x,y,z)*CFrame.Angles(0,alongZ and math.pi/2 or 0,0)*CFrame.Angles(1,0,0)
        local p={kind="Roof",category="Roofs",id="Roof_Barrel",style="Barrel",size={w,h,d},
            cf=packCf(cf),lv=lv,roofSettings={RoofHeight=height,RoofOverhang=overhang,RoofRotation=rotation,RoofPitch=.6}}
        parts[i]=p
        local plan=roofPlan(p)
        assert(plan.source=="estimated footprint" and plan.w==expectedW and plan.d==expectedD,i)
        if i~=4 then
            local obj=mock.item(p.id,origin*CFrame.new(x,15*(lv+1)-.08,z),"wrong"..i,p.category,
                Vector3.new(w+2.1,6.5,d+1.5),"Roofs")
            obj:SetAttribute("Storey",lv)
            obj:SetAttribute("RoofHeight",.6)
            obj:SetAttribute("RoofOverhang",.8)
            obj:SetAttribute("RoofRotation",.4)
            wrong[i]=obj
        end
    end
    local other=mock.item("101",origin*CFrame.new(0,1,0),"chair")
    parts[7]={kind="Item",id="101",category="Furniture",lv=0,size={2,2,2},cf=packCf(CFrame.new(0,1,0))}
    parts[8]={kind="Item",id="114",category="Shelves",lv=0,size={7.6,.6,10},cf=packCf(CFrame.new(-40,.375,10))}
    local shelves=mock.remote("PlaceItem")
    local event=mock.remote("PlaceRoof",function(style,x,z,w,d,height,overhang,rotation,color,mat,opt,lv)
        assert(style=="Barrel" and x==10 and z==27.5 and w==50 and d==35 and lv==4)
        assert(height==13.50585346 and overhang==3.02301578 and rotation==0 and opt==nil)
        local p=parts[4]
        local obj=mock.item(p.id,origin*unpackCf(p.cf),"trial",p.category,Vector3.new(table.unpack(p.size)),"Roofs")
        for k,v in pairs(p.roofSettings) do obj:SetAttribute(k,v) end
        obj:SetAttribute("Storey",lv)
    end)
    local before=checkSpots()
    assert(#panelMarks==5 and before.issues[4].kind=="missing")
    local function tap() if repair.focus then spotButton.Activated.Fire() else requestPaste("roof") end end
    tap()
    assert(armed and armed.roofIndex==4 and #event.calls==0,status.Text)
    tap()
    assert(#event.calls==1 and #shelves.calls==0 and status.Text:find("verified"),status.Text)
    local after=checkSpots()
    assert(after.matched[4] and after.count==2)
    for i,obj in pairs(wrong) do
        assert(obj:IsDescendantOf(mock.plot) and after.issues[i].kind=="off")
    end
    tap()
    assert(not armed and #event.calls==1)
    after.links[4]:SetAttribute("RoofRotation",.4)
    assert(checkSpots().issues[4].reason=="RoofRotation")
    mock.clear()
    disarm()
    local calls=mock.remote("PlaceRoof")
    for i=1,6 do
        local p=parts[i]
        assert(placeOne(p,origin,15))
        local a=calls.calls[i]
        assert(a[6]==p.roofSettings.RoofHeight and a[7]==p.roofSettings.RoofOverhang
            and a[8]==p.roofSettings.RoofRotation and a[12]==p.lv)
    end
    parts[7],parts[8]=nil,nil
    paste()
    paste()
    assert(#calls.calls==7,"unconfirmed first barrel must pause others")
    parts[1].roofSettings.RoofWidth=41
    parts[1].roofSettings.RoofDepth=70
    assert(roofPlan(parts[1]).source=="footprint" and roofPlan(parts[1]).w==41)
    parts[2].size[1]+=2
    assert(roofPlan(parts[2]).source=="bounds only")
    print("Barrel roof checks passed")
end
exerciseRoofs()
