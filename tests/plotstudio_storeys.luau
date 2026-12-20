-- Grouped decks must survive capture, save, reload and repair as separate slabs.
do
    mock.clear()
    local deckSize=Vector3.new(12,.5,10)
    for n,rootName in ipairs({"Structures","Floors"}) do
        local root=mock.new("Folder",rootName,mock.plot)
        local group=mock.new("Model","Storey",root,{GUID="group"..n})
        for j=1,2 do
            local slab=mock.item("32",CFrame.new(j*12,14.75,n*10),
                rootName..j,"Floors",deckSize,rootName)
            slab.Parent=group
        end
    end
    local single=mock.new("Part","Slab",mock.plot.Floors)
    single.CFrame,single.Size=CFrame.new(0,14.75,10),deckSize
    mock.item("77",CFrame.new(0,14.75,20),"tile","Furniture",deckSize,"Floors")
    for i,category in ipairs({"Ceilings","Structural","Lights"}) do
        mock.item(tostring(100+i),CFrame.new(i*4,13,0),category,category,nil,category)
    end

    -- The roof starts at Y=30 and covers the second storey (index 1).
    local roofSize=Vector3.new(12,4,10)
    mock.item("Roof_Gable",CFrame.new(6,32,0),"gable","Roofs",roofSize,"Roofs")
    local hip=mock.item("Roof_Hip",CFrame.new(18,32,0),"hip","Roofs",roofSize,"Roofs")
    hip:SetAttribute("Storey",0)
    local bp=assert(capture(mock.plot))
    assert(#bp.parts==11,"capture must keep six slabs, three items and two roofs")
    bp=assert(getBPfromText(Http:JSONEncode(bp)))
    local floors,anonymous,byGuid=0,0,{}
    for _,p in ipairs(bp.parts) do
        if p.finishGuid then byGuid[p.finishGuid]=p end
        if p.kind=="Floor" then
            floors+=1
            if not p.id then anonymous+=1 end
            assert(p.lv==1 and p.size[1]==12 and p.size[3]==10,"captured a container as a slab")
        end
    end
    assert(floors==6 and anonymous==1 and byGuid.tile.kind=="Floor")
    for _,category in ipairs({"Ceilings","Structural","Lights"}) do
        assert(byGuid[category].kind=="Item" and byGuid[category].category==category)
    end
    assert(byGuid.gable.lv==1 and byGuid.hip.lv==0,"respect eaves and explicit storey")
    local _,count=reconcile(bp,plotFrame(mock.plot),scene(mock.plot))
    assert(count==#bp.parts,"reloaded pieces must still match the source")

    local legacy={format="plotcopier-1",parts={
        {kind="Floor",category="Shelves",id="114",size={2,2,2},cf=packCf(CFrame.identity)}
    }}
    local migrated=assert(getBPfromText(Http:JSONEncode(legacy))).parts[1]
    assert(migrated.kind=="Item" and migrated.legacyBounds,"retain old shelf migration")

    -- Give the upper deck a chance to replicate before placing lights below it.
    mock.clear()
    local slabCf=CFrame.new(4,14.75,2)
    local light=mock.item("103",CFrame.new(4,13.5,2),"lamp","Lights",nil,"Lights")
    light:SetAttribute("Storey",0)
    mock.item("32",slabCf,"deck","Floors",deckSize,"Structures")
    current=assert(capture(mock.plot))
    mock.clear()
    selectedBase=nil
    local deck,requested
    local floorEvent=mock.remote("PlaceFloor",function(id,category,cf,sx,sz,_,_,lv)
        assert(id=="32" and category=="Floors" and cf==slabCf and sx==12 and sz==10 and lv==1)
        requested=true
    end)
    mock.onWait=function()
        if requested and not deck then
            deck=mock.item("32",slabCf,"new-deck","Floors",deckSize,"Structures")
            deck:SetAttribute("Storey",1)
        end
    end
    local itemEvent=mock.remote("PlaceItem",function(id,category,cf)
        assert(deck and category=="Lights","light sent before the upper deck")
        mock.item(id,cf,"new-lamp",category,nil,"Lights"):SetAttribute("Storey",0)
    end)
    paste()
    assert(armed and #floorEvent.calls+#itemEvent.calls==0)
    paste()
    assert(not busy and not armed and #floorEvent.calls==1 and #itemEvent.calls==1,status.Text)
    assert(checkSpots().count==2,"both deck and lamp must be confirmed")
    mock.clear()
    local refused=mock.remote("PlaceFloor")
    local lights=mock.remote("PlaceItem")
    paste()
    paste()
    assert(#refused.calls==2 and #lights.calls==0,"retry once, no floating lights if the deck failed")
    local result=checkSpots()
    for i,p in ipairs(current.parts) do
        if p.category=="Lights" then assert(result.issues[i].kind=="blocked") end
    end
    mock.lockedLevel=1
    local locked=checkSpots()
    for i,p in ipairs(current.parts) do
        if p.kind=="Floor" then assert(locked.issues[i].reason:find("locked")) end
    end
    paste()
    paste()
    assert(#refused.calls==2 and #lights.calls==0,"skip a known locked level")
    print("Plot Studio storey checks passed")
end
