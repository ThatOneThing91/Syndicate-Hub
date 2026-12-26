-- A guest can inspect individual remaining spots even when the podiums
-- cannot be raised. Nothing in the guide should arm a transfer.
do
    mock.clear()
    local owner=mock.new("Player","PlotOwner",Players)
    owner.UserId,owner.DisplayName=123,"Owner"
    function Players:GetPlayerByUserId(id)
        if id==owner.UserId then return owner end
        if id==player.UserId then return player end
    end
    local attrs=table.clone(mock.plot.attrs)
    attrs.OwnerUserId,attrs.OriginX,attrs.OriginZ,attrs.RotationY=owner.UserId,250,120,35
    local plot=mock.new("Model","Plot2",mock.plot.Parent,attrs)
    local origin=plotFrame(plot)
    local floor=mock.new("Part","Floor",mock.new("Folder","Base",plot))
    floor.CFrame=origin*CFrame.new(0,-.5,0)
    local banner=mock.new("TextLabel","Target",mock.new("ScreenGui","Build",player.PlayerGui))
    banner.Text="Building on Owner's plot · $1,000 left"
    repair.guest={owner=owner,plot=plot}
    local originalRequire=require
    require=function(module)
        if module==RS.Modules.PlotConfig then
            return {StoreyHeight=15,IsStoreyUnlocked=function(p,lv) return p==owner and lv~=1 end}
        end
        return originalRequire(module)
    end
    local move,place,roof=mock.remote("MoveItem"),mock.remote("PlaceItem"),mock.remote("PlaceRoof")
    local parts={}
    current={name="GuestGuide",format="plotcopier-1",storeyHeight=15,parts=parts}
    local function add(cat,id,level,cf,size)
        parts[#parts+1]={kind="Item",category=cat,id=id,lv=level,cf=packCf(cf),size=size or {2,2,2}}
    end
    local function live(i,guid,offset)
        local p=parts[i]
        local name=p.category=="Chairs" and "Furniture" or p.category
        local root=plot:FindFirstChild(name) or mock.new("Folder",name,plot)
        local obj=mock.new("Model","Item",root,{Category=p.category,ItemId=p.id,GUID=guid,Storey=p.lv})
        obj.Size=Vector3.new(table.unpack(p.size))
        obj.CFrame=origin*unpackCf(p.cf)*(offset or CFrame.identity)
        return obj
    end
    for layer=0,14 do
        for col=1,2 do
            add("Shelves","124",0,CFrame.new(10*col,.425+.75*layer,35),{7.6,.6,10.05})
        end
    end
    live(1,"base1")
    live(2,"base2")
    live(1,"spare",CFrame.new(0,0,-60))
    add("Chairs","72",0,CFrame.new(-2,.4625,-31.75)*CFrame.Angles(0,math.pi/2,0))
    parts[31].boundsOffset=packCf(CFrame.new(0,.25,.5))
    local chair=live(31,"chair",CFrame.new(0,.8,0))
    add("Outdoor","205",0,CFrame.new(25,3,-20))
    live(32,"palm1",CFrame.new(.5,0,0))
    live(32,"palm2",CFrame.new(-.5,0,0))
    add("Outdoor","232",1,CFrame.new(-12,17,20))
    add("Outdoor","9040",0,CFrame.new(-20,3,20))
    add("Outdoor","280",0,CFrame.new(-30,5,-20))
    live(35,"dup",CFrame.new(0,-1,0))
    live(35,"dup",CFrame.new(15,0,0))
    local state=checkSpots()
    assert(spotButton.Visible and spotButton.Text=="NEXT SPOT" and state.guestJobs.heightHeld==28,detail.Text)
    assert(detail.Text:find("28 held by height",1,true) and detail.Text:find("NEXT SPOT",1,true),detail.Text)
    assert(#targetMarks==2 and #panelMarks==0,"Keep both initial layer guides without a guessed live item")
    local function cycle(i,kind,red)
        spotButton.Activated.Fire()
        assert(not armed and not busy and repair.focus.index==i and #targetMarks==1,status.Text)
        assert(status.Text:find("#"..i.." F"..(parts[i].lv+1),1,true) and status.Text:find(kind,1,true),status.Text)
        local mark=targetMarks[1]
        assert(mark.Adornee==floor and mark.Name=="PlotStudioTarget"..i and mark.Color3.B==1)
        local goal=origin*unpackCf(parts[i].cf)*(unpackCf(parts[i].boundsOffset) or CFrame.identity)
        local actual=floor.CFrame*mark.CFrame
        assert((actual.Position-goal.Position).Magnitude<.001 and rotationError(actual,goal)<.01)
        if red then
            assert(#panelMarks==1 and panelMarks[1].Adornee==red and panelMarks[1].FillColor==COLORS.red)
        else
            assert(#panelMarks==0,"Never guess a red source")
        end
    end
    cycle(31,"off",chair)
    cycle(32,"ambiguous")
    assert(detail.Text:find("2 possible palms",1,true),detail.Text)
    local notes=table.concat(logs,"\n")
    assert(notes:find("Palm #32 candidate 1/2 | F1",1,true) and
        notes:find("Palm #32 candidate 2/2 | F1",1,true),"Missing palm candidates in the guide")
    cycle(33,"blocked")
    cycle(34,"missing")
    assert(status.Text:find("Owner vehicle",1,true))
    cycle(35,"off")
    chair:PivotTo(origin*unpackCf(parts[31].cf))
    cycle(32,"ambiguous") -- Wrap and skip the freshly corrected chair.
    parts[36]={kind="Roof",id="Roof_Gable",style="Gable",lv=0,size={20,5,20},cf=packCf(CFrame.new(0,15,0))}
    spotButton.Activated.Fire()
    assert(not repair.focus and not spotButton.Visible and #targetMarks==0)
    checkSpots()
    assert(not repair.focus and not spotButton.Visible)
    parts[36]=nil
    checkSpots()
    banner.Text=""
    spotButton.Activated.Fire()
    assert(not repair.focus and not armed and #targetMarks==0 and #panelMarks==0)
    assert(#move.calls==0 and #place.calls==0 and #roof.calls==0,"Guide sent an order or move")
    print("Guest spot guide checks passed")
end
