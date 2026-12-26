-- Staged selling squares belong to the selected plot. Only a confirmed
-- guest preview can move them, using the native editor's active context.
do
    mock.clear()
    local owner=mock.new("Player","PlotOwner",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.OriginZ,attrs.RotationY=owner.UserId,250,120,35
    local plot=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local shelves=mock.new("Folder","Shelves",plot)
    local shapes=mock.new("Folder","Shapes",plot)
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
    local function tap() pasteButton.Activated.Fire() end
    repair.selector.Activated.Fire()
    for _,button in ipairs(leftScroll:GetChildren()) do
        if button:IsA("TextButton") and button.Text:find("@PlotOwner",1,true) then
            button.Activated.Fire()
            break
        end
    end
    assert(repair.guest and repair.guest.plot==plot and repair.stackButton.Text=="MOVE PODIUMS",status.Text)
    repair.sell.mode.Activated.Fire() -- repair the saved positions, without a standing anchor
    assert(not repair.sell.custom)

    local function podium(id,cf)
        return {kind="Item",category="Shelves",id=id,name=repair.podiumNames[id],
            lv=0,size={7.6,.6,10.05},cf=packCf(cf)}
    end
    local function layer(n)
        return CFrame.new(20,.5+(n-1)*.75,22)*CFrame.Angles(0,math.pi/2,0)
    end
    local shape={kind="Item",category="Shapes",id="258",lv=1,
        size={2,2,2},cf=packCf(CFrame.new(0,16,0))}
    local items=mock.remote("PlaceItem",function(id,cat,cf,_,_,_,size,lv)
        if cat~="Shapes" then return end
        local obj=mock.new("Model","Item",shapes,{ItemId=id,Category=cat,GUID="shape",Storey=lv})
        obj.CFrame,obj.Size=cf,size
    end)
    local begin=mock.remote("BeginMoveItem")
    local staged={}
    local pending,early,reject,rebuild
    local move=mock.remote("MoveItem",function(guid,cf)
        if pending then early=true end
        if reject or not staged[guid] then return end
        assert(math.abs(staged[guid]:GetPivot().Y-cf.Y)<=.10,"Guest podium changed elevation")
        pending=true
        local due=mock.time+.55
        mock.onWait=function()
            if mock.time<due then return end
            mock.onWait=nil
            if rebuild then
                local old=staged[guid]
                local replica=mock.new("Model",old.Name,shelves,table.clone(old.attrs))
                replica.CFrame,replica.Size=cf,old.Size
                old:Destroy()
                staged[guid]=replica
            else
                staged[guid]:PivotTo(cf)
            end
            pending=false
        end
    end)
    -- A missing F1 column and a single Wooden square must not become
    -- guest purchase requests or stop the first F2 shape.
    current={name="noStaging",format="plotcopier-1",parts={podium("124",layer(2)),
        podium("124",layer(1)),podium("114",CFrame.new(5,.5,22)),shape}}
    tap()
    assert(armed and #items.calls==0 and #move.calls==0,status.Text)
    tap()
    assert(#items.calls==1 and items.calls[1][2]=="Shapes" and items.calls[1][8]==1 and
        items.calls[1][9]==marker and #move.calls==0 and checkSpots().matched[4],status.Text)

    -- The previous guest release attempted to purchase several podiums.
    -- Its old attempts must not prevent reuse after the owner supplies them.
    current={name="ownerStaging",format="plotcopier-1",parts={}}
    for i=14,1,-1 do table.insert(current.parts,podium("124",layer(i))) end
    local single=CFrame.new(-20,.5,22)
    current.parts[15]=podium("124",single)
    current.parts[16]=shape
    local progress,path=readProgress(current,plot)
    for i=1,7 do progress.attempts[tostring(i)]=2 end
    writeProgress(progress,path,{})
    local function supply(id,guid,cf,lv)
        local obj=mock.new("Model",repair.podiumNames[id],shelves,
            {ItemId=id,Category="Shelves",Storey=lv or 0,GUID=guid})
        obj.Size,obj.CFrame=Vector3.new(7.6,.6,10.05),origin*cf
        return obj
    end
    local exact=supply("124","already",single)
    local wood=supply("114","wood",CFrame.new(0,.5,22))
    local upstairs=supply("124","otherLevel",CFrame.new(10,15.5,0),1)
    for i=0,13 do
        local guid="supply"..i
        staged[guid]=supply("124",guid,CFrame.new((i%7)*12-36,layer(i+1).Y,math.floor(i/7)*18-30))
    end
    tap()
    assert(armed and #move.calls==0 and #items.calls==1,"Staged podiums require confirmation")
    repair.stackButton.Activated.Fire()
    assert(armed and armed.podiumOnly and #move.calls==0,"Switching modes needs a new confirmation")
    disarm()
    -- A surplus requires its own review, with only the proposed subset marked.
    local extra=supply("124","spare",CFrame.new(36,.5,6))
    tap()
    assert(armed and armed.podiumOnly and #panelMarks==14 and #move.calls==0 and #items.calls==1,
        "Surplus needs a separate review")
    extra:Destroy()
    disarm()
    tap()
    assert(armed and #move.calls==0 and #panelMarks==14,status.Text)
    for _,mark in ipairs(panelMarks) do
        local obj=mark.Adornee
        assert(staged[obj:GetAttribute("GUID")]==obj,"Preview highlighted an unrelated podium")
    end
    -- Editing a source after preview or losing the editor must invalidate
    -- consent before the first move.
    staged.supply0:PivotTo(origin*CFrame.new(-36,.5,6))
    tap()
    assert(#move.calls==0,"Stale podium preview")
    if not armed then tap() end
    assert(armed,status.Text)
    build.isOpen=false
    tap()
    assert(not armed and #move.calls==0,status.Text)
    build.isOpen=true

    -- A rejected podium is not a reason to abandon the missing shapes.
    shapes:GetChildren()[1]:Destroy()
    reject=true
    tap()
    assert(armed and #move.calls==0,status.Text)
    tap()
    assert(#move.calls==1 and #items.calls==2 and items.calls[2][2]=="Shapes" and not busy and not armed,
        "Unverified first guest move must pause the column. "..status.Text)
    reject=false
    table.clear(move.calls)
    tap()
    assert(armed and #move.calls==0,status.Text)
    tap()
    assert(#move.calls==14 and not pending and not early,status.Text)
    local used={}
    for i,args in ipairs(move.calls) do
        local guid,cf=args[1],args[2]
        assert(staged[guid] and not used[guid],"Moved an unrelated or already used square")
        used[guid]=true
        assert(args.n==8 and args[3]==nil and args[4]==1 and args[5]==false and args[6]==nil
            and args[7]==0 and args[8]==marker,"Wrong guest editor arguments")
        local goal=origin*layer(i)
        assert((cf.Position-goal.Position).Magnitude<.001 and rotationError(cf,goal)<.01,
            "Wrong saved height, facing or layer order")
    end
    local state=checkSpots()
    assert(state.count==16 and state.links[15]==exact and wood.CFrame==origin*CFrame.new(0,.5,22)
        and upstairs.CFrame==origin*CFrame.new(10,15.5,0),status.Text)
    tap()
    assert(not armed and #items.calls==2 and #move.calls==14 and #begin.calls==0,status.Text)
    assert(not mock.plot:FindFirstChild("Shelves"))
    -- On a fresh plot all fifteen can be supplied together. Two copies
    -- with the same GUID must both be excluded until identity is unique.
    for _,obj in ipairs(shelves:GetChildren()) do obj:Destroy() end
    table.clear(move.calls)
    table.clear(staged)
    -- Duplicate the top layer so all lower layers and the separate
    -- ground square remain usable while that identity is ambiguous.
    for i=0,14 do
        local guid="batch"..i
        local y=i==0 and layer(14).Y or i==1 and single.Y or layer(i-1).Y
        staged[guid]=supply("124",guid,CFrame.new((i%5)*14-28,y,math.floor(i/5)*15-33))
    end
    rebuild=true
    staged.batch1:SetAttribute("Storey",nil)
    local duplicate=supply("124","batch0",CFrame.new(42,layer(14).Y,-33))
    tap()
    assert(armed and #panelMarks==14 and #move.calls==0,status.Text)
    for _,mark in ipairs(panelMarks) do assert(mark.Adornee:GetAttribute("GUID")~="batch0") end
    duplicate:Destroy()
    tap()
    assert(armed and #panelMarks==15 and #move.calls==0,"Additional moves need a fresh preview")
    tap()
    assert(#move.calls==15 and #items.calls==2 and not early and not pending,status.Text)
    assert(checkSpots().count==16 and #begin.calls==0,status.Text)
    print("Guest podium tests passed")
end
