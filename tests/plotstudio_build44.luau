-- Synthetic save matching the reported counts. All native slabs are on F1,
-- while F2–F5 each have one shape deck and elevated fixtures tagged F1.
do
    mock.clear()
    local bp={format="plotcopier-1",name="Plot5",storeyHeight=15,parts={}}
    local function add(kind,category,id,cf,size)
        table.insert(bp.parts,{kind=kind,category=category,id=id,cf=packCf(cf),size=size,
            lv=0,length=kind=="Wall" and 10 or nil})
    end
    for i=0,73 do
        add("Floor","Floors","32",CFrame.new(i%10*8-36,-.25,math.floor(i/10)*8-28),{8,.5,8})
    end
    for i=0,258 do
        local slot=math.floor(i/5)
        add("Item","Outdoor","91",CFrame.new(slot%8*4-14,i%5*15+1,math.floor(slot/8)*4-12),{2,2,2})
    end
    for lv=4,0,-1 do
        for x=-10,10,10 do
            add("Wall","Walls","5",CFrame.new(x,lv*15+7.5,16),{10,15,.5})
        end
        if lv>0 then add("Item","Shapes","258",CFrame.new(0,lv*15-.25,0),{32,.5,32}) end
    end
    current=assert(getBPfromText(Http:JSONEncode(bp)))
    mock.plot:SetAttribute("OriginX",140)
    mock.plot:SetAttribute("OriginY",23.5)
    local decks,fixtures={},{}
    local floors=mock.remote("PlaceFloor",function(id,cat,cf,w,d,a,b,lv)
        assert(lv==0 and cf.Y==23.75)
        mock.item(id,cf,"slab"..tostring(cf.Position),cat,Vector3.new(w,.5,d),"Floors")
        decks[lv]=true
    end)
    local walls=mock.remote("PlaceWall",function(id,cat,a,b,length,angle,y,c,d,opt,lv)
        assert(decks[lv] and y==24+15*lv)
        local cf=CFrame.new((a.X+b.X)/2,y+7.5,a.Z)
        local wall=mock.item(id,cf,"wall"..tostring(cf.Position),cat,Vector3.new(length,15,.5),"Structures")
        wall:SetAttribute("WallCFrame",cf)
        wall:SetAttribute("WallLength",length)
        wall:SetAttribute("Storey",0)
    end)
    local items=mock.remote("PlaceItem",function(id,cat,cf,a,b,grid,size,lv)
        if cat=="Shapes" then
            assert(lv>0 and not decks[lv] and cf==CFrame.new(140,23.75+15*lv,0))
            assert(id=="258" and size==Vector3.new(32,.5,32))
            decks[lv]=true
        else
            assert(decks[lv] and cf.Y==25+15*lv and math.abs(cf.X-140)<=14)
            fixtures[lv]=true
        end
        mock.item(id,cf,"item"..tostring(cf.Position),cat,size):SetAttribute("Storey",0)
    end)
    local function sent() return #floors.calls+#walls.calls+#items.calls end
    pasteButton.Activated.Fire()
    assert(armed and sent()==0,status.Text)
    pasteButton.Activated.Fire()
    assert(not armed and not busy and checkSpots().count==352,status.Text)
    assert(#floors.calls==74 and #walls.calls==15 and #items.calls==263)
    for lv=0,4 do assert(decks[lv] and fixtures[lv],"missing F"..(lv+1)) end
    pasteButton.Activated.Fire()
    assert(not armed and sent()==352,"verified pieces must not be ordered twice")
    print("Plot Studio build checks passed")
end
