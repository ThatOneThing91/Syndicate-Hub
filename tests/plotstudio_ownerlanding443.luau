-- A mixed repair like save 17. Two palms are at floor height below their
-- saved targets, and several independent outdoor orders never verified.
do
    mock.clear()
    mock.plot.Name="Plot2"
    mock.plot:SetAttribute("RotationY",-40)
    local origin=plotFrame(mock.plot)
    mock.floor.CFrame=origin*CFrame.new(0,-.5,0)
    local module=mock.new("ModuleScript","BuildState",RS.Modules)
    local editor={isOpen=true,GetBuildOwner=function() return player end}
    local original=require
    require=function(m)
        if m==module then return editor end
        return original(m)
    end
    local source=CFrame.new(-20.5,45.125,59)
    local size=Vector3.new(8.11,7.545,8.044)
    local function item(id,pivot,lv,category)
        return {kind="Item",category=category or "Outdoor",id=id,lv=lv,cf=packCf(pivot),
            boundsOffset=packCf(CFrame.identity),size={size.X,size.Y,size.Z}}
    end
    local bp={name="17",created=443,format="plotcopier-1",storeyHeight=15,parts={
        item("205",CFrame.new(-20.5,49.125,59),3),
        item("205",CFrame.new(63.817,5.316,-36.964),0),
        item("232",CFrame.new(-2.75,52.125,51),3),
        item("205",CFrame.new(62.364,7.884,-55.298),0),
        item("101",CFrame.new(0,4,0),0,"Furniture"),
        item("102",CFrame.new(20,4,0),0,"Furniture"),
        item("205",CFrame.new(1.5,49.125,67),3)
    }}
    bp.parts[1].grouped=true -- differs from the loose, ungrouped live copy
    current=bp
    local progress,path=readProgress(bp,mock.plot)
    progress.attempts={["1"]=9,["2"]=1,["3"]=9,["7"]=9}
    writeProgress(progress,path,{})
    local function tree(guid,cf,lv)
        local obj=mock.item("205",origin*cf,guid,"Outdoor",size,"Outdoor")
        obj:SetAttribute("Storey",lv)
        return obj
    end
    local upstairs=tree("upstairs",source,3)
    local manual=tree("manual",CFrame.new(62.25,2.884,-55.25),0)
    local a=tree("twin-a",CFrame.new(1.5,45.125,67),3)
    local b=tree("twin-b",CFrame.new(1.5,45.125,67),3)
    mock.item("101",origin*CFrame.new(0,4,0),"ok","Furniture",size)
    local order=mock.remote("PlaceItem",function(id,category,cf)
        if id=="102" then mock.item(id,cf,"new",category,size) end
    end)
    local models={upstairs=upstairs,manual=manual}
    local move=mock.remote("MoveItem",function(id,cf)
        assert(models[id],"Chose an unapproved model")
        models[id]:PivotTo(cf)
    end)
    local routed=0
    function editor.FireBuildEvent(event,...)
        assert(event==move)
        routed+=1
        event:FireServer(...)
    end
    local state=checkSpots()
    assert(state.issues[1].kind=="off" and state.issues[1].row.object==upstairs)
    assert(state.issues[2].kind=="missing","The F4 palms held a different F1 palm")
    assert(state.issues[3].retryHeld and state.issues[7].kind=="ambiguous")
    assert(not canMove(bp.parts[1],state.issues[1],nil),"Grouped target entered general move path")
    assert(repair.heightJob(bp,state,1) and not repair.heightJob(bp,state,7))
    upstairs:SetAttribute("GroupGUID","live-group")
    assert(not repair.heightJob(bp,checkSpots(),1),"Live group became eligible")
    upstairs:SetAttribute("GroupGUID",nil)
    upstairs:SetAttribute("Storey",2)
    assert(not repair.heightJob(bp,checkSpots(),1),"Cross-floor move approved")
    upstairs:SetAttribute("Storey",3)
    local file=folder.."/plotstudio_diagnostic.json"
    writefile(file,Http:JSONEncode({schema="invalid"}))
    paste()
    assert(not (armed and armed.heights),"Malformed report fell through to a trial")
    disarm()
    delfile(file)
    paste()
    assert(armed and #armed.heights==2 and #panelMarks==2 and detail.Text:lower():find("cost"))
    upstairs:PivotTo(origin*(source+Vector3.new(0,.25,0)))
    paste()
    assert(armed and #move.calls==0 and #order.calls==0,"Confirmed a stale source pose")
    paste()
    assert(routed==2 and #move.calls==2 and #order.calls==2,status.Text.." "..detail.Text)
    local ordered={}
    for _,call in ipairs(order.calls) do ordered[call[1]]=true end
    assert(ordered["102"] and ordered["205"],"Lost an independent purchase or repeated a blocked one")
    assert(move.calls[1][1]=="upstairs" and move.calls[1][7]==3)
    assert(move.calls[2][1]=="manual" and move.calls[2][7]==0)
    assert((manual:GetPivot().Position-(origin*unpackCf(bp.parts[4].cf)).Position).Magnitude<.001)
    local finished=checkSpots()
    assert(finished.links[1]==upstairs and finished.links[4]==manual and finished.matched[6])
    assert(finished.issues[3].retryHeld and finished.issues[7].kind=="ambiguous")
    assert(a:GetPivot()==b:GetPivot() or (a:GetPivot().Position-b:GetPivot().Position).Magnitude<.001)
    assert(bp.parts[1].grouped,"Mutated the save")
    -- A third unanswered direct attempt exhausts the budget. The next
    -- preview should explain the hold without arming another order.
    paste()
    assert(armed)
    paste()
    local capped=checkSpots()
    assert(capped.issues[2].retryHeld and #order.calls==3)
    paste()
    assert(not armed and #order.calls==3 and status.Text:find("held"),status.Text)
    -- An existing copy that arrives later must still qualify for a move.
    local late=tree("late",CFrame.new(63.75,2.884,-37),0)
    models.late=late
    paste()
    assert(armed and #armed.heights==1 and not next(armed.heights.orders))
    paste()
    assert(#order.calls==3 and #move.calls==3 and checkSpots().links[2]==late)
    print("Owner landing checks passed")
end
