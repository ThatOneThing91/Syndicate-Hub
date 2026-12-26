-- Guest repair should skip owner-only targets and continue past an isolated
-- missing item without relaxing the first-order checks on an empty plot.
do
    mock.clear()
    local owner=mock.new("Player","PlotOwner",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do if p.UserId==id then return p end end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.RotationY=owner.UserId,240,35
    local plot=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local shelves=mock.new("Folder","Shelves",plot)
    local outdoor=mock.new("Folder","Outdoor",plot)
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    local editor=mock.new("ModuleScript","BuildState",RS.Modules)
    local activeOwner=owner
    local build={
        isOpen=true,
        GetBuildOwner=function() return activeOwner end,
        FireBuildEvent=function(event,...) event:FireServer(...) end,
    }
    local originalRequire=require
    require=function(module)
        if module==editor then return build end
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,GridSteps={1,.5,.25},IsStoreyUnlocked=function(p) return p==owner end}
        end
        return originalRequire(module)
    end
    repair.guest={owner=owner,plot=plot}
    local function tap() pasteButton.Activated.Fire() end
    local box=CFrame.new(0,0,-1.225)
    local function podium(guid,cf)
        local obj=mock.new("Model","Modern Large Floor Podium",shelves,
            {ItemId="124",Category="Shelves",GUID=guid,Storey=0})
        obj.Size,obj.boundsCf=Vector3.new(7.6,.6,10.05),box
        obj:PivotTo(origin*cf)
        local slot=mock.new("Attachment","SnapPoint1",obj,{SlotWidth=6.5,SlotDepth=6.5})
        slot.WorldCFrame=obj:GetPivot()*CFrame.new(0,.3,0)
        return obj
    end
    local function square(y)
        return {kind="Item",category="Shelves",id="124",lv=0,name="Modern Large Floor Podium",
            cf=packCf(CFrame.new(20,y,24)),size={7.6,.6,10.05},boundsOffset=packCf(box)}
    end
    local function prop(id,lv,size,x,y,z)
        return {kind="Item",category="Outdoor",id=id,lv=lv,size=size,cf=packCf(CFrame.new(x,y,z))}
    end
    local van=prop("9040",0,{14,12,29},-30,5,-18)
    local elevator=prop("280",1,{10,12,10.15},20,24.375,30)
    local palm=prop("205",0,{8.11,7.55,8.04},-18,3,10)
    local secondPalm=prop("205",0,palm.size,1,3,14)
    local bush=prop("232",0,{4,3.5,4},-12,2,30)
    local bonsai=prop("233",3,{7.35,11.97,7.32},-20,49.125,24)
    local move=mock.remote("MoveItem")
    local mode,base,spare,vehicle
    local place=mock.remote("PlaceItem",function(id,cat,cf,_,_,_,_,lv)
        if mode=="silent" then return end
        if id=="205" and not vehicle and mode~="shelf" then
            if mode=="closed" then build.isOpen=false
            elseif mode=="allowance" then banner.Text="Building on Owner's plot · $0 left"
            elseif mode=="owner" then activeOwner=player
            elseif mode=="scan" then base:Destroy()
            elseif mode=="stop" then cancel=true end
            return
        end
        if id=="205" and vehicle then
            -- The van leaves as the palm arrives. In the unsafe case a
            -- separate, unassigned item's GUID also changes with no count loss.
            vehicle:Destroy()
            if mode=="vanAndLoss" then spare:SetAttribute("GUID","replaced") end
        end
        local part=if id=="205" then palm elseif id=="232" then bush elseif id=="233" then bonsai else nil
        if not part then return end
        local obj=mock.new("Model","Item",outdoor,{ItemId=id,Category=cat,GUID="prop"..id,Storey=lv})
        obj.CFrame,obj.Size=cf,Vector3.new(table.unpack(part.size))
    end)
    for _,scenario in ipairs({"empty","closed","owner","allowance","stop","scan",
        "silent","stable","shelf","van","vanAndLoss","duplicateVan"}) do
        mode=scenario
        vehicle=nil
        table.clear(place.calls)
        for _,obj in ipairs(shelves:GetChildren()) do obj:Destroy() end
        for _,obj in ipairs(outdoor:GetChildren()) do obj:Destroy() end
        activeOwner,build.isOpen=owner,true
        banner.Text="Building on Owner's plot · $1,000 left"
        current={name="Continue_"..mode,format="plotcopier-1",storeyHeight=15,parts={palm,bush,bonsai}}
        if mode~="empty" then
            current.parts={square(.4252),square(1.1752),van,elevator,palm,bush,bonsai}
            base=podium("base",unpackCf(current.parts[1].cf))
            spare=podium("spare",CFrame.new(-30,.375,34))
            if mode=="silent" or mode=="stable" then
                table.insert(current.parts,6,secondPalm)
            elseif mode=="shelf" then
                -- This synthetic shelf is a regular order, unlike a selling
                -- square. A first success on a palm cannot validate shelves.
                for _,x in ipairs({10,18}) do
                    table.insert(current.parts,6,{kind="Item",category="Shelves",id="77",
                        lv=0,size={3,4,2},cf=packCf(CFrame.new(x,2,-10))})
                end
            elseif mode=="van" or mode=="vanAndLoss" or mode=="duplicateVan" then
                local function liveVan(x)
                    local obj=mock.new("Model","Armored Police Van",outdoor,
                        {ItemId=van.id,Category=van.category,GUID="van",Storey=0})
                    obj.CFrame,obj.Size=origin*unpackCf(van.cf)*CFrame.new(x,0,0),Vector3.new(table.unpack(van.size))
                    return obj
                end
                vehicle=liveVan(0)
                if mode=="duplicateVan" then liveVan(36) end
            end
            local progress,path=readProgress(current,plot)
            progress.attempts["4"]=3
            writeProgress(progress,path,{})
        end
        tap()
        assert(armed and not armed.podiumOnly and #place.calls==0,mode.." preview: "..status.Text)
        if mode~="empty" then
            assert(armed.guestJobs.heightHeld==1 and armed.guestJobs.vehicles==0,status.Text)
            assert(not armed.matched[3],"A parked van must not contribute to the main build")
            for i=1,#current.parts do
                assert((armed.guestOrders[i]==true)==(i>=5),"Unexpected order eligibility for #"..i)
            end
        end
        tap()
        assert(not busy and not armed and #move.calls==0,mode.." transfer: "..status.Text)
        assert(#place.calls>=1 and place.calls[1][1]=="205",mode.." first order: "..status.Text)
        if mode=="silent" then
            assert(#place.calls==2 and place.calls[2][1]=="232",
                "Stop after two unconfirmed catalog types on a populated plot. "..status.Text)
        elseif mode=="stable" then
            assert(#place.calls==3 and place.calls[2][1]=="232" and place.calls[3][1]=="233",
                "Expected one palm attempt followed by the bush and bonsai. "..status.Text)
            local state=checkSpots()
            assert(state.count==3 and state.links[1]==base and state.matched[7] and state.matched[8],status.Text)
            assert(not state.matched[5] and not state.matched[6],"The silent palm order was counted as a match")
            local progress=readProgress(current,plot)
            assert(progress.attempts["4"]==3 and progress.attempts["5"]==1,"Unexpected duplicate order")
        elseif mode=="shelf" then
            assert(#place.calls==4 and place.calls[2][1]=="77" and place.calls[3][1]=="232"
                and place.calls[4][1]=="233","A silent shelf blocked unrelated work or was repeated")
            local state=checkSpots()
            assert(state.count==4 and state.matched[5] and state.matched[8] and state.matched[9],status.Text)
        elseif mode=="van" then
            assert(#place.calls==3 and place.calls[2][1]=="232" and place.calls[3][1]=="233",
                "The departing owner vehicle blocked unrelated placements. "..status.Text)
            local state=checkSpots()
            assert(state.count==4 and not state.matched[3] and state.matched[5] and state.matched[6]
                and state.matched[7],"Departed van must remain outstanding")
        else
            assert(#place.calls==1,mode.." should stop before the second order")
        end
    end
    print("Guest continuation checks passed")
end
