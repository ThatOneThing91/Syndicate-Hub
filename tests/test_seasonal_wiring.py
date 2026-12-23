"""Exercise the actual seasonal wiring with an event-driven Roblox-like world."""
from pathlib import Path
import subprocess
import sys
import tempfile
from seasonal_source import read_source, section

HERE = Path(__file__).resolve().parent
LUAU = sys.argv[1] if len(sys.argv) > 1 else "luau"
COMPILER = sys.argv[2] if len(sys.argv) > 2 else "luau-compile"
source = read_source(sys.argv[3] if len(sys.argv)>3 else None)
collector = section(source,"local function createSeasonalCollector(deps)","-- End seasonal collection controller.")
wiring = section(source,"-- Seasonal collection runtime wiring.","\nend)()\n-- SYNDICATE_CHRISTMAS_COLLECTION_END")
prelude = r'''
local checks=0
local function check(name,callback) callback();checks+=1;print('PASS '..name) end
local function fixture(options)
 options=options or {}
 local f={toggles={},promptCalls=0,touchCalls={},taps=0,driverCreates=0,driverCancels=0,
  driverDestroys=0,restores=0,acquireCalls=0,releases=0,prepares=0,allSignals={},moves={}}
 local clock,serial,queue=0,0,{}
 local function schedule(at,thread)
  serial+=1;queue[#queue+1]={at=at,thread=thread,serial=serial}
 end
 local task={}
 function task.spawn(callback) schedule(clock,coroutine.create(callback)) end
 function task.delay(seconds,callback) schedule(clock+seconds,coroutine.create(callback)) end
 function task.defer(callback) task.delay(0,callback) end
 function task.wait(seconds) return coroutine.yield(seconds or .03) end
 function f.advance(seconds)
  local finish=clock+seconds;local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.serial<b.serial end)
   local entry=queue[1];if not entry or entry.at>finish then break end
   table.remove(queue,1);clock=entry.at
   local ok,seconds=coroutine.resume(entry.thread);assert(ok,seconds)
   if coroutine.status(entry.thread)~='dead' then schedule(clock+(seconds or .03),entry.thread) end
   steps+=1;assert(steps<50000,'wiring scheduler did not yield')
  end
  clock=finish
 end
 f.delay=task.delay
 f.pending=function() return #queue end
 local os={clock=function() return clock end}
 local function signal(owner,name)
  local self={owner=owner,name=name,connections={}};f.allSignals[#f.allSignals+1]=self
  function self:Connect(callback)
   local connection={Function=callback,Connected=true,Enabled=true}
   function connection:Disconnect() self.Connected=false;self.Enabled=false end
   function connection:Fire(...) if self.Connected then return self.Function(...) end end
   self.connections[#self.connections+1]=connection;return connection
  end
  function self:Fire(...)
   for _,connection in ipairs(table.clone(self.connections)) do
    if connection.Connected then connection.Function(...) end
   end
  end
  return self
 end
 local vector={}
 vector.__index=function(value,key)
  if key=='Magnitude' then return math.sqrt(value.X^2+value.Y^2+value.Z^2) end
 end
 local function vec(x,y,z) return setmetatable({X=x or 0,Y=y or 0,Z=z or 0},vector) end
 vector.__add=function(a,b) return vec(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
 vector.__sub=function(a,b) return vec(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
 local Vector3={new=vec,zero=vec()}
 local cf={}
 local function frame(position) return setmetatable({Position=position},cf) end
 cf.__mul=function(a,b) return frame(a.Position+b.Position) end
 cf.__sub=function(a,b) return frame(a.Position-b) end
 local CFrame={new=frame}
 local UDim2={new=function(...) return {...} end}
 local guiClasses={Frame=true,TextButton=true,TextLabel=true,ImageButton=true,CanvasGroup=true}
 local methods={}
 function methods:IsA(kind)
  return kind==self.ClassName or kind=='BasePart' and self.ClassName=='Part'
   or kind=='GuiObject' and guiClasses[self.ClassName]
   or kind=='GuiButton' and (self.ClassName=='TextButton' or self.ClassName=='ImageButton')
 end
 function methods:GetChildren() return table.clone(self.children) end
 function methods:GetDescendants()
  local result={}
  local function visit(item)
   for _,child in ipairs(item.children) do result[#result+1]=child;visit(child) end
  end
  visit(self);return result
 end
 function methods:IsDescendantOf(ancestor)
  local item=self.Parent
  while item do if item==ancestor then return true end;item=item.Parent end
  return false
 end
 function methods:FindFirstChild(name,recursive)
  for _,child in ipairs(recursive and self:GetDescendants() or self.children) do
   if child.Name==name then return child end
  end
 end
 function methods:FindFirstChildOfClass(kind)
  for _,child in ipairs(self.children) do if child:IsA(kind) then return child end end
 end
 function methods:GetPropertyChangedSignal(name)
  if not self.properties[name] then self.properties[name]=signal(self,name) end
  return self.properties[name]
 end
 function methods:GetFocusedTextBox() return self.focused end
 function methods:GetServerTimeNow() return clock end
 function methods:InputHoldBegin() f.promptCalls+=1 end
 function methods:InputHoldEnd() end
 function methods:Destroy() self.Destroying:Fire();self.Parent=nil end
 local function node(class,name,parent,properties)
  local value={children={},properties={},props={ClassName=class,Name=name,Visible=true,
   Enabled=true,CanTouch=true,Transparency=0,Health=100,HoldDuration=0,MaxActivationDistance=10,
   ActionText='',CFrame=frame(vec()),Size=vec(1,1,1)}}
  for _,name in ipairs({'ChildAdded','ChildRemoved','DescendantAdded','DescendantRemoving',
   'Destroying','CharacterAdded','CharacterRemoving','TextBoxFocused','TextBoxFocusReleased','MouseButton1Down'}) do
   value.props[name]=signal(value,name)
  end
  for key,item in pairs(properties or {}) do value.props[key]=item end
  setmetatable(value,{
   __index=function(self,key)
    if key=='Position' then return self.props.CFrame.Position end
    return methods[key] or self.props[key]
   end,
   __newindex=function(self,key,item)
    local old=self.props[key];if old==item then return end
    if key=='Parent' then
     if old then
      local ancestor=old
      while ancestor do
       ancestor.DescendantRemoving:Fire(self)
       for _,child in ipairs(self:GetDescendants()) do ancestor.DescendantRemoving:Fire(child) end
       ancestor=ancestor.Parent
      end
      table.remove(old.children,table.find(old.children,self))
     end
     self.props.Parent=item
     if old then old.ChildRemoved:Fire(self) end
     if item then
      item.children[#item.children+1]=self;item.ChildAdded:Fire(self)
      local ancestor=item
      while ancestor do
       ancestor.DescendantAdded:Fire(self)
       for _,child in ipairs(self:GetDescendants()) do ancestor.DescendantAdded:Fire(child) end
       ancestor=ancestor.Parent
      end
     end
    else
     self.props[key]=item
     if key=='CFrame' and self.Name=='HumanoidRootPart' then f.moves[#f.moves+1]=item end
    end
    if self.properties[key] then self.properties[key]:Fire() end
   end,
  })
  if parent then value.Parent=parent end
  return value
 end
 function f.connections(root,recursive)
  local owners={[root]=true}
  if recursive then for _,item in ipairs(root:GetDescendants()) do owners[item]=true end end
  local count=0
  for _,sig in ipairs(f.allSignals) do
   if owners[sig.owner] then for _,connection in ipairs(sig.connections) do if connection.Connected then count+=1 end end end
  end
  return count
 end
 local workspace=node('Workspace','Workspace')
 local parent=node('PlayerGui','PlayerGui')
 local gui=node('ScreenGui','Syndicate',parent)
 local player=node('Player','LocalPlayer')
 local function makeCharacter(position)
  local character=node('Model','Character',workspace)
  local root=node('Part','HumanoidRootPart',character,{CFrame=frame(position)})
  node('Humanoid','Humanoid',character,{Sit=false})
  return character,root
 end
 player.Character,f.root=makeCharacter(vec(100,50,100))
 f.origin=f.root.CFrame
 local GuiService=node('GuiService','GuiService',nil,{MenuIsOpen=false})
 local Input=node('UserInputService','UserInputService')
 function f.menu(open) GuiService.MenuIsOpen=open end
 function f.textbox(open)
  Input.focused=open and {} or nil
  if open then Input.TextBoxFocused:Fire(Input.focused) else Input.TextBoxFocusReleased:Fire() end
 end
 local RunService={Heartbeat={Wait=function() return task.wait(1/60) end}}
 local replicated=node('ReplicatedStorage','ReplicatedStorage')
 local modules=node('Folder','Modules',replicated)
 local screens=node('Folder','Screens',modules)
 node('ModuleScript','UnwrapPresent',screens,{value={}})
 node('ModuleScript','SleighDropConfig',modules,{value={}})
 node('ModuleScript','UIController',modules,{value={Close=function() end}})
 local game={GetService=function(_,name) assert(name=='ReplicatedStorage');return replicated end}
 local require=function(module) return module.value end
 local gameScreen=node('ScreenGui','Game',parent)
 local unwrapPanel=node('Frame','UnwrapPresentPanel',gameScreen)
 local tap=node('TextButton','Tap',unwrapPanel)
 tap.MouseButton1Down:Connect(function() f.taps+=1 end)
 local getconnections=function(sig) return sig.connections end
 local firesignal=function(sig,...) return sig:Fire(...) end
 local fireproximityprompt=function(prompt)
  assert(prompt:IsA('ProximityPrompt'));f.promptCalls+=1
 end
 local firetouchinterest=function(root,part,state)
  assert(root==f.root and part:IsA('BasePart'))
  f.touchCalls[#f.touchCalls+1]={part=part,state=state,at=clock}
  if state==0 and options.hideOnTouch then part.Transparency=1 end
  if state==0 and options.removeOnTouch then part.Parent=nil end
 end
 local function createSantaUnwrapDriver(deps)
  f.driverCreates+=1;local active=false
  return {
   Busy=function() return active end,
   Run=function(activate,current)
    active=true
    local opened,reason=activate(current)
    if not opened then active=false;return 'retry',reason end
    if f.unwrapUnavailable then
     task.wait(.05);active=false
     return current() and 'retry' or 'cancelled','Present response is temporarily unavailable.'
    end
    deps.press();task.wait(.05);active=false
    return current() and 'success' or 'cancelled'
   end,
   Cancel=function() f.driverCancels+=1;active=false end,
   Destroy=function() f.driverDestroys+=1;active=false end,
  }
 end
 local Backend={}
 local priorAction=function() f.priorAction=(f.priorAction or 0)+1 end
 local priorToggle=function() f.priorToggle=(f.priorToggle or 0)+1 end
 Backend.CancelQuestTravel=priorAction;Backend.CancelQuestTravelForToggle=priorToggle
 function Backend.TryAcquireQuestTravel(owner)
  f.acquireCalls+=1
  if not f.requested then f.requested=owner end
  if f.requested~=owner or f.backendBusy then return false end
  f.held=owner;return true
 end
 function Backend.ReleaseQuestTravel(owner)
  f.releases+=1
  if f.requested==owner then f.requested=nil end
  if f.held==owner then f.held=nil end
 end
 function Backend.PrepareSharedTravel(_,current) f.prepares+=1;return current() end
 local MimeQuests={Busy=function() return false end}
 local QuestTravelBlockers={}
 local misc={};local tabs={Event={page={}}};local rowSpecs={}
 local function section(target)
  assert(target==tabs.Event.page,'Seasonal section must use the Event tab')
 end
 local function row(target,title,description)
  assert(target==tabs.Event.page,'Seasonal status must use the Event tab: '..title)
  local card={};rowSpecs[card]={description={Text=description}};return card
 end
 local function toggle(target,title,description,initial,callback)
  assert(target==tabs.Event.page,'Seasonal toggle must use the Event tab: '..title)
  f.toggles[title]=callback
  if options.initialCallback then callback(initial) end
 end
 f.gifts=node('Folder','SleighPresents',workspace)
 f.snow=node('Folder','PersonalSnowballs',workspace)
 function f.gift(parentOverride)
  local item=node('Model','Present',parentOverride or f.gifts)
  local part=node('Part','GiftBody',item,{CFrame=frame(vec(1,2,3))})
  local prompt=node('ProximityPrompt','Open',part,{ActionText='Unwrap'});return item,part,prompt
 end
 function f.snowball(model)
  if not model then return node('Part','Snowball',f.snow,{CFrame=frame(vec(5,2,3))}) end
  local item=node('Model','Snowball',f.snow)
  local body=node('Part','Body',item,{CanTouch=false,CFrame=frame(vec(5,2,3))})
  local trigger=node('Part','Trigger',item,{Transparency=1,CFrame=frame(vec(5,2,3))})
  item.PrimaryPart=trigger;return item,body,trigger
 end
 f.node=node;f.workspace=workspace;f.player=player;f.gui=gui;f.input=Input;f.guiService=GuiService
 f.modules=modules;f.screens=screens
 f.backend=Backend;f.blockers=QuestTravelBlockers
 function f.respawn()
  player.CharacterRemoving:Fire(player.Character)
  player.Character,f.root=makeCharacter(vec(500,50,500))
  player.CharacterAdded:Fire(player.Character)
 end
'''
postlude = r'''
 f.collectors=collectors;f.watchers=watchers;f.firstPart=firstPart;f.status=statusLabels
 f.set=function(title,value) assert(f.toggles[title],title);f.toggles[title](value) end
 return f
end

check('initial toggle callbacks are safe before controller assignment',function()
 local f=fixture({initialCallback=true});f.advance(1)
 assert(f.acquireCalls==0 and f.connections(f.gifts)==0 and f.connections(f.snow)==0)
end)
check('Santa visits direct Present children and uses the scoped native button',function()
 local f=fixture();local item=f.gift()
 local nested=f.node('Folder','Nested',f.gifts);f.gift(nested)
 f.set('Auto Santa Presents',true);f.advance(3)
 assert(f.promptCalls==1 and f.taps==1 and #f.touchCalls==0 and f.driverCreates==1)
 assert(f.root.CFrame==f.origin and f.status.santaPresents.Text:find('Opened 1',1,true))
 f.collectors.santaPresents:Wake();f.advance(1);assert(f.promptCalls==1)
end)
check('Santa stays enabled through long idle gaps and future drops without reopening completed gifts',function()
 local f=fixture();f.set('Auto Santa Presents',true);f.advance(120)
 assert(f.promptCalls==0 and f.acquireCalls==0 and f.root.CFrame==f.origin)
 for drop=1,3 do
  for n=1,5 do f.gift() end
  f.advance(10)
  assert(f.promptCalls==drop*5 and f.taps==drop*5,'a future drop was not collected exactly once')
  assert(f.root.CFrame==f.origin and not f.collectors.santaPresents:Busy())
  local calls,moves,acquires=f.promptCalls,#f.moves,f.acquireCalls
  -- Leave every finished model and prompt in place while the toggle remains ON.
  f.advance(180)
  assert(f.promptCalls==calls and #f.moves==moves and f.acquireCalls==acquires,
   'idle waiting reopened a completed gift or started another trip')
 end
end)
check('completed Santa gifts stay skipped through existing prompt and body readiness changes',function()
 local f=fixture();local item,body,prompt=f.gift()
 f.set('Auto Santa Presents',true);f.advance(5);assert(f.promptCalls==1 and f.taps==1)
 local moves,acquires=#f.moves,f.acquireCalls
 prompt.Enabled=false;f.advance(5);prompt.Enabled=true;f.advance(15)
 assert(f.promptCalls==1 and f.taps==1,'prompt readiness reopened a completed gift')
 body.Parent=nil;f.advance(5);body.Parent=item;f.advance(15)
 assert(f.promptCalls==1 and f.taps==1,'body replication reopened the same completed gift')
 assert(#f.moves==moves and f.acquireCalls==acquires and f.root.CFrame==f.origin)
end)
check('a transient failed unwrap retries later while completed retries stay skipped',function()
 local f=fixture();f.unwrapUnavailable=true;f.gift()
 f.set('Auto Santa Presents',true);f.advance(3)
 local failedCalls=f.promptCalls
 assert(failedCalls>=1 and failedCalls<=3 and f.taps==0,'failed unwrap retried without a bounded pause')
 assert(not f.collectors.santaPresents:Busy() and f.root.CFrame==f.origin and not f.held)
 f.unwrapUnavailable=false;f.advance(15)
 assert(f.promptCalls==failedCalls+1 and f.taps==1,'a transient failed gift never recovered')
 assert(f.root.CFrame==f.origin and not f.held and not f.requested)
 local calls,moves,acquires=f.promptCalls,#f.moves,f.acquireCalls
 f.advance(120)
 assert(f.promptCalls==calls and f.taps==1 and #f.moves==moves and f.acquireCalls==acquires,
  'a successful retry kept reopening the gift')
end)
check('a future gift whose prompt replicates late is collected without toggling again',function()
 local f=fixture();f.set('Auto Santa Presents',true);f.advance(20)
 local item=f.node('Model','Present',f.gifts)
 local body=f.node('Part','GiftBody',item)
 f.advance(5)
 assert(f.promptCalls==0 and f.root.CFrame==f.origin)
 f.node('ProximityPrompt','Open',body,{ActionText='Unwrap'})
 f.advance(10)
 assert(f.promptCalls==1 and f.taps==1,'late prompt remained permanently skipped')
 assert(f.root.CFrame==f.origin and not f.collectors.santaPresents:Busy())
 f.advance(30);assert(f.promptCalls==1,'completed late-ready gift was reopened')
end)
check('a future gift whose prompt enables late is collected without toggling again',function()
 local f=fixture();f.set('Auto Santa Presents',true);f.advance(20)
 local _,_,prompt=f.gift();prompt.Enabled=false
 f.advance(5);assert(f.promptCalls==0)
 prompt.Enabled=true;f.advance(10)
 assert(f.promptCalls==1 and f.taps==1,'late Enabled change did not recover the gift')
 assert(f.root.CFrame==f.origin and not f.collectors.santaPresents:Busy())
end)
check('a gift assigned its final Present name after the first wake is still discovered',function()
 local f=fixture();f.set('Auto Santa Presents',true);f.advance(20)
 local item=f.gift();item.Name='Model'
 f.advance(5);assert(f.promptCalls==0)
 item.Name='Present';f.advance(10)
 assert(f.promptCalls==1 and f.taps==1,'final Present name was not observed')
 assert(f.root.CFrame==f.origin)
end)
check('late gift body readiness wakes collection after the model was initially empty',function()
 local f=fixture();f.set('Auto Santa Presents',true);f.advance(20)
 local item=f.node('Model','Present',f.gifts)
 f.advance(5);assert(f.promptCalls==0)
 local body=f.node('Part','GiftBody',item)
 f.node('ProximityPrompt','Open',body,{ActionText='Unwrap'});f.advance(10)
 assert(f.promptCalls==1 and f.taps==1 and f.root.CFrame==f.origin)
end)
check('a folder assigned its final SleighPresents name after replication is discovered',function()
 local f=fixture();f.gifts.Parent=nil
 f.set('Auto Santa Presents',true);f.advance(20)
 f.gifts=f.node('Folder','Folder',f.workspace);f.gift()
 f.advance(5);assert(f.promptCalls==0)
 f.gifts.Name='SleighPresents';f.advance(10)
 assert(f.promptCalls==1 and f.taps==1,'final collection folder name was never discovered')
 assert(f.root.CFrame==f.origin)
end)
check('later Santa drops recover when unwrap controls finish loading after preparation retries',function()
 local f=fixture();local screen=f.screens:FindFirstChild('UnwrapPresent');screen.Parent=nil
 f.set('Auto Santa Presents',true);f.advance(20);f.gift();f.advance(5)
 assert(f.promptCalls==0 and f.driverCreates==0 and f.root.CFrame==f.origin)
 screen.Parent=f.screens;f.advance(15)
 assert(f.promptCalls==1 and f.taps==1,'ready controls did not restart the waiting gift')
 assert(f.driverCreates==1 and f.root.CFrame==f.origin and not f.held and not f.requested)
end)
check('Santa folder replacement and reused gift identities continue later drops',function()
 local f=fixture();local originalGift=f.gift();local originalFolder=f.gifts
 f.set('Auto Santa Presents',true);f.advance(5);assert(f.promptCalls==1)
 originalFolder.Parent=nil;assert(f.connections(originalFolder,true)==0)
 f.gifts=f.node('Folder','SleighPresents',f.workspace);local nextGift=f.gift();f.advance(10)
 assert(f.promptCalls==2 and f.connections(originalGift,true)==0)
 nextGift.Parent=nil;f.advance(1);nextGift.Parent=f.gifts;f.advance(10)
 assert(f.promptCalls==3,'a genuinely removed and reused gift stayed completed')
 f.gifts.Parent=nil;f.advance(1);f.gifts=originalFolder;originalFolder.Parent=f.workspace;f.advance(10)
 assert(f.promptCalls==4,'a reused collection folder did not resume')
 assert(f.root.CFrame==f.origin and not f.held and not f.requested)
end)
check('turning Santa off cancels persistent waiting before a future drop becomes ready',function()
 local f=fixture();f.set('Auto Santa Presents',true);f.advance(60)
 local item=f.node('Model','Present',f.gifts);local body=f.node('Part','GiftBody',item)
 f.advance(5);f.set('Auto Santa Presents',false)
 local calls,moves,acquires=f.promptCalls,#f.moves,f.acquireCalls
 f.node('ProximityPrompt','Open',body,{ActionText='Unwrap'});f.gift();f.advance(60)
 assert(f.promptCalls==calls and #f.moves==moves and f.acquireCalls==acquires)
 assert(f.connections(f.gifts,true)==0 and f.connections(f.workspace)==0 and f.pending()==0)
 assert(not f.held and not f.requested and f.root.CFrame==f.origin)
end)
check('destroying the UI cancels Santa idle waits and future readiness callbacks',function()
 local f=fixture();f.set('Auto Santa Presents',true);f.advance(60)
 local item=f.node('Model','Present',f.gifts);local body=f.node('Part','GiftBody',item)
 f.advance(5);f.gui:Destroy()
 local calls,moves,acquires=f.promptCalls,#f.moves,f.acquireCalls
 f.node('ProximityPrompt','Open',body,{ActionText='Unwrap'});f.gift();f.advance(60)
 assert(f.promptCalls==calls and #f.moves==moves and f.acquireCalls==acquires)
 assert(f.connections(f.gifts,true)==0 and f.connections(f.workspace)==0 and f.pending()==0)
 assert(not f.held and not f.requested and f.root.CFrame==f.origin)
end)
check('snowball contacts do not claim ten collected and stale wakes do not duplicate a pass',function()
 local f=fixture();for i=1,10 do f.snowball() end
 f.set('Auto Snowballs',true);f.advance(12)
 assert(#f.touchCalls==20 and f.promptCalls==0 and f.driverCreates==0 and f.root.CFrame==f.origin)
 assert(f.status.personalSnowballs.Text:find('Visited 10 Snowball targets',1,true))
 assert(f.status.personalSnowballs.Text:find('not confirmed',1,true))
 f.collectors.personalSnowballs:Wake();f.advance(1);assert(#f.touchCalls==20)
end)
check('transparent named snowballs are visited and visibility changes do not count as collection',function()
 local f=fixture();local item=f.snowball();item.Transparency=1
 f.set('Auto Snowballs',true);f.advance(2);assert(#f.touchCalls==2)
 assert(f.status.personalSnowballs.Text:find('not confirmed',1,true))
 item.Transparency=0;f.advance(.2)
 item.Transparency=1;f.advance(.3);item.Transparency=0;f.advance(2)
 assert(#f.touchCalls==2 and f.root.CFrame==f.origin)
end)
check('visible model with an invisible collider is touched without immediate false completion',function()
 local f=fixture();local item,body,trigger=f.snowball(true)
 f.set('Auto Snowballs',true);f.advance(2)
 assert(#f.touchCalls==2 and f.touchCalls[1].part==trigger)
 assert(f.status.personalSnowballs.Text:find('not confirmed',1,true))
 body.Transparency=1;f.advance(.3);body.Transparency=0;f.advance(2)
 assert(#f.touchCalls==2)
end)
check('contact-triggered invisibility is not reported as disappearance',function()
 local f=fixture({hideOnTouch=true});f.snowball()
 f.set('Auto Snowballs',true);f.advance(2)
 assert(#f.touchCalls==2 and f.status.personalSnowballs.Text:find('not confirmed',1,true))
 assert(f.root.CFrame==f.origin)
end)
check('actual removal clears the batch and reports waiting for the next spawn',function()
 local f=fixture({removeOnTouch=true});f.snowball()
 f.set('Auto Snowballs',true);f.advance(2)
 assert(#f.touchCalls==2 and f.status.personalSnowballs.Text:find('batch cleared',1,true))
 assert(f.root.CFrame==f.origin)
end)
check('removed item observers are disconnected without accumulating per respawn',function()
 local f=fixture();f.menu(true);f.set('Auto Snowballs',true)
 for i=1,40 do
  local item=f.snowball(true);assert(f.connections(item,true)>0)
  item.Parent=nil;assert(f.connections(item,true)==0,'removed item retained observers')
 end
 f.advance(1)
 assert(f.connections(f.snow)==2 and f.connections(f.workspace)==2 and #f.touchCalls==0)
 f.set('Auto Snowballs',false)
 assert(f.connections(f.snow)==0 and f.connections(f.workspace)==0)
end)
check('folder replacement disconnects stale models and observes the replacement',function()
 local f=fixture();local oldItem=f.snowball()
 f.set('Auto Snowballs',true);f.advance(2);assert(#f.touchCalls==2)
 local oldFolder=f.snow;oldFolder.Parent=nil
 assert(f.connections(oldFolder,true)==0)
 f.snow=f.node('Folder','PersonalSnowballs',f.workspace);f.snowball();f.advance(2)
 assert(#f.touchCalls==4 and f.connections(oldItem,true)==0)
end)
check('same removed and re-added identity is eligible without duplicate observers',function()
 local f=fixture();local item=f.snowball()
 f.set('Auto Snowballs',true);f.advance(2);local count=f.connections(item,true)
 item.Parent=nil;assert(f.connections(item,true)==0)
 item.Parent=f.snow;f.advance(2)
 assert(#f.touchCalls==4 and f.connections(item,true)==count)
end)
check('disabled collection has no folder observers, contacts, or new movement',function()
 local f=fixture();local item=f.snowball()
 f.set('Auto Snowballs',true);f.advance(2);f.set('Auto Snowballs',false)
 local contacts,moves=#f.touchCalls,#f.moves
 item.Transparency=1;item.Transparency=0;f.snowball();f.advance(5)
 assert(#f.touchCalls==contacts and #f.moves==moves)
 assert(f.connections(f.snow,true)==0 and f.connections(f.workspace)==0)
end)
check('menu blocks starts and pauses an active trip until it closes',function()
 local f=fixture();f.snowball();f.snowball();f.menu(true)
 f.set('Auto Snowballs',true);f.advance(1)
 assert(f.acquireCalls==0 and #f.touchCalls==0)
 f.menu(false);f.advance(.45);assert(f.collectors.personalSnowballs:Busy())
 f.menu(true);assert(not f.collectors.personalSnowballs:Busy() and f.root.CFrame==f.origin)
 local contacts=#f.touchCalls;f.advance(1);assert(#f.touchCalls==contacts)
 f.menu(false);f.advance(3);assert(#f.touchCalls>contacts and f.root.CFrame==f.origin)
end)
check('textbox focus cancels before gift activation and release wakes it again',function()
 local f=fixture();f.gift();f.set('Auto Santa Presents',true);f.advance(.1)
 f.textbox(true);assert(f.root.CFrame==f.origin)
 f.advance(1);assert(f.promptCalls==0)
 f.textbox(false);f.advance(2);assert(f.promptCalls==1)
end)
check('backend pending reservation retries with one owner and releases cleanly',function()
 local f=fixture();f.backendBusy=true;f.snowball();f.set('Auto Snowballs',true);f.advance(1.1)
 local request=f.requested;assert(request and f.acquireCalls>=3 and not f.held)
 f.backendBusy=false;f.advance(2)
 assert(#f.touchCalls==2 and not f.requested and not f.held)
end)
check('both enabled collectors serialize their movement without idle deadlock',function()
 local f=fixture();f.gift();f.snowball()
 f.set('Auto Santa Presents',true);f.set('Auto Snowballs',true);f.advance(4)
 assert(f.promptCalls==1 and #f.touchCalls==2 and f.root.CFrame==f.origin)
 assert(not f.held and not f.requested)
end)
check('live toggle OFF ON cancels old travel before replacement work',function()
 local f=fixture();f.snowball();f.set('Auto Snowballs',true);f.advance(.1)
 f.set('Auto Snowballs',false);assert(f.root.CFrame==f.origin and not f.held)
 f.set('Auto Snowballs',true);f.advance(3)
 assert(not f.collectors.personalSnowballs:Busy() and f.root.CFrame==f.origin)
 assert(f.connections(f.snow)==2)
end)
check('character change aborts old movement and never returns new root to old origin',function()
 local f=fixture();f.snowball();f.set('Auto Snowballs',true);f.advance(.1)
 f.respawn();local newOrigin=f.root.CFrame;f.advance(3)
 assert(f.root.CFrame==newOrigin and f.root.CFrame~=f.origin)
 assert(not f.collectors.personalSnowballs:Busy() and not f.held)
end)
check('manual travel preserves prior cancellation hooks and stops collection',function()
 local f=fixture();f.snowball();f.set('Auto Snowballs',true);f.advance(.1)
 f.backend.CancelQuestTravel();assert(f.priorAction==1 and f.root.CFrame==f.origin)
 f.blockers.manual=function() return true end
 f.advance(1);assert(not f.collectors.personalSnowballs:Busy())
 local contacts=#f.touchCalls
 f.blockers.manual=nil;f.advance(2)
 assert(#f.touchCalls>contacts and f.root.CFrame==f.origin)
 f.backend.CancelQuestTravelForToggle('Auto Bowling');assert(f.priorToggle==1)
end)
check('UI destruction disconnects observers, restores hooks and destroys the driver',function()
 local f=fixture();f.gift();f.snowball()
 f.set('Auto Santa Presents',true);f.set('Auto Snowballs',true);f.advance(.1)
 f.gui:Destroy();f.advance(2)
 assert(f.connections(f.gifts,true)==0 and f.connections(f.snow,true)==0)
 assert(f.connections(f.workspace)==0 and f.connections(f.player)==0)
 assert(f.connections(f.input)==0 and f.connections(f.guiService)==0)
 assert(not f.blockers.santaPresents and not f.blockers.personalSnowballs and not f.held)
 assert(f.driverDestroys==1 and f.root.CFrame==f.origin)
 f.backend.CancelQuestTravel();assert(f.priorAction==1)
end)
print('PASS seasonal runtime wiring cases: '..checks)
'''
with tempfile.TemporaryDirectory() as temp:
    script = Path(temp) / "seasonal_wiring_test.luau"
    script.write_text(collector + "\n" + prelude + "\n" + wiring + "\n" + postlude)
    subprocess.run([COMPILER, "--null", str(script)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([LUAU, str(script)], check=True)
