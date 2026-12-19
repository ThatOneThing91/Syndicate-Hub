"""Exercise live selectable NPC discovery using the production directory.

Run with luau and luau-compile; append --decoded candidate.lua for a preview.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if len(sys.argv) == 5:
    assert sys.argv[3] == '--decoded'
    source = Path(sys.argv[4]).read_text()
else:
    assert len(sys.argv) == 3
    wrapper = (ROOT / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i,b in enumerate(raw)).decode()
a = source.index('local function createNpcQuestDirectory(')
b = source.index('\nend\n\n-- Run the game', a) + len('\nend')
directory = source[a:b]
harness = r'''
local cases=0
local function check(name,fn)
 fn();cases+=1;print('PASS '..name)
end
local function signal()
 local listeners={}
 local self={}
 function self:Connect(fn)
  local connection={Connected=true,fn=fn}
  function connection:Disconnect() self.Connected=false end
  table.insert(listeners,connection)
  return connection
 end
 function self:Fire(...)
  local snapshot=table.clone(listeners)
  for _,connection in ipairs(snapshot) do if connection.Connected then connection.fn(...) end end
 end
 function self:Count()
  local count=0
  for _,connection in ipairs(listeners) do if connection.Connected then count+=1 end end
  return count
 end
 return self
end
local function node(class,name,parent,props)
 local self={children={},signals={},class=class}
 local state=props or {}
 state.Name=name;state.Parent=parent
 if state.Visible==nil then state.Visible=true end
 if state.Enabled==nil then state.Enabled=true end
 if state.Text==nil then state.Text='' end
 self.DescendantAdded=signal();self.DescendantRemoving=signal();self.AncestryChanged=signal()
 setmetatable(self,{
  __index=function(_,key) return state[key] end,
  __newindex=function(_,key,value)
   state[key]=value
   if self.signals[key] then self.signals[key]:Fire() end
  end,
 })
 function self:IsA(kind)
  return kind==class or kind=='GuiObject' and (class=='Frame' or class=='TextLabel' or class=='ImageLabel')
   or kind=='BasePart' and class=='Part'
 end
 function self:IsDescendantOf(ancestor)
  local current=self.Parent
  while current do if current==ancestor then return true end;current=current.Parent end
  return false
 end
 function self:GetDescendants()
  local result={}
  local function walk(root)
   for _,child in ipairs(root.children) do table.insert(result,child);walk(child) end
  end
  walk(self);return result
 end
 function self:FindFirstChildOfClass(kind)
  for _,child in ipairs(self.children) do if child:IsA(kind) then return child end end
 end
 function self:GetPropertyChangedSignal(property)
  if not self.signals[property] then self.signals[property]=signal() end
  return self.signals[property]
 end
 function self:Remove()
  local removed={self}
  for _,child in ipairs(self:GetDescendants()) do table.insert(removed,child) end
  local ancestor=self.Parent
  while ancestor do
   for _,child in ipairs(removed) do ancestor.DescendantRemoving:Fire(child) end
   ancestor=ancestor.Parent
  end
  if self.Parent then table.remove(self.Parent.children,table.find(self.Parent.children,self)) end
  self.Parent=nil;self.AncestryChanged:Fire(self,nil)
 end
 if parent then
  table.insert(parent.children,self)
  local ancestor=parent
  while ancestor do ancestor.DescendantAdded:Fire(self);ancestor=ancestor.Parent end
 end
 return self
end
''' + directory + r'''
local function fixture(build)
 local world=node('Workspace','Workspace')
 local f={world=world,changes={},available={},marks={},queue={}}
 function f.defer(fn) f.queue[#f.queue+1]=fn end
 function f.flush()
  local work=f.queue;f.queue={}
  for _,fn in ipairs(work) do fn() end
 end
 function f.npc(name,parent,settings)
  settings=settings or {}
  local model=node('Model',name,parent or world)
  if not settings.noHumanoid then node('Humanoid','Humanoid',model) end
  local part
  if not settings.noTarget then part=node('Part','HumanoidRootPart',model) end
  local prompt=node('ProximityPrompt',settings.promptName or 'Talk',part or model,
   {ActionText=settings.actionText or 'Talk',Enabled=settings.enabled~=false})
  local mark
  if settings.marker~=false then mark=node('BillboardGui','QuestMarker',model,{Enabled=settings.shown==true}) end
  return model,prompt,mark
 end
 if build then build(f) end
 local scans=0;local original=world.GetDescendants
 function world:GetDescendants() scans+=1;return original(self) end
 f.scans=function() return scans end
 f.dir=createNpcQuestDirectory(world,function(name,shown) f.marks[#f.marks+1]={name,shown} end,
  function(name,qualified) f.available[#f.available+1]={name,qualified} end,
  {defer=f.defer,onChanged=function(names) f.changes[#f.changes+1]=names end,
   isPlayerCharacter=function(model) return model.isPlayer==true end})
 f.flush()
 return f
end
local function names(f,expected)
 local actual=f.dir.List()
 assert(#actual==#expected,'wrong name count: '..table.concat(actual,','))
 for index,name in ipairs(expected) do assert(actual[index]==name,'wrong sorted NPC name') end
end
check('loaded direct Lucky Beach Sam is selectable with a hidden quest marker',function()
 local f=fixture(function(f)
  local areas=node('Folder','Areas',f.world);local beach=node('Folder','Lucky Beach',areas)
  f.sam=f.npc('Sam',beach)
  f.npc('Mime',node('Folder','Carnival',f.world),{marker=false,promptName='NPCQuestPrompt'})
  f.npc('Shopkeeper',nil,{marker=false})
 end)
 names(f,{'Mime','Sam'});assert(f.dir.Find('sam')==f.sam)
 assert(#f.marks==0 and #f.changes==1 and f.scans()==1)
end)
check('server-known quest giver is listed without advertising generic Talk shops',function()
 local f=fixture(function(f)
  f.npc('Sam',nil,{marker=false});f.npc('Shopkeeper',nil,{marker=false})
 end)
 names(f,{})
 assert(f.dir.Remember('Sam')==true and f.dir.Remember('sam')==false)
 f.flush();names(f,{'Sam'});assert(#f.changes==2 and f.scans()==1)
 f.dir.Seed();f.flush();assert(#f.changes==2,'unchanged list should not repaint')
end)
check('target replication controls listing without excluding the NPC lookup',function()
 local f=fixture(function(f) f.model=f.npc('Sam',nil,{noTarget=true}) end)
 names(f,{});assert(f.dir.Find('Sam')==f.model)
 local root=node('Part','HumanoidRootPart',f.model)
 f.flush();names(f,{'Sam'})
 root:Remove();f.flush();names(f,{})
 assert(f.dir.Find('Sam')==f.model and f.scans()==1)
end)
check('disabled Talk hides the option while retaining identity for an in-flight visit',function()
 local f=fixture(function(f) f.model,f.prompt=f.npc('Sam') end)
 names(f,{'Sam'})
 f.prompt.Enabled=false;f.flush();names(f,{})
 assert(f.dir.Find('Sam')==f.model,'dialogue disabling Talk must not erase current NPC identity')
 f.prompt.Enabled=true;f.flush();names(f,{'Sam'})
 assert(#f.changes==3)
end)
check('limited NPC streaming out disappears and a current replacement appears once',function()
 local f=fixture(function(f) f.model=f.npc('Winter Guide') end)
 names(f,{'Winter Guide'})
 f.model:Remove();f.flush();names(f,{})
 assert(not f.dir.Find('Winter Guide'))
 local replacement=f.npc('Winter Guide');f.flush();names(f,{'Winter Guide'})
 assert(f.dir.Find('Winter Guide')==replacement and #f.changes==3 and f.scans()==1)
end)
check('case-insensitive duplicate identities are excluded until unambiguous',function()
 local f=fixture(function(f) f.model=f.npc('Sam') end)
 local duplicate=f.npc('SAM');f.flush();names(f,{})
 assert(f.dir.Find('Sam')==nil)
 duplicate:Remove();f.flush();names(f,{'Sam'});assert(f.dir.Find('Sam')==f.model)
end)
check('prompt action and name changes refresh selectable NPCs',function()
 local f=fixture(function(f) f.model,f.prompt=f.npc('Sam',nil,{actionText='Inspect'}) end)
 names(f,{})
 f.prompt.ActionText='Talk';f.flush();names(f,{'Sam'})
 f.prompt.ActionText='Inspect';f.flush();names(f,{})
 f.prompt.Name='QuestPrompt';f.flush();names(f,{'Sam'})
 f.prompt.Name='Inspect';f.flush();names(f,{})
end)
check('nonhumanoid quest prompt qualification and requalification remain live',function()
 local f=fixture(function(f)
  f.model,f.prompt=f.npc('Quest Totem',nil,{noHumanoid=true,marker=false,promptName='QuestPrompt',actionText='Inspect'})
 end)
 names(f,{'Quest Totem'})
 f.prompt.Name='Inspect';f.flush();names(f,{})
 f.prompt.Name='QuestPrompt';f.flush();names(f,{'Quest Totem'})
 assert(f.scans()==1)
end)
check('renamed quest NPC updates marker identity and sorted option name',function()
 local f=fixture(function(f) f.model=f.npc('Sam',nil,{shown=true});f.npc('Mime') end)
 names(f,{'Mime','Sam'})
 f.model.Name='Aaron';f.flush();names(f,{'Aaron','Mime'})
 assert(f.dir.Find('Sam')==nil and f.dir.Find('aaron')==f.model)
 assert(f.marks[#f.marks][1]=='Aaron')
end)
check('reparenting into a tool excludes an NPC without requiring another world scan',function()
 local f=fixture(function(f) f.model=f.npc('Sam') end)
 local tool=node('Tool','Held prop',f.world)
 table.remove(f.world.children,table.find(f.world.children,f.model))
 f.model.Parent=tool;tool.children[#tool.children+1]=f.model
 f.model.AncestryChanged:Fire(f.model,tool);f.flush();names(f,{})
 assert(not f.dir.Find('Sam'))
 table.remove(tool.children,table.find(tool.children,f.model))
 f.model.Parent=f.world;f.world.children[#f.world.children+1]=f.model
 f.model.AncestryChanged:Fire(f.model,f.world);f.flush();names(f,{'Sam'})
 assert(f.scans()==1)
end)
check('replication bursts are coalesced and caller mutations do not corrupt directory state',function()
 local f=fixture()
 f.npc('Sam');f.npc('Mime');f.npc('Winter Guide')
 assert(#f.queue==1);f.flush();names(f,{'Mime','Sam','Winter Guide'})
 assert(#f.changes==2)
 local visible=f.dir.List();visible[1]='Poisoned';f.changes[2][1]='Tampered'
 names(f,{'Mime','Sam','Winter Guide'})
 f.dir.Seed();f.flush();assert(#f.changes==2)
end)
check('remembering a name before its NPC streams in does not list unavailable names',function()
 local f=fixture();f.dir.Remember('Sam');f.flush();names(f,{})
 f.npc('Sam',nil,{marker=false});f.flush();names(f,{'Sam'})
end)
check('cosmetic changes do not rescan the world or republish the options',function()
 local f=fixture(function(f) f.model=f.npc('Sam') end)
 for i=1,60 do local particle=node('ParticleEmitter','Glow',f.model);particle:Remove() end
 f.flush();assert(f.scans()==1 and #f.changes==1)
end)
check('destroy cancels queued list updates and all NPC name and ancestry hooks',function()
 local f=fixture(function(f) f.model,f.prompt=f.npc('Sam') end)
 f.prompt.Enabled=false;assert(#f.queue==1)
 f.dir.Destroy();f.flush();names(f,{})
 assert(f.dir.Remember('Sam')==false and #f.changes==1)
 assert(f.model:GetPropertyChangedSignal('Name'):Count()==0 and f.model.AncestryChanged:Count()==0)
 assert(f.prompt.AncestryChanged:Count()==0 and f.world.DescendantAdded:Count()==0)
end)
check('an absent world remains an empty inert directory',function()
 local values={}
 local dir=createNpcQuestDirectory(nil,function() end,nil,{onChanged=function(names) values[#values+1]=names end})
 assert(#dir.List()==0 and dir.Find('Sam')==nil and #values==1)
 dir.Remember('Sam');assert(#values==1)
 dir.Destroy()
end)
print('PASS live NPC directory cases: '..cases)
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'npc-directory-live.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)
