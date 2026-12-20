-- Exercise actual saved-row and button handlers, including executor file failures.
local function checkSavedBaseDeletion()
    mock.clear()
    local function button(parent,text)
        for _,b in ipairs(parent:GetChildren()) do
            if b:IsA("TextButton") and b.Text:find(text,1,true) then return b end
        end
    end
    assert(not button(win,"COPY JSON") and not button(win,"READ GITHUB"))
    assert(button(win,"DELETE BASE")==deleteButton and deleteButton)
    local function tap() deleteButton.Activated.Fire() end
    local function stop() assert(button(win,"STOP")).Activated.Fire() end
    local function selectRow(name)
        assert(button(rightScroll,name),"missing saved row "..name).Activated.Fire()
        assert(current.name==name and selectedBase)
    end
    local function save(name)
        nameEntry.Text=name
        saveCurrent()
        assert(library[selectedBase] and current.name==name,status.Text)
        return selectedBase,library[selectedBase].path
    end
    local source=mock.item("100",CFrame.new(2,1,3),"chair")
    current=assert(capture(mock.plot))
    local a,pathA=save("Alpha")
    local b,pathB=save("Beta")
    local fileA,fileB=readfile(pathA),readfile(pathB)
    local progress=folder.."/_progress_Alpha_0_Plot1.json"
    local diagnostic=folder.."/plotstudio_diagnostic.json"
    local outside=folder.."/../outside.json"
    mock.files[progress],mock.files[diagnostic]=fileA,fileB
    mock.files[outside]=fileA
    library={}
    loadLocal()
    refresh()
    assert(#sortedLibrary()==2,"progress, diagnostics and non-base paths are never base rows")
    selectRow("Alpha")
    tap()
    assert(deleteButton.Text~="DELETE BASE" and isfile(pathA))
    stop()
    assert(deleteButton.Text=="DELETE BASE")
    tap()
    assert(isfile(pathA),"STOP must cancel confirmation")
    selectRow("Beta")
    tap()
    assert(isfile(pathA) and isfile(pathB),"confirmations cannot follow a selection change")
    mock.time+=13
    tap()
    assert(isfile(pathB),"expired confirmation must not delete")
    stop()
    busy=true
    tap()
    tap()
    busy=false
    assert(deleteButton.Text=="DELETE BASE" and isfile(pathB),"cannot delete mid-transfer")

    local remove=delfile
    local function failed(fn)
        delfile=fn
        tap()
        tap()
        assert(library[b] and selectedBase==b and readfile(pathB)==fileB,status.Text)
        stop()
        delfile=remove
    end
    failed(nil)
    failed(function() error("read-only") end)
    failed(function() end) -- some hosts silently ignore removal
    tap()
    mock.files[pathB]=fileA
    tap()
    assert(readfile(pathB)==fileA and library[b],"do not delete a file replaced after preview")
    mock.files[pathB]=fileB
    stop()

    selectRow("Alpha")
    nameEntry.Text="Beta" -- editing the save-as name must never redirect deletion
    tap()
    assert(readfile(pathA)==fileA)
    tap()
    assert(not isfile(pathA) and not library[a] and not button(rightScroll,"Alpha"),status.Text)
    assert(not selectedBase and not current and nameEntry.Text=="")
    tap()
    tap()
    assert(readfile(pathB)==fileB and library[b],"no automatic selection of a deletion target")

    selectRow("Beta")
    local write=writefile
    writefile,delfile=nil,nil
    local session=save("Temporary")
    tap()
    assert(library[session])
    tap()
    writefile,delfile=write,remove
    assert(not library[session] and not selectedBase and not current)

    -- A host can list absolute paths but lack isfile. The displayed file
    -- and deletion target must agree even when its internal name differs.
    local native="C:\\workspace\\SyndicateHub\\SavedBases\\Other.json"
    mock.files[native]=fileA
    local list,exists=listfiles,isfile
    listfiles=function()
        local files={}
        for path in pairs(mock.files) do table.insert(files,path) end
        return files
    end
    isfile=nil
    loadLocal()
    refresh()
    assert(button(rightScroll,"Other")).Activated.Fire()
    tap()
    assert(status.Text:find("Other") and mock.files[native]==fileA)
    tap()
    listfiles,isfile=list,exists
    assert(not isfile(native) and not button(rightScroll,"Other"),status.Text)
    assert(readfile(outside)==fileA)
    assert(readfile(progress)==fileA and readfile(diagnostic)==fileB and readfile(pathB)==fileB)
    assert(source:IsDescendantOf(mock.plot) and #scene(mock.plot)==1)
    print("Plot Studio deletion checks passed")
end
checkSavedBaseDeletion()
