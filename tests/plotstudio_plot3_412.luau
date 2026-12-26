-- Plot3 after four of the six barrel roofs verified. Retain the reported
-- indices, pivots, settings and storeys. Unreported transforms, the four
-- successful barrels' axes, and the surrounding inventory are synthetic.
local function replayPlot3()
    mock.clear()
    mock.plot.Name="Plot3"
    mock.plot:SetAttribute("OriginX",145)
    mock.plot:SetAttribute("OriginY",1700)
    mock.plot:SetAttribute("RotationY",90)
    mock.plot:SetAttribute("SizeX",200)
    mock.plot:SetAttribute("SizeZ",200)
    local origin=plotFrame(mock.plot)
    local parts,placed={},{}
    local function add(i,id,category,lv,cf,size,kind)
        local p={kind=kind or "Item",id=id,category=category,lv=lv,cf=packCf(cf),size=size}
        assert(parts[i]==nil,i)
        parts[i]=p
        return p
    end
    local function arrive(i,cf,size)
        local p=parts[i]
        local guid=(placed[i] and "replacement-" or "dest-")..i
        local obj=mock.item(p.id,origin*(cf or unpackCf(p.cf)),guid,p.category,
            size or Vector3.new(table.unpack(p.size)),p.category)
        obj:SetAttribute("Storey",p.lv)
        if p.kind=="Wall" then
            obj:SetAttribute("WallCFrame",obj.CFrame)
            obj:SetAttribute("WallLength",p.length)
        elseif p.kind=="Roof" then
            for k,v in pairs(p.roofSettings) do obj:SetAttribute(k,v) end
        elseif p.boundsOffset then
            obj.boundsCf=obj.CFrame*unpackCf(p.boundsOffset)
        end
        placed[i]=obj
        return obj
    end

    -- The two conflicting roofs have the original defaults in live data.
    -- Reconstruct an orthogonal frame from each logged ridge and angle
    -- difference, since the report did not include either full basis.
    local bad={
        [166]={live=Vector3.new(-25.01446533203125,74.92626953125,63.96490478515625),
            size=Vector3.new(128.340,6.510,28.454),ridge=Vector3.new(1,-.000017777085304260254,-.0000017889316268338007),
            angle=73.59,distance=8.286,x=-25,z=65,w=120,d=40},
        [169]={live=Vector3.new(7.23101806640625,44.9202880859375,17.48626708984375),
            size=Vector3.new(67.411,6.571,36.719),ridge=Vector3.new(-.000023894774130894803,-.000010013580322265625,-1),
            angle=69.73,distance=1.938,x=7.5,z=17.5,w=45,d=55},
    }
    for n,r in ipairs({
        {62.50685,61.14087,30,120.50267,42.53539,39.22005,6.03221052,10,3,3,true},
        {62.49994,76.76978,-7.20496,45.65386,32.56785,20.4371,6.54458545,5.076657,2,4,false},
        {-25.000064849853516,83.2117919921875,63.9847412109375,126.23959350585938,46.79216003417969,26.884174346923828,20,2.869472504990344,0,4,false},
        {10,80.05884,26.73431,56.54694,41.25853,22.33585,13.50585346,3.02301578,0,4,false},
        {62.28725,76.57056,55,73.34101,40.94028,30.85871,6.76914248,6.42016,0,4,true},
        {7.2409210205078125,46.8577880859375,17.50006103515625,65.30928039550781,47.12904739379883,35.03169631958008,7.891927645963499,4.903920835018408,0,2,true},
    }) do
        local i=163+n
        local x,y,z,w,h,d,height,overhang,rotation,lv,alongZ=table.unpack(r)
        local b=bad[i]
        local ridge=b and b.ridge.Unit or (alongZ and -Vector3.zAxis or Vector3.xAxis)
        local up=(Vector3.yAxis-ridge*ridge.Y).Unit
        local basis=CFrame.fromMatrix(Vector3.zero,ridge,up)
        local cf=CFrame.new(x,y,z)*basis*CFrame.Angles(math.rad(b and b.angle or 60),0,0)
        local p=add(i,"Roof_Barrel","Roofs",lv,cf,{w,h,d},"Roof")
        p.style="Barrel"
        p.roofSettings={RoofHeight=height,RoofOverhang=overhang,RoofRotation=rotation,RoofPitch=.6}
        if b then
            local wrong=arrive(i,CFrame.new(b.live)*basis,b.size)
            wrong:SetAttribute("RoofHeight",.6)
            wrong:SetAttribute("RoofOverhang",.8)
            wrong:SetAttribute("RoofRotation",.4)
        else arrive(i) end
    end

    -- All nineteen floor podiums share an item ID. The box centers in
    -- the report were about 1.225 studs behind the requested pivots.
    local podiums={
        {810,-45.750030517578125,.4251708984375,-28.499969482421875},
        {812,-61.750030517578125,.4251708984375,-35.999969482421875},
        {816,-35.000022888183594,.3751220703125,-13.5},
        {823,-69.24999237060547,.4251708984375,-28.5},
        {827,-23.74999237060547,.375,9},
        {828,-27.50002670288086,.3751220703125,-13.5},
        {829,-46.250030517578125,.375,1.500030517578125},
        {836,-61.24999237060547,.375,-5.999969482421875},
        {838,-68.75,.375,1.5},
        {844,-32.499935150146484,.375,16.5},
        {845,-31.25002670288086,.375,1.5},
        {846,-38.250030517578125,.4251708984375,-28.499969482421875},
        {848,-72.50003051757812,.375,-13.5},
        {852,-30.749988555908203,.4251708984375,-28.5},
        {855,-54.25002670288086,.4251708984375,-28.499969482421875},
        {856,-76.25,.375,9},
        {857,-38.75002670288086,.375,-6},
        {858,-61.250022888183594,.375,9},
        {862,-53.75,.375,1.5},
    }
    for _,r in ipairs(podiums) do
        local i,x,y,z=table.unpack(r)
        local p=add(i,"114","Shelves",0,CFrame.new(x,y,z),{7.600005,.600000024,10.050003})
        p.name="Wooden Large Floor Podium"
        p.boundsOffset=packCf(CFrame.new(0,0,-1.225))
    end

    -- Populate the 188 verified deck pieces and unrelated, matched objects.
    for i=1,163 do
        local lv=(i-1)%5
        local wall=add(i,"5","Walls",lv,CFrame.new(math.floor((i-1)/5)*5-80,15*lv+7.5,85),{5,15,.5},"Wall")
        wall.length,wall.height=5,15
        arrive(i)
    end
    local idx=169
    for floor,counts in ipairs({{102,0,0},{17,3,0},{10,2,0},{15,2,0},{34,2,1}}) do
        local lv=floor-1
        for j=1,counts[1]+counts[2]+counts[3] do
            idx+=1
            local x,z=((j-1)%12)*12-72,math.floor((j-1)/12)*12-42
            if j<=counts[1] then
                add(idx,"32","Floors",lv,CFrame.new(x,15*lv-.25,z),{12,.5,12},"Floor")
            elseif j<=counts[1]+counts[2] then
                add(idx,"258","Shapes",lv,CFrame.new(x,15*lv-.25,z),{12,.5,12})
            else
                add(idx,"40","Ceilings",lv,CFrame.new(x,15*lv-.0375,z),{12,.075,12},"Floor")
            end
            arrive(idx)
        end
    end
    assert(idx==357)
    -- Retain the floor-by-floor item and shape totals. The 19 missing
    -- podium records already occupy the reported positions on level one.
    for floor,counts in ipairs({{267,167},{104,103},{107,106},{39,38},{29,24}}) do
        local lv=floor-1
        for j=1,counts[1]-(lv==0 and #podiums or 0) do
            repeat idx+=1 until not parts[idx]
            local cf=CFrame.new(((j-1)%36)*3-72,lv*15+1,math.floor((j-1)/36)*3+(lv==0 and 24 or -45))
            local shape=j<=counts[2]
            add(idx,shape and "258" or "101",shape and "Shapes" or "Furniture",lv,cf,{2,2,2})
            arrive(idx)
        end
    end
    assert(idx==903)
    current=assert(getBPfromText(Http:JSONEncode({format="plotcopier-1",name="Plot3 regression",parts=parts})))
    local progress,path=readProgress(current,mock.plot)
    for n,r in ipairs(podiums) do progress.attempts[tostring(r[1])]=n<=4 and 5 or 4 end
    writeProgress(progress,path,{})

    local state=checkSpots()
    assert(state.count==882 and #state.physical==884,status.Text)
    assert(#panelMarks==2 and #targetMarks==19,"show both roof conflicts and all 19 missing podiums")
    for i=164,169 do
        local b=bad[i]
        if b then
            local issue=assert(state.issues[i])
            assert(issue.kind=="off" and issue.reason=="RoofHeight" and issue.row.object==placed[i])
            assert(math.abs(issue.distance-b.distance)<.001 and math.abs(issue.angle-b.angle)<.01)
            local plan=roofPlan(current.parts[i])
            assert(plan.x==b.x and plan.z==b.z and plan.w==b.w and plan.d==b.d)
        else assert(state.matched[i] and state.links[i]==placed[i]) end
    end
    for n,r in ipairs(podiums) do
        local issue=assert(state.issues[r[1]])
        assert(issue.kind=="missing" and issue.attempts==(n<=4 and 5 or 4))
    end
    local roofs=mock.remote("PlaceRoof",function(style,x,z,w,d,height,overhang,rotation,_,_,_,lv)
        local i=lv==4 and 166 or 169
        local b,p=bad[i],current.parts[i]
        assert(not placed[i]:IsDescendantOf(mock.plot),"existing roof must never be duplicated")
        assert(style=="Barrel" and lv==p.lv and x==b.x and z==b.z and w==b.w and d==b.d)
        assert(height==p.roofSettings.RoofHeight and overhang==p.roofSettings.RoofOverhang and rotation==0)
        arrive(i)
    end)
    local floors=mock.remote("PlaceFloor")
    local shelves=mock.remote("PlaceItem")
    local function tapRoof() if repair.focus then spotButton.Activated.Fire() else requestPaste("roof") end end
    -- A moved roof still exists. An unrelated missing roof could otherwise
    -- turn this tap into the wrong replacement preview.
    tapRoof()
    assert(not armed and #panelMarks==1 and panelMarks[1].Adornee==placed[166],status.Text)
    local original=placed[166].CFrame
    placed[166]:PivotTo(original+Vector3.new(20,0,0))
    tapRoof()
    assert(not armed and #roofs.calls==0,"a moved roof was mistaken for a removed roof")
    placed[166]:PivotTo(original)
    tapRoof()
    local folder=placed[164].Parent
    placed[164].Parent=nil
    tapRoof()
    assert(not armed and #roofs.calls==0,"guide switched to a different missing roof")
    placed[164].Parent=folder
    for n,i in ipairs({166,169}) do
        tapRoof()
        assert(not armed and #roofs.calls==n-1 and #panelMarks==1,status.Text)
        assert(panelMarks[1].Adornee==placed[i] and placed[i]:IsDescendantOf(mock.plot),"mark only roof #"..i)
        placed[i]:Destroy() -- Simulate the owner removing the highlighted roof.
        tapRoof()
        assert(armed and armed.roofIndex==i and #roofs.calls==n-1,status.Text)
        tapRoof()
        assert(not armed and #roofs.calls==n and #shelves.calls==0,status.Text)
        local updated=checkSpots()
        assert(updated.count==882+n and updated.matched[i] and updated.links[i]==placed[i],status.Text)
    end
    paste()
    assert(armed and #shelves.calls==0,"preview must be read-only")
    paste()
    assert(#shelves.calls==2,"expect one bounded attempt per podium height, got "..#shelves.calls)
    local heights={}
    for _,call in ipairs(shelves.calls) do
        assert(call[1]=="114" and call[2]=="Shelves" and call[8]==0)
        local localCf=origin:ToObjectSpace(call[3])
        local found=false
        for _,r in ipairs(podiums) do
            if (localCf.Position-unpackCf(parts[r[1]].cf).Position).Magnitude<.001 then found=true end
        end
        assert(found,"a visible box center cannot replace the saved podium pivot")
        heights[math.round(localCf.Y*1000)]=true
    end
    assert(heights[375] and heights[425],"same-height failure suppressed a distinct support height")
    assert(#roofs.calls==2 and #floors.calls==0)
    local refused=checkSpots()
    assert(refused.count==884 and #refused.physical==884,"failed attempts cannot count as matches")
    for _,r in ipairs(podiums) do
        assert(refused.issues[r[1]].kind=="missing")
        arrive(r[1]) -- Simulate eventual editor placements for the final check.
    end
    assert(checkSpots().count==903 and #scene(mock.plot)==903)
    print("Plot3 4.12 replay passed")
end
replayPlot3()
