-- Two mixed-format stacks, nine owner vehicles and an ordinary outdoor
-- item on a rotated guest plot. One column was grouped in the blueprint.
do
    mock.clear()
    local owner=mock.new("Player","PlotOwner",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.OriginZ,attrs.RotationY=owner.UserId,250,120,35
    attrs.SizeX,attrs.SizeZ=160,160
    local plot=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local shelves=mock.new("Folder","Shelves",plot)
    local outdoor=mock.new("Folder","Outdoor",plot)
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    banner.Text="Building on Owner's plot · $1,000 left"
    local editor=mock.new("ModuleScript","BuildState",RS.Modules)
    local marker={}
    local build={
        isOpen=true,
        GetBuildOwner=function() return owner end,
        FireBuildEvent=function(event,...)
            local args=table.pack(...)
            args[args.n+1]=marker
            event:FireServer(table.unpack(args,1,args.n+1))
        end
    }
    local originalRequire=require
    require=function(module)
        if module==editor then return build end
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,IsStoreyUnlocked=function(p) return p==owner end}
        end
        return originalRequire(module)
    end
    repair.selector.Activated.Fire()
    for _,button in ipairs(leftScroll:GetChildren()) do
        if button:IsA("TextButton") and button.Text:find("@PlotOwner",1,true) then
            button.Activated.Fire()
            break
        end
    end
    assert(repair.guest and repair.guest.plot==plot,status.Text)
    repair.sell.mode.Activated.Fire() -- repair the saved positions, without a standing anchor
    assert(not repair.sell.custom)
    local function tap() pasteButton.Activated.Fire() end

    local parts={}
    current={format="plotcopier-1",name="TwinStacks",storeyHeight=15,parts=parts}
    local baseY=.4251708984375
    -- Descending save order is intentionally unsuitable for building.
    for layer=14,0,-1 do
        for col=1,2 do
            local dx,dz=0,0
            if col==2 and layer==6 then dx,dz=.027771,.052704 end
            local pose=CFrame.new(33+10*col+dx,baseY+.75*layer,67.5+dz)*
                CFrame.Angles(0,col==1 and math.pi/2 or -math.pi/2,0)
            parts[#parts+1]={kind="Item",category="Shelves",id="124",lv=0,
                name=col==1 and "Modern Large Floor Podium" or nil,grouped=col==1,
                size={7.6,.6,10.05},cf=packCf(pose)}
        end
    end
    for n,id in ipairs({"9040","9007","9009","9010","9036","9037","9053","9062","9065"}) do
        parts[#parts+1]={kind="Item",category="Outdoor",id=id,lv=0,
            size={10,7,20},cf=packCf(CFrame.new(-60,4,n*14-70))}
    end
    parts[40]={kind="Item",category="Outdoor",id="232",lv=3,
        name="Round Garden Bush",size={4,3.5,4},cf=packCf(CFrame.new(-3,52.125,51))}
    local progress,path=readProgress(current,plot)
    progress.attempts={["1"]=3,["16"]=1,["29"]=1}
    writeProgress(progress,path,{})

    local staged={}
    local function supply(n)
        local guid="loose"..n
        local obj=mock.new("Model","Modern Large Floor Podium",shelves,
            {Category="Shelves",ItemId="124",GUID=guid,Storey=0})
        obj.Size=Vector3.new(7.6,.6,10.05)
        -- Two loose copies per elevation. The surplus 31st is a third
        -- eligible source for the top layer during the second delivery.
        local layer=math.min(14,math.floor((n-1)/2))
        obj.CFrame=origin*CFrame.new(45-18*((n-1)%6),.375+.75*layer,-72+15*math.floor((n-1)/6))
        staged[guid]=obj
    end
    local move=mock.remote("MoveItem",function(guid,cf)
        if staged[guid] and staged[guid]:GetAttribute("Category")=="Shelves" then
            assert(math.abs(staged[guid]:GetPivot().Y-cf.Y)<=.10,"Guest podium changed elevation")
        end
        if staged[guid] then staged[guid]:PivotTo(cf) end
    end)
    local place=mock.remote("PlaceItem",function(id,cat,cf,_,_,_,_,lv)
        if cat~="Outdoor" or id~="232" then return end
        local obj=mock.new("Model","Round Garden Bush",outdoor,
            {Category=cat,ItemId=id,GUID="bush",Storey=lv})
        obj.Size,obj.CFrame=Vector3.new(4,3.5,4),cf
    end)
    for i=1,30 do supply(i) end
    tap()
    assert(armed and #move.calls==0 and #place.calls==0,"Preview must not change the plot")
    assert(#panelMarks==30,"Expected all 30 owner podiums highlighted, got "..#panelMarks)
    tap()
    assert(#move.calls==30 and not armed and not busy,status.Text)
    local used={}
    for n,args in ipairs(move.calls) do
        local guid,cf=args[1],args[2]
        assert(staged[guid] and not used[guid] and args[8]==marker and args[7]==0,
            "Each guest source must be used exactly once on the selected storey")
        used[guid]=true
        assert(math.abs(cf.Y-origin.Y-baseY-.75*math.floor((n-1)/2))<.001,
            "Both columns must fill from the bottom")
    end
    assert(#place.calls==1 and place.calls[1][1]=="232" and place.calls[1][8]==3 and
        place.calls[1][9]==marker,"Only the F4 bush can be purchased")
    local state=checkSpots()
    assert(state.count==31 and state.matched[40],status.Text)
    for i=1,30 do
        local actual=assert(state.links[i],"Unmatched podium #"..i):GetPivot()
        local expected=origin*unpackCf(parts[i].cf)
        assert((expected.Position-actual.Position).Magnitude<.001 and rotationError(actual,expected)<.01,
            "A saved offset or facing was lost")
    end
    tap()
    if armed then tap() end
    assert(#move.calls==30 and #place.calls==1,"Do not retry vehicles on a guest repair")

    -- A smaller delivery is enough to start, leaving the rest of each
    -- column for the next visit. Superfluous matching spares require review.
    disarm()
    for _,obj in ipairs(shelves:GetChildren()) do obj:Destroy() end
    table.clear(staged)
    table.clear(move.calls)
    for i=1,4 do supply(i) end
    tap()
    assert(armed and #move.calls==0 and #panelMarks==4,status.Text)
    tap()
    assert(#move.calls==4 and #place.calls==1,status.Text)
    state=checkSpots()
    for i=27,30 do assert(state.matched[i],"Missing bottom layer #"..i) end
    for i=5,31 do supply(i) end
    tap()
    assert(armed and armed.podiumOnly and not armed.podiumButton and #panelMarks==26
        and #move.calls==4 and #place.calls==1,"Surplus needs a separate review")

    -- The dedicated action previews an explicit subset, ignoring unrelated
    -- vehicle streaming. Even a fresh missing bush cannot trigger an order.
    outdoor:FindFirstChild("Round Garden Bush"):Destroy()
    local van=mock.new("Model","Van",outdoor,{Category="Outdoor",ItemId="9040",GUID="vehicle",Storey=0})
    van.Size,van.CFrame=Vector3.new(10,7,20),origin*unpackCf(parts[31].cf)
    local function podiumTap() repair.stackButton.Activated.Fire() end
    podiumTap()
    assert(armed and armed.podiumOnly and armed.podiumButton and #panelMarks==26 and #move.calls==4,status.Text)
    local allowed={}
    for _,mark in ipairs(panelMarks) do allowed[mark.Adornee:GetAttribute("GUID")]=true end
    mock.onWait=function()
        if #move.calls>4 then van:Destroy();mock.onWait=nil end
    end
    podiumTap()
    assert(#move.calls==30 and #place.calls==1 and not busy and not armed,status.Text)
    for n=5,30 do assert(allowed[move.calls[n][1]],"Unapproved spare was used") end
    assert(checkSpots().count==30 and not van.Parent,status.Text)
    podiumTap()
    assert(not armed and #move.calls==30 and #place.calls==1,status.Text)

    -- Ordinary repair previews only uniquely identified, aligned offsets.
    local chairs=mock.new("Folder","Furniture",plot)
    local function displaced(id,cat,x,y,gap,lv)
        local guid="off"..#parts
        local obj=mock.new("Model","Prop",cat=="Outdoor" and outdoor or chairs,
            {Category=cat,ItemId=id,Storey=lv,GUID=guid})
        local cf=CFrame.new(x,y,-12)
        parts[#parts+1]={kind="Item",category=cat,id=id,lv=lv,size={2,2,2},cf=packCf(cf)}
        obj.CFrame,obj.Size=origin*cf+Vector3.new(0,gap,0),Vector3.new(2,2,2)
        staged[guid]=obj
    end
    for i=1,5 do displaced("72","Chairs",i*4,.4625,.8,0) end
    displaced("205","Outdoor",-10,7.88,-5,0)
    displaced("205","Outdoor",-20,3.88,-1,0)
    displaced("205","Outdoor",-30,-1.875,2,0)
    displaced("280","Outdoor",-40,49.125,-4,3)
    tap()
    assert(armed and #panelMarks==9 and #move.calls==30,status.Text)
    tap()
    assert(#move.calls==39 and #place.calls==2 and place.calls[2][1]=="232",status.Text)
    assert(checkSpots().count==#parts-9,"Only the nine owner vehicles should remain")

    -- A group flag in the captured blueprint describes the source. Only
    -- loose, uniquely matched destination items can be corrected as guests.
    disarm()
    for _,folder in ipairs({chairs,outdoor}) do
        for _,obj in ipairs(folder:GetChildren()) do obj:Destroy() end
    end
    parts={}
    current={format="plotcopier-1",name="LooseGuestMembers",storeyHeight=15,parts=parts}
    displaced("72","Chairs",4,.4625,.8,0)
    displaced("72","Chairs",8,.4625,.8,0)
    parts[1].grouped,parts[2].grouped=true,true
    staged.off1:SetAttribute("GroupId","keep")
    local size={8.11,7.545,8.044}
    parts[3]={kind="Item",category="Outdoor",id="205",lv=3,size=size,grouped=true,
        cf=packCf(CFrame.new(1.5,49.125,67))}
    parts[4]={kind="Item",category="Outdoor",id="205",lv=0,size=size,
        cf=packCf(CFrame.new(63.817,5.316,-36.964))}
    local palm=mock.new("Model","Bottle Palm Tree",outdoor,
        {Category="Outdoor",ItemId="205",Storey=3,GUID="palm"})
    palm.Size,palm.CFrame=Vector3.new(table.unpack(size)),origin*CFrame.new(1.5,45.125,67)
    staged.palm=palm
    progress,path=readProgress(current,plot)
    progress.attempts={["4"]=1}
    writeProgress(progress,path,{})
    state=checkSpots()
    assert(state.issues[3].kind=="off" and state.issues[3].row.object==palm and
        state.issues[4].kind=="missing","F4 palm must not block a different F1 palm")
    local jobs=repair.guestMoves(current,state,false)
    assert(#jobs==2 and jobs[1].row.object==staged.off0 and jobs[2].row.object==palm,
        "Only a loose chair and the same-storey palm should be eligible")
    local guest=repair.guest
    repair.guest=nil
    assert(not canMove(parts[1],state.issues[1],nil) and not canMove(parts[3],state.issues[3],nil),
        "The source group exception is guest-only")
    repair.guest=guest
    palm:SetAttribute("GUID","off0")
    assert(#repair.guestMoves(current,checkSpots(),false)==0,"Both moves need unique destination IDs")
    palm:SetAttribute("GUID","palm")
    palm.Size=Vector3.new(8.11,3,8.044)
    assert(#repair.guestMoves(current,checkSpots(),false)==1,"Never correct an incompatible palm")
    palm.Size=Vector3.new(table.unpack(size))
    palm:SetAttribute("Storey",2)
    assert(#repair.guestMoves(current,checkSpots(),false)==1,"Never move a palm from another floor")
    palm:SetAttribute("Storey",3)
    palm:SetAttribute("GroupGUID","keep")
    assert(#repair.guestMoves(current,checkSpots(),false)==1,"Never move a grouped palm")
    palm:SetAttribute("GroupGUID",nil)
    parts[4]=nil
    table.clear(move.calls)
    table.clear(place.calls)
    tap()
    assert(armed and #panelMarks==2 and #move.calls==0,status.Text)
    tap()
    state=checkSpots()
    assert(#move.calls==2 and #place.calls==0 and state.links[1]==staged.off0 and state.links[3]==palm,
        "Repair must use only the two approved loose items")
    assert(state.issues[2].kind=="off" and parts[1].grouped and parts[3].grouped,
        "Preserve the destination group and saved group flags")
    print("Guest two-stack checks passed")
end
