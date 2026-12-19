"""Exercise the real dropdown widget, including opt-in live popup refresh.

python tests/test_live_dropdown.py /path/to/luau [optional decoded source]
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) > 2:
    source = Path(sys.argv[2]).read_text()
else:
    wrapper = (Path(__file__).resolve().parents[1] / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte-key[i % len(key)]-(i+1) % 251) % 256 for i, byte in enumerate(raw)).decode()
start = source.index('local openDropdownClose\n')
end = source.index('local applyAutomationPreset\n', start)

harness = r'''
local function fixture()
 local rowSpecs={}
 local Enum=setmetatable({}, {__index=function(_,group)
  return setmetatable({}, {__index=function(_,name) return group..'.'..name end})
 end})
 local UDim={new=function(scale,offset) return {Scale=scale or 0,Offset=offset or 0} end}
 local UDim2={}
 function UDim2.new(sx,ox,sy,oy) return {X=UDim.new(sx,ox),Y=UDim.new(sy,oy)} end
 function UDim2.fromOffset(x,y) return UDim2.new(0,x,0,y) end
 function UDim2.fromScale(x,y) return UDim2.new(x,0,y,0) end
 local Vector2={new=function(x,y) return {X=x,Y=y} end}
 local Color3={fromRGB=function(r,g,b)
  return {R=r,G=g,B=b,Lerp=function(self) return self end}
 end}
 local accent=Color3.fromRGB(100,50,150)
 local muted=Color3.fromRGB(100,100,100)
 local Input={GamepadEnabled=false}
 local GuiService={}
 local TweenInfo={new=function() return {} end}
 local TweenService={Create=function(_,target,_,properties)
  return {Play=function() for key,value in pairs(properties) do target[key]=value end end}
 end}
 local function signal(owner)
  local result={connections={}}
  function result:Fire(...)
   if owner.destroyed then return end
   local active=table.clone(self.connections)
   for _,connection in ipairs(active) do if connection.Connected then connection.callback(...) end end
  end
  function result:Connect(callback)
   local connection={Connected=true,callback=callback}
   function connection:Disconnect() self.Connected=false end
   self.connections[#self.connections+1]=connection
   return connection
  end
  return result
 end
 local created={}
 local function make(class,properties,parent)
  local object={ClassName=class,Parent=parent,children={},CanvasPosition=Vector2.new(0,0),
   AbsolutePosition=Vector2.new(200,100),AbsoluteSize=Vector2.new(172,34)}
  for key,value in pairs(properties or {}) do object[key]=value end
  object.Activated=signal(object);object.MouseEnter=signal(object);object.MouseLeave=signal(object)
  function object:IsA(name) return self.ClassName==name or name=='GuiObject' and self.ClassName~='UICorner' and self.ClassName~='UIStroke' and self.ClassName~='UIListLayout' and self.ClassName~='UIPadding' end
  function object:GetChildren() return table.clone(self.children) end
  function object:GetDescendants()
   local result={}
   for _,child in ipairs(self.children) do
    result[#result+1]=child
    for _,descendant in ipairs(child:GetDescendants()) do result[#result+1]=descendant end
   end
   return result
  end
  function object:Destroy()
   if self.destroyed then return end
   self.destroyed=true
   for _,child in ipairs(table.clone(self.children)) do child:Destroy() end
   if self.Parent then
    local index=table.find(self.Parent.children,self)
    if index then table.remove(self.Parent.children,index) end
   end
   self.Parent=nil
   for _,event in ipairs({self.Activated,self.MouseEnter,self.MouseLeave}) do
    for _,connection in ipairs(event.connections) do connection:Disconnect() end
   end
  end
  if parent then parent.children[#parent.children+1]=object end
  created[#created+1]=object
  return object
 end
 local function button(parent,text,properties)
  local object=make('TextButton',properties,parent);object.Text=text;return object
 end
 local function frame(parent,properties) return make('Frame',properties,parent) end
 local function label(parent,text,properties)
  local object=make('TextLabel',properties,parent);object.Text=text;return object
 end
 local function tint(object) return object end
 local function connect(event,fn) return event:Connect(fn) end
 local function row(parent,name)
  local object=frame(parent,{});object.rowName=name;rowSpecs[object]={};return object
 end
 local gui=make('ScreenGui',{})
 local page=frame(gui,{})
 local workspace={CurrentCamera={ViewportSize=Vector2.new(1000,800)}}
'''+source[start:end]+r'''
 local function currentList()
  for _,object in ipairs(created) do
   if object.ClassName=='ScrollingFrame' and not object.destroyed then return object end
  end
 end
 local function options()
  local list=currentList();local result={}
  if list then
   for _,child in ipairs(list:GetChildren()) do
    if child:IsA('TextButton') then result[#result+1]=child end
   end
  end
  table.sort(result,function(a,b) return a.LayoutOrder<b.LayoutOrder end)
  return result
 end
 local changes={}
 return {
  new=function(items,initial,multi,noun)
   local object=dropdown(page,'Capsule item','Description',items,function(value) changes[#changes+1]=value end,initial,multi,noun)
   local row=page.children[#page.children]
   return object,rowSpecs[row].control
  end,
  list=currentList,options=options,changes=changes,close=closeDropdown,
  point=Vector2.new,
  text=function()
   local result={}
   for _,object in ipairs(created) do
    if not object.destroyed and type(object.Text)=='string' then result[#result+1]=object.Text end
   end
   return table.concat(result,'\n')
  end,
 }
end
local count=0
local function test(name,fn) fn();count+=1;print('PASS '..name) end

test('single choice uses the displayed options and one callback',function()
 local f=fixture();local picker,button=f.new({'Ruby','Emerald'},'Ruby')
 assert(picker:Get()=='Ruby' and #f.changes==0 and not picker:IsOpen())
 button.Activated:Fire()
 local options=f.options();assert(picker:IsOpen() and #options==2)
 assert(options[2].Text:find('Emerald',1,true))
 options[2].Activated:Fire()
 assert(picker:Get()=='Emerald' and #f.changes==1 and f.changes[1]=='Emerald')
 assert(not picker:IsOpen() and f.list()==nil)
 assert(not picker:Set('Missing',true) and #f.changes==1)
end)
test('default SetOptions keeps compatibility without rebuilding an open popup',function()
 local f=fixture();local picker,button=f.new({'Ruby','Emerald'},'Ruby')
 button.Activated:Fire();local list=f.list();local old=f.options()[1]
 picker:SetOptions({'Sapphire','Ruby'},'Ruby')
 assert(f.list()==list and f.options()[1]==old and #f.changes==0)
 f.close();button.Activated:Fire()
 assert(f.options()[1].Text:find('Sapphire',1,true) and picker:Get()=='Ruby')
end)
test('live refresh preserves the popup, list and scroll while replacing options',function()
 local f=fixture();local picker,button=f.new({'Ruby $100','Emerald $200'},'Emerald $200')
 button.Activated:Fire()
 local list=f.list();local popup=list.Parent;local position=f.point(0,87)
 list.CanvasPosition=position
 local old=f.options()[2]
 picker:SetOptions({'Emerald $250','Sapphire $300'},'Emerald $250',true)
 assert(picker:IsOpen() and f.list()==list and list.Parent==popup and list.CanvasPosition==position)
 assert(picker:Get()=='Emerald $250' and #f.changes==0)
 local options=f.options();assert(#options==2 and options[1].Text:find('Emerald $250',1,true))
 old.Activated:Fire();assert(#f.changes==0,'a destroyed option fired a stale selection')
 options[2].Activated:Fire()
 assert(picker:Get()=='Sapphire $300' and #f.changes==1 and f.changes[1]=='Sapphire $300')
end)
test('repeated live refresh leaves one active row per option',function()
 local f=fixture();local picker,button=f.new({'First','Second'},'First')
 button.Activated:Fire();local list=f.list()
 for index=1,20 do
  picker:SetOptions({'First','Updated '..index},'First',true)
  assert(f.list()==list and #f.options()==2 and #f.changes==0)
 end
 f.options()[2].Activated:Fire()
 assert(#f.changes==1 and f.changes[1]=='Updated 20')
end)
test('unchanged loading state keeps active option buttons stable',function()
 local f=fixture();local picker,button=f.new({'Ruby','Emerald'},'Ruby')
 button.Activated:Fire();local option=f.options()[2]
 for _=1,8 do picker:SetLoading(false) end
 assert(f.options()[2]==option and not option.destroyed,'unchanged loading state rebuilt active options')
 option.Activated:Fire()
 assert(#f.changes==1 and f.changes[1]=='Emerald')
end)
test('multi choice stays open and retains eligible selections on live refresh',function()
 local f=fixture();local picker,button=f.new({'Worm','Minnow','Shrimp'},{'Worm'},true,'bait')
 button.Activated:Fire();f.options()[2].Activated:Fire()
 assert(picker:IsOpen() and #picker:Get()==2 and #f.changes==1)
 picker:SetOptions({'Minnow','Shrimp','Squid'},nil,true)
 assert(#picker:Get()==1 and picker:Get()[1]=='Minnow' and #f.options()==3)
 f.options()[3].Activated:Fire()
 assert(picker:IsOpen() and #picker:Get()==2 and #f.changes==2)
 assert(f.changes[2][1]=='Minnow' and f.changes[2][2]=='Squid')
end)
test('an initially empty loading picker receives selectable items without reopening',function()
 local f=fixture();local picker,button=f.new({})
 button.Activated:Fire();assert(not picker:IsOpen(),'ordinary empty picker changed behavior')
 picker:SetLoading(true)
 assert(button.Text:find('Loading',1,true))
 button.Activated:Fire()
 local list=f.list();assert(picker:IsOpen() and list and #f.options()==0)
 assert(f.text():find('Loading items',1,true))
 picker:SetOptions({'Ruby','Emerald'},'Emerald',true)
 picker:SetLoading(false)
 assert(picker:IsOpen() and f.list()==list and #f.options()==2)
 assert(not f.text():find('Loading items',1,true),'loading row survived the response')
 f.options()[1].Activated:Fire()
 assert(picker:Get()=='Ruby' and #f.changes==1 and f.changes[1]=='Ruby')
end)
test('finishing an empty response removes loading state without selecting an item',function()
 local f=fixture();local picker,button=f.new({})
 picker:SetLoading(true);button.Activated:Fire()
 picker:SetOptions({},nil,true);picker:SetLoading(false)
 assert(picker:Get()==nil and #f.changes==0 and #f.options()==0)
 assert(not f.text():find('Loading items',1,true))
 f.close();button.Activated:Fire();assert(not picker:IsOpen())
end)
test('NPC options refresh without selecting a different NPC or accepting stale clicks',function()
 local f=fixture();local picker,button=f.new({'Choose NPC','Miner','Sam'},'Choose NPC')
 assert(picker:Get()=='Choose NPC' and #f.changes==0)
 button.Activated:Fire();f.options()[3].Activated:Fire()
 assert(picker:Get()=='Sam' and #f.changes==1 and f.changes[1]=='Sam')
 button.Activated:Fire();local stale=f.options()[3];local list=f.list()
 picker:SetOptions({'Choose NPC','Miner'},'Choose NPC',true)
 assert(picker:Get()=='Choose NPC' and f.list()==list and #f.options()==2)
 assert(not f.text():find('Sam',1,true) and #f.changes==1)
 stale.Activated:Fire();assert(#f.changes==1,'removed NPC option dispatched a stale visit')
 picker:SetOptions({'Choose NPC','Event Giver','Miner'},'Choose NPC',true)
 assert(picker:Get()=='Choose NPC' and #f.changes==1,'new event NPC was selected automatically')
 f.options()[2].Activated:Fire()
 assert(picker:Get()=='Event Giver' and #f.changes==2)
end)
print('PASS '..count..' actual dropdown UI scenarios')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'live-dropdown.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)

