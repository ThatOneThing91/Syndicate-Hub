-- Real elevations should survive stale storey tags and rotation between plots.
do
    local function location(x,y,z,angle)
        mock.clear()
        mock.plot:SetAttribute("OriginX",x)
        mock.plot:SetAttribute("OriginY",y-.5)
        mock.plot:SetAttribute("OriginZ",z)
        mock.plot:SetAttribute("RotationY",angle)
        return CFrame.new(x,y,z)*CFrame.Angles(0,math.rad(angle),0)
    end
    local function slabCf(level)
        return CFrame.new(6,level==0 and .0375 or 15*level-.25,-8)
    end
    local function slab(cf,level,guid)
        local obj=mock.item("32",cf,guid,"Floors",Vector3.new(12,.5,10),"Structures")
        obj:SetAttribute("Storey",level)
        return obj
    end
    local function wall(origin,level,guid)
        local cf=origin*CFrame.new(6,level*15+7.5,-13)
        local obj=mock.item("5",cf,guid,"Walls",Vector3.new(12,15,.5),"Structures")
        obj:SetAttribute("Storey",level)
        obj:SetAttribute("WallCFrame",cf)
        obj:SetAttribute("WallLength",12)
    end
    local source=location(111,34,-20,33)
    for level=4,0,-1 do
        wall(source,level,"wall"..level)
        slab(source*slabCf(level),0,"slab"..level)
    end
    local bp=assert(capture(mock.plot))
    assert(#bp.parts==10)
    for _,p in ipairs(bp.parts) do
        if p.kind=="Floor" then
            assert(p.lv==tonumber(p.finishGuid:sub(-1)),"stale Storey=0 on "..p.finishGuid)
            p.lv=0 -- also exercise an older saved base separately from capture
        end
    end
    current=assert(getBPfromText(Http:JSONEncode(bp)))
    for _,p in ipairs(current.parts) do
        assert(p.lv==tonumber(p.finishGuid:sub(-1)),"incorrect saved level on "..p.finishGuid)
    end
    local destination=location(-37,112,400,-61)
    local pending,placed,order={},{},{}
    local rejectNext=false
    local floors=mock.remote("PlaceFloor",function(id,cat,cf,w,d,_,_,lv)
        table.insert(order,"floor"..lv)
        if rejectNext then rejectNext=false;return end
        pending[lv]={cf=cf,ready=mock.time+.23}
    end)
    mock.onWait=function()
        for lv,item in pairs(pending) do
            if mock.time>=item.ready then
                placed[lv]=slab(item.cf,lv,"new-slab"..lv)
                pending[lv]=nil
            end
        end
    end
    local walls=mock.remote("PlaceWall",function(id,cat,a,b,length,angle,y,c,m,option,lv)
        table.insert(order,(placed[lv] and "wall" or "early-wall")..lv)
        wall(destination,lv,"new-wall"..lv)
    end)
    local function repair()
        local before=#floors.calls+#walls.calls
        paste()
        assert(armed and #floors.calls+#walls.calls==before,"preview must be read-only")
        paste()
        assert(not armed and not busy and not status.Text:find("error"),status.Text)
    end
    repair()
    assert(#floors.calls==5 and #walls.calls==5,status.Text)
    for lv=0,4 do
        assert(order[lv*2+1]=="floor"..lv and order[lv*2+2]=="wall"..lv,table.concat(order,", "))
        local f,w=floors.calls[lv+1],walls.calls[lv+1]
        assert(f.n==8 and f[1]=="32" and f[2]=="Floors" and f[4]==12 and f[5]==10 and f[8]==lv)
        local target=destination*slabCf(lv)
        assert((f[3].Position-target.Position).Magnitude<.001,"incorrect world height or horizontal offset")
        assert(f[3].RightVector:Dot(target.RightVector)>.99999,"rotation lost")
        assert(w[11]==lv and math.abs(w[7]-(destination.Y+lv*15))<.001)
    end
    assert(checkSpots().count==10)

    -- On an otherwise complete plot, a lone small missing slab must get a
    -- second chance even if no other placement made progress on this pass.
    placed[3]:Destroy()
    placed[3]=nil
    rejectNext=true
    assert(checkSpots().count==9)
    repair()
    assert(#floors.calls==7 and #walls.calls==5,"only the missing slab should be retried")
    for i=6,7 do
        local f=floors.calls[i]
        assert(f[8]==3 and f[4]==12 and f[5]==10)
        assert((f[3].Position-(destination*slabCf(3)).Position).Magnitude<.001)
    end
    assert(checkSpots().count==10)
    paste()
    assert(not armed and #floors.calls==7 and #walls.calls==5 and #scene(mock.plot)==10)
    print("Plot Studio five level checks passed")
end
