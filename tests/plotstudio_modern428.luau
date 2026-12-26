-- The 14 logged pivots on Plot3. The yaw, housing offset and attachment
-- locations below are simulated. A .6-thick model has .75 saved spacing.
do
    local heights={10.1751708984375,1.1751708984375,5.6751708984375,7.1751708984375,
        9.4251708984375,10.9251708984375,2.6751708984375,6.4251708984375,
        4.1751708984375,4.9251708984375,1.9251708984375,7.9251708984375,
        8.6751708984375,3.4251708984375}
    local size=Vector3.new(7.6,.6,10.05)
    local box=CFrame.new(0,0,-1.225)
    local facing=CFrame.Angles(0,math.pi/2,0)
    local function podium(id,cf,guid)
        local obj=mock.item(id,cf,guid,"Shelves",size,"Shelves")
        obj.Name=repair.podiumNames[id]
        obj.boundsCf=cf*box
        obj:SetAttribute("Storey",0)
        local att=mock.new("Attachment","SnapPoint1",obj,{SlotWidth=6,SlotDepth=6})
        att.WorldCFrame=cf*CFrame.new(0,.3,id=="124" and 0 or 1)
        return obj
    end
    local function run(mode)
        mock.clear()
        disarm()
        mock.plot:SetAttribute("RotationY",35)
        local origin=plotFrame(mock.plot)
        local parts={}
        current={format="plotcopier-1",name="Modern-"..mode,parts=parts}
        for i,y in ipairs(heights) do
            parts[i]={kind="Item",id="124",category="Shelves",name="Modern Large Floor Podium",
                lv=0,size={7.6,.6,10.05},cf=packCf(CFrame.new(43,y,67.49995422363281)*facing),
                boundsOffset=packCf(box)}
        end
        local function pivot(layer)
            return origin*CFrame.new(43,heights[2]+(layer-1)*.75,67.5)*facing
        end
        local ready=0
        if mode=="retry" then
            local progress,path=readProgress(current,mock.plot)
            for i=1,#parts do progress.attempts[tostring(i)]=i==11 and 3 or 4 end
            writeProgress(progress,path,{})
        elseif mode=="resume" then
            for i=1,3 do podium("124",pivot(i),"existing"..i) end
            ready=3
        elseif mode=="blocked" then
            parts[2].salePoints={{name="SnapPoint1",cf=packCf(CFrame.new(0,.3,0)),width=6,depth=6}}
            podium("114",pivot(1)*CFrame.new(3,0,0),"blocking")
        end
        -- Wooden samples with the same exterior dimensions must never
        -- supply a selling point to an older Modern save.
        for i=1,3 do podium("114",origin*CFrame.new(i*10,1,-10),"wood"..i) end
        local before=checkSpots()
        assert(before.goals[2] and (before.goals[2].source=="inferred")==(mode=="resume"))
        if mode=="new" then
            local large=table.clone(parts)
            for i=15,2125 do large[i]={kind="Item",category="Shapes",id="258"} end
            local groups,indexed=repair.podiumGroups({parts=large},before,origin)
            assert(#groups==1 and #groups[1]==14 and indexed[2][1].i==2,"lost column on a large initial paste")
        end
        if mode=="blocked" then assert(before.issues[2].kind=="blocked") end
        local event=mock.remote("PlaceItem",function(id,cat,cf,_,_,_,_,lv)
            assert(id=="124" and cat=="Shelves" and lv==0)
            local nextLayer=ready+1
            local wanted=pivot(nextLayer)
            assert((cf.Position-wanted.Position).Magnitude<.001 and
                cf.RightVector:Dot(wanted.RightVector)>.99999,"wrong saved layer or facing")
            if mode=="reject" and nextLayer==4 then return end
            local due=mock.time+.55
            mock.onWait=function()
                if mock.time<due then return end
                mock.onWait=nil
                podium(id,cf,"placed"..nextLayer)
                ready=nextLayer
            end
        end)
        paste()
        assert(#event.calls==0)
        paste()
        local after=checkSpots()
        if mode=="blocked" then
            assert(#event.calls==0 and ready==0,"placed above blocked base")
        elseif mode=="reject" then
            assert(#event.calls==4 and ready==3 and after.count==3,"retried or skipped a missing layer")
        else
            assert(ready==14 and after.count==14,status.Text)
            assert(#event.calls==(mode=="resume" and 11 or 14))
            assert(after.goals[2].source=="inferred")
            local prior=#event.calls
            paste()
            assert(#event.calls==prior and not armed,"already correct layers must be skipped")
            local modern=0
            for _,p in ipairs(assert(capture(mock.plot)).parts) do
                if p.id=="124" then modern+=1;assert(p.salePoints and p.salePoints[1].width==6) end
            end
            assert(modern==14)
        end
    end
    for _,mode in ipairs({"new","retry","resume","blocked","reject"}) do run(mode) end
    print("Modern podium checks passed")
end
