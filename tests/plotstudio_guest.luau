-- The Build menu uses a display name while BUILD FOR lists account names.
do
    mock.clear()
    assert(GUI.Parent==player.PlayerGui,"The copier needs ordinary PlayerGui access")
    local owner=mock.new("Player","BuilderAccount",Players)
    owner.UserId,owner.DisplayName=111,"Grace"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do
            if p.UserId==id then return p end
        end
    end
    -- Only the mock editor appends this opaque marker. A direct send, or
    -- truncating varargs at a nil slot, will fail the packet checks below.
    local editor=mock.new("ModuleScript","BuildState",mock.new("Folder","Build",RS.Modules))
    local activeOwner=owner
    local marker={}
    local build={
        isOpen=true,
        GetBuildOwner=function() return activeOwner end,
        FireBuildEvent=function(remote,...)
            local args=table.pack(...)
            args[args.n+1]=marker
            remote:FireServer(table.unpack(args,1,args.n+1))
        end
    }
    local originalRequire=require
    require=function(module)
        if module==editor then return build end
        return originalRequire(module)
    end
    local mine=mock.plot
    local attrs=table.clone(mine.attrs)
    attrs.OwnerUserId,attrs.OriginX=owner.UserId,300
    local target=mock.new("Model","Plot2",mine.Parent,attrs)
    local menu=mock.new("ScreenGui","Build",player.PlayerGui)
    local forbidden=mock.new("TextLabel","Unreadable",player.PlayerGui)
    setmetatable(forbidden,{__index=function(obj,k)
        if k=="Text" then error("The current thread cannot access 'Instance' (lacking capability Plugin)") end
        return Instance.__index(obj,k)
    end})
    local ownLabel=mock.new("TextLabel","CopierStatus",GUI)
    ownLabel.Text="Building on Wrong's plot · $250,000 left"
    local targetEvent=mock.new("RemoteFunction","SetBuildTarget",mock.events)
    local reselections=0
    function targetEvent:InvokeServer() reselections+=1 end
    local banner=mock.new("TextLabel","Target",menu)
    banner.Text="Building on Grace's plot · $250,000 left"
    menu.Enabled=false
    current={name="17",format="plotcopier-1",parts={
        {kind="Floor",category="Floors",id="32",lv=0,size={8,.5,8},cf=packCf(CFrame.new(0,-.25,0))},
        {kind="Wall",category="Walls",id="3",lv=0,length=10,size={10,15,.5},cf=packCf(CFrame.new(0,7.5,8))}
    }}
    local order=mock.remote("PlaceFloor",function(id,cat,cf,w,d)
        assert(cf.X==300,"Wrong destination")
        local folder=mock.new("Folder","Floors",target)
        local slab=mock.new("Model","Item",folder,{ItemId=id,Category=cat,GUID="guest1",Storey=0})
        slab.CFrame,slab.Size=cf,Vector3.new(w,.5,d)
    end)
    local walls=mock.remote("PlaceWall",function(id,cat,a,b,length,angle,y)
        local cf=CFrame.new((a.X+b.X)/2,y+7.5,a.Z)
        local wall=mock.new("Model","Item",mock.new("Folder","Structures",target),
            {ItemId=id,Category=cat,GUID="guestWall",Storey=0,WallCFrame=cf,WallLength=length})
        wall.CFrame,wall.Size=cf,Vector3.new(length,15,.5)
    end)
    local function tap() pasteButton.Activated.Fire() end
    assert(not repair.guideButton.Visible,"A guide purchase is only available on a guest plot")
    repair.selector.Activated.Fire()
    for _,button in ipairs(leftScroll:GetChildren()) do
        if button:IsA("TextButton") and button.Text:find("@BuilderAccount",1,true) then
            button.Activated.Fire()
            break
        end
    end
    assert(repair.guest and repair.guest.plot==target,status.Text)
    assert(repair.guideButton.Visible and repair.guideButton.Text=="GUIDE SHAPE","Guest guide button missing")
    tap()
    assert(not armed and #order.calls==0)
    menu.Enabled=true
    -- Opening Build disables other screens. Restore our own controls only.
    local function hide(control,key)
        control[key]=false
        control:GetPropertyChangedSignal(key).Fire()
    end
    local unrelated=mock.new("ScreenGui","Inventory",player.PlayerGui)
    unrelated.Enabled=false
    hide(GUI,"Enabled")
    assert(GUI.Enabled and win.Visible and not bubble.Visible)
    assert(menu.Enabled and not unrelated.Enabled and not armed and #order.calls==0)
    -- An owner lookup which suspends must not leave a preview alive or
    -- release an order when the obsolete callback eventually returns.
    do
        local lookup=build.GetBuildOwner
        local oldThread
        build.GetBuildOwner=function()
            oldThread=coroutine.running()
            coroutine.yield()
            return owner
        end
        local attempt=coroutine.create(tap)
        assert(coroutine.resume(attempt))
        assert(coroutine.status(attempt)=="dead" and not checking and not armed)
        assert(status.Text:find("owner check unavailable") and #order.calls==0,status.Text)
        assert(oldThread and not coroutine.resume(oldThread))
        build.GetBuildOwner=lookup
    end
    -- Simulate an editor callback that leaves its calling thread unable to
    -- write the copier GUI. In 4.26 both the step 5 update and its cleanup
    -- failed, leaving the preview clock alive until the 20-second timeout.
    do
        local noUi={}
        local oldOwner,oldDelay=build.GetBuildOwner,task.delay
        local oldStatus,oldDetail=status,detail
        local timer
        task.delay=function(seconds,fn,request)
            assert(seconds==1)
            timer=function() fn(request) end
        end
        build.GetBuildOwner=function()
            noUi[coroutine.running()]=true
            return oldOwner()
        end
        local function guarded(label)
            return setmetatable({},{__index=label,__newindex=function(_,k,v)
                assert(not noUi[coroutine.running()],"UI unavailable after editor callback")
                label[k]=v
            end})
        end
        status,detail=guarded(status),guarded(detail)
        local start=#logs
        local ok,err=coroutine.resume(coroutine.create(tap))
        local preview=armed
        for _=1,20 do
            if not timer then break end
            local tick=timer
            timer=nil
            tick()
        end
        status,detail=oldStatus,oldDetail
        build.GetBuildOwner,task.delay=oldOwner,oldDelay
        local trace=table.concat(logs,"\n",start+1)
        assert(not trace:find("Preview stalled",1,true),trace)
        assert(ok,err)
        assert(next(noUi) and preview and armed==preview and not checking,trace)
        assert(not trace:find("Checking move settings",1,true),trace)
    end
    assert(armed and armed.plot==target and #order.calls==0,status.Text)
    banner.Text="Building on Tester's plot · $250,000 left"
    tap()
    assert(not armed and #order.calls==0,status.Text)
    banner.Text="Building on Grace's plot · $0 left"
    tap()
    assert(not armed and #order.calls==0 and status.Text:find("allowance"),status.Text)
    banner.Text="Building on <b>Grace</b>’s plot · $250,000 left"
    local other=mock.new("Player","Other",Players)
    other.UserId,other.DisplayName=222,"GRACE"
    assert(not repair.allowed(target),"Duplicate display name")
    other.Name,other.DisplayName="grace","Other"
    assert(not repair.allowed(target),"Conflicts with another username")
    other:Destroy()
    assert(repair.allowed(target))
    banner.Text="Building on @Grace's plot · $250,000 left"
    assert(not repair.allowed(target),"Explicit @ must match the account")
    banner.Text="Building on @BuilderAccount's plot · $250,000 left"
    assert(repair.allowed(target))
    owner.DisplayName="Blue Moon"
    banner.Text="Building on Blue Moon's plot · $250,000 left"
    assert(repair.allowed(target))
    owner.DisplayName="Grace"
    banner.Text="Building on Grace's plot · $250,000 left"
    target:SetAttribute("OwnerUserId",player.UserId)
    assert(not repair.allowed(target))
    target:SetAttribute("OwnerUserId",owner.UserId)
    tap()
    assert(armed and #order.calls==0,status.Text)
    build.isOpen=false
    assert(not repair.allowed(target),"Closed native Build menu")
    tap()
    assert(not armed and #order.calls==0 and #walls.calls==0,status.Text)
    build.isOpen=true
    tap()
    assert(armed and #order.calls==0,status.Text)
    activeOwner=player
    assert(not repair.allowed(target),"The native editor targets another owner")
    tap()
    assert(not armed and #order.calls==0 and #walls.calls==0,status.Text)
    activeOwner=owner
    tap()
    assert(armed and #order.calls==0,status.Text)
    do
        local saved,oldDefer=armed,task.defer
        local queue={}
        task.defer=function(fn) table.insert(queue,fn) end
        task.wait(.2)
        hide(GUI,"Enabled")
        hide(win,"Visible")
        hide(pasteButton,"Visible")
        assert(#queue==1)
        table.remove(queue)()
        assert(GUI.Enabled and win.Visible and pasteButton.Visible)
        assert(pasteButton.Text=="CONFIRM REPAIR" and armed==saved)
        assert(#order.calls==0 and #walls.calls==0 and reselections==0)
        for _,b in ipairs(top:GetChildren()) do
            if b.Text=="—" then b.Activated.Fire() end
        end
        assert(minimized and not win.Visible and bubble.Visible)
        task.wait(.2)
        hide(GUI,"Enabled")
        hide(bubble,"Visible")
        table.remove(queue)()
        assert(GUI.Enabled and bubble.Visible and not win.Visible)
        bubble.Activated.Fire()
        assert(win.Visible and not bubble.Visible and armed==saved and #order.calls==0)
        task.defer=oldDefer
    end
    tap()
    assert(#order.calls==1 and not busy and not armed,status.Text)
    local floor=order.calls[1]
    assert(floor.n==9 and floor[6]==nil and floor[7]==nil and floor[8]==0 and floor[9]==marker)
    assert(#walls.calls==1,status.Text)
    local wall=walls.calls[1]
    assert(wall.n==12 and wall[8]==nil and wall[9]==nil and wall[10]==nil and
        wall[11]==0 and wall[12]==marker,"Native wall arguments changed")
    assert(checkSpots().count==2,status.Text)
    assert(not mine:FindFirstChild("Floors") and not mine:FindFirstChild("Structures"))

    -- A silent editor must not receive a whole batch. A late first piece
    -- should release the remaining orders only after it has appeared.
    for _,folder in ipairs(target:GetChildren()) do folder:Destroy() end
    current={name="guestShapes",format="plotcopier-1",parts={}}
    for i=1,10 do
        current.parts[i]={kind="Item",category="Shapes",id="258",lv=0,
            size={2,2,2},cf=packCf(CFrame.new(4*i-20,1,0))}
    end
    local shapes=mock.new("Folder","Shapes",target)
    local silent,pending,early=true,false,false
    local items=mock.remote("PlaceItem",function(id,cat,cf,paint,material,step,size,lv)
        if silent then return end
        if pending then early=true end
        local function arrive()
            local obj=mock.new("Model","Item",shapes,{ItemId=id,Category=cat,
                GUID="guestShape"..cf.X,Storey=lv})
            obj.CFrame,obj.Size=cf,size
        end
        if not pending and #shapes:GetChildren()==0 then
            pending=true
            local due=mock.time+.8
            mock.onWait=function()
                if mock.time<due then return end
                mock.onWait=nil
                pending=false
                arrive()
            end
        else
            arrive()
        end
    end)
    local native=build.FireBuildEvent
    local failed=0
    build.FireBuildEvent=function()
        failed+=1
        error("mock editor unavailable")
    end
    tap()
    tap()
    assert(failed==1 and #items.calls==0 and not busy and not armed,
        "Native failure must stop without direct fallback")
    build.FireBuildEvent=native
    tap()
    assert(armed and #items.calls==0,status.Text)
    tap()
    assert(#items.calls==1 and not busy and not armed,"Unverified guest batch: "..#items.calls)
    silent=false
    tap()
    assert(armed and #items.calls==1,status.Text)
    tap()
    assert(not pending and not early and #items.calls==11,status.Text)
    for _,args in ipairs(items.calls) do
        assert(args.n==9 and args[7]==Vector3.new(2,2,2) and args[8]==0 and args[9]==marker)
    end
    assert(checkSpots().count==10 and not mine:FindFirstChild("Shapes"),status.Text)
    -- Same floor counts as save 17, synthetic shapes. The only upper
    -- platform must not be the first test of guest placement.
    for _,child in ipairs(shapes:GetChildren()) do child:Destroy() end
    table.clear(items.calls)
    current={name="guestLarge",format="plotcopier-1",parts={}}
    for floor,count in ipairs({684,585,772,64,20}) do
        for j=1,count do
            local lv=floor-1
            table.insert(current.parts,{kind="Item",category="Shapes",id="258",lv=lv,
                size={2,2,2},cf=packCf(CFrame.new((j%30)*3-44,lv*15+1,math.floor(j/30)*3-44))})
        end
    end
    current.parts[1270]={kind="Item",category="Shapes",id="456",lv=2,deck=true,
        size={7,.5,7},cf=packCf(CFrame.new(4,30.325,31.5))}
    require=function(module)
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,IsStoreyUnlocked=function(p) return p==owner end}
        end
        return originalRequire(module)
    end
    silent=true
    local realStatus=status
    local suspended
    status=setmetatable({},{__index=realStatus,__newindex=function(_,key,value)
        if key=="Text" and value:find("Preparing confirmation",1,true) then
            suspended=coroutine.running()
            coroutine.yield()
        end
        realStatus[key]=value
    end})
    tap()
    status=realStatus
    assert(suspended and coroutine.status(suspended)=="dead" and not checking)
    assert(#items.calls==0 and pasteButton.Text=="CONFIRM REPAIR")
    assert(armed and #current.parts==2125,status.Text)
    -- A failed indexing paint must not cancel support checks, suppress
    -- the first order, or trigger a new server target selection.
    local denied=0
    status=setmetatable({},{__index=realStatus,__newindex=function(_,key,value)
        if key=="Text" and value:find("Indexing decks",1,true) then
            denied+=1
            error("The current thread cannot access 'Instance' (lacking capability Plugin)")
        end
        realStatus[key]=value
    end})
    tap()
    status=realStatus
    assert(denied==1 and reselections==0)
    assert(table.concat(logs,"\n"):find("Supports indexed",1,true))
    assert(#items.calls==1 and items.calls[1][8]==0 and status.Text:find("unconfirmed"),status.Text)
    -- Loss of real controls, allowance or the owner during indexing must
    -- still prevent any order, even when cosmetic updates are optional.
    for _,lost in ipairs({"menu","owner","allowance","controls"}) do
        table.clear(items.calls)
        tap()
        assert(armed)
        mock.onWait=function()
            if not status.Text:find("Indexing decks",1,true) then return end
            mock.onWait=nil
            if lost=="menu" then menu.Enabled=false
            elseif lost=="owner" then activeOwner=player
            elseif lost=="allowance" then banner.Text="Building on Grace's plot · $0 left"
            else GUI.Enabled=false end
        end
        tap()
        assert(not mock.onWait and not busy and not armed and #items.calls==0 and reselections==0,lost)
        menu.Enabled,GUI.Enabled,activeOwner=true,true,owner
        banner.Text="Building on Grace's plot · $250,000 left"
    end
    -- If orders dry up later, pause after a bounded batch as well.
    table.clear(items.calls)
    silent=false
    build.FireBuildEvent=function(...)
        native(...)
        silent=true
    end
    tap()
    tap()
    assert(#items.calls>1 and #items.calls<=16 and status.Text:find("stopped verifying"),status.Text)
    assert(#shapes:GetChildren()==1)
    build.FireBuildEvent=native
    editor:Destroy()
    assert(not repair.allowed(target),"Missing BuildState must block guest orders")
    require=originalRequire
    repair.guest=nil
    updatePlotRows(true)
    assert(not repair.guideButton.Visible and repair.sell.button.Text=="STACK SELL AREA")
    assert(repair.stackButton.Visible~=false and repair.stackButton.Text=="MOVE PODIUMS","Owner move control unavailable")
    assert(not repair.destination(),"Guest banner must block own-plot orders")
    menu.Enabled=false
    assert(repair.destination()==mine)
    task.wait(.2)
    local queued
    task.defer=function(fn) queued=fn end
    hide(GUI,"Enabled")
    shutdown()
    queued()
    assert(not GUI.Parent and not GUI.Enabled,"Close must win over a pending restore")
    print("Plot Studio guest checks passed")
end
