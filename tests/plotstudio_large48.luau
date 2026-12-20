-- Max-size local blueprint. No real plot or live placements.
do
    mock.clear()
    local parts={}
    current={name="Big",format="plotcopier-1",parts=parts,storeyHeight=15}
    for i=0,1999 do
        local lv=math.floor(i/400)
        local x,z=(i%20)*5-47.5,(math.floor(i/20)%20)*5-47.5
        parts[#parts+1]={kind="Floor",id="32",category="Floors",lv=lv,
            cf=packCf(CFrame.new(x,lv*15-.25,z)),size={5,.5,5}}
        for j=-2,2 do
            parts[#parts+1]={kind="Item",category="Furniture",id="101",lv=lv,
                cf=packCf(CFrame.new(x+j,lv*15+1,z)),size={1,2,1}}
        end
    end
    local floor=mock.remote("PlaceFloor",function() cancel=true end)
    local item=mock.remote("PlaceItem")
    local function pasteTap() pasteButton.Activated.Fire() end
    local function stop()
        for _,v in ipairs(win:GetChildren()) do
            if v.Text=="STOP" then v.Activated.Fire();return end
        end
        error("missing STOP")
    end
    local original=supportPlan
    local plans=0
    supportPlan=function(...)
        plans+=1
        return original(...)
    end
    pasteTap()
    assert(armed and not checking and not busy and plans==0 and #floor.calls==0,status.Text)
    assert(status.Text:find("12000") and status.Text:find("Plot1"))
    stop()
    -- A different floor supersedes the full preview, including mid-scan.
    local switched=false
    mock.onWait=function()
        if status.Text:find("Reading save") then
            mock.onWait=nil
            switched=true
            floorButtons[3].Activated.Fire()
        end
    end
    pasteTap()
    assert(switched and armed and armed.onlyLevel==3 and not checking and plans==0,status.Text)
    assert(#floor.calls==0)
    stop()
    for lv=0,4 do
        floorButtons[lv].Activated.Fire()
        assert(armed and armed.onlyLevel==lv and not checking and plans==0)
        stop()
    end
    pasteTap()
    mock.onWait=function()
        if status.Text:find("Indexing decks") then mock.onWait=nil;stop() end
    end
    pasteTap()
    assert(not busy and plans==1 and not armed and #floor.calls==0 and status.Text:find("STOPPED"),status.Text)
    pasteTap()
    pasteTap()
    assert(plans==2 and #floor.calls==1 and floor.calls[1][8]==0 and #item.calls==0,status.Text)
    assert(not busy and not checking and not armed)
    local plan=original(current)
    for i=2401,#parts,6 do
        for j=1,5 do assert(#plan.supports[i+j]==1 and plan.supports[i+j][1]==i) end
    end
    print("Plot Studio large preview passed")
end
