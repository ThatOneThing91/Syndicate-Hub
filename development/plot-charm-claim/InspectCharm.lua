-- Read-only inspection of your placed gavel, charm fields and claim status.
-- Invokes only CharmClaim("status", dynamicId); never claims or teleports.
local Players=game:GetService('Players')
local ReplicatedStorage=game:GetService('ReplicatedStorage')
local player=Players.LocalPlayer
assert(player,'Run this from your Roblox client.')
local lines={'SYNDICATE CHARM DIAGNOSTIC'}
local function add(value) lines[#lines+1]=tostring(value) end
local function read(fn,fallback)
 local ok,value=pcall(fn)
 return ok and value or fallback
end
local function path(object) return read(function() return object:GetFullName() end,object.Name) end
local function display(value)
 local text=tostring(value)
 if #text>1500 then text=text:sub(1,1500)..' [truncated]' end
 return text
end
local function attributes(object)
 local attrs=object:GetAttributes()
 local names={}
 for name in pairs(attrs) do names[#names+1]=name end
 table.sort(names)
 for _,name in ipairs(names) do add('  '..name..' = '..display(attrs[name])) end
end
local function related(name)
 name=tostring(name):lower()
 return name:find('charm',1,true) or name:find('trophy',1,true) or name:find('gavel',1,true)
end
add('Server time: '..read(function() return workspace:GetServerTimeNow() end,'unavailable'))
add('Relevant player attributes:')
for name,value in pairs(player:GetAttributes()) do
 if related(name) or name:lower():find('diamond',1,true) then add('  '..name..' = '..display(value)) end
end
local plots=workspace:FindFirstChild('_Plots')
local plot
if plots then
 for _,candidate in ipairs(plots:GetChildren()) do
  local owner=tonumber(candidate:GetAttribute('OwnerUserId') or candidate:GetAttribute('OwnerUserID'))
  if owner==player.UserId then
   if plot then error('Multiple plots match your account; inspection stopped.') end
   plot=candidate
  end
 end
end
local found={}
if plot then
 add('\nOWN PLOT: '..path(plot))
 attributes(plot)
 for _,object in ipairs(plot:GetDescendants()) do
  if object:IsA('Model') and (related(object.Name) or object:GetAttribute('CharmItemId')~=nil
   or object:GetAttribute('TrophyUid')~=nil or object:GetAttribute('GavelTrophy')==true) then
   found[#found+1]=object
  end
 end
 table.sort(found,function(a,b) return path(a)<path(b) end)
 add('Gavel/trophy candidates: '..#found)
 for index,object in ipairs(found) do
  if index>25 then add('Further candidates omitted.');break end
  add('\nMODEL: '..path(object))
  attributes(object)
  local count=0
  for _,child in ipairs(object:GetDescendants()) do
   local attrs=child:GetAttributes()
   if child:IsA('ProximityPrompt') then
    add('  PROMPT: '..path(child))
    add('    Enabled='..tostring(child.Enabled)..'; ActionText='..child.ActionText..'; ObjectText='..child.ObjectText)
    add('    Distance='..tostring(child.MaxActivationDistance)..'; HoldDuration='..tostring(child.HoldDuration))
    attributes(child)
    count+=1
   elseif child:IsA('TextLabel') or child:IsA('TextButton') then
    if child.Text~='' then add('  TEXT: '..path(child)..' = '..display(child.Text));count+=1 end
   elseif next(attrs) then
    local relevant=false
    for name in pairs(attrs) do
     local lower=name:lower()
     if related(name) or lower:find('claim',1,true) or lower:find('ready',1,true)
      or lower:find('cooldown',1,true) or lower:find('diamond',1,true) then relevant=true;break end
    end
    if relevant then add('  CHILD: '..path(child));attributes(child);count+=1 end
   end
   if count>=50 then add('  Further child details omitted.');break end
  end
 end
else add('\nOwn plot is not loaded or has no matching ownership attribute.') end

local events=ReplicatedStorage:FindFirstChild('Events')
local ui=events and events:FindFirstChild('UI')
local claim=ui and ui:FindFirstChild('CharmClaim')
add('\nCLAIM REMOTE: '..(claim and (path(claim)..' ['..claim.ClassName..']') or 'not found'))

-- Query only the verified read-only mode; never send "claim" from inspection.
local function uuid(value)
 if type(value)~='string' or #value~=36 then return nil end
 return value:match('^%x%x%x%x%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%x%x%x%x%x%x%x%x$') and value or nil
end
local function serializable(value,seen,depth)
 if depth>10 then return '[depth limit]' end
 local kind=typeof(value)
 if kind=='Instance' then return path(value)..' ['..value.ClassName..']' end
 if kind~='table' then
  if kind=='number' and (value~=value or math.abs(value)==math.huge) then return tostring(value) end
  if kind=='nil' or kind=='string' or kind=='boolean' or kind=='number' then return value end
  return tostring(value)
 end
 if seen[value] then return '[cycle]' end
 seen[value]=true
 local copy={}
 local count=0
 for key,child in pairs(value) do
  count+=1
  if count>150 then copy['[truncated]']=true;break end
  copy[tostring(key)]=serializable(child,seen,depth+1)
 end
 seen[value]=nil
 return copy
end
if claim and claim:IsA('RemoteFunction') then
 local checked={}
 local count=0
 local timedOut=false
 for _,object in ipairs(found) do
  if timedOut or count>=6 then break end
  if tostring(object:GetAttribute('CharmItemId'))=='1455' and object:GetAttribute('IsStockItem')~=true then
   local identities={object:GetAttribute('TrophyUid'),object:GetAttribute('GUID'),object:GetAttribute('Guid'),object.Name}
   for _,value in pairs(identities) do
    local id=uuid(value)
    if id and not checked[id] then
     checked[id]=true
     count+=1
     add('\nSTATUS ID: '..id..' from '..path(object))
     local completed=false
     local response
     task.spawn(function()
      response=table.pack(pcall(function() return claim:InvokeServer('status',id) end))
      completed=true
     end)
     local deadline=os.clock()+6
     while not completed and os.clock()<deadline do task.wait(0.05) end
     if completed then
      local encoded=read(function() return game:GetService('HttpService'):JSONEncode(serializable(response,{},0)) end,'Could not encode result.')
      add('Status result (first value is transport success): '..encoded)
     else
      add('Status request did not return within 6 seconds; no further requests sent.')
      timedOut=true
     end
     if timedOut or count>=6 then break end
    end
   end
  end
 end
 if count==0 then add('No dynamic Diamond Charm gavel UUID found for status lookup.') end
end
local scripts={}
for _,root in pairs({player:FindFirstChild('PlayerScripts'),ReplicatedStorage:FindFirstChild('Modules')}) do
 if root then
  for _,object in ipairs(root:GetDescendants()) do
   if (object:IsA('LocalScript') or object:IsA('ModuleScript')) and related(object.Name) then scripts[#scripts+1]=path(object) end
  end
 end
end
table.sort(scripts)
add('\nRELATED GAME SCRIPTS:')
for _,name in ipairs(scripts) do add(name) end
local report=table.concat(lines,'\n')
print(report)
local copy=setclipboard or toclipboard
local copied=type(copy)=='function' and pcall(copy,report)
pcall(function()
 game:GetService('StarterGui'):SetCore('SendNotification',{
  Title='Charm inspection complete',
  Text=copied and 'Report copied. Paste it into our chat.' or 'Report printed in the executor console.',
  Duration=10,
 })
end)
return report
