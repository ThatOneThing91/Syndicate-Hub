-- Five vertical chair misses alongside a new order and an unavailable
-- outdoor piece. A move trial must never suppress or substitute a purchase.
do
    mock.clear()
    mock.plot.Name="Plot3"
    mock.plot:SetAttribute("RotationY",65)
    local origin=plotFrame(mock.plot)
    local function add(category,id,cf)
        local parts=current.parts
        parts[#parts+1]={kind="Item",category=category,id=id,lv=0,cf=packCf(cf),size={2,2,2}}
        return origin*cf
    end
    current={name="17",format="plotcopier-1",parts={}}
    local seats={}
    for i,pos in ipairs({{-2.25,-31.75},{-2,-38.75},{-2.25,-34.25},{8,-38.75},{6,-38.75}}) do
        local target=add("Chairs","72",CFrame.new(pos[1],.4625244,pos[2]))
        local guid="chair"..i
        seats[guid]=mock.item("72",target+Vector3.new(0,.800049,0),guid,"Chairs")
        seats[guid]:SetAttribute("Storey",0)
    end
    local x=add("Furniture","101",CFrame.new(10,1,0))
    mock.item("101",x,"existing","Furniture")
    add("Outdoor","9037",CFrame.new(-54.75,2.739,7.75))
    add("Furniture","102",CFrame.new(20,1,0))
    local progress,path=readProgress(current,mock.plot)
    progress.attempts["7"]=3
    writeProgress(progress,path,{})
    local place=mock.remote("PlaceItem",function(id,cat,cf)
        assert(id=="102","Unexpected purchase")
        if id=="102" then mock.item(id,cf,"new",cat) end
    end)
    local accept=false
    local move=mock.remote("MoveItem",function(guid,cf,a,b,c,d,lv)
        assert(seats[guid] and a==nil and b==0 and c==true and d==nil and lv==0)
        if accept then seats[guid]:PivotTo(cf) end
    end)
    paste()
    assert(armed and armed.mixed and status.Text:find("5 chair/table") and detail.Text:find("cost currency"),status.Text)
    assert(#place.calls==0 and #move.calls==0)
    paste()
    assert(#move.calls==1 and #place.calls==1,"Should stop after one unconfirmed move and skip car orders")
    assert(checkSpots().count==2)
    accept=true
    paste()
    assert(armed and not armed.mixed,"The only missing item is a vehicle. No further purchases.")
    paste()
    assert(#move.calls==6 and #place.calls==1 and checkSpots().count==7,status.Text)
    -- A different horizontal position cannot use the taller vertical limit.
    seats.chair1:PivotTo(seats.chair1.CFrame+Vector3.new(.2,.8,0))
    local issue=checkSpots().issues[1]
    assert(issue.kind=="off" and not canMove(current.parts[1],issue,{furnitureOnly=true}))
    print("Mixed chair checks passed")
end
