-- Replay the seven logged exceptions on a rotated destination. All other
-- items are stand-ins, including 21 already matched pieces on F3.
do
    mock.clear()
    game.PlaceId=123
    mock.plot:SetAttribute("OriginX",200)
    mock.plot:SetAttribute("OriginY",1700)
    mock.plot:SetAttribute("RotationY",35)
    local origin=plotFrame(mock.plot)
    mock.floor.CFrame=origin*CFrame.new(0,-.5,0)
    mock.floor.Size=Vector3.new(180,1,180)
    local raw={
        [1]={-29.1002197265625,-64.59982299804688,-28.99993896484375,-64.49996948242188},
        [16]={-57.7999267578125,51.0999755859375,-57.74993896484375,51.00006103515625},
        [26]={-29.0999755859375,-55.14990234375,-29,-55.250030517578125},
        [41]={-29.0999755859375,-74.04995727539062,-29,-73.99996948242188},
        [42]={-29.0999755859375,-83.04989624023438,-29,-83},
    }
    local parts,models={},{}
    current={format="plotcopier-1",name="Plot5_20261219_2224",created=777,parts=parts}
    for i=1,352 do
        local s=raw[i]
        local level=i>=300 and i<=320 and 2 or 0
        local cf=CFrame.new((i%20)*4-40,level*15+1,22+math.floor(i/20)*3)
        local category,id,size,actual="Furniture","101",{2,2,2}
        if level==2 then
            category=i<317 and "Outdoor" or "Shapes"
        elseif s then
            local y=i==16 and .1251220703125 or .125
            cf=CFrame.new(s[1],y,s[2])
            actual=CFrame.new(s[3],y,s[4])
            if i==16 then actual=actual*CFrame.Angles(0,math.rad(.02),0) end
            category,id,size=i==16 and "Lights" or "Outdoor",i==16 and "218" or "237",{2,.25,2}
        elseif i==247 then
            category,id="Outdoor","9036"
            cf=CFrame.new(-2.5,5.571044921875,17.750015258789062)
        elseif i==347 then
            category,id,size="Doors","14",{6,10,.6}
            cf=CFrame.new(-.0001220703125,5.074951171875,-50)
        end
        parts[i]={kind="Item",category=category,id=id,lv=level,size=size,
            cf=packCf(cf),boundsOffset=packCf(CFrame.identity)}
        if i==347 then
            parts[i].wallUnresolved=true
        elseif i~=247 then
            local obj=mock.item(id,origin*(actual or cf),"dest"..i,category,Vector3.new(table.unpack(size)))
            obj:SetAttribute("Storey",level)
            models["dest"..i]=obj
        end
    end
    local place=mock.remote("PlaceItem")
    local move=mock.remote("MoveItem",function(guid,cf,empty,step,flag,other,level)
        assert(models[guid] and empty==nil and step==.05 and flag==false and other==nil and level==0)
        models[guid]:PivotTo(cf)
    end)
    local begin=mock.remote("BeginMoveItem")
    local undo=mock.remote("CancelMoveItem")
    local before=checkSpots()
    assert(before.count==345 and before.issues[247].kind=="missing" and before.issues[347].kind=="blocked")
    assert(status.Text:find("5 grid offsets") and detail.Text:find("Moves off"),detail.Text)
    assert(#targetMarks==2)
    for _,mark in ipairs(targetMarks) do
        local i=tonumber(mark.Name:match("%d+$"))
        assert(i==247 or i==347)
        assert(((mock.floor.CFrame*mark.CFrame).Position-(origin*unpackCf(parts[i].cf)).Position).Magnitude<.001)
    end
    for i in pairs(raw) do assert(before.issues[i].gridSnap and before.issues[i].distance>.10) end
    assert(floorButtons[2].Text:find("21/21") and floorButtons[2].TextColor3==COLORS.green)
    floorButtons[2].Activated.Fire()
    assert(status.Text:find("21/21") and #targetMarks==0 and not armed)
    assert(#place.calls+#move.calls==0)
    paste()
    assert(armed and not detail.Text:find("Recapture"),detail.Text)
    disarm()
    local function event(name,...)
        local values={}
        for i,v in ipairs({...}) do values[i]={index=i,value=v} end
        return {remote=name,args={argumentCount=#values,values=values}}
    end
    local chair={type="CFrame",components=packCf(CFrame.new(-4,1,0))}
    local function sample(step,flag)
        local empty={type="nil"}
        local report={schema="plotstudio-diagnostic-1",player={userId=42},placeId=123,ownTargetVerified=true,
            targetPlot={objects={{kind="Item",category="Furniture",cframe=chair,
                attributes={GUID="example",Storey=0}}}},
            capturedRemoteCalls={event("BeginMoveItem","example"),event("CancelMoveItem","example"),
                event("BeginMoveItem","example"),event("MoveItem","example",chair,empty,step,flag,empty,0)}}
        writefile(folder.."/plotstudio_diagnostic.json",Http:JSONEncode(report))
    end
    sample(.05,true)
    assert(not getProfile(),"never infer a group/unknown flag")
    sample(1,false)
    assert(getProfile().step==1)
    checkSpots()
    assert(detail.Text:find("too coarse"),detail.Text)
    for i in pairs(raw) do assert(not canMove(parts[i],before.issues[i],getProfile())) end
    sample(.05,false)
    local profile=assert(getProfile())
    assert(profile.step==.05 and profile.plain)
    local light=table.clone(parts[16])
    light.boundsOffset=packCf(CFrame.new(0,3,0))
    assert(not canMove(light,before.issues[16],profile))
    assert(not movable(parts[16]),"never stage lighting")
    checkSpots()
    assert(detail.Text:find("Move sample verified"),detail.Text)
    paste()
    assert(armed and not next(move.calls) and not next(place.calls))
    for i in pairs(raw) do assert(armed.approved[i]=="dest"..i) end
    paste()
    assert(#move.calls==5 and #begin.calls==5 and #undo.calls==0,status.Text)
    for _,call in ipairs(move.calls) do assert(call.n==7) end
    for _,call in ipairs(place.calls) do assert(call[1]=="9036","repurchased a grid offset or guessed the door") end
    local after=checkSpots()
    assert(after.count==350 and after.issues[247] and after.issues[347])
    for i in pairs(raw) do assert(after.links[i]==models["dest"..i]) end
    -- A finer step can also come from the editor. Keep staged pivots and
    -- points that already fit on the original grid at their original step.
    mock.gridSteps={1,.25,.1,.05,0,".01"}
    local steps=editorSteps()
    assert(#steps==2 and bestGrid(unpackCf(parts[1].cf),.25,steps)==.1)
    assert(bestGrid(unpackCf(parts[26].cf),.25,steps)==.05)
    assert(bestGrid(unpackCf(parts[247].cf),.25,steps)==.25)
    local function order(p,stage)
        assert(placeOne(p,origin,15,stage,nil,steps))
        return place.calls[#place.calls][6]
    end
    assert(order(parts[26])==.05 and order(parts[26],origin)==.25)
    print("Plot Studio grid checks passed")
end
