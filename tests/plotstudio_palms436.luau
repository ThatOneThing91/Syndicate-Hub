-- Preserve approved horizontal positions when only height is representable.
do
    mock.clear()
    local owner=mock.new("Player","OwnerAccount",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.OriginZ,attrs.RotationY=owner.UserId,250,120,35
    attrs.SizeX,attrs.SizeZ=180,180
    local plot=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local outdoor=mock.new("Folder","Outdoor",plot)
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
    local size={8.11,7.5455,8.044}
    local function palm(lv,cf)
        return {kind="Item",category="Outdoor",id="205",lv=lv,size=size,cf=packCf(cf)}
    end
    local function live(id,lv,cf)
        local obj=mock.new("Model","Bottle Palm Tree",outdoor,
            {Category="Outdoor",ItemId="205",Storey=lv,GUID=id})
        obj.Size,obj.CFrame=Vector3.new(table.unpack(size)),origin*cf
        return obj
    end
    local yaw=CFrame.Angles(0,-math.pi/3,0)
    local parts={palm(0,CFrame.new(62.3642578,7.884277,-55.297943)*yaw),
        palm(0,CFrame.new(62.846069,3.884277,-19.00003))}
    current={name="PalmHeights",format="plotcopier-1",parts=parts}
    local trees={a=live("a",0,CFrame.new(62.25,2.8844,-55.25)*yaw),
        b=live("b",0,CFrame.new(62.749939,2.884277,-18.99997))}
    local place=mock.remote("PlaceItem")
    local move=mock.remote("MoveItem",function(guid,cf)
        local tree=trees[guid]
        if not tree then return end
        local d=tree:GetPivot().Position-cf.Position
        if d.X*d.X+d.Z*d.Z<.000001 then tree:PivotTo(cf) end
    end)
    tap()
    assert(armed and armed.guestJobs.heightOnly==2 and #panelMarks==2 and #move.calls==0,detail.Text)
    assert(armed.guestJobs[1].i==2 and detail.Text:find("Keep palm X/Z",1,true),detail.Text)
    tap()
    assert(#move.calls==2 and #place.calls==0,status.Text)
    local after=checkSpots()
    assert(after.count==1 and after.matched[2] and after.issues[1].kind=="off",status.Text)
    assert(math.abs(after.issues[1].distance-.1239)<.001)
    assert(math.abs(origin:ToObjectSpace(trees.a:GetPivot()).Y-7.884277)<.001)
    assert(table.concat(logs,"\n"):find("height verified",1,true))
    tap()
    assert(not armed and #move.calls==2 and #place.calls==0,"No duplicate height adjustment")

    -- A pair of possible F4 palms stays ambiguous. Neither is an F1 spare.
    parts[3]=palm(3,CFrame.new(1.5,49.125,67))
    parts[4]=palm(0,CFrame.new(63.817,5.316,-36.964))
    local first=live("up1",3,CFrame.new(1.5,45.125,67))
    local second=live("up2",3,CFrame.new(1.5,45.125,67))
    local progress,path=readProgress(current,plot)
    progress.attempts={["4"]=1}
    writeProgress(progress,path,{3,4})
    after=checkSpots()
    assert(after.issues[3].kind=="ambiguous" and after.issues[3].candidateCount==2)
    assert(after.issues[4].kind=="missing","Unrelated F4 ambiguity blocked F1")
    tap()
    assert(armed and #armed.guestJobs==0 and armed.guestOrders[4] and not armed.guestOrders[3],status.Text)
    local sameFloor=live("different",0,CFrame.new(0,2.88,1))
    tap()
    assert(not armed and #move.calls==2 and #place.calls==0,"Unassigned F1 palm must prevent a new purchase")
    sameFloor:Destroy()
    second:Destroy()
    first:SetAttribute("GroupId","locked")
    after=checkSpots()
    assert(after.issues[3].kind=="blocked" and after.issues[4].kind=="missing")
    first:SetAttribute("Storey",nil)
    after=checkSpots()
    assert(after.issues[4].kind=="blocked","Unknown floor must not authorize a repeat")
    print("Guest palm height checks passed")
end
