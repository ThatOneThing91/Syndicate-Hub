-- Five aligned chairs from save 17. Some loose guest copies have no F1
-- tag or only a Furniture category. Nearby lookalikes must stay untouched.
do
    mock.clear()
    local owner=mock.new("Player","PlotOwner",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.OriginY,attrs.RotationY=owner.UserId,250,45,35
    local plot=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local furniture=mock.new("Folder","Furniture",plot)
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    banner.Text="Building on Owner's plot · $1,000 left"
    local editor=mock.new("ModuleScript","BuildState",RS.Modules)
    local originalRequire=require
    require=function(module)
        if module==editor then
            return {isOpen=true,GetBuildOwner=function() return owner end,
                FireBuildEvent=function(event,...) event:FireServer(...) end}
        end
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,IsStoreyUnlocked=function(p) return p==owner end}
        end
        return originalRequire(module)
    end
    repair.guest={owner=owner,plot=plot}
    local parts,chairs,prior={},{},{}
    current={name="17",format="plotcopier-1",storeyHeight=15,parts=parts}
    local function add(x,z,category,storey)
        local i=#parts+1
        local target=CFrame.new(x,.4625244,z)*CFrame.Angles(0,math.pi/2,0)
        local p={kind="Item",category="Chairs",id="72",lv=0,name="Modern Dining Chair",
            size={2,2.5,2},cf=packCf(target),boundsOffset=packCf(CFrame.identity)}
        local obj=mock.new("Model",p.name,furniture,
            {ItemId=72,Category=category,GUID=100+i,Storey=storey})
        obj.Size=Vector3.new(table.unpack(p.size))
        obj.CFrame=origin*target+Vector3.new(0,.800049,0)
        parts[i],chairs[i],prior[i]=p,obj,obj:GetPivot()
        return obj,p
    end
    add(-2.25,-31.75,"Chairs",0)
    add(-2,-38.75,"Chairs",nil)
    add(-2.25,-34.25,"Furniture",0)
    add(8,-38.75,"Furniture",nil)
    add(6,-38.75,nil,nil)
    parts[5].grouped=true

    add(-30,12,"Chairs",0):SetAttribute("GroupId","live")
    add(-25,12,"Chairs",1)
    local generic,saved=add(-20,12,"Furniture",0)
    generic.Name,saved.name="Model","Model"
    local _,unnamed=add(-15,12,"Furniture",0)
    unnamed.name=nil
    add(-10,12,"Furniture",0).Name="Dining Stool"
    add(-5,12,"Decorations",0)
    add(0,12,"Furniture",0).Size=Vector3.new(3,2.5,2)
    local high=add(5,12,"Chairs",nil)
    high.boundsCf=high.CFrame+Vector3.new(0,.25,0) -- bottom at +0.2626
    local tilted=add(10,12,"Chairs",nil)
    tilted.boundsCf=tilted.CFrame*CFrame.Angles(math.rad(6),0,0)
    local repeated=add(15,12,"Chairs",0)
    local duplicate=add(20,12,"Chairs",0)
    repeated:SetAttribute("GUID",tostring(duplicate:GetAttribute("GUID")))
    local other,otherPart=add(25,12,"Furniture",0)
    other:SetAttribute("ItemId",73)
    otherPart.id="73"

    local place=mock.remote("PlaceItem")
    local move=mock.remote("MoveItem",function(guid,cf)
        local i=tonumber(guid)-100
        if i>=1 and i<=5 then chairs[i]:PivotTo(cf) end
    end)
    local before=checkSpots()
    for i=1,#parts do
        local issue=before.issues[i]
        assert(issue and issue.kind=="off","A displaced chair must not be ordered again #"..i)
    end
    assert(before.issues[4].row.category=="Furniture" and before.issues[4].row.lv==nil)
    assert(#repair.guestMoves(current,before,false)==5)
    assert(before.issues[4].row.category=="Furniture" and before.issues[4].row.lv==nil,
        "Review must preserve the original scan")
    local function tap() pasteButton.Activated.Fire() end
    tap()
    assert(armed and #armed.guestJobs==5 and #panelMarks==5 and #move.calls==0 and #place.calls==0,status.Text)
    for _,job in ipairs(armed.guestJobs) do
        assert(job.i<=5 and job.row.object==chairs[job.i],"Unsafe chair included in preview")
    end
    tap()
    assert(not armed and not busy and #move.calls==5 and #place.calls==0,status.Text)
    local after=checkSpots()
    assert(after.count==5 and parts[5].grouped,"Verify each chair and preserve saved metadata")
    for _,args in ipairs(move.calls) do
        assert(type(args[1])=="string" and args[7]==0,"Use a normalized ID and F1")
    end
    for i,obj in ipairs(chairs) do
        if i<=5 then
            assert(after.links[i]==obj,"Wrong chair moved #"..i)
            local target=origin*unpackCf(parts[i].cf)
            assert((target.Position-obj:GetPivot().Position).Magnitude<.001)
        else
            assert(obj:GetPivot()==prior[i],"Held item changed #"..i)
        end
    end
    tap()
    assert(not armed and #move.calls==5 and #place.calls==0,"No replacement orders or repeated repairs")
    print("Guest chair height checks passed")
end
