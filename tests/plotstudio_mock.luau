-- Prepend to the unmodified PlotStudio script and append the test cases.
-- The mock runs synchronously. Only the permanent GUI refresh task is skipped.
local mock = {files={}, time=0}
local getgenv = function() return mock end
local builtinType = typeof
local function typeof(v)
    return type(v)=="table" and v._type or builtinType(v)
end

local Vector3 = {_type="Vector3"}
function Vector3.new(x,y,z)
    return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},Vector3)
end
function Vector3:Dot(v) return self.X*v.X+self.Y*v.Y+self.Z*v.Z end
function Vector3:Cross(v)
    return Vector3.new(self.Y*v.Z-self.Z*v.Y,self.Z*v.X-self.X*v.Z,self.X*v.Y-self.Y*v.X)
end
function Vector3:Abs() return Vector3.new(math.abs(self.X),math.abs(self.Y),math.abs(self.Z)) end
function Vector3:__index(k)
    if k=="Magnitude" then return math.sqrt(self:Dot(self)) end
    if k=="Unit" then return self/self.Magnitude end
    return Vector3[k]
end
function Vector3.__add(a,b) return Vector3.new(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function Vector3.__sub(a,b) return Vector3.new(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function Vector3.__unm(a) return Vector3.new(-a.X,-a.Y,-a.Z) end
function Vector3.__mul(a,b)
    if type(a)=="number" then return b*a end
    if type(b)=="number" then return Vector3.new(a.X*b,a.Y*b,a.Z*b) end
    return Vector3.new(a.X*b.X,a.Y*b.Y,a.Z*b.Z)
end
function Vector3.__div(a,b) return a*(1/b) end
function Vector3.__eq(a,b) return a.X==b.X and a.Y==b.Y and a.Z==b.Z end
function Vector3:__tostring() return string.format("%g, %g, %g",self.X,self.Y,self.Z) end
Vector3.zero = Vector3.new()
Vector3.xAxis,Vector3.yAxis,Vector3.zAxis = Vector3.new(1,0,0),Vector3.new(0,1,0),Vector3.new(0,0,1)

local CFrame = {_type="CFrame"}
-- Rotation columns are Right, Up and negative Look in Roblox.
function CFrame.fromMatrix(p,r,u,b)
    b=b or r:Cross(u)
    return setmetatable({Position=p,RightVector=r,UpVector=u,LookVector=-b,
        XVector=r,YVector=u,ZVector=b,X=p.X,Y=p.Y,Z=p.Z},CFrame)
end
function CFrame.new(x,y,z,a,b,c,d,e,f,g,h,i)
    local p=typeof(x)=="Vector3" and x or Vector3.new(x,y,z)
    if a then
        return CFrame.fromMatrix(p,Vector3.new(a,d,g),Vector3.new(b,e,h),Vector3.new(c,f,i))
    end
    return CFrame.fromMatrix(p,Vector3.xAxis,Vector3.yAxis,Vector3.zAxis)
end
CFrame.identity=CFrame.new()
function CFrame.Angles(x,y,z)
    local cx,sx,cy,sy,cz,sz=math.cos(x),math.sin(x),math.cos(y),math.sin(y),math.cos(z),math.sin(z)
    return CFrame.new(0,0,0,cy*cz,-cy*sz,sy,
        cx*sz+sx*sy*cz,cx*cz-sx*sy*sz,-sx*cy,
        sx*sz-cx*sy*cz,sx*cz+cx*sy*sz,cx*cy)
end
function CFrame:ToOrientation()
    return math.asin(-self.ZVector.Y),math.atan2(self.ZVector.X,self.ZVector.Z),
        math.atan2(self.XVector.Y,self.YVector.Y)
end
function CFrame:GetComponents()
    local a,b,c=self.XVector,self.YVector,self.ZVector
    return self.X,self.Y,self.Z,a.X,b.X,c.X,a.Y,b.Y,c.Y,a.Z,b.Z,c.Z
end
function CFrame:VectorToWorldSpace(v)
    return self.XVector*v.X+self.YVector*v.Y+self.ZVector*v.Z
end
function CFrame:VectorToObjectSpace(v)
    return Vector3.new(v:Dot(self.XVector),v:Dot(self.YVector),v:Dot(self.ZVector))
end
function CFrame:PointToWorldSpace(v) return self.Position+self:VectorToWorldSpace(v) end
function CFrame:PointToObjectSpace(v) return self:VectorToObjectSpace(v-self.Position) end
function CFrame.__add(a,b) return CFrame.fromMatrix(a.Position+b,a.XVector,a.YVector,a.ZVector) end
function CFrame.__sub(a,b) return a+(-b) end
function CFrame.__mul(a,b)
    if typeof(b)=="Vector3" then return a:PointToWorldSpace(b) end
    return CFrame.fromMatrix(a*b.Position,a:VectorToWorldSpace(b.XVector),
        a:VectorToWorldSpace(b.YVector),a:VectorToWorldSpace(b.ZVector))
end
function CFrame.__eq(a,b)
    return a.Position==b.Position and a.XVector==b.XVector and a.YVector==b.YVector and a.ZVector==b.ZVector
end
function CFrame:Inverse()
    local a,b,c=self.XVector,self.YVector,self.ZVector
    return CFrame.new(0,0,0,a.X,a.Y,a.Z,b.X,b.Y,b.Z,c.X,c.Y,c.Z)-self:VectorToObjectSpace(self.Position)
end
function CFrame:ToObjectSpace(cf) return self:Inverse()*cf end
function CFrame:ToWorldSpace(cf) return self*cf end
function CFrame:__index(k)
    if k=="Rotation" then return self-self.Position end
    return CFrame[k]
end

local function signal()
    local s={}
    function s:Connect(fn) self.Fire=fn; return {Disconnect=function() self.Fire=nil end} end
    return s
end
local Instance={_type="Instance"}
function Instance:__index(k)
    if k=="Parent" then return self._parent end
    if k=="Position" then return self.CFrame.Position end
    return Instance[k] or self:FindFirstChild(k)
end
function Instance:__newindex(k,v)
    if k~="Parent" then rawset(self,k,v);return end
    local old=rawget(self,"_parent")
    if old then table.remove(old.children,table.find(old.children,self)) end
    rawset(self,"_parent",v)
    if v then table.insert(v.children,self) end
end
function mock.new(class,name,parent,attrs)
    local obj=setmetatable({ClassName=class,Name=name or class,attrs=attrs or {},children={},
        Activated=signal(),InputBegan=signal(),InputEnded=signal(),InputChanged=signal(),
        CFrame=CFrame.identity,Size=Vector3.new(2,2,2),Transparency=0,
        Color={R=.5,G=.5,B=.5},Material={Name="Plastic"}},Instance)
    obj.Parent=parent
    return obj
end
function Instance.new(class) return mock.new(class) end
function Instance:GetPropertyChangedSignal(key)
    local signals=rawget(self,"propertySignals") or {}
    rawset(self,"propertySignals",signals)
    signals[key]=signals[key] or signal()
    return signals[key]
end
function Instance:IsA(class)
    return self.ClassName==class or (class=="BasePart" and self.ClassName=="Part")
end
function Instance:Destroy() self.Parent=nil end
function Instance:GetAttribute(k) return self.attrs[k] end
function Instance:SetAttribute(k,v) self.attrs[k]=v end
function Instance:GetChildren() return table.clone(self.children) end
function Instance:GetDescendants()
    local result=self:GetChildren()
    local i=1
    while i<=#result do
        for _,child in ipairs(result[i].children) do table.insert(result,child) end
        i+=1
    end
    return result
end
function Instance:FindFirstChild(name,deep)
    for _,child in ipairs(deep and self:GetDescendants() or self.children) do
        if child.Name==name then return child end
    end
end
Instance.WaitForChild=Instance.FindFirstChild
function Instance:IsDescendantOf(parent)
    return self.Parent~=nil and (self.Parent==parent or self.Parent:IsDescendantOf(parent))
end
function Instance:FindFirstAncestorOfClass(class)
    local p=self.Parent
    while p and not p:IsA(class) do p=p.Parent end
    return p
end
function Instance:GetBoundingBox() return self.boundsCf or self.CFrame,self.Size end
function Instance:GetPivot() return self.CFrame end
function Instance:PivotTo(cf)
    if self.boundsCf then self.boundsCf=cf*self.CFrame:ToObjectSpace(self.boundsCf) end
    self.CFrame=cf
end

local game=mock.new("DataModel")
game.GetService=Instance.FindFirstChild
local workspace=mock.new("Workspace","Workspace",game)
function workspace:GetPartBoundsInBox(cf,size)
    if mock.query then return mock.query(cf,size) end
    return {}
end
local players=mock.new("Players","Players",game)
mock.player=mock.new("Player","Tester",players)
mock.player.UserId=42
mock.player.DisplayName="Tester"
players.LocalPlayer=mock.player
players.GetPlayers=Instance.GetChildren
function players:GetPlayerByUserId(id) if id==42 then return mock.player end end
mock.new("PlayerGui","PlayerGui",mock.player)
mock.new("CoreGui","CoreGui",game)
mock.new("UserInputService","UserInputService",game)
mock.rs=mock.new("ReplicatedStorage","ReplicatedStorage",game)
local config=mock.new("ModuleScript","PlotConfig",mock.new("Folder","Modules",mock.rs))
local function require(module)
    assert(module==config)
    return {StoreyHeight=15,GridSteps=mock.gridSteps,CategoryToFolder={Floors=mock.floorFolder,Shelves=mock.shelfFolder},IsStoreyUnlocked=function(player,level)
        assert(player==mock.player)
        return level~=mock.lockedLevel
    end}
end
mock.events=mock.new("Folder","Plot",mock.new("Folder","Events",mock.rs))
mock.plot=mock.new("Model","Plot1",mock.new("Folder","_Plots",workspace),{OwnerUserId=42,
    OriginX=0,OriginY=-.5,OriginZ=0,SizeX=100,SizeY=1,SizeZ=100,RotationY=0})
mock.floor=mock.new("Part","Floor",mock.new("Folder","Base",mock.plot))
mock.floor.CFrame=CFrame.new(0,-.5,0)
mock.floor.Size=Vector3.new(100,1,100)
local plotDefaults=table.clone(mock.plot.attrs)
local floorCf,floorSize=mock.floor.CFrame,mock.floor.Size
function mock.item(id,cf,guid,category,size,rootName)
    local name=rootName or "Furniture"
    local root=mock.plot:FindFirstChild(name) or mock.new("Folder",name,mock.plot)
    local m=mock.new("Model","Item",root,{ItemId=id,Category=category or "Furniture",GUID=guid})
    m.CFrame=cf
    if size then m.Size=size end
    return m
end
function mock.remote(name,callback)
    local event=mock.new("RemoteEvent",name,mock.events)
    event.calls={}
    function event:FireServer(...)
        table.insert(self.calls,table.pack(...))
        if callback then callback(...) end
    end
    return event
end
function mock.clear()
    for _,obj in ipairs(mock.plot:GetChildren()) do if obj.Name~="Base" then obj:Destroy() end end
    for _,obj in ipairs(mock.events:GetChildren()) do obj:Destroy() end
    mock.plot.attrs=table.clone(plotDefaults)
    mock.floor.CFrame,mock.floor.Size=floorCf,floorSize
    mock.time,mock.onWait,mock.files=0,nil,{}
    mock.query=nil
    mock.lockedLevel=nil
    mock.gridSteps=nil
    mock.floorFolder=nil
    mock.shelfFolder=nil
end

-- Simulate serialization with independent copies on write and read.
local http=mock.new("HttpService","HttpService",game)
local function copy(value)
    if type(value)~="table" then return value end
    local result={}
    for k,v in pairs(value) do result[k]=copy(v) end
    return result
end
local encoded={}
function http:JSONEncode(data)
    table.insert(encoded,copy(data))
    return tostring(#encoded)
end
function http:JSONDecode(key) return copy(assert(encoded[tonumber(key)])) end
local function readfile(path) return assert(mock.files[path],"missing file") end
local function writefile(path,data) mock.files[path]=data end
local function listfiles()
    local paths={}
    for path in pairs(mock.files) do table.insert(paths,path) end
    return paths
end
local function isfile(path) return mock.files[path]~=nil end
local function delfile(path) mock.files[path]=nil end
local os=setmetatable({clock=function() return mock.time end},{__index=os})
local task={startup=true}
function task.defer(fn,...) return fn(...) end
function task.spawn(fn,...)
    if task.startup then task.startup=false;return end
    return fn(...)
end
function task.wait(seconds)
    local dt=seconds or .016
    mock.time+=dt
    if mock.onWait then mock.onWait(dt) end
    return dt
end
local Enum=setmetatable({}, {__index=function(_,key)
    return setmetatable({}, {__index=function(_,name) return key.."."..name end})
end})
local UDim={new=function(...) return {...} end}
local UDim2={new=UDim.new,fromOffset=UDim.new}
local Vector2={new=function(x,y) return {X=x,Y=y} end}
local Color3={new=function(r,g,b) return {R=r,G=g,B=b,_type="Color3"} end}
function Color3.fromRGB(r,g,b) return Color3.new(r/255,g/255,b/255) end
