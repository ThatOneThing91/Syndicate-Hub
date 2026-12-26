do
    local button=repair.uploadButton
    local tap=button.Activated.Fire
    local received,delays={},{}
    local key=string.rep('a',64)
    local root="https://plotstudio-saves.syndicate-hub.workers.dev"
    local file="Alpha-"..string.rep("c",32)..".json"
    local mode="queued"
    function task.delay(dt,fn,...)
        local args=table.pack(...)
        delays[dt]=function() fn(table.unpack(args,1,args.n)) end
    end
    mock.request=function(o)
        table.insert(received,o)
        if mode=="failure" then error(key) end
        if mode=="timeout" then delays[45]();return nil end
        if mode=="invalid" then return {StatusCode=200,Body='bad'} end
        if o.Method=="POST" and mode=="queued" then
            tap()
            return {StatusCode=202,Body=Http:JSONEncode({file=file,state="queued"})}
        end
        return {StatusCode=200,Body=Http:JSONEncode({file=file,state="published"})}
    end
    assert(button.Text:find("PUBLIC"))
    for _,node in ipairs(win:GetDescendants()) do
        assert(node.Text~="TEST ROOF","Old test button still present")
    end
    tap()
    assert(#received==0)
    mock.item(258,CFrame.new(0,4,2),"f1","Shapes",Vector3.new(2,2,2))
    current=assert(capture(mock.plot))
    tap()
    assert(#received==0)
    nameEntry.Text="First";saveCurrent()
    nameEntry.Text="Alpha";saveCurrent()
    local path=library[selectedBase].path
    local json=mock.files[path]
    tap()
    assert(#received==0 and status.Text:find("private"),status.Text)
    repair.uploadKey=key
    nameEntry.Text="OtherName"
    tap()
    assert(#received==1 and status.Text:find("queued") and button.Text==repair.uploadLabel,status.Text)
    local first=received[1]
    assert(first.Method=="POST" and first.Url==root.."/upload/Alpha" and first.Body==json)
    assert(first.Headers.Authorization=="Bearer "..key)
    delays[60]()
    assert(#received==2 and received[2].Method=="GET" and received[2].Url==root.."/status/"..file)
    assert(not received[2].Body and status.Text:find("verified"))
    mock.files[path]=Http:JSONEncode({format="plotcopier-1",parts={},name="Alpha"})
    tap()
    assert(#received==2 and status.Text:find("changed"))
    mock.files[path]=json
    mode="failure";tap()
    assert(#received==3 and not status.Text:find("verified") and button.Text==repair.uploadLabel)
    mode="invalid";tap()
    assert(#received==4 and not status.Text:find("verified"))
    mode="timeout";tap()
    assert(#received==5 and not status.Text:find("verified") and button.Text==repair.uploadLabel)
    mode="published";tap()
    assert(#received==6 and status.Text:find("verified"))
    selectedBase="memory:Alpha"
    library[selectedBase]={bp=current,label="Alpha"}
    tap()
    assert(#received==7 and Http:JSONDecode(received[7].Body).name=="Alpha")
    assert(not table.concat(logs," "):find(key,1,true))
    print("Plot Studio upload checks passed")
end
