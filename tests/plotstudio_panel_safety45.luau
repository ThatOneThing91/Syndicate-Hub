-- Simulate a captured ceiling on the first room's upper boundary.
do
    local high=CFrame.new(-5,14.9525,2.5)
    local small=CFrame.new(25,14.9525,-40)
    local function panel(cf,w,d,key)
        local obj=mock.item("40",cf,key,"Ceilings",Vector3.new(w,.075,d),"Structures")
        obj:SetAttribute("Storey",0)
    end
    local function reset()
        mock.clear()
        disarm()
        cancel=false
        sessionProgress={}
        selectedBase=nil
    end
    local function load()
        current=assert(getBPfromText(Http:JSONEncode(assert(capture(mock.plot)))))
        reset()
    end
    local function build()
        floorButtons[1].Activated.Fire()
        assert(armed and not busy,status.Text)
        floorButtons[1].Activated.Fire()
        assert(not armed and not busy and not status.Text:find("error"),status.Text)
    end
    reset()
    panel(high,50,105,"large")
    panel(small,10,20,"small")
    load()
    for _,kind in ipairs({"silence","rotation","size","height","stop"}) do
        reset()
        local floors=mock.remote("PlaceFloor",function(id,cat,cf,w,d)
            if kind=="rotation" then panel(cf*CFrame.Angles(0,math.rad(15),0),w,d,"rotated")
            elseif kind=="size" then panel(cf,5,5,"short")
            elseif kind=="height" then panel(cf+Vector3.new(0,15,0),w,d,"too-high") end
        end)
        if kind=="stop" then
            mock.onWait=function()
                if #floors.calls==0 then return end
                mock.onWait=nil
                for _,b in ipairs(win:GetChildren()) do
                    if b.Text=="STOP" then b.Activated.Fire();return end
                end
                error("STOP not found")
            end
        end
        build()
        assert(#floors.calls==1 and floors.calls[1][3]==small,kind.." must stop before the large request")
        if kind=="stop" then assert(cancel and status.Text:find("STOPPED"),status.Text) end
        assert(checkSpots().count==0,kind.." must not verify a bad or absent panel")
        if kind=="height" then
            sessionProgress={}
            local state=checkSpots()
            assert(state.issues[2].kind=="off" and #panelMarks==1,"remember wrong-storey panel on reload")
            panelMarks[1].Adornee:Destroy()
            assert(checkSpots().issues[2].kind=="missing","clearing the panel releases its hold")
        end
    end

    reset()
    mock.lockedLevel=1
    local floors=mock.remote("PlaceFloor")
    floorButtons[1].Activated.Fire()
    assert(not armed and #floors.calls==0 and status.Text:find("locked"),status.Text)

    -- Delayed small panel establishes the route. Only the large request
    -- is rejected. Its fallback tiles must remain inside the saved area.
    reset()
    local delivered,area=false,0
    floors=mock.remote("PlaceFloor",function(id,cat,cf,w,d,_,_,lv)
        if cf==small then
            local due=mock.time+1.2
            mock.onWait=function()
                if mock.time>=due then
                    mock.onWait=nil
                    panel(cf,w,d,"received")
                    delivered=true
                end
            end
        elseif delivered and w<=40 and d<=40 then
            area+=w*d
            panel(cf,w,d,"tile"..area)
        end
    end)
    build()
    assert(delivered and checkSpots().count==2 and area==50*105,status.Text)
    assert(#floors.calls==8 and floors.calls[1][3]==small and floors.calls[2][3]==high)
    for i,args in ipairs(floors.calls) do
        assert(args[1]=="40" and args[2]=="Ceilings" and args[8]==0)
        if i>2 then
            local pos=high:PointToObjectSpace(args[3].Position)
            assert(math.abs(pos.X)+args[4]/2<=25.001 and math.abs(pos.Z)+args[5]/2<=52.501)
        end
    end
    floorButtons[1].Activated.Fire()
    assert(not armed and #floors.calls==8,"verified tile coverage must survive a second tap")

    -- A floor directly above a ceiling is distinct from its underside.
    reset()
    panel(small,10,20,"underside")
    local top=small+Vector3.new(0,.085,0)
    mock.item("32",top,"top","Floors",Vector3.new(10,.075,20),"Structures"):SetAttribute("Storey",1)
    load()
    floors=mock.remote("PlaceFloor",function(id,cat,cf,w,d,_,_,lv)
        mock.item(id,cf,cat,cat,Vector3.new(w,.075,d),"Structures"):SetAttribute("Storey",lv)
    end)
    build()
    assert(#floors.calls==2 and checkSpots().count==2,"coincident floor and ceiling need separate requests")

    -- Strip widths below the shape-platform heuristic are still actual
    -- ceilings. Preserve the storey independently from the visible deck.
    reset()
    for room=0,4 do
        local cf=CFrame.new(0,room*15+14.9525,0)
        local m=mock.item("40",cf,"panel"..room,"Ceilings",Vector3.new(5,.075,10),"Structures")
        m:SetAttribute("Storey",room)
    end
    local narrow=assert(getBPfromText(Http:JSONEncode(assert(capture(mock.plot)))))
    assert(#narrow.parts==5)
    for _,p in ipairs(narrow.parts) do
        local room=tonumber(p.finishGuid:sub(-1))
        assert(p.kind=="Floor" and p.lv==math.min(room+1,4) and p.ceilingStorey==room)
    end
    local legacy={format="plotcopier-1",name="Offsets",parts={{kind="Item",id=40,
        category="Ceilings",lv=1,cf=packCf(CFrame.new(10,8,0)),size={5,.075,10},
        boundsOffset=packCf(CFrame.new(-10,6.9525,0))}}}
    for _=1,2 do legacy=assert(getBPfromText(Http:JSONEncode(legacy))) end
    local p=legacy.parts[1]
    assert(p.cf[1]==0 and math.abs(p.cf[2]-14.9525)<.001 and p.ceilingStorey==0 and not p.boundsOffset)
    print("Plot Studio panel safety passed")
end
