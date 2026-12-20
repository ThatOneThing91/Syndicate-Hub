-- Two panels and a hinged door in the same wall, copied to a rotated plot.
do
    local function reset()
        mock.clear()
        disarm()
        cancel=false
        selectedBase=nil
        sessionProgress={}
    end
    local function repair()
        paste()
        assert(armed,"must preview the repair")
        paste()
        assert(not busy and not armed and not status.Text:find("error"),status.Text)
    end
    local function wall(origin,guid,shift)
        local cf=origin*CFrame.new(0,7.5,shift or 0)
        local obj=mock.item("5",cf,guid,"Walls",Vector3.new(44,15,.5),"Structures")
        obj:SetAttribute("WallCFrame",cf)
        obj:SetAttribute("WallLength",44)
        obj:SetAttribute("WallHeight",15)
        obj:SetAttribute("Storey",0)
        return obj
    end
    local function opening(id,cat,cf,guid,host)
        local door=cat=="Doors"
        local obj=mock.item(id,cf,guid,cat,Vector3.new(door and 6 or 11,10,.6),"Structures")
        obj.boundsCf=cf*CFrame.new(door and 3 or 0,5,0)
        if host then
            obj:SetAttribute("WallGUID",host:GetAttribute("GUID"))
            obj.Parent=host
        end
        return obj
    end
    reset()
    mock.plot:SetAttribute("RotationY",-30)
    local origin=plotFrame(mock.plot)
    local source=wall(origin,"source-wall")
    local panel=opening("100","Windows",origin*CFrame.new(-12,0,0),"src-left",source)
    panel:SetAttribute("WallCFrame",source.CFrame)
    panel:SetAttribute("WallLength",44)
    panel:SetAttribute("CustomColor",Color3.new(.3,.6,.8))
    panel:SetAttribute("CustomMaterial","Metal")
    local door=opening("99","Doors",origin*CFrame.new(-3,0,0),"src-door",source)
    door:SetAttribute("Category","Structures")
    door:SetAttribute("ItemCategory","Doors")
    -- Separate Structures child without an explicit link. Its geometry must suffice.
    opening("100","Windows",origin*CFrame.new(12,0,0),"src-right")
    local bp=assert(getBPfromText(Http:JSONEncode(assert(capture(mock.plot)))))
    assert(#bp.parts==4 and bp.parts[1].kind=="Wall")
    local doorIndex
    for i,p in ipairs(bp.parts) do
        if i>1 then assert(p.kind=="Item" and p.wallIndex==1) end
        if p.category=="Doors" then doorIndex=i end
    end
    assert(doorIndex)
    reset()
    current=bp
    mock.plot:SetAttribute("RotationY",90)
    mock.plot:SetAttribute("OriginX",65)
    origin=plotFrame(mock.plot)
    local host,queued
    local createWall=mock.remote("PlaceWall",function() queued=mock.time end)
    mock.onWait=function()
        if queued and not host and mock.time-queued>.2 then host=wall(origin,"destination-wall") end
    end
    local ordinary=mock.remote("PlaceItem")
    local inserts=mock.remote("PlaceWindow",function(id,cat,cf,guid,color,material,level)
        assert(host and guid=="destination-wall" and level==0)
        local pos=origin:PointToObjectSpace(cf.Position)
        if pos.X < -10 then
            assert(color and color.G==.6 and material=="Metal")
        else
            assert(not color and not material)
        end
        if cat=="Doors" then assert(math.abs(pos.X+3)<.001) end
        opening(id,cat,cf,"dest"..tostring(pos.X),host)
    end)
    assert(checkSpots().issues[doorIndex].kind=="blocked")
    assert(#ordinary.calls+#inserts.calls+#createWall.calls==0)
    repair()
    assert(checkSpots().count==4,status.Text)
    assert(#ordinary.calls==0 and #createWall.calls==1 and #inserts.calls==3)
    for _,args in ipairs(inserts.calls) do assert(args.n==7 and args[4]=="destination-wall") end
    paste()
    assert(not armed and #inserts.calls==3)

    -- The v4.0 result in the video: matching door handles, solid wall behind them.
    local brick=mock.new("Part","Wall",host)
    brick.CFrame=host.CFrame
    brick.Size=Vector3.new(8,15,.5)
    local blocked=checkSpots()
    assert(blocked.count==3 and blocked.issues[doorIndex].reason:find("solid wall"))
    repair()
    assert(#ordinary.calls==0 and #inserts.calls==3,"never stack doors or replace walls")
    brick:Destroy()
    assert(checkSpots().count==4)
    local actual=checkSpots().links[doorIndex]
    actual:SetAttribute("WallGUID","wrong-wall")
    assert(checkSpots().issues[doorIndex].kind=="blocked")
    actual:Destroy()
    opening("101","Windows",origin*CFrame.new(-3,0,0),"other-opening",host)
    assert(checkSpots().issues[doorIndex].reason:find("occupied"))

    -- An old blueprint has no references. Refuse a generic fallback when
    -- the destination wall is ambiguous, unidentifiable, or fails to appear.
    reset()
    for _,p in ipairs(bp.parts) do p.wallIndex=nil end
    current=bp
    local dst=wall(CFrame.identity,"good")
    local extra=wall(CFrame.identity,"second",.3)
    ordinary=mock.remote("PlaceItem")
    inserts=mock.remote("PlaceWindow")
    repair()
    assert(#inserts.calls+#ordinary.calls==0 and checkSpots().issues[doorIndex].kind=="blocked")
    extra:Destroy()
    dst:SetAttribute("GUID",nil)
    repair()
    assert(#inserts.calls+#ordinary.calls==0)
    dst:SetAttribute("GUID","good")
    repair()
    assert(#inserts.calls==3 and #ordinary.calls==0,"at most one attempt per insert")
    for _,args in ipairs(inserts.calls) do assert(args[4]=="good") end
    reset()
    createWall=mock.remote("PlaceWall")
    ordinary=mock.remote("PlaceItem")
    inserts=mock.remote("PlaceWindow")
    repair()
    assert(#createWall.calls==1 and #ordinary.calls+#inserts.calls==0)
    -- If the wall arrives late, resolve the previously blocked pieces on pass 2.
    local started=mock.time
    mock.onWait=function()
        if mock.time-started>1 and not mock.plot:FindFirstChild("Structures") then wall(CFrame.identity,"late") end
    end
    repair()
    assert(#inserts.calls==3 and #ordinary.calls==0 and inserts.calls[1][4]=="late")
    reset()
    local waiting=wall(CFrame.identity,nil)
    inserts=mock.remote("PlaceWindow")
    mock.onWait=function() if mock.time>1 then waiting:SetAttribute("GUID","late-id") end end
    repair()
    assert(#inserts.calls==3 and inserts.calls[1][4]=="late-id","wall GUID can arrive without a count change")
    reset()
    local wallPart=wall(CFrame.identity,"wall")
    local part=mock.new("Part","Window",wallPart,{ItemId="100",Category="Windows",GUID="glass"})
    part.CFrame=CFrame.new(4,6,0)
    current=assert(capture(mock.plot))
    assert(checkSpots().count==2,"the opening cannot be its own obstruction")
    local swung=opening("99","Doors",CFrame.new(-5,0,0),"swing",wallPart)
    swung.boundsCf=CFrame.new(-2,5,1.5)
    current=assert(capture(mock.plot))
    assert(current.parts[3].wallUnresolved,"ambiguous open door must not be sent as furniture")
    swung:Destroy()
    ordinary=mock.remote("PlaceItem")
    repair()
    assert(#ordinary.calls==0)
    print("Plot Studio storefront checks passed")
end
