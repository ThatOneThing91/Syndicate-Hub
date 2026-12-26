-- Plot2 has no saved movement diagnostic. Its active owner editor is the
-- only permitted route for these two height adjustments.
do
    mock.clear()
    local plot=mock.plot
    plot.Name="Plot2"
    plot:SetAttribute("OriginX",-450)
    plot:SetAttribute("OriginY",1719.5)
    plot:SetAttribute("OriginZ",300)
    plot:SetAttribute("RotationY",35)
    plot:SetAttribute("SizeX",180)
    plot:SetAttribute("SizeZ",180)
    local origin=plotFrame(plot)
    mock.floor.CFrame=origin*CFrame.new(0,-.5,0)
    mock.floor.Size=Vector3.new(180,1,180)
    mock.gridSteps={1,.5,.25}
    local module=mock.new("ModuleScript","BuildState",RS.Modules)
    local other=mock.new("Player","OtherOwner",Players)
    other.UserId=99
    local owner=player
    local requests={}
    local editor={isOpen=true,GetBuildOwner=function() return owner end}
    function editor.FireBuildEvent(event,...)
        table.insert(requests,{event=event,args=table.pack(...)})
        event:FireServer(...)
    end
    local oldRequire=require
    require=function(m)
        if m==module then return editor end
        return oldRequire(m)
    end

    local bp={name="17",created=443,format="plotcopier-1",storeyHeight=15,parts={}}
    local byId={}
    local function add(id,modelName,pos,lv,size,guid,rise)
        local piece={kind="Item",category="Outdoor",id=id,lv=lv,name=modelName,
            cf=packCf(pos),size=size,boundsOffset=packCf(CFrame.identity)}
        table.insert(bp.parts,piece)
        local target=origin*pos
        local source=target-Vector3.new(0,rise,0)
        local obj=mock.item(id,source,guid,"Outdoor",Vector3.new(table.unpack(size)),"Outdoor")
        obj.Name=modelName
        obj:SetAttribute("Storey",lv)
        local row={object=obj,source=source,target=target,level=lv}
        byId[guid]=row
        return row
    end
    local lift=add("280","Elevator",CFrame.new(35,49.125,66)*CFrame.Angles(0,-math.pi/2,0),
        3,{10,12,10.15},"lift-f4",4)
    local palm=add("205","Bottle Palm Tree",CFrame.new(62.75,3.8843,-19)*CFrame.Angles(0,.45,0),
        0,{8.11,7.5455,8.044},"tree-f1",1)
    local truck=add("9053","Skull Truck",CFrame.new(-57,3.55,27.5),0,{9.57,7.68,28.78},"truck-f1",1)
    current=bp
    local reject=false
    local move=mock.remote("MoveItem",function(guid,cf)
        if not reject and byId[guid] then byId[guid].object:PivotTo(cf) end
    end)
    local begin=mock.remote("BeginMoveItem")
    local undo=mock.remote("CancelMoveItem")
    local place=mock.remote("PlaceItem")
    local function tap()
        pasteButton.Activated.Fire()
        assert(not busy,"PASTE / REPAIR did not release the build lock")
        assert(#place.calls==0 and #begin.calls==0 and #undo.calls==0,"Unexpected order or move protocol")
        assert(#move.calls==#requests,"Move sent outside the active editor")
        assert(truck.object:GetPivot()==truck.source,"Vehicle action during a main build")
    end
    local function preview()
        local before=#requests
        tap()
        assert(armed and #requests==before,"Expected a dry preview. "..status.Text.." | "..detail.Text)
    end
    local function validate(index)
        local request=requests[index]
        assert(request and request.event==move,"Expected MoveItem through the editor")
        local args=request.args
        local row=byId[args[1]]
        assert(row==lift or row==palm,"Wrong GUID")
        assert(args.n==7 and args[3]==nil and args[4]==0 and args[5]==true and args[6]==nil
            and args[7]==row.level,"Lost optional slots, move flags or destination floor")
        local cf=args[2]
        assert((cf.Position-row.target.Position).Magnitude<.001 and rotationError(cf,row.target)<.01,
            "Expected the saved pose in world coordinates")
        return row
    end
    local initial=checkSpots()
    assert(initial.count==0 and math.abs(initial.issues[1].vertical-4)<.001
        and math.abs(initial.issues[2].vertical-1)<.001,"Fixture did not produce the expected height offsets")
    assert(not isfile(folder.."/plotstudio_diagnostic.json") and #requests==0)
    preview()
    owner=other
    tap()
    assert(#requests==0,"Editor changed owner before confirmation")
    owner=player
    disarm()
    preview()
    editor.isOpen=false
    tap()
    assert(#requests==0,"Editor closed before confirmation")
    editor.isOpen=true
    disarm()

    -- Refusing one correction must not trigger a duplicate, a different
    -- move, or an attempt to place a replacement in the same run.
    reject=true
    preview()
    tap()
    assert(#requests==1 and not armed,"Expected one failed move. "..status.Text.." | "..detail.Text)
    validate(1)
    assert(lift.object:GetPivot()==lift.source and palm.object:GetPivot()==palm.source)
    assert(checkSpots().count==0,"A refused move counted as a successful correction")

    -- A fresh confirmation permits another attempt. The order of the
    -- two independent corrections is immaterial but the floor is per item.
    reject=false
    preview()
    tap()
    assert(#requests==3,"Failed to move both existing items. "..status.Text.." | "..detail.Text)
    assert(validate(2)~=validate(1),"Repeated a failed move before trying the independent correction")
    assert(validate(2)~=validate(3),"Duplicate movement of the same item")
    local after=checkSpots()
    assert(after.count==2 and after.links[1]==lift.object and after.links[2]==palm.object
        and not after.matched[3],"Only the two height corrections should match in the full save")
    tap()
    assert(#requests==3 and not armed,"Repeated a confirmed move or offered a vehicle order")
    print("Owner outdoor move checks passed")
end
