-- Save 17 on a new plot slot. A verified shape must not authorize a
-- second order for an unanswered palm, even if another prop arrives.
do
    mock.clear()
    local owner=mock.new("Player","PlotOwner",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.RotationY=owner.UserId,240,35
    attrs.SizeX,attrs.SizeZ=180,180
    local plot=mock.new("Model","Plot7",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local outdoor=mock.new("Folder","Outdoor",plot)
    local shapes=mock.new("Folder","Shapes",plot)
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    banner.Text="Building on Owner's plot · $1,000 left"
    local editor=mock.new("ModuleScript","BuildState",RS.Modules)
    local oldRequire=require
    require=function(module)
        if module==editor then
            return {isOpen=true,GetBuildOwner=function() return owner end,
                FireBuildEvent=function(event,...) event:FireServer(...) end}
        end
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,GridSteps={1,.5,.25},IsStoreyUnlocked=function(p) return p==owner end}
        end
        return oldRequire(module)
    end
    repair.guest={owner=owner,plot=plot}
    local function tap() pasteButton.Activated.Fire() end
    local shape={kind="Item",category="Shapes",id="258",lv=0,size={2,2,2},cf=packCf(CFrame.new(0,1,0))}
    local palm={kind="Item",category="Outdoor",id="205",lv=0,
        size={8.11,7.5455,8.044},cf=packCf(CFrame.new(62.846069,3.884277,-19.00003))}
    local bush={kind="Item",category="Outdoor",id="232",lv=3,
        size={4,3.5,4},cf=packCf(CFrame.new(-2.75,52.125,51))}
    local move=mock.remote("MoveItem")
    local place=mock.remote("PlaceItem",function(id,cat,cf,_,_,_,size,lv)
        if id=="205" then return end
        local obj=mock.new("Model","Item",cat=="Outdoor" and outdoor or shapes,
            {ItemId=id,Category=cat,GUID="prop"..id,Storey=lv})
        obj.CFrame,obj.Size=cf,size or Vector3.new(table.unpack(bush.size))
    end)
    current={name="17",created=123,format="plotcopier-1",parts={shape,palm,bush}}
    local prior,path=readProgress(current,mock.plot)
    prior.attempts["2"]=3
    writeProgress(prior,path,{2})
    tap()
    assert(armed and armed.guestOrders[2] and #place.calls==0,"Other plot's hold leaked into this preview")
    tap()
    local state=checkSpots()
    assert(state.count==2 and state.matched[1] and state.matched[3] and state.issues[2].kind=="missing",status.Text)
    assert(#place.calls==3 and place.calls[1][1]=="258" and place.calls[2][1]=="205"
        and place.calls[3][1]=="232","One confirmation sent "..#place.calls.." orders for three targets")
    assert(readProgress(current,plot).attempts["2"]==1 and readProgress(current,mock.plot).attempts["2"]==3)

    -- A loose palm arrives low. Two distinct confirmations leave it at
    -- its original position. The same move must then yield to other work.
    local tree=mock.new("Model","Bottle Palm Tree",outdoor,
        {Category="Outdoor",ItemId="205",Storey=0,GUID="tree"})
    tree.Size=Vector3.new(table.unpack(palm.size))
    tree.CFrame=origin*CFrame.new(62.75,2.884277,-19)
    for attempt=1,2 do
        tap()
        assert(armed and #armed.guestJobs==1 and armed.guestJobs[1].heightOnly and not armed.guestOrders[2],status.Text)
        tap()
        assert(#move.calls==attempt and #place.calls==3,status.Text)
    end
    tap()
    assert(not armed and #move.calls==2 and #place.calls==3,"Identical stalled move offered a third time")
    state.links[3]:Destroy()
    tap()
    assert(armed and #armed.guestJobs==0 and armed.guestOrders[3],status.Text)
    tap()
    assert(#move.calls==2 and #place.calls==4 and place.calls[4][1]=="232" and checkSpots().matched[3],status.Text)
    tree:PivotTo(origin*CFrame.new(62.75,3.134277,-19))
    tap()
    assert(armed and #armed.guestJobs==1 and armed.guestJobs[1].row.object==tree and
        #move.calls==2 and #place.calls==4,"Changed source should be eligible for fresh confirmation")
    print("Guest outdoor retry checks passed")
end
