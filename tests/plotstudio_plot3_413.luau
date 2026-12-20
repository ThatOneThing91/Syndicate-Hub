-- Replay the second Plot3 report on a rotated plot with a pre-4.13 save.
-- Only the 23 missing pivots, indices and attempt counts are from the log.
-- The remaining geometry, local yaw and measured attachments are simulated.
local function replayPodiums()
    mock.clear()
    disarm()
    mock.plot.Name="Plot3"
    mock.plot:SetAttribute("OriginX",237)
    mock.plot:SetAttribute("OriginY",29.5)
    mock.plot:SetAttribute("OriginZ",-135)
    mock.plot:SetAttribute("RotationY",35)
    mock.plot:SetAttribute("SizeX",200)
    mock.plot:SetAttribute("SizeZ",200)
    local origin=plotFrame(mock.plot)
    mock.floor.CFrame=origin*CFrame.new(0,-.5,0)
    mock.floor.Size=Vector3.new(200,1,200)
    local targets={
        [810]={-45.750030517578125,.4251708984375,-28.499969482421875,6},
        [812]={-61.750030517578125,.4251708984375,-35.999969482421875,5},
        [816]={-35.000022888183594,.3751220703125,-13.5,5},
        [820]={-46.250022888183594,.375,9.000030517578125,4},
        [823]={-69.24999237060547,.4251708984375,-28.5,5},
        [827]={-23.74999237060547,.375,9,4},
        [828]={-27.50002670288086,.3751220703125,-13.5,4},
        [829]={-46.250030517578125,.375,1.500030517578125,4},
        [836]={-61.24999237060547,.375,-5.999969482421875,5},
        [838]={-68.75,.375,1.5,4},
        [844]={-32.499935150146484,.375,16.5,4},
        [845]={-31.25002670288086,.375,1.5,4},
        [846]={-38.250030517578125,.4251708984375,-28.499969482421875,5},
        [848]={-72.50003051757812,.375,-13.5,4},
        [852]={-30.749988555908203,.4251708984375,-28.5,5},
        [855]={-54.25002670288086,.4251708984375,-28.499969482421875,5},
        [856]={-76.25,.375,9,5},
        [857]={-38.75002670288086,.375,-6,5},
        [858]={-61.250022888183594,.375,9,4},
        [859]={-46.25,.375,-5.999969482421875,4},
        [860]={-53.75,.375,9,4},
        [862]={-53.75,.375,1.5,5},
        [863]={-53.75,.375,-5.999969482421875,4},
    }
    local size=Vector3.new(7.6,.6,10.05)
    local box=CFrame.new(0,0,-1.225)
    local slot=CFrame.new(0,.3,0)*CFrame.Angles(0,math.pi/2,0)
    local function arrive(guid,cf)
        local obj=mock.item("114",cf,guid,"Shelves",size,"Shelves")
        obj.Name="Wooden Large Floor Podium"
        obj:SetAttribute("Storey",0)
        obj.boundsCf=cf*box
        local body=mock.new("Part","Deck",obj)
        body.CFrame=obj.boundsCf
        body.Size=size
        local snap=mock.new("Attachment","SnapPoint1",body,{SlotWidth=6.5,SlotDepth=6.5})
        snap.WorldCFrame=cf*slot
        snap.CFrame=body.CFrame:ToObjectSpace(snap.WorldCFrame)
        return obj
    end
    local parts,visible,other={},0,0
    for i=1,903 do
        local guid="existing-"..i
        if i>=804 and i<=863 then
            local r=targets[i]
            local cf
            if r then
                cf=CFrame.new(r[1],r[2],r[3])
            else
                cf=CFrame.new(5+visible%7*7.5,.375,-40+math.floor(visible/7)*7.5)
                    *CFrame.Angles(0,(visible%4)*math.pi/2,0)
                arrive(guid,origin*cf)
                visible+=1
            end
            parts[i]={kind="Item",id="114",category="Shelves",name="Wooden Large Floor Podium",
                lv=0,size={7.6,.6,10.05},cf=packCf(cf),boundsOffset=packCf(box)}
        else
            local cf=CFrame.new(-60+(other%41)*3,1,29+math.floor(other/41)*3)
            parts[i]={kind="Item",id="101",category="Furniture",lv=0,size={2,2,2},cf=packCf(cf)}
            mock.item("101",origin*cf,guid)
            other+=1
        end
    end
    assert(visible==37 and other==843)
    current=assert(getBPfromText(Http:JSONEncode({format="plotcopier-1",name="Plot3 alignment",parts=parts})))
    local count=0
    local event=mock.remote("PlaceItem",function(_,_,cf)
        count+=1
        arrive("new-"..count,cf)
    end)
    -- Beyond the normal two-stud matching radius but inside the selling area.
    -- Test before adding prior attempts to rule out a generic spare-item hold.
    local extra=arrive("overlap",origin*CFrame.new(-79.5,.375,9))
    local crowded=checkSpots()
    assert(crowded.issues[856].kind=="blocked","overlap with a measured live square was overlooked")
    assert(crowded.issues[862].kind=="missing","an unrelated selling area was held")
    extra:Destroy()
    local progress,path=readProgress(current,mock.plot)
    for i,r in pairs(targets) do progress.attempts[tostring(i)]=r[4] end
    writeProgress(progress,path,{})
    local before=checkSpots()
    assert(before.count==880 and #before.physical==880,status.Text)
    for i,r in pairs(targets) do
        assert(before.issues[i].kind=="missing" and before.issues[i].attempts==r[4],i)
    end
    paste()
    assert(armed and #event.calls==0,"preview should be read-only")
    paste()
    assert(#event.calls==23,"expected 23 requests, got "..#event.calls)
    local seen={}
    for _,call in ipairs(event.calls) do
        assert(call[1]=="114" and call[2]=="Shelves" and call[8]==0)
        local cf=origin:ToObjectSpace(call[3])
        local found
        for i,r in pairs(targets) do
            local target=Vector3.new(math.round(r[1]*4)/4,r[2],math.round(r[3]*4)/4)
            if (target-cf.Position).Magnitude<1e-7 then found=i;break end
        end
        assert(found,"incorrect local X/Z grid or pivot Y at "..tostring(cf.Position))
        assert(not seen[found],"duplicate podium #"..found)
        assert(cf.RightVector.X>.999999 and cf.UpVector.Y>.999999,"incorrect facing at #"..found)
        seen[found]=true
    end
    local after=checkSpots()
    assert(after.count==903 and #after.physical==903,status.Text)
    for i in pairs(targets) do assert(seen[i] and after.matched[i],i) end
    paste()
    paste()
    assert(#event.calls==23,"successful placement was retried")
    print("Plot3 alignment replay passed")
end
replayPodiums()
