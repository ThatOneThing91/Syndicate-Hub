-- Real F1-F5 button callbacks, level-local saves and independent floor recovery.
do
    local function reset()
        mock.clear()
        sessionProgress={}
        selectedBase=nil
        cancel=false
        disarm()
    end
    local function press(lv)
        floorButtons[lv].Activated.Fire()
        assert(not busy and not status.Text:find("error"),status.Text)
    end
    local function slab(lv,cf,id,w,d)
        local part=mock.item("32",cf,id,"Floors",Vector3.new(w or 12,.5,d or 10),"Structures")
        part:SetAttribute("Storey",lv)
        return part
    end
    reset()
    local folder=mock.new("Folder","Storeys",mock.plot)
    local nested=mock.new("Folder","Floors",mock.new("Folder","Level4",mock.plot))
    local wall=mock.item("5",CFrame.new(0,7.5,0),"wall","Walls",Vector3.new(12,15,.5),"Structures")
    wall:SetAttribute("WallLength",12)
    wall:SetAttribute("WallCFrame",wall.CFrame)
    local tagged=mock.item("90",CFrame.new(10,0,0),"holder","Structural",nil,"Structures")
    local parents={wall,tagged,folder,nested}
    for lv=0,4 do
        local obj=slab(0,CFrame.new(-10,lv*15-.25,12),"source"..lv)
        if lv>0 then obj.Parent=parents[lv] end
    end
    local plan=assert(capture(mock.plot))
    local count=0
    for _,p in ipairs(plan.parts) do
        if p.kind=="Floor" then
            count+=1
            assert(p.finishGuid=="source"..p.lv,"missing or duplicate nested floor "..tostring(p.finishGuid).." "..tostring(p.lv))
        end
    end
    assert(count==5,"five floors expected in mixed containers, got "..count)
    current=plan
    reset()
    local f=mock.remote("PlaceFloor",function(id,cat,cf,x,z,a,b,lv)
        slab(0,cf,"dest"..lv,x,z) -- replicated tags can be stale, too
    end)
    local w=mock.remote("PlaceWall")
    local items=mock.remote("PlaceItem")
    checkSpots()
    for lv=0,4 do
        assert(floorButtons[lv].Text:find("0/1"),floorButtons[lv].Text)
    end
    press(0)
    assert(armed and armed.onlyLevel==0 and #f.calls==0)
    press(1)
    assert(armed and armed.onlyLevel==1 and #f.calls==0,"switching floors must not confirm the old repair")
    assert(floorButtons[1].Text=="F2 FIX?")
    press(1)
    assert(not armed and #f.calls==1 and f.calls[1][8]==1 and f.calls[1][3].Y==14.75)
    assert(floorButtons[1].Text:find("1/1"),floorButtons[1].Text)
    press(1)
    assert(not armed and #f.calls==1 and status.Text:find("already verified"))
    press(4)
    assert(armed and not pasteButton.Text:find("CONFIRM"))
    checkSpots()
    assert(not armed)
    press(4)
    press(4)
    assert(#f.calls==2 and f.calls[2][8]==4 and f.calls[2][3].Y==59.75)
    assert(#w.calls==0 and #items.calls==0,"a floor-only repair must not order any other pieces")
    mock.lockedLevel=3
    press(3)
    assert(not armed and #f.calls==2 and status.Text:find("locked"))
    reset()
    -- Migrate an old storey-local height exactly once. Preserve an intentional
    -- offset well away from any standard layer.
    local legacy={format="plotcopier-1",name="legacy",parts={},storeyHeight=15}
    for lv=0,4 do
        table.insert(legacy.parts,{kind="Floor",category="Floors",id="32",lv=lv,
            size={12,.5,10},cf=packCf(CFrame.new(5,.0375,4))})
    end
    table.insert(legacy.parts,{kind="Floor",category="Floors",id="32",lv=2,
        size={12,.5,10},cf=packCf(CFrame.new(20,33,4))})
    current=assert(getBPfromText(Http:JSONEncode(legacy)))
    current=assert(getBPfromText(Http:JSONEncode(current)))
    for lv=0,4 do assert(math.abs(current.parts[lv+1].cf[2]-15*lv-.0375)<.001) end
    assert(current.parts[6].cf[2]==33 and current.parts[6].lv==2)
    -- A per-floor failure must not cancel the fallback on a later floor.
    reset()
    current={format="plotcopier-1",parts={},name="two-decks",storeyHeight=15}
    for _,v in ipairs({{1,-35},{1,35},{2,0}}) do
        table.insert(current.parts,{kind="Floor",category="Floors",id="32",lv=v[1],
            size={60,.5,10},cf=packCf(CFrame.new(v[2],v[1]*15-.25,0))})
    end
    -- F2 has no confirmed surface. A high fixture with no exact floor contact
    -- should be held there, without suppressing an F3 request.
    for lv=1,2 do
        table.insert(current.parts,{kind="Item",category="Outdoor",id="91",lv=lv,
            size={2,2,2},cf=packCf(CFrame.new(4,lv*15+3,2))})
    end
    items=mock.remote("PlaceItem",function(id,category,cf,a,b,grid,size,lv)
        mock.item(id,cf,"decoration"..lv,category):SetAttribute("Storey",lv)
    end)
    f=mock.remote("PlaceFloor",function(id,cat,cf,x,z,a,b,lv)
        if x<=40 and lv==2 then slab(lv,cf,"dest"..cf.X,x,z) end
    end)
    paste()
    paste()
    local final=checkSpots()
    assert(final.count==2 and final.matched[3],"two failures on F2 must not cancel F3")
    assert(#items.calls==1 and items.calls[1][8]==2,"hold F2 fixtures, build on the verified F3")
    assert(floorButtons[2].Text:find("1/1"))
    press(4)
    assert(not armed and status.Text:find("No floor slabs"),status.Text)
    print("Plot Studio floor controls checks passed")
end
