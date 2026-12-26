-- A vehicle in any state must not change the main build's score or orders.
-- Use the same blueprint for the owner's and the guest's regular repair.
do
    mock.clear()
    local owner=mock.new("Player","PlotOwner",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.RotationY=owner.UserId,250,35
    local destination=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    local editor=mock.new("ModuleScript","BuildState",RS.Modules)
    local originalRequire=require
    require=function(module)
        if module==editor then
            return {isOpen=true,GetBuildOwner=function() return owner end,
                FireBuildEvent=function(event,...) event:FireServer(...) end}
        end
        return originalRequire(module)
    end
    local function tap() pasteButton.Activated.Fire() end
    local function saved(id,x,z)
        return {kind="Item",category="Outdoor",id=id,lv=0,size={4,3.5,4},cf=packCf(CFrame.new(x,2,z))}
    end
    local vehicles={}
    for i,id in ipairs({"9007","9009","9010","9036","9037","9040","9053","9062","9065"}) do
        vehicles[i]=saved(id,-40+8*i,-24)
    end
    local bush,palm=saved("232",11,16),saved("205",24,20)
    local move=mock.remote("MoveItem")
    local outdoor
    local function live(p,guid,cf)
        local obj=mock.new("Model","Item",outdoor,{ItemId=p.id,Category=p.category,Storey=0,GUID=guid})
        obj.CFrame,obj.Size=cf,Vector3.new(table.unpack(p.size))
        return obj
    end
    local place=mock.remote("PlaceItem",function(id,cat,cf)
        if id==bush.id and cat==bush.category then live(bush,"bush",cf) end
    end)
    for _,mode in ipairs({"owner","guest"}) do
        local guest=mode=="guest"
        local plot=guest and destination or mock.plot
        local origin=plotFrame(plot)
        repair.guest=guest and {owner=owner,plot=plot} or nil
        banner.Text=guest and "Building on Owner's plot · $1,000 left" or ""
        outdoor=mock.new("Folder","Outdoor",plot)
        table.clear(place.calls)
        local parts=table.clone(vehicles)
        table.insert(parts,9,bush)
        parts[11]=palm
        current={name="Vehicles_"..mode,created=1234,format="plotcopier-1",storeyHeight=15,parts=parts}
        local parked=live(parts[1],"parked",origin*unpackCf(parts[1].cf))
        local off=live(parts[2],"off",origin*unpackCf(parts[2].cf)*CFrame.new(0,-1,0))
        local extra=live(parts[4],"elsewhere",origin*CFrame.new(-31,2,27))
        local offPose,extraPose=off:GetPivot(),extra:GetPivot()
        live(palm,"palm",origin*unpackCf(palm.cf))
        -- The last run attempted #4 and a stray of the same type blocks
        -- another order there. Other vehicle entries are simply missing.
        local progress,path=readProgress(current,plot)
        progress.attempts["4"]=2
        progress.hasScan=true
        writeProgress(progress,path,{3,4,5,6,7,8,9,10})
        tap()
        assert(armed and not busy and #place.calls==0 and #move.calls==0,mode.." preview "..status.Text)
        assert(status.Text:find("1/2",1,true),mode.." must count the palm alone. "..status.Text)
        if guest then
            assert(armed.guestOrders[9],"Missing bush should retain saved index #9")
            for i in pairs(armed.guestOrders) do assert(i==9,"Unexpected guest order #"..i) end
            parked:Destroy() -- A vehicle leaving after preview cannot change the approved work.
        end
        tap()
        assert(not busy and not armed and #move.calls==0 and #place.calls==1,mode.." orders "..status.Text)
        assert(place.calls[1][1]==bush.id and place.calls[1][2]==bush.category)
        assert((place.calls[1][3].Position-(origin*unpackCf(bush.cf)).Position).Magnitude<.001)
        assert(status.Text:find("2/2",1,true) and not status.Text:find("INCOMPLETE",1,true),
            mode.." must finish with two verified build objects. "..status.Text)
        assert(off:GetPivot()==offPose and extra:GetPivot()==extraPose,"A vehicle moved")
        assert(current.parts==parts and #parts==11 and parts[9]==bush and parts[11]==palm)
        for i,v in ipairs(vehicles) do assert(parts[i<9 and i or i+1]==v,"Original blueprint reordered") end
        local after=readProgress(current,plot)
        assert(after.partCount==11 and after.attempts["9"]==1,"Lost the original blueprint index")
        assert(not after.attempts["4"] or after.attempts["4"]==2,"Vehicle attempt count increased")
        assert(#after.lastMissing==0,"Main progress still expects vehicles")
        local full=checkSpots()
        assert(full.issues[2].kind=="off" and full.issues[3].kind=="missing" and full.issues[4].kind=="blocked")
        assert(status.Text:find("Full save",1,true) and full.count==(guest and 2 or 3))
        assert(table.concat(logs,"\n"):find("Main build | 2/2 correct | 0 unresolved | 9 vehicles excluded",1,true))
        tap()
        assert(not armed and #place.calls==1 and #move.calls==0,"Completed save should stay complete")
        current={name="OnlyVehicles_"..mode,format="plotcopier-1",parts=table.clone(vehicles)}
        tap()
        assert(not busy and not armed and #place.calls==1 and #move.calls==0,"Vehicle-only save armed a build")
        assert(not status.Text:lower():find("error",1,true),status.Text)
    end
    -- Match the 2,125-entry save without assuming a range of vehicle IDs.
    local parts=table.clone(vehicles)
    for i=10,2125 do parts[i]=palm end
    parts[10]={kind="Item",category="Outdoor",id="9008"}
    parts[11]={kind="Item",category="Shapes",id="9007"}
    parts[12]={kind="Item",category="Outdoor",id="280"}
    parts[13]={kind="Item",category="Shelves",id="124"}
    parts[1]=saved(9007,20,0)
    local scope=repair.buildScope({parts=parts})
    assert(scope.total==2116 and scope.ignored[1] and not scope.ignored[10] and not scope.ignored[11])
    print("Vehicle exclusion checks passed")
end
