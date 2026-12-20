-- Exercise real repair control flow with a simulated editor on a rotated plot.
local function podiumCases()
    local size=Vector3.new(7.6,.6,10.05)
    local function run(name,mode)
        mock.clear()
        disarm()
        mock.plot:SetAttribute("RotationY",90)
        local origin=plotFrame(mock.plot)
        local parts={}
        current={format="plotcopier-1",name=name,parts=parts}
        for i=1,6 do
            local y=i<=3 and .375 or .42517
            local cf=CFrame.new((i-4)*12,y,-12)
            parts[i]={kind="Item",id="114",category="Shelves",name="Wooden Large Floor Podium",
                size={7.6,.6,10.05},lv=0,cf=packCf(cf),boundsOffset=packCf(CFrame.new(0,0,-1.225))}
        end
        parts[7]={kind="Item",id="101",category="Furniture",lv=0,size={2,2,2},cf=packCf(CFrame.new(30,1,32))}
        mock.item("101",origin*unpackCf(parts[7].cf),"anchor")
        local progress,path=readProgress(current,mock.plot)
        for i=1,6 do progress.attempts[tostring(i)]=4 end
        writeProgress(progress,path,{})
        local seen={}
        local function add(i,cf)
            local obj=mock.item("114",cf,"podium"..i,"Shelves",size,"Shelves")
            obj.boundsCf=cf*CFrame.new(0,0,-1.225)
        end
        local event=mock.remote("PlaceItem",function(id,cat,cf,_,_,step,shape,lv)
            local i=math.round(origin:ToObjectSpace(cf).X/12)+4
            assert(id=="114" and cat=="Shelves" and step==.25 and shape==nil and lv==0)
            assert((cf.Position-expectedCf(parts[i],origin).Position).Magnitude<.001)
            assert(not seen[i],"duplicate order")
            seen[i]=true
            if mode=="deny" then return end
            if mode=="split" and i<=3 then return end
            if mode=="partial" and i==2 then return end
            if mode=="off" then add(i,origin*CFrame.new(40,.375,32));return end
            if mode=="stop" then mock.onWait=function() cancel=true end;return end
            if mode=="delayed" then
                local due=mock.time+1.85
                mock.onWait=function()
                    if mock.time>=due then mock.onWait=nil;add(i,cf) end
                end
                return
            end
            add(i,cf)
        end)
        if mode=="crowded" then
            mock.item("201",origin*unpackCf(parts[1].cf),"near")
        elseif mode=="preexisting" then
            mock.item("114",origin*CFrame.new(40,.375,32),"spare","Furniture",size)
        elseif mode=="configured" then
            mock.shelfFolder="FloorFixtures"
            for i=1,6 do
                local cf=expectedCf(parts[i],origin)
                local item=mock.item("114",cf,"shelf"..i,"Shelves",size,mock.shelfFolder)
                item.boundsCf=cf*CFrame.new(0,0,-1.225)
            end
        end
        paste()
        assert(#event.calls==0)
        paste()
        mock.onWait=nil
        local state=checkSpots()
        local count=#event.calls
        if mode=="split" then
            assert(count==4 and state.count==4 and state.matched[6] and not state.matched[1])
        elseif mode=="partial" then
            assert(count==5 and state.count==5 and not seen[3])
        elseif mode=="off" or mode=="stop" then
            assert(count==1 and state.count==1)
        elseif mode=="preexisting" then
            assert(count==0 and state.count==1)
        elseif mode=="configured" then
            assert(count==0 and state.count==7)
        elseif mode=="deny" then
            assert(count==2 and state.count==1)
            paste();paste()
            assert(#event.calls==4 and seen[2] and seen[5],"rotate to a less-attempted spot")
        else
            assert(count==6 and state.count==7,status.Text)
            if mode=="crowded" then
                assert((origin:ToObjectSpace(event.calls[1][3]).Position-unpackCf(parts[1].cf).Position).Magnitude>1)
            end
            paste();paste()
            assert(#event.calls==count,"verified placements were ordered twice")
        end
    end
    for _,mode in ipairs({"accepted","split","partial","delayed","crowded","preexisting","configured","deny","off","stop"}) do
        run("Podiums-"..mode,mode)
    end
    print("Podium verification passed")
end
podiumCases()
