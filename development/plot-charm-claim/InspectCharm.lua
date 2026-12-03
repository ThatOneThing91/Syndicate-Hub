-- Read-only inspection of your placed gavel, charm fields and relevant client
-- scripts. Does not fire/invoke remotes, teleport, claim, or alter the hub.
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

-- Source is read only for charm/trophy/gavel scripts belonging to the game.
-- If the executor has no decompiler, paths and instance attributes still work.
local scripts={}
for _,root in pairs({player:FindFirstChild('PlayerScripts'),ReplicatedStorage:FindFirstChild('Modules')}) do
 if root then
  for _,object in ipairs(root:GetDescendants()) do
   if (object:IsA('LocalScript') or object:IsA('ModuleScript')) and related(object.Name) then scripts[#scripts+1]=object end
  end
 end
end
table.sort(scripts,function(a,b)
 local ac=a.Name:lower():find('claim',1,true) and 0 or a:IsA('LocalScript') and 1 or 2
 local bc=b.Name:lower():find('claim',1,true) and 0 or b:IsA('LocalScript') and 1 or 2
 if ac~=bc then return ac<bc end
 return path(a)<path(b)
end)
add('\nRELATED GAME SCRIPTS:')
for _,object in ipairs(scripts) do add(path(object)) end
local decoded=0
for _,object in ipairs(scripts) do
 if decoded>=4 then break end
 local source=read(function() return object.Source end,nil)
 if (type(source)~='string' or source=='') and type(decompile)=='function' then
  source=read(function() return decompile(object) end,nil)
 end
 if type(source)=='string' and source~='' then
  decoded+=1
  add('\nSOURCE: '..path(object))
  add(source:sub(1,45000))
  if #source>45000 then add('[Source truncated after 45,000 characters]') end
 end
end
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
