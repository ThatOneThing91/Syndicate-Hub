-- Replay the reported exceptions. Unlisted misses use synthetic shelf
-- stand-ins to exercise the retry guard, not a claim about their identity.
do
    mock.clear()
    mock.plot:SetAttribute("RotationY",35)
    mock.plot:SetAttribute("OriginY",1700)
    local origin=plotFrame(mock.plot)
    local parts={}
    local function add(i,id,cat,x,y,z,lv,size)
        parts[i]={kind="Item",id=id,category=cat,lv=lv,size=size,
            cf=packCf(CFrame.new(x,y,z)),boundsOffset=packCf(CFrame.identity)}
        return parts[i]
    end
    local levels={}
    for n,row in ipairs({
        {366,-20.275085,7.125,16.650024,0},
        {724,-20.348106,22.124756,16.48468,0},
        {425,-20.164055,37.124878,16.137634,1},
        {436,-19.908993,52.124878,16.431885,3},
        {449,-20.055298,67.124878,16.848389,4},
    }) do
        local i,x,y,z,lv=table.unpack(row)
        add(i,"258","Shapes",x,y,z,lv,{.04999999329447746,16.100000381469727,3.999999523162842})
        levels[i]=n-1
    end
    for _,r in ipairs({
        {553,77.227432,29.979,78.642273,14.0041666,60.000774,14.00177},
        {569,77.999,30.9786,-15.9862,14.00315,62.0007,14.00033},
        {782,43.99885,30.4786,-15.9862,14.00311,61.0007,14.00033},
        {798,43.99897,30.4786,78.0137,14.00311,61.0007,14.00033},
    }) do
        add(r[1],"260","Shapes",r[2],r[3],r[4],0,{r[5],r[6],r[7]})
        levels[r[1]]=0
    end
    for i=810,828 do add(i,"114","Shelves",(i-810)*9-80,.425,-28.5,0,{7.6,.6,10.05}) end
    local shelf=parts[810]
    shelf.cf=packCf(CFrame.new(-45.75003,.42517,-28.49997))
    parts[812].cf=packCf(CFrame.new(-61.75003,.42517,-35.99997))
    parts[816].cf=packCf(CFrame.new(-35.00002,.37512,-13.5))
    for _,r in ipairs({
        {164,62.50685,61.14087,30,3,59.919},
        {165,62.49994,76.7698,-7.205,4,74.936},
        {166,-25,83.21179,63.98474,4,75},
        {167,10,80.05884,26.73431,4},
        {168,62.28725,76.57056,55,4,74.92249},
        {169,7.24092,46.85779,17.5,2,44.9203},
    }) do
        local i,x,y,z,lv,actual=table.unpack(r)
        local p=add(i,"Roof_Barrel","Roofs",x,y,z,lv,{126.23959,46.79216,26.88417})
        p.kind,p.style,p.roofSettings="Roof","Barrel",{RoofRotation=3,RoofPitch=.6}
        if actual then
            local obj=mock.item(p.id,origin*CFrame.new(x,actual,z)*CFrame.Angles(0,1.2,0),
                "roof"..i,p.category,Vector3.new(110,8,21),"Roofs")
            obj:SetAttribute("Storey",lv)
            obj:SetAttribute("RoofRotation",0)
        end
    end
    parts[167].roofSettings={RoofWidth=55,RoofDepth=20}
    for i=1,903 do
        if not parts[i] then
            local p=add(i,"101","Furniture",i%40*4-80,1,math.floor(i/40)*4,0,{2,2,2})
            mock.item(p.id,origin*unpackCf(p.cf),"existing"..i)
        end
    end
    current=assert(getBPfromText(Http:JSONEncode({name="Large",format="plotcopier-1",parts=parts})))
    for i,lv in pairs(levels) do assert(current.parts[i].lv==lv,"level "..i) end
    local progress,path=readProgress(current,mock.plot)
    for i=1,903 do progress.attempts[tostring(i)]=4 end
    writeProgress(progress,path,{})
    local before=checkSpots()
    assert(before.count==869 and before.issues[166].kind=="off" and before.issues[167].kind=="missing")
    local logText=table.concat(logs,"\n")
    for i in pairs(before.issues) do assert(logText:find("#"..i.." ",1,true),"omitted "..i) end
    assert(logText:find("RoofRotation=3") and #targetMarks==12)
    assert(logText:find("live settings RoofRotation=0") and logText:find("Shelves 114 x19"))
    local shelves,accept=0,false
    local roofs=mock.remote("PlaceRoof")
    local floor=mock.remote("PlaceFloor")
    mock.remote("PlaceItem",function(id,cat,cf,a,b,step,size,lv)
        if id=="114" then
            shelves+=1
            if not accept then return end
            size=Vector3.new(7.6,.6,10.05)
        elseif id=="258" then
            assert(size.X==.05 and size.Y==16.1 and size.Z==4)
        else
            assert(id=="260" and size.X==14 and size.Z==14 and size.Y==math.round(size.Y))
        end
        local obj=mock.item(id,cf,"new"..tostring(cf.Position),cat,size)
        obj:SetAttribute("Storey",lv)
    end)
    paste()
    paste()
    assert(#floor.calls==0 and #roofs.calls==1 and roofs.calls[1][4]==55 and roofs.calls[1][5]==20)
    assert(shelves==1,"a refused shelf must pause similar repeated attempts")
    local after=checkSpots()
    assert(after.count==878,status.Text)
    for i in pairs(levels) do assert(after.matched[i]) end
    accept=true
    paste()
    paste()
    assert(checkSpots().count==897 and shelves==20,status.Text)
    print("Large repair checks passed")
end
