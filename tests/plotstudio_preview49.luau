-- Suspend the same operations that can yield on a device. A late response
-- must not hijack the next preview or enable an unverified upper storey.
do
    mock.clear()
    mock.plot.Name="Plot3"
    local function slab(lv)
        return {kind="Floor",category="Floors",id="32",lv=lv,size={8,.5,8},
            cf=packCf(CFrame.new(0,lv*15-.25,0))}
    end
    current={name="Preview49",format="plotcopier-1",parts={slab(0),slab(1)}}
    local function tap() pasteButton.Activated.Fire() end
    local delayed,waiting={},{}
    task.delay=function(seconds,fn,request)
        assert(seconds==1)
        delayed[#delayed+1]=function() fn(request) end
    end
    local function second()
        local batch=delayed
        delayed={}
        for _,fn in ipairs(batch) do fn() end
    end
    local function resume(thread,...)
        local ok,msg=coroutine.resume(thread,...)
        assert(ok,tostring(msg))
    end
    task.spawn=function(fn,...)
        local co=coroutine.create(fn)
        resume(co,...)
        if coroutine.status(co)=="suspended" then table.insert(waiting,co) end
    end
    local place=mock.remote("PlaceFloor",function(id,cat,cf,w,d,a,b,lv)
        mock.item(id,cf,"dest"..lv,cat,Vector3.new(w,.5,d),"Floors"):SetAttribute("Storey",lv)
    end)
    local realRequire=require
    local levels={}
    require=function(module)
        local cfg=realRequire(module)
        cfg.IsStoreyUnlocked=function(_,lv)
            levels[lv]=(levels[lv] or 0)+1
            if lv==1 then coroutine.yield() end
            return false
        end
        return cfg
    end
    local realRead=readfile
    readfile=function() error("unexpected read of absent file") end
    tap()
    assert(armed and not checking and #place.calls==0 and #waiting==1,status.Text)
    tap()
    assert(not busy and #place.calls==1 and place.calls[1][8]==0,status.Text)
    assert(levels[1]==1 and not levels[2] and not levels[3] and not levels[4])
    floorButtons[1].Activated.Fire()
    assert(not armed and status.Text:find("access pending"),status.Text)
    resume(table.remove(waiting))
    floorButtons[1].Activated.Fire()
    assert(not armed and status.Text:find("locked") and #place.calls==1,status.Text)
    -- A stalled module load must not block a confirmed F1 placement either.
    mock.clear()
    sessionProgress={}
    require=function(module) coroutine.yield();return realRequire(module) end
    place=mock.remote("PlaceFloor",function(id,cat,cf,w,d,a,b,lv)
        mock.item(id,cf,"test"..lv,cat,Vector3.new(w,.5,d),"Floors"):SetAttribute("Storey",lv)
    end)
    tap()
    tap()
    assert(#place.calls==1 and place.calls[1][8]==0 and not busy and #waiting==1,status.Text)
    resume(table.remove(waiting))
    require=realRequire
    mock.clear()
    sessionProgress={}
    current.parts={slab(0)}
    local realExists=isfile
    isfile=function() return true end
    readfile=function() coroutine.yield();return "bad" end
    place=mock.remote("PlaceFloor")
    local slow=coroutine.create(tap)
    resume(slow)
    assert(checking and detail.Text:find("Step 1/5"))
    for i=1,19 do second() end
    assert(checking and detail.Text:find("19s elapsed"))
    second()
    assert(status.Text:find("timed out") and not checking and not armed)
    assert(pasteButton.Text=="PASTE / REPAIR" and detail.Text:find("Reading saved progress"))
    readfile,isfile=realRead,realExists
    tap()
    local new=assert(armed)
    resume(slow)
    second()
    assert(armed==new and #place.calls==0 and not checking)
    print("Plot Studio preview recovery passed")
end
