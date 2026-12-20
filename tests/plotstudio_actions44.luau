-- Exercise the UI wiring. Activated sends an input object and a click count,
-- neither of which should be treated as an optional floor number.
do
    mock.clear()
    local function press(button)
        assert(button.Activated.Fire,"No callback for "..button.Text)
        button.Activated.Fire({UserInputType=Enum.UserInputType.Touch},1)
        assert(not busy and not status.Text:find("error"),status.Text)
    end
    local function click(parent,label)
        for _,button in ipairs(parent:GetChildren()) do
            if button:IsA("TextButton") and button.Text:find(label,1,true) then
                press(button)
                return
            end
        end
        error("Button not found: "..label)
    end
    -- The selected source has a different origin from the player's plot.
    local source=mock.new("Model","Plot5",mock.plot.Parent,table.clone(mock.plot.attrs))
    source:SetAttribute("OwnerUserId",99)
    source:SetAttribute("OriginX",150)
    local target=CFrame.new(8,1,-4)
    local chair=mock.item("101",plotFrame(source)*target,"source")
    chair.Parent=mock.new("Folder","Furniture",source)
    refresh()
    click(leftScroll,"Plot5")
    click(win,"COPY PLOT")
    nameEntry.Text="Original"
    click(win,"SAVE BASE")
    nameEntry.Text="Renamed"
    click(win,"SAVE BASE")
    local function selectSave(name)
        click(rightScroll,name)
        assert(current.name==name and nameEntry.Text==name,"Save As changed the other saved row")
        assert(not armed and pasteButton.Text=="PASTE / REPAIR","Selecting a save must reset confirmation")
    end
    selectSave("Original")
    local placed=mock.remote("PlaceItem",function(id,category,cf)
        mock.item(id,cf,"destination",category)
    end)
    local function preview()
        press(pasteButton)
        assert(armed and armed.onlyLevel==nil and #placed.calls==0,status.Text)
        assert(pasteButton.Text~="PASTE / REPAIR","Preview needs a visible confirmation button")
    end
    preview()
    selectSave("Renamed")
    preview()
    click(win,"STOP")
    assert(not armed and #placed.calls==0 and pasteButton.Text=="PASTE / REPAIR")
    local stopped=status.Text:lower()
    assert(stopped:find("cancel") or stopped:find("preview"),status.Text)

    selectSave("Original")
    preview()
    -- An empty plot becoming occupied requires a fresh overlap warning.
    mock.item("202",CFrame.new(-38,1,40),"first")
    preview()
    assert(armed.overlap,"Review changed overlap risk before placing")
    -- A second distant arrival leaves that risk and the repair plan unchanged.
    mock.item("203",CFrame.new(-32,1,40),"second")
    press(pasteButton)
    assert(not armed and #placed.calls==1,"Unrelated arrivals must not cause an endless preview")
    assert(placed.calls[1][1]=="101" and placed.calls[1][3]==target,"Paste into the owned plot")
    assert(pasteButton.Text=="PASTE / REPAIR")
    press(pasteButton)
    assert(not armed and #placed.calls==1,"Verified repair must be idempotent")
end

do
    mock.clear()
    local function stop()
        for _,child in ipairs(win:GetChildren()) do
            if child.Text=="STOP" then child.Activated.Fire();return end
        end
        error("STOP missing")
    end
    sessionProgress={}
    -- STOP and a failed scan must both leave the next tap as a fresh preview.
    local read,exists=readfile,isfile
    isfile=function() return true end
    readfile=function()
        stop()
        error("read cancelled")
    end
    pasteButton.Activated.Fire()
    readfile,isfile=read,exists
    assert(not armed and not checking and status.Text:lower():find("cancel"),status.Text)
    local children=mock.plot.GetChildren
    mock.plot.GetChildren=function() error("test scan failure") end
    pasteButton.Activated.Fire()
    mock.plot.GetChildren=children
    assert(status.Text:find("test scan failure") and not armed and not checking,status.Text)
    mock.onWait=function()
        mock.onWait=nil
        assert(pasteButton.Text=="CHECKING..." and status.Text:find("Checking"))
    end
    pasteButton.Activated.Fire()
    assert(armed and not checking)
    stop()
    print("Plot Studio actions checks passed")
end
