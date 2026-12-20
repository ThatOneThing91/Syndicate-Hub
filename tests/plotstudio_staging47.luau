-- Reproduce the remaining Outdoor placements with the five-slot chair sample.
do
    mock.clear()
    disarm()
    selectedBase=nil
    cancel=false
    sessionProgress={}
    game.PlaceId=123
    local function event(name,...)
        local values={}
        for i,v in ipairs({...}) do values[i]={index=i,value=v} end
        return {remote=name,args={argumentCount=#values,values=values}}
    end
    local chair={type="CFrame",components=packCf(CFrame.new(-4,1,0))}
    local report={schema="plotstudio-diagnostic-1",player={userId=42},placeId=123,ownTargetVerified=true,
        targetPlot={objects={{kind="Item",category="Furniture",cframe=chair,
            attributes={GUID="example",Storey=0}}}},
        capturedRemoteCalls={event("BeginMoveItem","example"),event("CancelMoveItem","example"),
            event("BeginMoveItem","example"),event("MoveItem","example",chair,{type="nil"},.25,0)}}
    writefile(folder.."/plotstudio_diagnostic.json",Http:JSONEncode(report))
    mock.floor.Size=Vector3.new(180,1,180)
    mock.plot:SetAttribute("SizeX",180)
    mock.plot:SetAttribute("SizeZ",180)
    local parts={}
    current={format="plotcopier-1",name="mixed",created=1234,parts=parts}
    parts[1]={kind="Item",category="Outdoor",id="237",lv=0,size={2,.25,2},
        cf=packCf(CFrame.new(-29.1002197265625,.125,-64.59982299804688)),boundsOffset=packCf(CFrame.identity)}
    local snapped=CFrame.new(-28.99993896484375,.125,-64.49996948242188)
    local first=mock.item("237",snapped,"snapped","Outdoor",Vector3.new(2,.25,2))
    -- Preserve the indexes in the repair log. All intervening items already match.
    for i=2,246 do
        local cf=CFrame.new((i%20)*4-40,1,24+math.floor(i/20)*4)
        parts[i]={kind="Item",category="Furniture",id="101",lv=0,size={2,2,2},
            cf=packCf(cf),boundsOffset=packCf(CFrame.identity)}
        mock.item("101",cf,"verified"..i)
    end
    local target=CFrame.new(-2.5,5.571044921875,17.750015258789062)
    parts[247]={kind="Item",category="Outdoor",id="9036",lv=0,size={2,2,2},
        cf=packCf(target),boundsOffset=packCf(CFrame.identity)}
    local staged
    local place=mock.remote("PlaceItem",function(id,cat,cf)
        if cf~=target then staged=mock.item(id,cf,"staged",cat) end
    end)
    local begin=mock.remote("BeginMoveItem")
    mock.remote("CancelMoveItem")
    local move=mock.remote("MoveItem",function(guid,cf)
        -- A move of #1 stays snapped. It must not prevent #247 from staging.
        if guid=="staged" then staged:PivotTo(cf) end
    end)
    assert(getProfile())
    local before=checkSpots()
    assert(before.count==245 and before.issues[247].kind=="missing")
    paste()
    assert(armed and #place.calls+#begin.calls+#move.calls==0)
    paste()
    assert(not armed and not busy and #place.calls==2,status.Text)
    assert(place.calls[1][1]=="9036" and place.calls[1][3]==target)
    assert(place.calls[2][1]=="9036" and place.calls[2][3]~=target)
    assert(begin.calls[1][1]=="staged" and move.calls[1][1]=="staged")
    local call=move.calls[1]
    assert(call.n==5 and call[2]==target and call[3]==nil and call[4]==.25 and call[5]==0)
    assert(#move.calls==1 or (#move.calls==2 and move.calls[2][1]=="snapped"))
    local after=checkSpots()
    assert(staged.CFrame==target and after.links[247]==staged and first.CFrame==snapped)
    assert(#scene(mock.plot)==247 and not next(after.extras))
    paste()
    if armed then paste() end
    assert(#place.calls==2 and #scene(mock.plot)==247,"A retry re-ordered an existing item")
end

-- Snap the final pivot in plot space. The target, bounds and world origin
-- all have different fractional coordinates.
do
    mock.clear()
    local origin=CFrame.new(12.08,3,-21.06)*CFrame.Angles(0,math.pi/2,0)
    mock.floor.CFrame=origin*CFrame.new(0,-.5,0)
    local offset=CFrame.new(.36,.7,-.08)
    local target=CFrame.new(17.12,4.93,-12.09)*CFrame.Angles(0,math.pi/2,0)
    local p={kind="Item",category="Outdoor",id="9036",lv=0,size={2,2,2},
        cf=packCf(target),boundsOffset=packCf(offset)}
    local world=assert(stageSpot(mock.plot,origin,p,{}))
    local pivot=origin:ToObjectSpace(world)
    assert(math.abs(pivot.X*4-math.round(pivot.X*4))<1e-6)
    assert(math.abs(pivot.Z*4-math.round(pivot.Z*4))<1e-6)
    assert(math.abs((pivot*offset).Y-1)<1e-6 and rotationError(pivot,target)<.001)
end

-- The base lies underneath the deck. Only the last panel has clear space.
do
    mock.clear()
    for i=0,99 do
        local x,z=(i%10)*10-45,math.floor(i/10)*10-45
        mock.item("32",CFrame.new(x,.0375,z),"floor"..i,"Floors",Vector3.new(10,.075,10),"Floors")
        if i<99 then
            mock.item("101",CFrame.new(x,1.075,z),"block"..i,"Furniture",Vector3.new(10,2,10))
        end
    end
    local p={kind="Item",category="Outdoor",id="9036",lv=0,size={2,2,2},
        cf=packCf(CFrame.new(-2.5,5.571044921875,17.750015258789062)),boundsOffset=packCf(CFrame.identity)}
    local spot=assert(stageSpot(mock.plot,CFrame.identity,p,scene(mock.plot)),"Skipped the only clear panel")
    assert(math.abs(spot.X-45)<=4 and math.abs(spot.Z-45)<=4 and math.abs(spot.Y-1.075)<1e-6)
end

-- On a later repair a distant copy could have arrived while the script
-- was closed. Do not purchase again or assume this copy is safe to move.
do
    mock.clear()
    disarm()
    sessionProgress={}
    local target=CFrame.new(-2.5,5.571044921875,17.750015258789062)
    local p={kind="Item",category="Outdoor",id="9036",lv=0,size={2,2,2},name="Saved prop",
        cf=packCf(target),boundsOffset=packCf(CFrame.identity)}
    current={format="plotcopier-1",name="late",created=1234,parts={p}}
    local placed=mock.remote("PlaceItem")
    paste()
    paste()
    assert(#placed.calls==1 and checkSpots().issues[1].kind=="missing")
    assert(table.concat(logs,"\n"):find("Saved prop"))
    local late=mock.item("9036",CFrame.new(14,1,15),"other","Outdoor")
    sessionProgress={}
    local issue=checkSpots().issues[1]
    assert(issue.kind=="blocked" and issue.reason:find("unassigned") and #targetMarks==1)
    paste()
    if armed then paste() end
    assert(#placed.calls==1 and late.CFrame==CFrame.new(14,1,15))
    late:PivotTo(target)
    assert(checkSpots().count==1)
end
print("Plot Studio staging checks passed")
