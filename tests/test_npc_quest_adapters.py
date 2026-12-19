"""Exercise real NPC discovery and physical visit adapters with deterministic Roblox mocks.

Run: python tests/test_npc_quest_adapters.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/candidate.lua (or the isolated adapters).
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
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i, b in enumerate(raw)).decode()


def extract(start, ending):
    offset = source.index(start)
    return source[offset:source.index(ending, offset) + len(ending)]


directory_start = source.index('local function createNpcQuestDirectory(')
directory_return = source.index(' return {Find=find', directory_start)
directory = source[directory_start:source.index('\nend', directory_return) + len('\nend')]
adapter = extract('local function createNpcQuestVisitAdapter(deps)',
                  ' return {CanTravel=canTravel,Prompt=prompt,Cancel=cancel,Busy=function() return busy end}\nend')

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
 self.DescendantAdded=signal();self.DescendantRemoving=signal()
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
  self.Parent=nil
 end
 if parent then
  table.insert(parent.children,self)
  local ancestor=parent
  while ancestor do ancestor.DescendantAdded:Fire(self);ancestor=ancestor.Parent end
 end
 return self
end
''' + directory + r'''
local function directoryFixture(build)
 local areas=node('Folder','Areas')
 local beach=node('Folder','Lucky Beach',areas)
 local folder=node('Folder','NPC',beach)
 local npc=node('Model','Beach Captain',folder)
 local bill=node('BillboardGui','Quest',npc)
 local frame=node('Frame','Frame',bill)
 if build then build(npc,bill,frame) end
 local marks={}
 local dir=createNpcQuestDirectory(areas,function(name,value) table.insert(marks,{name,value}) end)
 return {areas=areas,beach=beach,folder=folder,npc=npc,bill=bill,frame=frame,marks=marks,dir=dir}
end
check('recorded direct Lucky Beach Sam path is discovered with its visible quest marker',function()
 local areas=node('Folder','Areas')
 local beach=node('Folder','Lucky Beach',areas)
 local sam=node('Model','Sam',beach)
 node('Humanoid','Humanoid',sam)
 local head=node('Part','Head',sam)
 local bill=node('BillboardGui','Quest',head)
 node('TextLabel','Status',bill,{Text='!'})
 local marks={}
 local dir=createNpcQuestDirectory(areas,function(name,value) table.insert(marks,{name,value}) end)
 assert(dir.Find('Sam')==sam and dir.Find('sam')==sam)
 assert(#marks==1 and marks[1][1]=='Sam' and marks[1][2]==true)
 dir.Seed();assert(#marks==2)
 dir.Destroy()
end)
check('direct area NPC with no visible marker is resolvable for server-known quest updates',function()
 local f=directoryFixture()
 local sam=node('Model','Sam',f.beach)
 node('Humanoid','Humanoid',sam)
 node('ProximityPrompt','Talk',sam,{ActionText='Talk'})
 assert(f.dir.Find('Sam')==sam and #f.marks==0)
end)
check('ordinary direct area models with exclamation decorations are not quest NPCs',function()
 local f=directoryFixture()
 local garage=node('Model','Surf Shack',f.beach)
 node('BillboardGui','ExclamationMark',garage)
 local decoration=node('Part','Quest Statue',f.beach)
 node('TextLabel','Status',decoration,{Text='!'})
 assert(f.dir.Find('Surf Shack')==nil and f.dir.Find('Quest Statue')==nil and #f.marks==0)
end)
check('direct NPC streaming Humanoid after its marker binds earlier descendants once',function()
 local f=directoryFixture()
 local sam=node('Model','Sam',f.beach)
 local head=node('Part','Head',sam)
 local billboard=node('BillboardGui','Quest',head)
 local label=node('TextLabel','Status',billboard,{Text='!'})
 assert(f.dir.Find('Sam')==nil and #f.marks==0)
 node('Humanoid','Humanoid',sam)
 assert(f.dir.Find('Sam')==sam and #f.marks==1 and f.marks[1][1]=='Sam')
 local listeners=label:GetPropertyChangedSignal('Visible'):Count()
 for i=1,20 do node('Part','Extra'..i,sam) end
 assert(#f.marks==1 and label:GetPropertyChangedSignal('Visible'):Count()==listeners)
 billboard.Enabled=false;billboard.Enabled=true
 assert(#f.marks==2)
end)
check('direct and folder NPCs with the same event name remain ambiguous',function()
 local f=directoryFixture()
 local direct=node('Model','Beach Captain',f.beach)
 node('Humanoid','Humanoid',direct)
 assert(f.dir.Find('Beach Captain')==nil)
 direct:Remove()
 assert(f.dir.Find('Beach Captain')==f.npc)
end)
check('direct NPC streaming out removes marker listeners and replacement is discovered',function()
 local f=directoryFixture()
 local sam=node('Model','Sam',f.beach)
 node('Humanoid','Humanoid',sam)
 local label=node('TextLabel','Status',sam,{Text='!'})
 assert(f.dir.Find('Sam')==sam and #f.marks==1)
 sam:Remove()
 assert(f.dir.Find('Sam')==nil and label:GetPropertyChangedSignal('Visible'):Count()==0)
 label.Visible=false;label.Visible=true
 assert(#f.marks==1)
 local replacement=node('Model','Sam',f.beach)
 node('Humanoid','Humanoid',replacement)
 local replacementLabel=node('TextLabel','Status',replacement,{Text='!'})
 assert(f.dir.Find('Sam')==replacement and #f.marks==2)
 f.dir.Destroy()
 assert(replacementLabel:GetPropertyChangedSignal('Visible'):Count()==0)
end)
check('direct models that lose their Humanoid cannot remain quest lookup targets',function()
 local f=directoryFixture()
 local sam=node('Model','Sam',f.beach)
 local humanoid=node('Humanoid','Humanoid',sam)
 local label=node('TextLabel','Status',sam,{Text='!'})
 assert(f.dir.Find('Sam')==sam and #f.marks==1)
 humanoid:Remove()
 assert(f.dir.Find('Sam')==nil)
 label.Visible=false;label.Visible=true
 assert(#f.marks==1)
end)
check('directory seeds loaded visible exclamation and finds NPC case-insensitively',function()
 local f=directoryFixture(function(_,_,frame) node('TextLabel','Status',frame,{Text=' <b>!</b> '}) end)
 assert(#f.marks==1 and f.marks[1][1]=='Beach Captain' and f.marks[1][2]==true)
 assert(f.dir.Find('beach captain')==f.npc)
end)
check('directory excludes ordinary Talk prompts and other visible labels',function()
 local f=directoryFixture(function(npc,_,frame)
  node('ProximityPrompt','NPCQuestPrompt',npc,{ActionText='Talk'})
  node('TextLabel','QuestTitle',frame,{Text='Active quest'})
 end)
 assert(#f.marks==0 and f.dir.Find('Beach Captain')==f.npc)
end)
check('hidden ancestor prevents initial marker and visibility only sends true',function()
 local label
 local f=directoryFixture(function(_,bill,frame)
  bill.Enabled=false;label=node('ImageLabel','ExclamationMark',frame)
 end)
 assert(#f.marks==0)
 f.bill.Enabled=true;assert(#f.marks==1)
 f.bill.Enabled=false;f.frame.Visible=false;label.Visible=false
 assert(#f.marks==1,'world marker hiding must not confirm acceptance')
 f.bill.Enabled=true;f.frame.Visible=true;assert(#f.marks==1)
 label.Visible=true;assert(#f.marks==2)
end)
check('ordinary replicated descendants do not resend an unchanged marker',function()
 local f=directoryFixture(function(_,_,frame) node('ImageLabel','ExclamationMark',frame) end)
 for i=1,20 do node('Part','Unrelated'..i,f.npc) end
 assert(#f.marks==1)
 f.dir.Seed();assert(#f.marks==2)
end)
check('directory discovers future NPCs and late markers',function()
 local f=directoryFixture()
 local npc=node('Model','Old Miner',f.folder)
 local billboard=node('BillboardGui','ExclamationMark',npc,{Enabled=false})
 assert(f.dir.Find('old miner')==npc and #f.marks==0)
 billboard.Enabled=true
 assert(#f.marks==1 and f.marks[1][1]=='Old Miner')
end)
check('initial blank text becomes a marker without recursive or duplicate listeners',function()
 local label
 local f=directoryFixture(function(_,_,frame) label=node('TextLabel','Status',frame) end)
 local textSignal=label:GetPropertyChangedSignal('Text')
 assert(#f.marks==0 and textSignal:Count()==1)
 label.Text='!';assert(#f.marks==1)
 local listenerCount=textSignal:Count()
 for _=1,20 do
  label.Text='';label.Text='!'
 end
 assert(#f.marks==21 and textSignal:Count()==listenerCount,'dynamic recognition leaked or duplicated listeners')
 label:Remove()
 assert(textSignal:Count()==0)
 label.Text='';label.Text='!';assert(#f.marks==21)
 f.dir.Destroy()
end)
check('blank-label discovery watcher is cleaned before marker recognition',function()
 local label
 local f=directoryFixture(function(_,_,frame) label=node('TextLabel','Status',frame) end)
 f.dir.Destroy()
 assert(label:GetPropertyChangedSignal('Text'):Count()==0)
 label.Text='!';assert(#f.marks==0)
end)
check('directory rejects ambiguous same-name NPCs until removed',function()
 local f=directoryFixture()
 local duplicate=node('Model','Beach Captain',f.folder)
 assert(f.dir.Find('Beach Captain')==nil)
 duplicate:Remove()
 assert(f.dir.Find('Beach Captain')==f.npc)
end)
check('marker removal disconnects property watchers and NPC removal invalidates lookup',function()
 local label
 local f=directoryFixture(function(_,_,frame) label=node('ImageLabel','ExclamationMark',frame) end)
 assert(label:GetPropertyChangedSignal('Visible'):Count()==1)
 label:Remove()
 assert(label:GetPropertyChangedSignal('Visible'):Count()==0)
 label.Visible=false;label.Visible=true;assert(#f.marks==1)
 f.npc:Remove();assert(f.dir.Find('Beach Captain')==nil)
 f.dir.Seed();assert(#f.marks==1)
end)
check('directory Destroy disconnects added and property listeners',function()
 local label
 local f=directoryFixture(function(_,_,frame) label=node('ImageLabel','ExclamationMark',frame) end)
 f.dir.Destroy()
 assert(f.areas.DescendantAdded:Count()==0 and f.areas.DescendantRemoving:Count()==0)
 assert(label:GetPropertyChangedSignal('Visible'):Count()==0)
 label.Visible=false;label.Visible=true
 local npc=node('Model','New NPC',f.folder);node('BillboardGui','ExclamationMark',npc)
 assert(#f.marks==1 and f.dir.Find('Beach Captain')==nil)
end)
check('missing Areas yields an inert directory',function()
 local count=0
 local dir=createNpcQuestDirectory(nil,function() count+=1 end)
 assert(dir.Find('Mime')==nil);dir.Seed();dir.Destroy();assert(count==0)
end)

check('candidate availability fires once without treating discovery as a quest marker',function()
 local areas=node('Folder','Areas');local area=node('Folder','Lucky Beach',areas)
 local sam=node('Model','Sam',area);node('Humanoid','Humanoid',sam)
 local available,marks={},{}
 local dir=createNpcQuestDirectory(areas,function(name,value) table.insert(marks,{name,value}) end,
  function(name) table.insert(available,name) end)
 assert(#available==1 and available[1]=='Sam' and #marks==0)
 node('Part','HumanoidRootPart',sam);node('Part','Hand',sam)
 node('TextLabel','Name',sam,{Text='Sam'})
 dir.Seed();dir.Seed()
 assert(#available==1 and #marks==0,'ordinary descendants or seeding renewed availability')
 dir.Destroy()
end)
check('late Humanoid qualification announces availability only after becoming a valid NPC',function()
 local areas=node('Folder','Areas');local area=node('Folder','Lucky Beach',areas)
 local sam=node('Model','Sam',area);local bill=node('BillboardGui','Quest',sam)
 node('TextLabel','Status',bill,{Text='!'})
 local available,marks={},{}
 local dir=createNpcQuestDirectory(areas,function(name,value) table.insert(marks,{name,value}) end,
  function(name) table.insert(available,name) end)
 assert(#available==0 and #marks==0)
 node('Humanoid','Humanoid',sam)
 assert(#available==1 and available[1]=='Sam' and #marks==1 and dir.Find('Sam')==sam)
 node('Part','Arm',sam);dir.Seed()
 assert(#available==1)
 dir.Destroy()
end)
check('streamed replacement announces availability again while marker-only changes do not',function()
 local areas=node('Folder','Areas');local area=node('Folder','Lucky Beach',areas)
 local sam=node('Model','Sam',area);node('Humanoid','Humanoid',sam)
 local available,marks={},{}
 local dir=createNpcQuestDirectory(areas,function(name,value) table.insert(marks,{name,value}) end,
  function(name) table.insert(available,name) end)
 local bill=node('BillboardGui','Quest',sam)
 local label=node('TextLabel','Status',bill,{Text='!'})
 label.Visible=false;label.Visible=true
 assert(#available==1)
 sam:Remove();assert(dir.Find('Sam')==nil and #available==1)
 local replacement=node('Model','Sam',area);node('Humanoid','Humanoid',replacement)
 assert(#available==2 and available[2]=='Sam' and dir.Find('Sam')==replacement)
 assert(#marks==2,'reloading an NPC without a marker must not create new quest availability')
 dir.Destroy()
end)
check('Humanoid reload renews candidate availability once and cleanup ends callbacks',function()
 local areas=node('Folder','Areas');local area=node('Folder','Lucky Beach',areas)
 local sam=node('Model','Sam',area);local humanoid=node('Humanoid','Humanoid',sam)
 local count=0
 local dir=createNpcQuestDirectory(areas,function() end,function(name) assert(name=='Sam');count+=1 end)
 assert(count==1)
 humanoid:Remove();assert(dir.Find('Sam')==nil)
 node('Humanoid','Humanoid',sam);assert(count==2 and dir.Find('Sam')==sam)
 node('Part','Leg',sam);assert(count==2)
 dir.Destroy()
 sam:Remove();local replacement=node('Model','Sam',area);node('Humanoid','Humanoid',replacement)
 assert(count==2)
end)
check('folder NPC availability is optional and independent of children or marker broadcasts',function()
 local areas=node('Folder','Areas');local area=node('Folder','Carnival',areas);local folder=node('Folder','NPC',area)
 local count,marks=0,0
 local dir=createNpcQuestDirectory(areas,function() marks+=1 end,function(name) assert(name=='Mime');count+=1 end)
 local mime=node('Model','Mime',folder)
 node('Part','Head',mime);node('Humanoid','Humanoid',mime)
 assert(count==1 and marks==0)
 node('BillboardGui','ExclamationMark',mime);assert(count==1 and marks==1)
 dir.Seed();assert(count==1 and marks==2)
 dir.Destroy()
 -- Existing two-argument callers remain valid.
 local legacy=createNpcQuestDirectory(areas,function() end)
 assert(legacy.Find('Mime')==mime);legacy.Destroy()
end)

check('workspace directory discovers nested quest NPCs outside Areas and world NPC folders',function()
 local world=node('Workspace','Workspace')
 local events=node('Folder','Events',world);local carnival=node('Model','Carnival',events)
 local platform=node('Folder','Platform',carnival)
 local mime=node('Model','Mime',platform);node('Humanoid','Humanoid',mime)
 node('ProximityPrompt','TalkPrompt',mime,{ActionText='Talk'})
 local bill=node('BillboardGui','Quest',mime);node('TextLabel','Mark',bill,{Text='!'})
 local npcFolder=node('Folder','NPCs',world);local guide=node('Model','Map Guide',npcFolder)
 node('ImageLabel','ExclamationMark',guide)
 local marks,available={},{}
 local dir=createNpcQuestDirectory(world,function(name,value) table.insert(marks,{name,value}) end,
  function(name) table.insert(available,name) end)
 assert(dir.Find('mime')==mime and dir.Find('Map Guide')==guide)
 assert(#marks==2 and #available==2)
 dir.Seed();assert(#marks==4 and #available==3,'enable must seed the qualified Talk NPC')
 dir.Destroy()
end)
check('workspace server-known Talk NPCs resolve without inventing available quests',function()
 local world=node('Workspace','Workspace');local town=node('Folder','Town',world)
 local shop=node('Model','Shopkeeper',town);node('Humanoid','Humanoid',shop)
 node('ProximityPrompt','DialoguePrompt',shop,{ActionText='Talk'})
 local count=0
 local dir=createNpcQuestDirectory(world,function() count+=1 end)
 assert(dir.Find('Shopkeeper')==shop and count==0)
 dir.Seed();assert(count==0,'Talk alone advertised a quest')
 dir.Destroy()
end)
check('workspace ignores decorative models pets nonquest prompts and unrelated text watchers',function()
 local world=node('Workspace','Workspace');local objects=node('Folder','Decorations',world)
 local sign=node('Model','Sale Stand',objects);local text=node('TextLabel','Price',sign,{Text='!'})
 node('ProximityPrompt','Buy',sign,{ActionText='Buy'})
 local pet=node('Model','Pet',world);node('Humanoid','Humanoid',pet)
 node('ProximityPrompt','PetPrompt',pet,{ActionText='Feed'})
 local statue=node('Model','Statue',world);node('Humanoid','Humanoid',statue)
 local count=0
 local dir=createNpcQuestDirectory(world,function() count+=1 end)
 assert(not dir.Find('Sale Stand') and not dir.Find('Pet') and not dir.Find('Statue') and count==0)
 assert(text:GetPropertyChangedSignal('Text'):Count()==0,'watched ordinary world UI')
 dir.Destroy()
end)
check('workspace excludes player characters and tools through their full ancestry',function()
 local world=node('Workspace','Workspace');local players=node('Folder','NPCs',world)
 local player=node('Model','Mime',players);node('Humanoid','Humanoid',player)
 local nested=node('Model','Quest Copy',player)
 node('ProximityPrompt','NPCQuestPrompt',nested,{ActionText='Talk'})
 node('BillboardGui','ExclamationMark',nested)
 local tool=node('Tool','Quest Tool',world);local prop=node('Model','Tool NPC',tool)
 node('ProximityPrompt','QuestPrompt',prop,{ActionText='Talk'});node('BillboardGui','QuestMarker',prop)
 local count=0
 local dir=createNpcQuestDirectory(world,function() count+=1 end,nil,
  {isPlayerCharacter=function(model) return model==player end})
 assert(not dir.Find('Mime') and not dir.Find('Quest Copy') and not dir.Find('Tool NPC') and count==0)
 dir.Destroy()
end)
check('explicit quest prompts support nonhumanoid NPC models and parts outside Areas',function()
 local world=node('Workspace','Workspace');local cavern=node('Folder','Cavern',world)
 local machine=node('Model','Quest Machine',cavern);local body=node('Part','Body',machine)
 node('ProximityPrompt','NPCQuestPrompt',body,{ActionText='Talk'})
 node('TextLabel','Status',body,{Text='!'})
 local statue=node('Part','Ancient Guide',cavern)
 node('ProximityPrompt','QuestPrompt',statue,{ActionText='Talk'})
 local count=0
 local dir=createNpcQuestDirectory(world,function() count+=1 end)
 assert(dir.Find('Quest Machine')==machine and dir.Find('Body')==nil)
 assert(dir.Find('Ancient Guide')==statue and count==1)
 dir.Destroy()
end)
check('world NPCs qualify when a Talk prompt or Humanoid replicates late',function()
 local world=node('Workspace','Workspace');local island=node('Folder','Island',world)
 local giver=node('Model','Island Giver',island);node('Humanoid','Humanoid',giver)
 local count,marks=0,0
 local dir=createNpcQuestDirectory(world,function() marks+=1 end,function() count+=1 end)
 assert(not dir.Find('Island Giver'))
 node('ProximityPrompt','TalkPrompt',giver,{ActionText='Talk'})
 assert(dir.Find('Island Giver')==giver and count==1 and marks==0)
 local late=node('Model','Late Giver',island)
 node('ProximityPrompt','TalkPrompt',late,{ActionText='Talk'})
 local label=node('TextLabel','Status',late,{Text='!'})
 assert(not dir.Find('Late Giver'))
 node('Humanoid','Humanoid',late)
 assert(dir.Find('Late Giver')==late and count==2 and marks==1)
 for i=1,15 do node('Part','Limb'..i,late) end
 assert(count==2 and marks==1)
 dir.Destroy();assert(label:GetPropertyChangedSignal('Visible'):Count()==0)
end)
check('world delayed Talk text and blank exclamation labels qualify without global rescans',function()
 local world=node('Workspace','Workspace');local model=node('Model','Delayed Giver',world)
 node('Humanoid','Humanoid',model)
 local prompt=node('ProximityPrompt','Prompt',model,{ActionText=''})
 local count,marks=0,0
 local dir=createNpcQuestDirectory(world,function() marks+=1 end,function() count+=1 end)
 assert(not dir.Find('Delayed Giver'))
 prompt.ActionText='Talk';assert(dir.Find('Delayed Giver')==model and count==1 and marks==0)
 local second=node('Model','Marked Giver',world);node('Humanoid','Humanoid',second)
 local label=node('TextLabel','Status',second,{Text=''})
 assert(not dir.Find('Marked Giver'))
 label.Text='!';assert(dir.Find('Marked Giver')==second and count==2 and marks==1)
 label.Text='';assert(dir.Find('Marked Giver')==second and count==2)
 label.Text='!';assert(marks==2 and count==2)
 dir.Destroy();assert(prompt:GetPropertyChangedSignal('ActionText'):Count()==0)
end)
check('world duplicate NPC names remain ambiguous across Areas and event regions',function()
 local world=node('Workspace','Workspace');local areas=node('Folder','Areas',world)
 local area=node('Folder','Beach',areas);local a=node('Model','Guide',area)
 node('Humanoid','Humanoid',a);node('ProximityPrompt','Talk',a,{ActionText='Talk'})
 local event=node('Folder','LiveEvent',world);local b=node('Model','GUIDE',event)
 node('Humanoid','Humanoid',b);node('ProximityPrompt','Talk',b,{ActionText='Talk'})
 local dir=createNpcQuestDirectory(world,function() end)
 assert(not dir.Find('Guide'))
 b:Remove();assert(dir.Find('Guide')==a)
 dir.Destroy()
end)
check('workspace directory reloads streamed NPCs and disconnects all discovery hooks',function()
 local world=node('Workspace','Workspace');local map=node('Folder','Map',world)
 local count,marks=0,0
 local dir=createNpcQuestDirectory(world,function() marks+=1 end,function() count+=1 end)
 local npc=node('Model','Wanderer',map);node('Humanoid','Humanoid',npc)
 node('ProximityPrompt','Talk',npc,{ActionText='Talk'})
 local label=node('TextLabel','Mark',npc,{Text='!'})
 assert(dir.Find('Wanderer')==npc and count==2 and marks==1,'late marker must qualify the Talk NPC')
 npc:Remove();assert(not dir.Find('Wanderer') and label:GetPropertyChangedSignal('Visible'):Count()==0)
 local replacement=node('Model','Wanderer',map);node('Humanoid','Humanoid',replacement)
 node('ProximityPrompt','QuestPrompt',replacement,{ActionText='Talk'})
 assert(dir.Find('Wanderer')==replacement and count==3 and marks==1)
 dir.Destroy()
 assert(world.DescendantAdded:Count()==0 and world.DescendantRemoving:Count()==0)
 local after=node('Model','After Destroy',map);node('ProximityPrompt','QuestPrompt',after,{ActionText='Talk'})
 assert(not dir.Find('After Destroy') and count==3)
end)
check('a marker-qualified world NPC renews pending visits when Talk becomes available',function()
 local world=node('Workspace','Workspace');local npc=node('Model','Event Giver',world)
 node('Humanoid','Humanoid',npc);node('TextLabel','Mark',npc,{Text='!'})
 local count,marks=0,0
 local dir=createNpcQuestDirectory(world,function() marks+=1 end,function() count+=1 end)
 assert(dir.Find('Event Giver')==npc and count==1 and marks==1)
 local prompt=node('ProximityPrompt','Talk',npc,{ActionText='Talk',Enabled=false})
 assert(count==1,'a disabled Talk prompt renewed a visit')
 prompt.Enabled=true;assert(count==2 and marks==1)
 node('Part','Hand',npc);dir.Seed();assert(count==3 and marks==2)
 prompt:Remove();assert(dir.Find('Event Giver')==npc and count==3)
 node('ProximityPrompt','ReplacementTalk',npc,{ActionText='Talk'})
 assert(count==4 and marks==2,'Talk reload did not renew exhausted known work')
 dir.Destroy()
end)
check('nonhumanoid quest prompt reload renews discovery without duplicating marker listeners',function()
 local world=node('Workspace','Workspace');local npc=node('Model','Quest Totem',world)
 local prompt=node('ProximityPrompt','QuestPrompt',npc,{ActionText='Talk'})
 local label=node('TextLabel','Status',npc,{Text='!'})
 local count,marks=0,0
 local dir=createNpcQuestDirectory(world,function() marks+=1 end,function() count+=1 end)
 assert(count==1 and marks==1 and dir.Find('Quest Totem')==npc)
 local listeners=label:GetPropertyChangedSignal('Visible'):Count()
 prompt:Remove();assert(not dir.Find('Quest Totem'))
 node('ProximityPrompt','QuestPrompt',npc,{ActionText='Talk'})
 assert(count==2 and dir.Find('Quest Totem')==npc and marks==1)
 assert(label:GetPropertyChangedSignal('Visible'):Count()==listeners)
 dir.Destroy()
end)
check('workspace scans once and ignores cosmetic descendant churn before player checks',function()
 local world=node('Workspace','Workspace');local npc=node('Model','Guide',world)
 node('Humanoid','Humanoid',npc);node('ProximityPrompt','Talk',npc,{ActionText='Talk'})
 local original=world.GetDescendants;local scans,playerChecks,available=0,0,0
 function world:GetDescendants() scans+=1;return original(self) end
 local dir=createNpcQuestDirectory(world,function() end,function() available+=1 end,
  {isPlayerCharacter=function() playerChecks+=1;return false end})
 local before=playerChecks
 for i=1,100 do
  local particle=node('ParticleEmitter','Glow'..i,npc)
  local sound=node('Sound','Audio'..i,npc)
  local attachment=node('Attachment','Anchor'..i,npc)
  particle:Remove();sound:Remove();attachment:Remove()
 end
 assert(scans==1 and playerChecks==before and available==1,'cosmetic churn rescanned or rechecked NPC ownership')
 dir.Destroy()
end)

check('discovery qualification requires quest evidence and an enabled Talk prompt',function()
 local world=node('Workspace','Workspace');local folder=node('Folder','NPC',world)
 local shop=node('Model','Shopkeeper',folder)
 node('ProximityPrompt','Talk',shop,{ActionText='Talk'})
 local quest=node('Model','Quest Giver',folder)
 local prompt=node('ProximityPrompt','QuestPrompt',quest,{ActionText='Talk',Enabled=false})
 local marks=node('BillboardGui','ExclamationMark',quest,{Enabled=false})
 local events={};local visibleMarks=0
 local dir=createNpcQuestDirectory(world,function() visibleMarks+=1 end,function(name,qualified)
  events[#events+1]={name=name,qualified=qualified}
 end)
 assert(#events==2 and not events[1].qualified and not events[2].qualified and visibleMarks==0)
 prompt.Enabled=true
 assert(#events==3 and events[3].name=='Quest Giver' and events[3].qualified==true)
 dir.Seed();assert(#events==4 and events[4].name=='Quest Giver' and visibleMarks==0)
 dir.Destroy();dir.Seed();assert(#events==4)
end)
check('a streamed marker qualifies a generic Talk NPC once without inventing visible availability',function()
 local world=node('Workspace','Workspace');local npc=node('Model','Giver',world)
 node('Humanoid','Humanoid',npc);node('ProximityPrompt','Talk',npc,{ActionText='Talk'})
 local evidence={};local visibleMarks=0
 local dir=createNpcQuestDirectory(world,function() visibleMarks+=1 end,function(_,qualified)
  evidence[#evidence+1]=qualified==true
 end)
 assert(#evidence==1 and evidence[1]==false)
 node('BillboardGui','QuestMarker',npc,{Enabled=false})
 assert(#evidence==2 and evidence[2]==true and visibleMarks==0)
 node('Part','Hand',npc);assert(#evidence==2)
 dir.Destroy()
end)

local vectorMeta={}
local function vec(x) return setmetatable({x=x,Magnitude=math.abs(x)},vectorMeta) end
vectorMeta.__add=function(a,b) return vec(a.x+b.x) end
vectorMeta.__sub=function(a,b) return vec(a.x-b.x) end
vectorMeta.__mul=function(a,b) return vec(a.x*b) end
local function cf(x) return {Position=vec(x),LookVector=vec(1)} end
local Vector3={zero=vec(0)}
local CFrame={lookAt=function(position) return cf(position.x) end}
''' + adapter + r'''
local function visitFixture(useInteraction)
 local clock,sequence=0,0
 local queue={}
 local f={live=true,idle=true,pending=true,calls=0,nativeCalls=0,remoteReads=0,reports={},invokeWait=0,held=nil,reserved=nil,acquires=0,releases=0}
 local function schedule(at,thread)
  sequence+=1;table.insert(queue,{at=at,sequence=sequence,thread=thread})
 end
 local function spawn(fn) schedule(clock,coroutine.create(fn)) end
 local function delay(seconds,fn) schedule(clock+seconds,coroutine.create(fn)) end
 local function wait(seconds) return coroutine.yield(seconds) end
 f.wait=wait
 function f.run(seconds)
  local untilTime=clock+seconds
  local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.sequence<b.sequence end)
   local event=queue[1]
   if not event or event.at>untilTime then break end
   table.remove(queue,1);clock=event.at
   local ok,waitFor=coroutine.resume(event.thread);assert(ok,waitFor)
   if coroutine.status(event.thread)~='dead' then schedule(clock+(waitFor or 0),event.thread) end
   steps+=1;assert(steps<10000,'scheduler failed to yield')
  end
  clock=untilTime
 end
 local function makeRoot(x)
  return setmetatable({frame=cf(x),Parent=true,moves={}}, {
   __index=function(root,key)
    if key=='CFrame' then return root.frame end
    if key=='Position' then return root.frame.Position end
   end,
   __newindex=function(root,key,value)
    if key=='CFrame' then root.frame=value;table.insert(root.moves,value.Position.x)
    else rawset(root,key,value) end
   end,
  })
 end
 f.makeRoot=makeRoot;f.root=makeRoot(0);f.character={}
 f.target={Position=vec(10),CFrame=cf(10),Parent=true}
 f.npc={Parent=true,IsA=function(_,kind) return kind=='Model' end,
  FindFirstChild=function(_,name) if name=='HumanoidRootPart' then return f.target end end}
 f.remote={IsA=function(_,kind) return kind=='RemoteFunction' end}
 function f.remote:InvokeServer(actual)
  assert(actual==f.npc);assert(f.held,'request sent without movement lease')
  f.calls+=1
  if f.invokeWait>0 then wait(f.invokeWait) end
  if f.throw then error('fixture remote failed') end
  return f.response
 end
 f.adapter=createNpcQuestVisitAdapter({
  alive=function() return f.live end,
  otherIdle=function() return f.idle end,
  root=function() return f.root end,
  character=function() return f.character end,
  find=function(name) assert(name=='Beach Captain');return f.npc end,
  remote=function() f.remoteReads+=1;return f.remote end,
  interact=useInteraction and function(actual,isCurrent,phase,reason)
   assert(actual==f.npc and f.held,'native Talk must own the NPC visit lease')
   f.nativeCalls+=1;f.isCurrent=isCurrent
   if f.onInteract then return f.onInteract(isCurrent,reason) end
   local authorized=isCurrent();f.pending=false;return authorized
  end or nil,
  beforeNext=function(npc,isCurrent,nextQuest)
   assert(npc==f.npc and f.held)
   if f.beforeNext then return f.beforeNext(isCurrent,nextQuest) end
   return true
  end,
  wait=wait,delay=delay,
  report=function(text) table.insert(f.reports,text) end,
  acquire=function(owner)
   f.acquires+=1
   if f.blocked then f.reserved=owner;return false end
   assert(f.held==nil or f.held==owner);f.held=owner;f.reserved=nil;return true
  end,
  release=function(owner)
   f.releases+=1
   if f.held==owner then f.held=nil end
   if f.reserved==owner then f.reserved=nil end
  end,
 })
 f.start=function(shouldSend,continueVisit,initialReason)
  spawn(function() f.ok,f.result=pcall(f.adapter.Prompt,'Beach Captain',shouldSend or function() return f.pending end,continueVisit,initialReason) end)
 end
 return f
end
check('normal NPC visit acquires lease, invokes actual NPC and restores home',function()
 local f=visitFixture();f.response={ok=true}
 assert(f.adapter.CanTravel() and f.held)
 f.start();f.run(1)
 assert(f.ok and f.result.ok and f.calls==1 and f.root.Position.x==0)
 assert(#f.root.moves==2 and f.root.moves[1]==13.5 and f.held==nil and not f.adapter.Busy())
end)
check('nearby NPC visit does not unnecessarily move the player',function()
 local f=visitFixture();f.root=f.makeRoot(8)
 f.start();f.run(1)
 assert(f.ok and f.calls==1 and #f.root.moves==0 and f.root.Position.x==8 and f.held==nil)
end)
check('blocked movement reservation clears on cancellation or another active task',function()
 local f=visitFixture();f.blocked=true
 assert(not f.adapter.CanTravel() and f.reserved)
 f.adapter.Cancel();assert(f.reserved==nil)
 assert(not f.adapter.CanTravel() and f.reserved)
 f.idle=false;assert(not f.adapter.CanTravel() and f.reserved==nil)
 f.start();f.run(1);assert(f.calls==0 and #f.root.moves==0)
end)
check('missing NPC and invalid remote release movement lease without a request',function()
 for _,kind in ipairs({'npc','remote'}) do
  local f=visitFixture();f[kind]=nil
  assert(f.adapter.CanTravel())
  f.start();f.run(1)
  assert(not f.ok and f.calls==0 and f.held==nil and not f.adapter.Busy())
 end
end)
check('OFF during settling prevents request and restores position',function()
 local f=visitFixture();local enabled=true
 f.start(function() return enabled end);f.run(.1);enabled=false;f.adapter.Cancel();f.run(1)
 assert(f.ok and f.result==false and f.calls==0 and f.root.Position.x==0 and f.held==nil)
end)
check('other work starting during settling prevents the request',function()
 local f=visitFixture()
 f.start();f.run(.1);f.idle=false;f.run(1)
 assert(f.ok and f.result==false and f.calls==0 and f.root.Position.x==0 and f.held==nil)
end)
check('character, NPC or streamed target removal during settling prevents request',function()
 for _,kind in ipairs({'character','npc','target'}) do
  local f=visitFixture()
  f.start();f.run(.1)
  if kind=='character' then f.root.Parent=nil elseif kind=='npc' then f.npc.Parent=nil else f.target.Parent=nil end
  f.run(1)
  assert(f.ok and f.result==false and f.calls==0 and f.held==nil)
 end
end)
check('remote exception restores home and releases physical lock',function()
 local f=visitFixture();f.throw=true
 f.start();f.run(1)
 assert(not f.ok and f.calls==1 and f.root.Position.x==0 and f.held==nil and not f.adapter.Busy())
 f.throw=false;f.start();f.run(1);assert(f.ok and f.calls==2)
end)
check('OFF and ON during a pending RPC cannot overlap visits',function()
 local f=visitFixture();f.invokeWait=5
 f.start();f.run(.3);assert(f.calls==1 and f.adapter.Busy())
 f.adapter.Cancel();assert(f.root.Position.x==0 and f.held==nil)
 assert(not f.adapter.CanTravel())
 assert(f.adapter.Prompt('Beach Captain',function() return true end)==false)
 f.run(6)
 assert(f.ok and f.calls==1 and #f.root.moves==2 and not f.adapter.Busy())
end)
check('stalled RPC timeout returns home but preserves physical request lock',function()
 local f=visitFixture();f.invokeWait=20
 f.start();f.run(13)
 assert(f.calls==1 and f.root.Position.x==0 and f.held==nil and f.adapter.Busy())
 assert(#f.reports==1 and not f.adapter.CanTravel())
 assert(f.adapter.Prompt('Beach Captain',function() return true end)==false)
 f.run(10)
 assert(f.ok and f.calls==1 and #f.root.moves==2 and not f.adapter.Busy())
end)
check('late response does not restore the old position over a respawn',function()
 local f=visitFixture();f.invokeWait=5
 f.start();f.run(.3)
 local old=f.root;f.root=f.makeRoot(900);f.character={}
 f.adapter.Cancel();f.run(6)
 assert(f.root.Position.x==900 and #f.root.moves==0 and #old.moves==1 and f.held==nil)
end)
check('hub closure prevents a settled request and safely cancels reservation',function()
 local f=visitFixture()
 assert(f.adapter.CanTravel())
 f.start();f.run(.1);f.live=false;f.adapter.Cancel();f.run(1)
 assert(f.ok and f.result==false and f.calls==0 and f.root.Position.x==0 and f.held==nil)
end)
check('native dialogue holds NPC position and lease through confirmation without direct RPC',function()
 local f=visitFixture(true);f.remote=nil
 f.onInteract=function(isCurrent)
  assert(isCurrent() and f.root.Position.x==13.5 and f.held)
  f.wait(2)
  assert(isCurrent() and f.root.Position.x==13.5 and f.held)
  f.pending=false;return {confirmed=true}
 end
 f.start();f.run(.3)
 assert(f.nativeCalls==1 and f.adapter.Busy() and f.held and f.root.Position.x==13.5)
 assert(f.calls==0 and f.remoteReads==0 and #f.root.moves==1)
 f.run(3)
 assert(f.ok and f.result.confirmed and f.root.Position.x==0 and #f.root.moves==2)
 assert(f.held==nil and not f.adapter.Busy() and f.calls==0 and f.remoteReads==0)
 assert(not f.isCurrent(),'completed visits must not authorize later native button presses')
end)
check('native dialogue cancellation restores home immediately and prevents late interaction',function()
 local f=visitFixture(true);local accepted=0
 f.onInteract=function(isCurrent)
  f.wait(4)
  if isCurrent() then accepted+=1;return true end
  return false
 end
 f.start();f.run(.3);f.adapter.Cancel()
 assert(f.root.Position.x==0 and f.held==nil and not f.isCurrent() and f.adapter.Busy())
 assert(not f.adapter.CanTravel())
 assert(f.adapter.Prompt('Beach Captain',function() return true end)==false)
 f.run(5)
 assert(f.ok and f.result==false and accepted==0 and f.nativeCalls==1 and f.calls==0)
 assert(#f.root.moves==2 and not f.adapter.Busy() and f.remoteReads==0)
end)
check('native dialogue stays at the NPC past the old watchdog until actual confirmation',function()
 local f=visitFixture(true);local accepted=0
 f.onInteract=function(isCurrent)
  f.wait(70)
  if isCurrent() then accepted+=1;f.pending=false;return true end
  return false
 end
 f.start();f.run(40)
 assert(f.root.Position.x==13.5 and f.held and f.isCurrent() and f.adapter.Busy())
 assert(#f.reports==0 and #f.root.moves==1 and not f.adapter.CanTravel())
 assert(f.adapter.Prompt('Beach Captain',function() return true end)==false)
 f.run(32)
 assert(f.ok and f.result==true and accepted==1 and f.nativeCalls==1 and f.calls==0)
 assert(#f.root.moves==2 and not f.adapter.Busy() and f.remoteReads==0 and not f.held)
end)
check('native dialogue cancelled while settling is never opened',function()
 local f=visitFixture(true)
 f.start();f.run(.1);f.adapter.Cancel();f.run(1)
 assert(f.ok and f.result==false and f.nativeCalls==0 and f.calls==0 and f.remoteReads==0)
 assert(f.root.Position.x==0 and f.held==nil and not f.adapter.Busy())
end)
check('native confirmation is cancelled by competing activity, respawn, removal, or lost authorization',function()
 for _,kind in ipairs({'idle','alive','character','root','npc','target','authorized'}) do
  local f=visitFixture(true);local authorized=true;local accepted=0
  f.onInteract=function(isCurrent)
   f.wait(1)
   if isCurrent() then accepted+=1;return true end
   return false
  end
  f.start(function() return authorized end);f.run(.3)
  if kind=='idle' then f.idle=false
  elseif kind=='alive' then f.live=false
  elseif kind=='character' then f.root=f.makeRoot(900);f.character={}
  elseif kind=='root' then f.root.Parent=nil
  elseif kind=='npc' then f.npc.Parent=nil
  elseif kind=='target' then f.target.Parent=nil
  else authorized=false end
  assert(not f.isCurrent())
  f.run(2)
  assert(f.ok and f.result==false and accepted==0 and f.held==nil and not f.adapter.Busy())
  assert(f.nativeCalls==1 and f.calls==0 and f.remoteReads==0)
  if kind=='character' then assert(f.root.Position.x==900 and #f.root.moves==0) end
 end
end)
check('native refusals and transient errors stay in place until cancelled or confirmed',function()
 for _,throws in ipairs({false,true}) do
  local f=visitFixture(true)
  f.onInteract=function(isCurrent)
   assert(isCurrent())
   if throws then error('Talk prompt unavailable') end
   return false
  end
  f.start();f.run(3)
  assert(f.ok==nil and f.root.Position.x==13.5 and f.held and f.adapter.Busy())
  assert(f.calls==0 and f.remoteReads==0 and #f.root.moves==1 and #f.reports==1)
  if throws then assert(f.nativeCalls>1 and f.nativeCalls<=4) else assert(f.nativeCalls==1) end
  f.adapter.Cancel();f.run(1)
  assert(f.ok and f.root.Position.x==0 and not f.held and not f.adapter.Busy() and #f.root.moves==2)
 end
end)
check('nearby native dialogue holds a lease without unnecessarily moving the player',function()
 local f=visitFixture(true);f.root=f.makeRoot(8)
 f.onInteract=function(isCurrent)
  f.wait(1);assert(f.held and isCurrent() and f.root.Position.x==8);f.pending=false;return true
 end
 f.start();f.run(.3)
 assert(f.nativeCalls==1 and f.adapter.Busy() and f.held and #f.root.moves==0)
 f.run(2)
 assert(f.ok and f.result==true and f.root.Position.x==8 and #f.root.moves==0)
 assert(f.held==nil and not f.adapter.Busy() and f.calls==0 and f.remoteReads==0)
end)
check('reward and next acceptance share one lease and original return position',function()
 local f=visitFixture(true);local continued=0
 f.onInteract=function(isCurrent)
  assert(isCurrent() and #f.root.moves==1 and f.held)
  f.wait(.4);f.pending=false;return true
 end
 f.beforeNext=function(isCurrent)
  if f.nativeCalls==0 then return true end
  f.wait(2);assert(isCurrent() and f.held and #f.root.moves==1);return true
 end
 f.start(nil,function(physicalCurrent)
  continued+=1;assert(physicalCurrent());f.pending=true;return function() return f.pending end
 end)
 f.run(1);assert(f.nativeCalls==1 and f.held and #f.root.moves==1)
 f.run(4)
 assert(f.ok and f.nativeCalls==2 and continued==1 and #f.root.moves==2 and f.root.Position.x==0 and not f.held)
end)
check('pending reward popup holds the visit without another Talk until it closes',function()
 local f=visitFixture(true);local ready=false
 f.beforeNext=function(isCurrent)
  if f.nativeCalls==0 then return true end
  assert(isCurrent());return ready,'Reward popup remained open'
 end
 f.start(nil,function() f.pending=true;return function() return f.pending end end)
 f.run(20)
 assert(f.ok==nil and f.nativeCalls==1 and #f.root.moves==1 and f.held and f.adapter.Busy())
 assert(#f.reports==1)
 ready=true;f.run(1)
 assert(f.ok and f.nativeCalls==2 and #f.root.moves==2 and f.root.Position.x==0 and not f.held)
end)
check('OFF during a pending reward popup restores once without another Talk',function()
 local f=visitFixture(true)
 f.beforeNext=function(isCurrent)
  if f.nativeCalls==0 then return true end
  f.wait(1);f.adapter.Cancel();assert(not isCurrent());return false,'Reward popup remained open'
 end
 f.start(nil,function() f.pending=true;return function() return f.pending end end);f.run(3)
 assert(f.ok and f.nativeCalls==1 and #f.root.moves==2 and f.root.Position.x==0 and not f.held and not f.adapter.Busy())
end)
check('native reward and acceptance hold one trip through longer phases',function()
 local f=visitFixture(true)
 f.onInteract=function(isCurrent) f.wait(6);assert(isCurrent() and f.held and #f.root.moves==1);f.pending=false;return true end
 f.beforeNext=function(isCurrent)
  if f.nativeCalls==0 then return true end
  f.wait(5);assert(isCurrent());return true
 end
 f.start(nil,function() f.pending=true;return function() return f.pending end end)
 f.run(13);assert(f.nativeCalls==2 and f.held and #f.root.moves==1 and #f.reports==0)
 f.run(6);assert(f.ok and #f.root.moves==2 and not f.held)
end)
check('an already queued completion gates the first Talk until its popup closes',function()
 local f=visitFixture(true)
 f.beforeNext=function(isCurrent)
  assert(f.nativeCalls==0);f.wait(2);assert(isCurrent() and f.held);return true
 end
 f.start();f.run(1)
 assert(f.nativeCalls==0 and #f.root.moves==1 and f.held)
 f.run(3)
 assert(f.ok and f.nativeCalls==1 and #f.root.moves==2 and not f.held)
end)
check('a successful native callback alone never authorizes return or a second Talk',function()
 local f=visitFixture(true)
 f.onInteract=function(isCurrent) assert(isCurrent());return true end
 f.start();f.run(40)
 assert(f.ok==nil and f.held and f.adapter.Busy() and #f.root.moves==1 and f.nativeCalls==1)
 assert(#f.reports==1)
 f.pending=false;f.run(.2)
 assert(f.ok and f.result==true and not f.held and #f.root.moves==2 and not f.adapter.Busy())
end)
check('physical invalidation releases a yielded native callback without waiting for its return',function()
 for _,kind in ipairs({'npc','root','character','idle'}) do
  local f=visitFixture(true)
  f.onInteract=function(isCurrent) f.wait(30);assert(not isCurrent());return false end
  f.start();f.run(.4)
  if kind=='npc' then f.npc.Parent=nil
  elseif kind=='root' then f.root.Parent=nil
  elseif kind=='character' then f.root=f.makeRoot(900);f.character={}
  else f.idle=false end
  f.run(.3)
  assert(not f.held and f.adapter.Busy() and not f.isCurrent(),kind)
  if kind=='character' then assert(f.root.Position.x==900 and #f.root.moves==0) end
  f.run(31);assert(f.ok and not f.adapter.Busy() and f.nativeCalls==1)
 end
end)
check('missing Talk can recover in place with bounded retry cadence',function()
 local f=visitFixture(true)
 f.onInteract=function(isCurrent)
  assert(isCurrent() and f.held and #f.root.moves==1)
  if f.nativeCalls<4 then error('Talk prompt is still streaming') end
  f.pending=false;return true
 end
 f.start();f.run(5)
 assert(f.ok and f.result==true and f.nativeCalls==4 and #f.reports==1 and #f.root.moves==2 and not f.held)
end)
check('queued next and continuation popup gates receive explicit next-quest intent',function()
 local f=visitFixture(true);local values={}
 f.beforeNext=function(isCurrent,nextQuest) table.insert(values,nextQuest);return true end
 f.start(nil,function() f.pending=true;return function() return f.pending end end,'next')
 f.run(2)
 assert(f.ok and #values==2 and values[1]==true and values[2]==true and f.nativeCalls==2)
 local initial=visitFixture(true);local first
 initial.beforeNext=function(_,nextQuest) first=nextQuest;return true end
 initial.start();initial.run(1);assert(initial.ok and first==false)
end)
check('transient popup gate exceptions and pending results never return before settling',function()
 local f=visitFixture(true);local gateCalls=0;local ready=false
 f.beforeNext=function(isCurrent)
  gateCalls+=1;assert(isCurrent() and f.held and #f.root.moves==1)
  if gateCalls==1 then error('Reward UI is still replicating') end
  if not ready then return false,'Reward popup remained open' end
  return true
 end
 f.start();f.run(15)
 assert(f.ok==nil and f.nativeCalls==0 and f.held and f.adapter.Busy() and #f.root.moves==1)
 assert(#f.reports==2 and gateCalls>2)
 ready=true;f.run(1)
 assert(f.ok and f.nativeCalls==1 and #f.root.moves==2 and f.root.Position.x==0 and not f.held)
end)
check('unavailable dialogue releases the visit without pretending it was confirmed',function()
 for _,reason in ipairs({'discover','next','ready','marker'}) do
  local f=visitFixture(true)
  f.onInteract=function(isCurrent,actualReason)
   assert(isCurrent() and actualReason==reason);return 'unavailable'
  end
  f.start(nil,nil,reason);f.run(1)
  assert(f.ok and f.result=='unavailable' and f.pending==true and f.nativeCalls==1)
  assert(not f.held and not f.adapter.Busy() and #f.root.moves==2)
 end
end)
check('continued quest dialogue receives next intent after the reward phase',function()
 local f=visitFixture(true);local reasons={}
 f.onInteract=function(isCurrent,reason)
  reasons[#reasons+1]=reason;assert(isCurrent());f.pending=false;return true
 end
 f.start(nil,function() f.pending=true;return function() return f.pending end end,'ready')
 f.run(2);assert(f.ok and #reasons==2 and reasons[1]=='ready' and reasons[2]=='next')
end)
check('repeated native popup gate errors back off while cancellation remains prompt',function()
 local f=visitFixture(true);local calls=0
 f.beforeNext=function() calls+=1;error('Reward UI unavailable') end
 f.start();f.run(20)
 assert(f.ok==nil and calls>=5 and calls<=8 and #f.reports==1)
 assert(f.nativeCalls==0 and #f.root.moves==1 and f.held)
 f.adapter.Cancel();f.run(.2)
 assert(f.ok and not f.held and not f.adapter.Busy() and #f.root.moves==2)
end)
print('PASS NPC quest adapter cases: '..cases)
'''

with tempfile.TemporaryDirectory() as temporary:
    script = Path(temporary) / 'npc_quest_adapters.luau'
    script.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(script)], check=True)
    subprocess.run([sys.argv[1], str(script)], check=True)

