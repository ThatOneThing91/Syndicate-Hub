-- Exercise the real buttons and replicated scene. The mock server deliberately
-- provides no stock/capacity API: a refusal is an unconfirmed order, not success.
local function runStackScenario(caseName)
    assert(repair.stack and repair.sell and repair.sell.button,"stacking feature is unavailable")
    assert(repair.sell.custom,"Stacking must start from the square underfoot by default")
    mock.clear()
    disarm()
    current,selectedBase,selectedPlot=nil,nil,nil
    cancel=false

    local function button(label)
        for _,obj in ipairs(win:GetDescendants()) do
            if obj:IsA("TextButton") and obj.Text==label then return obj end
        end
        error("missing actual UI control: "..label)
    end
    local function click(label)
        local obj=button(label)
        assert(obj.Activated.Fire,"button is not connected: "..label)
        obj.Activated.Fire({UserInputType=Enum.UserInputType.Touch},1)
    end
    for _,label in ipairs({"COPY PLOT","PASTE / REPAIR","STOP","SYNC FINISHES","CHECK SPOTS","COPY LOG"}) do
        button(label)
    end
    local function near(a,b,why)
        assert(math.abs(a-b)<.00001,why..": "..tostring(a).." versus "..tostring(b))
    end
    local function sameFrame(a,b,why)
        local ac,bc={a:GetComponents()},{b:GetComponents()}
        for i=1,12 do near(ac[i],bc[i],why.." component "..i) end
    end
    local function sameColor(a,b,why)
        assert(a and b,why..": color is missing")
        near(a.R,b.R,why.." red")
        near(a.G,b.G,why.." green")
        near(a.B,b.B,why.." blue")
    end
    -- Derive the height independently from the eight world-space box corners.
    local function verticalBounds(cf,size)
        local lo,hi=math.huge,-math.huge
        for _,x in ipairs({-1,1}) do for _,y in ipairs({-1,1}) do for _,z in ipairs({-1,1}) do
            local point=cf*Vector3.new(x*size.X/2,y*size.Y/2,z*size.Z/2)
            lo,hi=math.min(lo,point.Y),math.max(hi,point.Y)
        end end end
        return lo,hi
    end

    local generic=caseName=="generic" or caseName=="wrong-selling-point"
    local f={id=generic and "7001" or "114",category="Shelves",
        name=generic and "Metal Display Square" or "Wooden Large Floor Podium",
        size=generic and Vector3.new(3,.4,3) or Vector3.new(7.6,.6,10.05),
        offset=CFrame.new(.25,0,-1.225),color=Color3.new(.18,.31,.47),
        material=generic and "Metal" or "WoodPlanks",
        explicit=caseName~="sampled-finish" and caseName~="mixed-finish",mixed=caseName=="mixed-finish",
        times={},scheduled={},arrivals={},storey=0}
    mock.plot:SetAttribute("OriginX",140)
    mock.plot:SetAttribute("OriginY",23.5)
    mock.plot:SetAttribute("OriginZ",-80)
    mock.plot:SetAttribute("RotationY",35)
    mock.floor.CFrame=CFrame.new(140,23.5,-80)*CFrame.Angles(0,math.rad(35),0)
    f.origin=plotFrame(mock.plot)
    -- Tiny pitch/roll remains a flat surface, but detects yaw-only reconstruction.
    local saved=caseName=="saved-owner"
    local multi=caseName=="multi" or saved
    local facing=multi and CFrame.Angles(0,-math.pi/2,0) or CFrame.Angles(.0004,.73,-.0007)
    f.seedCf=f.origin*CFrame.new(4,.4,-7)*facing
    f.slotOffset=CFrame.new(.25,.2,-.3)*CFrame.Angles(0,.4,0)

    local function platform(cf,guid,options)
        local opts=options or {}
        local size=opts.size or f.size
        local obj=mock.item(opts.id or f.id,cf,guid,opts.category or f.category,size,"Shelves")
        obj.Name=f.name
        obj:SetAttribute("Storey",f.storey)
        obj.boundsCf=cf*(opts.offset or f.offset)
        local color=opts.color or f.color
        local material=opts.material or f.material
        if f.explicit then
            obj:SetAttribute("Color",color)
            obj:SetAttribute("Material",material)
        end
        local body=mock.new("Part","PlatformTop",obj)
        body.CFrame,body.Size=obj.boundsCf,size
        body.Color,body.Material=color,{Name=material}
        if f.mixed then
            -- The distinct trim is beyond the saved 80-part finish sample.
            -- Uniformity must be decided from every visible part before a
            -- requested override could repaint the whole model.
            for i=1,81 do
                local trim=mock.new("Part","Trim"..i,obj)
                trim.CFrame,trim.Size=obj.boundsCf,Vector3.new(.1,.1,.1)
                trim.Color=i==81 and Color3.new(.8,.3,.1) or color
                trim.Material={Name=i==81 and "Metal" or material}
            end
        end
        if generic then
            local point=mock.new("Attachment","SnapPoint1",body,{SlotWidth=2.5,SlotDepth=2.5})
            point.WorldCFrame=cf*(opts.slotOffset or f.slotOffset)
            point.WorldPosition=point.WorldCFrame.Position
            point.CFrame=body.CFrame:ToObjectSpace(point.WorldCFrame)
        end
        return obj
    end
    f.seed=platform(f.seedCf,"seed")
    local bottom,top=verticalBounds(f.seed.boundsCf,f.size)
    f.step=generic and top-bottom or .75
    local character=mock.new("Model","Character",workspace)
    mock.player.Character=character
    local root=mock.new("Part","HumanoidRootPart",character)
    root.Size=Vector3.new(2,2,1)
    local feet={mock.new("Part","LeftFoot",character),mock.new("Part","RightFoot",character)}
    local humanoid=mock.new("Humanoid","Humanoid",character)
    humanoid.Health,humanoid.FloorMaterial=100,{Name="WoodPlanks"}
    local function standAt(point)
        root.CFrame=CFrame.new(point+Vector3.new(0,3,0))
        for i,foot in ipairs(feet) do
            foot.Size=Vector3.new(.8,1,.9)
            foot.CFrame=CFrame.new(point+Vector3.new(i==1 and -.3 or .3,.5,0))
        end
    end
    standAt(Vector3.new(f.seed.boundsCf.X,top+.03,f.seed.boundsCf.Z))

    local function pivot(column)
        if saved then return f.origin*CFrame.new(4+(column-1)*10,.4,-7)*facing end
        return f.seedCf*CFrame.new(7.75*(column-1),0,0)
    end
    local blueprint
    if saved then
        platform(pivot(2),"seed2")
        blueprint={name="OwnerColumns",created=441,format="plotcopier-1",storeyHeight=15,parts={}}
        for layer=0,14 do
            for col=1,2 do
                local cf=f.origin:ToObjectSpace(pivot(col)+Vector3.new(0,layer*f.step,0))
                table.insert(blueprint.parts,{kind="Item",id=f.id,category=f.category,name=f.name,lv=0,
                    cf=packCf(cf),boundsOffset=packCf(f.offset),size={f.size.X,f.size.Y,f.size.Z}})
            end
        end
        current=blueprint
        standAt(f.origin*Vector3.new(-18,0,0))
    end

    local function arrive(call,index,options)
        local opts=table.clone(options or {})
        opts.id=opts.id or call[1]
        opts.category=opts.category or call[2]
        if not opts.color then opts.color=call[4] or (f.explicit and Color3.new(.5,.5,.5) or f.color) end
        opts.material=opts.material or call[5] or (f.explicit and "Plastic" or f.material)
        local obj=platform(opts.cf or call[3],opts.guid or ("arrival-"..index),opts)
        f.arrivals[#f.arrivals+1]={object=obj,time=mock.time}
        return obj
    end
    local function schedule(delay,callback)
        f.scheduled[#f.scheduled+1]={at=mock.time+delay,callback=callback}
    end
    local event={calls={},guides={},guideCount={}}
    local orders=mock.remote("PlaceItem",function(...)
        local args=table.pack(...)
        if args[2]=="Shapes" then
            table.insert(event.guides,args)
            if #event.guides>2 then return end
            local number=#event.guides
            local function addGuide()
                local obj=mock.item(args[1],args[3],"guide-"..number,args[2],args[7],"Shapes")
                obj.Name="Basic Cube"
                obj:SetAttribute("Storey",args[8])
            end
            if caseName=="multi" and number==1 then schedule(10,addGuide) else addGuide() end
            return
        end
        table.insert(event.calls,args)
        local count=#event.calls
        assert(count<=64,"stack kept ordering after a rejected or unverified placement")
        event.guideCount[count]=#event.guides
        f.times[count]=mock.time
        if f.onRequest then f.onRequest(args,count) end
    end)
    mock.onWait=function(dt)
        assert(mock.time<120,"stack never returned from idle verification")
        for i=#f.scheduled,1,-1 do
            local queued=f.scheduled[i]
            if queued.at<=mock.time then
                table.remove(f.scheduled,i)
                queued.callback()
            end
        end
        if f.onWait and #event.calls>0 then f.onWait(dt) end
    end
    local function start()
        local before=#orders.calls
        repair.sell.count.Text=multi and "2" or "1"
        click("STACK SELL AREA")
        assert(#orders.calls==before,"A preview placed an order")
        if repair.sell.button.Text=="CONFIRM STACKS" then
            local warning=(status.Text.." "..detail.Text):lower()
            assert(warning:find("cost") or warning:find("currency"),"Missing cost warning: "..warning)
            click("CONFIRM STACKS")
        end
        assert(not busy and not repair.stack.active,"stack did not release the shared busy state")
        assert(current==blueprint and selectedBase==nil,"stacking required or changed a saved blueprint")
    end
    local function verifyRequests()
        local columns=multi and 2 or 1
        assert(#event.guides==(#event.calls==0 and 0 or columns),"Unexpected guide orders")
        local guides={}
        local function atColumn(cf)
            if saved then return 1+math.round((f.origin:PointToObjectSpace(cf.Position).X-4)/10) end
            return 1+math.round(f.seedCf:PointToObjectSpace(cf.Position).X/7.75)
        end
        for i,call in ipairs(event.guides) do
            assert(call[1]=="258" and call[8]==f.storey,"Guide used the wrong shape or floor")
            local cf,size=call[3],call[7]
            local col=atColumn(cf)
            assert(col>0 and col<=columns and not guides[col],"Repeated or misplaced guide")
            guides[col]=i
            local center=pivot(col)*(generic and f.slotOffset or CFrame.identity)
            local point=cf:PointToObjectSpace(center.Position)
            assert(math.abs(point.X)<=.51 and math.abs(point.Z)<=.51 and
                math.max(math.abs(point.X),math.abs(point.Z))>=.49,"Guide misses the selling center")
            assert(cf.UpVector.Y>.999 and math.abs(size.X-1)<.01 and math.abs(size.Z-1)<.01 and
                cf.Y-size.Y*.5<=bottom+.01 and cf.Y+size.Y*.5>=top+14*f.step-.01,"Guide does not cover 15 layers")
        end
        local layers={1,saved and 1 or 0}
        for i,call in ipairs(event.calls) do
            assert(call[1]==f.id and call[2]==f.category,"placement changed the seed type or category")
            local col=atColumn(call[3])
            assert(guides[col] and (layers[col]==0 or guides[col]<=event.guideCount[i]),"Missing guide before stacking")
            sameFrame(call[3],pivot(col)+Vector3.new(0,f.step*layers[col],0),"requested layer "..i)
            layers[col]+=1
            assert(layers[col]<=15,"Stack exceeded 15 squares")
            if f.explicit or caseName=="sampled-finish" then
                sameColor(call[4],f.color,"requested color")
                assert(call[5]==f.material,"placement dropped the seed material")
            else
                assert(call[4]==nil and call[5]==nil,"mixed catalog finish became a single custom finish")
            end
            assert(call[7]==nil,"ordinary selling platforms must not receive a fabricated shape size")
            assert(call[8]==f.storey,"stack height silently changed the captured storey")
        end
        sameFrame(f.seed.CFrame,f.seedCf,"seed pivot changed")
        sameFrame(f.seed.boundsCf,f.seedCf*f.offset,"seed bounds changed")
        local body=assert(f.seed:FindFirstChild("PlatformTop"))
        sameColor(body.Color,f.color,"seed color changed")
        assert(body.Material.Name==f.material,"seed material changed")
    end
    local function unconfirmed()
        local run=assert(repair.stack.last,"no completed run was reported")
        assert(type(run.reason)=="string" and run.reason:lower():find("unconfirmed",1,true),
            "a silent server refusal must be reported as unconfirmed: "..tostring(run.reason))
        assert(not run.reason:find("Stack error",1,true),run.reason)
        return run
    end

    if caseName=="success" or multi then
        local count=saved and 28 or multi and 29 or 14
        f.onRequest=function(call,index) arrive(call,index) end
        if saved then
            start()
            assert(not armed and #orders.calls==0,"Custom mode used the saved layout with no square underfoot")
            repair.sell.mode.Activated.Fire()
            assert(not repair.sell.custom,"Could not switch to the saved positions")
        elseif caseName=="multi" then
            for _,invalid in ipairs({"0","1.5","100","9999"}) do
                repair.sell.count.Text=invalid
                click("STACK SELL AREA")
                assert(not armed and #orders.calls==0,"Approved an invalid or out-of-bounds stack count")
            end
        end
        repair.sell.count.Text=multi and "2" or "1"
        click("STACK SELL AREA")
        assert(repair.sell.button.Text=="CONFIRM STACKS" and #orders.calls==0,status.Text.." | "..detail.Text)
        click("STOP")
        assert(#orders.calls==0 and not armed and #targetMarks==0,"STOP did not cancel the stack preview")
        if caseName=="multi" then
            start()
            unconfirmed()
            start()
            assert(#orders.calls==1 and #event.calls==0,"Repeated a delayed guide or bought unsupported squares")
            task.wait(10)
        end
        start()
        assert(#event.calls==count and #f.arrivals==count,"Stack did not stop at 15 including the seed: "..status.Text)
        assert(repair.stack.last.complete and repair.stack.last.placed==count,"Stack did not verify all squares")
        if saved then assert(#current.parts==30,"Stacking changed the blueprint") end
        start()
        assert(#event.calls==count,"Re-click repeated a complete stack")
    elseif caseName=="generic" or caseName=="sampled-finish" or caseName=="mixed-finish" then
        local accepted=2
        f.onRequest=function(call,index) if index<=accepted then arrive(call,index) end end
        start()
        local run=unconfirmed()
        assert(#event.calls==accepted+1 and #f.arrivals==accepted,"stack stopped before the server limit or retried a rejection")
        assert(run.placed==accepted,"requested items were counted instead of verified arrivals")
        start()
        assert(#event.calls==accepted+1,"re-click resent the rejected next layer")
    elseif caseName=="delayed" then
        f.onRequest=function(call,index)
            if index<=2 then schedule(1.25,function() arrive(call,index) end) end
        end
        f.onWait=function()
            f.onWait=nil
            repair.sell.button.Activated.Fire()
            assert(#event.calls==1,"clicking during verification launched a concurrent order")
        end
        start()
        unconfirmed()
        assert(#event.calls==3 and #f.arrivals==2,"delayed accepted placements did not form one continuous stack")
        for i=2,#event.calls do
            assert(f.times[i]>=f.arrivals[i-1].time,"next order was sent before the previous arrival was verified")
        end
    elseif caseName=="timeout-reclick" then
        f.onRequest=function(call,index)
            if index==1 then schedule(10,function() arrive(call,index) end) end
        end
        start()
        assert(#event.calls==1 and #f.arrivals==0,"initial timeout ordered a second platform")
        unconfirmed()
        start()
        assert(#event.calls==1 and #f.arrivals==0,"re-click duplicated an unresolved layer")
        task.wait(math.max(.01,f.times[1]+10.1-mock.time))
        assert(#f.arrivals==1,"late replication fixture did not arrive")
        start()
        assert(#event.calls==2,"late arrival was not recovered before continuing upward")
        unconfirmed()
        start()
        assert(#event.calls==2,"the next unresolved layer was duplicated after recovery")
    elseif caseName=="stop" then
        f.onRequest=function(call,index)
            if index==1 then schedule(10,function() arrive(call,index) end) end
        end
        f.onWait=function()
            f.onWait=nil
            click("STOP")
        end
        start()
        assert(#event.calls==1 and mock.time-f.times[1]<1,"STOP allowed additional orders or waited out the full timeout")
        assert(repair.stack.last.reason:find("Stopped",1,true),"STOP was not reported")
        start()
        assert(#event.calls==1,"STOP discarded the unresolved order and let a re-click duplicate it")
        task.wait(math.max(.01,f.times[1]+10.1-mock.time))
        start()
        assert(#event.calls==2,"late arrival after STOP was not reused")
        unconfirmed()
    elseif caseName=="ownership" then
        f.onWait=function()
            f.onWait=nil
            mock.plot:SetAttribute("OwnerUserId",99)
        end
        start()
        assert(#event.calls==1 and mock.time-f.times[1]<1,"ownership loss allowed more orders")
        assert(repair.stack.last.reason:lower():find("ownership",1,true),"ownership loss was not explained")
        start()
        assert(#event.calls==1,"stack acted on a plot no longer owned by the player")
        mock.plot:SetAttribute("OwnerUserId",42)
        start()
        assert(#event.calls==1,"ownership interruption discarded the unresolved order")
    elseif caseName=="ambiguous-seed" then
        platform(f.seedCf,"second-seed")
        start()
        assert(#event.calls==0,"overlapping seeds were guessed instead of asking the player to stand clearly")
    elseif caseName=="off-plot" then
        standAt(Vector3.new(f.seed.boundsCf.X+200,top+.03,f.seed.boundsCf.Z))
        start()
        assert(#event.calls==0,"off-plot character selected a distant platform")
    elseif caseName=="other-owner-seed" then
        local foreign=mock.new("Model","Plot2",mock.plot.Parent,{OwnerUserId=99})
        f.seed.Parent=mock.new("Folder","Shelves",foreign)
        start()
        assert(#event.calls==0,"another owner's platform became a stacking seed")
    elseif caseName=="unsupported-seed" then
        f.seed:SetAttribute("Category","Furniture")
        start()
        assert(#event.calls==0,"an ordinary furniture item became a selling-platform seed")
    else
        local existing
        if caseName=="moved-existing" then
            existing=platform(f.seedCf+Vector3.new(20,0,0),"existing-elsewhere")
        end
        f.onRequest=function(call,index)
            local opts={}
            if caseName=="wrong-position" then opts.cf=call[3]+Vector3.new(.4,0,0)
            elseif caseName=="wrong-rotation" then opts.cf=call[3]*CFrame.Angles(0,math.pi/2,0)
            elseif caseName=="wrong-type" then opts.id="9999"
            elseif caseName=="wrong-size" then opts.size=f.size+Vector3.new(1,0,0)
            elseif caseName=="wrong-offset" then opts.offset=CFrame.new(.25,0,1.225)
            elseif caseName=="wrong-color" then opts.color=Color3.new(.8,.1,.2)
            elseif caseName=="wrong-material" then opts.material="Plastic"
            elseif caseName=="wrong-selling-point" then opts.slotOffset=f.slotOffset*CFrame.new(.25,0,0)
            elseif caseName=="ambiguous-arrivals" then
                arrive(call,index,{guid="duplicate-"..index})
            elseif caseName=="moved-existing" then
                existing:PivotTo(call[3])
                existing:FindFirstChild("PlatformTop").CFrame=existing.boundsCf
                return
            else error("unknown stacking scenario "..caseName) end
            arrive(call,index,opts)
        end
        start()
        assert(#event.calls==1,"an invalid or ambiguous arrival was accepted: "..caseName)
        local run=unconfirmed()
        assert(run.placed==0,"unverified appearance was reported as a successful placement")
        start()
        assert(#event.calls==1,"re-click duplicated the unresolved invalid arrival: "..caseName)
    end

    verifyRequests()
    print("Plot Studio stacking checks passed: "..caseName)
end
