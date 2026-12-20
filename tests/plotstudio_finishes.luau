-- An unsupported wall must not disable floor finishes. Count observed changes only.
do
    mock.clear()
    local objs={}
    local function sample(id,category,key,x)
        local cf=CFrame.new(x,1,0)
        local m=mock.item(id,cf,key,category,Vector3.new(6,.5,6),"Structures")
        if category=="Walls" then
            m:SetAttribute("WallCFrame",cf)
            m:SetAttribute("WallLength",6)
        end
        m:SetAttribute("Color",Color3.new(.1,.16,.2))
        m:SetAttribute("Material","Brick")
        objs[key]=m
    end
    sample("5","Walls","w",0)
    sample("32","Floors","a",10)
    sample("32","Floors","b",20)
    sample("32","Floors","c",30)
    current=assert(capture(mock.plot))
    for key,m in pairs(objs) do
        m:SetAttribute("Color",Color3.new(.9,.9,.9))
        m:SetAttribute("Material","Plastic")
        m:SetAttribute("GUID","dest-"..key)
    end
    local function respond(guid,attr,value)
        local k=assert(guid:match("^dest%-(.)$"))
        if k=="a" or k=="b" then objs[k]:SetAttribute(attr,value) end
    end
    local paint=mock.remote("ColorItem",function(guid,c) respond(guid,"Color",c) end)
    local material=mock.remote("MaterialItem",function(guid,m) respond(guid,"Material",m) end)
    selectedBase=nil
    syncFinishes()
    assert(#paint.calls==4 and #material.calls==4)
    assert(status.Text:find("4/8 changes verified"),status.Text)
    assert(objs.a:GetAttribute("Material")=="Brick" and objs.b:GetAttribute("Color").G==.16)
    assert(objs.w:GetAttribute("Material")=="Plastic" and objs.c:GetAttribute("Color").G==.9)
    paint:Destroy()
    syncFinishes()
    for _,call in ipairs(material.calls) do assert(call[2]=="Brick","no color sent to MaterialItem") end
    print("Plot Studio finish checks passed")
end
