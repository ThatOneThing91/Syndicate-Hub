-- The Build menu uses a display name while BUILD FOR lists account names.
do
    mock.clear()
    local owner=mock.new("Player","BuilderAccount",Players)
    owner.UserId,owner.DisplayName=111,"Grace"
    function Players:GetPlayerByUserId(id)
        for _,p in ipairs(self:GetPlayers()) do
            if p.UserId==id then return p end
        end
    end
    local mine=mock.plot
    local attrs=table.clone(mine.attrs)
    attrs.OwnerUserId,attrs.OriginX=owner.UserId,300
    local target=mock.new("Model","Plot2",mine.Parent,attrs)
    local menu=mock.new("ScreenGui","Build",player.PlayerGui)
    local banner=mock.new("TextLabel","Target",menu)
    banner.Text="Building on Grace's plot · $250,000 left"
    menu.Enabled=false
    current={name="17",format="plotcopier-1",parts={
        {kind="Floor",category="Floors",id="32",lv=0,size={8,.5,8},cf=packCf(CFrame.new(0,-.25,0))}
    }}
    local order=mock.remote("PlaceFloor",function(id,cat,cf,w,d)
        assert(cf.X==300,"Wrong destination")
        local folder=mock.new("Folder","Floors",target)
        local slab=mock.new("Model","Item",folder,{ItemId=id,Category=cat,GUID="guest1",Storey=0})
        slab.CFrame,slab.Size=cf,Vector3.new(w,.5,d)
    end)
    local function tap() pasteButton.Activated.Fire() end
    repair.selector.Activated.Fire()
    for _,button in ipairs(leftScroll:GetChildren()) do
        if button:IsA("TextButton") and button.Text:find("@BuilderAccount",1,true) then
            button.Activated.Fire()
            break
        end
    end
    assert(repair.guest and repair.guest.plot==target,status.Text)
    tap()
    assert(not armed and #order.calls==0)
    menu.Enabled=true
    tap()
    assert(armed and armed.plot==target and #order.calls==0,status.Text)
    banner.Text="Building on Tester's plot · $250,000 left"
    tap()
    assert(not armed and #order.calls==0,status.Text)
    banner.Text="Building on Grace's plot · $0 left"
    tap()
    assert(not armed and #order.calls==0 and status.Text:find("allowance"),status.Text)
    banner.Text="Building on <b>Grace</b>’s plot · $250,000 left"
    local other=mock.new("Player","Other",Players)
    other.UserId,other.DisplayName=222,"GRACE"
    assert(not repair.allowed(target),"Duplicate display name")
    other.Name,other.DisplayName="grace","Other"
    assert(not repair.allowed(target),"Conflicts with another username")
    other:Destroy()
    assert(repair.allowed(target))
    banner.Text="Building on @Grace's plot · $250,000 left"
    assert(not repair.allowed(target),"Explicit @ must match the account")
    banner.Text="Building on @BuilderAccount's plot · $250,000 left"
    assert(repair.allowed(target))
    owner.DisplayName="Blue Moon"
    banner.Text="Building on Blue Moon's plot · $250,000 left"
    assert(repair.allowed(target))
    owner.DisplayName="Grace"
    banner.Text="Building on Grace's plot · $250,000 left"
    target:SetAttribute("OwnerUserId",player.UserId)
    assert(not repair.allowed(target))
    target:SetAttribute("OwnerUserId",owner.UserId)
    tap()
    assert(armed and #order.calls==0,status.Text)
    tap()
    assert(#order.calls==1 and not busy and not armed,status.Text)
    assert(not mine:FindFirstChild("Floors"))
    repair.guest=nil
    assert(not repair.destination(),"Guest banner must block own-plot orders")
    menu.Enabled=false
    assert(repair.destination()==mine)
    print("Plot Studio guest checks passed")
end
