-- A missing F2 elevator used to stall guest repairs before the F4 props.
do
    mock.clear()
    local owner=mock.new("Player","PlotOwner",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX=owner.UserId,240
    local plot=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local outdoor=mock.new("Folder","Outdoor",plot)
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    banner.Text="Building on Owner's plot · $1,000 left"
    local editor=mock.new("ModuleScript","BuildState",RS.Modules)
    local originalRequire=require
    local gridSteps={1,.5,.25}
    require=function(module)
        if module==editor then
            return {isOpen=true,GetBuildOwner=function() return owner end,
                FireBuildEvent=function(event,...) event:FireServer(...) end}
        end
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,GridSteps=gridSteps,IsStoreyUnlocked=function(p) return p==owner end}
        end
        return originalRequire(module)
    end
    repair.guest={owner=owner,plot=plot}
    local function tap() pasteButton.Activated.Fire() end
    local elevator={kind="Item",category="Outdoor",id="280",lv=1,
        size={10,12,10.15},cf=packCf(CFrame.new(20,24.375,30))}
    local bush={kind="Item",category="Outdoor",id="232",lv=3,
        size={4,3.5,4},cf=packCf(CFrame.new(-12,52.125,30))}
    current={name="GuestElevator",format="plotcopier-1",parts={elevator,bush}}
    local progress,path=readProgress(current,plot)
    progress.attempts["1"]=2
    writeProgress(progress,path,{})
    local place=mock.remote("PlaceItem",function(id,cat,cf,_,_,_,_,lv)
        if id~="232" then return end
        local model=mock.new("Model","Bush",outdoor,{Category=cat,ItemId=id,GUID="bush",Storey=lv})
        model.CFrame,model.Size=cf,Vector3.new(table.unpack(bush.size))
    end)
    tap()
    tap()
    assert(#place.calls==1 and place.calls[1][1]=="280","Third attempt should still be available")
    tap()
    assert(armed and table.concat(logs,"\n"):find("Elevator #1 held after 3 attempts",1,true),status.Text)
    tap()
    assert(#place.calls==2 and place.calls[2][1]=="232" and checkSpots().matched[2],status.Text)
    tap()
    assert(not armed and #place.calls==2 and status.Text:find("elevator spot held"),status.Text)

    -- The owner's arrival at an offset remains eligible for a move.
    local model=mock.new("Model","Elevator",outdoor,{Category="Outdoor",ItemId="280",GUID="lift",Storey=1})
    model.Size=Vector3.new(table.unpack(elevator.size))
    model.CFrame=origin*unpackCf(elevator.cf)+Vector3.new(0,-4,0)
    local move=mock.remote("MoveItem",function(guid,cf) if guid=="lift" then model:PivotTo(cf) end end)
    tap()
    tap()
    assert(#move.calls==1 and #place.calls==2 and checkSpots().count==2,status.Text)

    -- A missing F1 palm with three earlier failures also yields to a fresh
    -- upstairs bush. Vehicles follow the separate owner-only rule.
    outdoor:FindFirstChild("Bush"):Destroy()
    local palm={kind="Item",category="Outdoor",id="205",lv=0,
        size={8.11,7.55,8.04},cf=packCf(CFrame.new(-18,3,10))}
    local van={kind="Item",category="Outdoor",id="9040",lv=0,
        size={14,12,29},cf=packCf(CFrame.new(-30,5,-18))}
    current={name="GuestPalm",format="plotcopier-1",parts={palm,van,bush}}
    progress,path=readProgress(current,plot)
    progress.attempts={["1"]=3,["2"]=4}
    writeProgress(progress,path,{})
    assert(not repair.holdGuestOutdoor(van,{kind="missing",attempts=4}))
    assert(not repair.holdGuestOutdoor(palm,{kind="off",attempts=4}))
    tap()
    assert(armed and table.concat(logs,"\n"):find("Outdoor 205 #1 held after 3 attempts",1,true),status.Text)
    tap()
    assert(#place.calls==3 and place.calls[3][1]=="232" and checkSpots().matched[3],status.Text)
    tap()
    assert(not armed and #place.calls==3 and status.Text:find("1 outdoor spot held"),status.Text)
    repair.guest=nil
    assert(not repair.holdGuestOutdoor(elevator,{kind="missing",attempts=3}))
    assert(not repair.holdGuestOutdoor(palm,{kind="missing",attempts=3}))

    -- Save 17, spot #1986. A captured group can have a loose copy on F2.
    -- Changing the saved elevation by .25 alone leaves .121 horizontal error.
    local target=CFrame.new(56.7020263671875,24.3751220703125,56.63893127441406)
    local source=CFrame.new(56.75,24.1251220703125,56.750030517578125)
    local saved=table.clone(elevator)
    saved.grouped,saved.cf=true,packCf(target)
    current={name="17",created=111,format="plotcopier-1",parts={saved}}
    model:PivotTo(origin*source)
    repair.guest={owner=owner,plot=plot}
    local issue=checkSpots().issues[1]
    assert(issue and issue.kind=="off" and canMove(saved,issue,nil),"Loose elevator was held")
    assert(not canMove(saved,issue,{}),"Owner move rules changed")
    model:SetAttribute("GroupId","locked")
    tap()
    assert(not armed and #move.calls==1,"Live group must be held")
    model:SetAttribute("GroupId",nil)
    tap()
    local job=armed and armed.guestJobs[1]
    assert(job and job.heightOnly and job.step==.25 and math.abs(job.residual-.121)<.001,status.Text)
    assert(detail.Text:find("Keep X/Z",1,true) and
        table.concat(logs,"\n"):find("Elevator #1 height only",1,true),detail.Text)
    tap()
    local after=checkSpots()
    assert(#move.calls==2 and #place.calls==3 and after.count==0 and after.issues[1].kind=="off",status.Text)
    local actual=origin:ToObjectSpace(model:GetPivot())
    assert(math.abs(actual.Y-target.Y)<.001 and math.abs(actual.X-source.X)<.001 and
        math.abs(actual.Z-source.Z)<.001 and math.abs(after.issues[1].distance-.121)<.001)
    tap()
    assert(not armed and #move.calls==2,"No repeat after height is already correct")

    -- A finer editor grid can bring all three axes within tolerance.
    -- Do not silently substitute a different move after the preview.
    model:PivotTo(origin*source)
    tap()
    assert(armed and armed.guestJobs[1].heightOnly,status.Text)
    table.insert(gridSteps,.125)
    tap()
    job=armed and armed.guestJobs[1]
    assert(job and not job.heightOnly and job.step==.125 and #move.calls==2,status.Text)
    tap()
    assert(#move.calls==3 and move.calls[3][4]==.125 and #place.calls==3 and checkSpots().count==1,status.Text)
    assert(saved.grouped and unpackCf(saved.cf).X==target.X,"Save changed during correction")
    print("Guest elevator checks passed")
end
