"""Exercise actual Lost & Found area routing and stale responses after manual auctions.

python tests/test_lostfound_visit.py /path/to/luau [protected-build]
python tests/test_lostfound_visit.py /path/to/luau --decoded /path/to/source.lua
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

luau = sys.argv[1]
if len(sys.argv) > 2 and sys.argv[2] == '--decoded':
    source = Path(sys.argv[3]).read_text()
else:
    path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / 'StorageHunters'
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', path.read_text(), re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte-key[i % len(key)]-(i+1) % 251) % 256 for i, byte in enumerate(raw)).decode()
start = source.index('local function TeleportToSelectedLostFound(')
end = source.index('-- Optional Lost & Found visit after the won garage has been collected.', start)
helpers = source[start:end]
start = source.index('local function LostFoundLooksLikeUUID(')
end = source.index('local function StartLostFoundUnloader(', start)
checker = source[start:end]

harness = r'''
local vm={}
local function vector(x,y,z) return setmetatable({X=x,Y=y,Z=z},vm) end
function vm.__add(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end
function vm.__sub(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end
function vm.__index(a,key) if key=='Magnitude' then return math.sqrt(a.X*a.X+a.Y*a.Y+a.Z*a.Z) end end
local fm={}
function fm.__add(a,b) return setmetatable({Position=a.Position+b},fm) end
local function frame(x) return setmetatable({Position=vector(x,0,0)},fm) end
local Vector3={new=vector}
local GUID='11111111-1111-1111-1111-111111111111'
local function fixture(options)
 options=options or {}
 local now,jobs=0,{}
 local os={clock=function() return now end}
 local task={}
 function task.wait(seconds) return coroutine.yield(seconds or .01) end
 function task.spawn(fn,...)
  local args=table.pack(...)
  local job={at=now,thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)}
  table.insert(jobs,job);return job
 end
 local function advance(seconds)
  local untilAt=now+seconds;local steps=0
  while true do
   table.sort(jobs,function(a,b) return a.at<b.at end)
   local job=jobs[1];if not job or job.at>untilAt then break end
   table.remove(jobs,1);now=job.at
   local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
   if coroutine.status(job.thread)~='dead' then job.at=now+math.max(.001,delay or .01);table.insert(jobs,job) end
   steps+=1;assert(steps<10000,'scheduler did not settle')
  end
  now=untilAt
 end
 local methods={}
 local function node(name,class,parent)
  local result=setmetatable({Name=name,ClassName=class,Parent=parent,children={}}, {__index=methods})
  if parent then table.insert(parent.children,result) end
  return result
 end
 function methods:IsA(class) return self.ClassName==class or class=='BasePart' and self.ClassName=='Part' end
 function methods:GetChildren() return self.children end
 function methods:FindFirstChild(name,recursive)
  for _,child in ipairs(self.children) do if child.Name==name then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChild(name,true);if found then return found end end end
 end
 function methods:FindFirstChildWhichIsA(class,recursive)
  for _,child in ipairs(self.children) do if child:IsA(class) then return child end end
  if recursive then for _,child in ipairs(self.children) do local found=child:FindFirstChildWhichIsA(class,true);if found then return found end end end
 end
 local workspace=node('Workspace','Workspace')
 local areas=node('Areas','Folder',workspace)
 for i,name in ipairs({'Selected Area','Manual Auction Area','Changed Area'}) do
  local area=node(name,'Folder',areas)
  local box=node('Lost and Found Box','Part',area)
  box.CFrame=frame(i*100);box.Position=box.CFrame.Position
  node('LostFoundPrompt','ProximityPrompt',box)
 end
 local moves={}
 local root=setmetatable({_cf=frame(0)}, {
  __index=function(self,key) return key=='Position' and self._cf.Position or key=='CFrame' and self._cf end,
  __newindex=function(self,key,value) if key=='CFrame' then rawset(self,'_cf',value);table.insert(moves,value.Position) else rawset(self,key,value) end end,
 })
 local State={Farming=options.farming==true,AutoPickupWonItems=options.pickup~=false,
  LostFoundUnloader=options.enabled~=false,SelectedArea='Selected Area'}
 local RunIds={LostFound=1,Farming=1}
 local HubDestroyed=false
 local ownsItems=false
 local ThisHubInstance={IndexAuctionSerial=1,PickupOwnsItems=function() return ownsItems end}
 local function GetRoot() return root end
 local queries,claims,notices={},{},{}
 local delay=0
 local GetLostItems={InvokeServer=function(_,area)
  table.insert(queries,area)
  if delay>0 then task.wait(delay) end
  return {GUID}
 end}
 local ClaimLostItem={InvokeServer=function(_,area,id) table.insert(claims,{area=area,id=id});return true end}
 local function Notify(...) table.insert(notices,table.pack(...)) end
 __HELPERS__
 __CHECKER__
 return {state=State,runIds=RunIds,hub=ThisHubInstance,queries=queries,claims=claims,moves=moves,
  teleport=TeleportToSelectedLostFound,check=function() task.spawn(CheckLostAndFound,RunIds.LostFound) end,
  advance=advance,setDelay=function(value) delay=value end,setOwns=function(value) ownsItems=value end,
  destroy=function() HubDestroyed=true end}
end
local count=0
local function test(name,callback) callback();count+=1;print('PASS '..name) end

test('manual auction box visit uses captured area with Farming off',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true))
 f.check();f.advance(.1)
 assert(#f.moves==1 and f.moves[1].X==200)
 assert(f.queries[1]=='Manual Auction Area' and f.claims[1].area=='Manual Auction Area')
 assert(f.state.SelectedArea=='Selected Area' and not f.state.Farming)
end)
test('no explicit visit preserves selected-area checks without movement',function()
 local f=fixture();f.check();f.advance(.1)
 assert(f.queries[1]=='Selected Area' and #f.claims==1 and #f.moves==0)
end)
test('failed box visit cannot change the target area',function()
 local f=fixture();assert(not f.teleport('Unavailable Area',true));f.check();f.advance(.1)
 assert(f.queries[1]=='Selected Area' and #f.moves==0 and not f.hub.LostFoundDestination)
end)
test('Lost Found off cannot teleport or claim',function()
 local f=fixture({enabled=false});assert(not f.teleport('Manual Auction Area',true))
 f.check();f.advance(.1);assert(#f.queries==0 and #f.claims==0 and #f.moves==0)
end)
test('pickup toggle is not required for an explicit manual Lost Found visit',function()
 local f=fixture({pickup=false});assert(f.teleport('Manual Auction Area',true))
 f.check();f.advance(.1);assert(f.claims[1].area=='Manual Auction Area')
end)
test('selection change expires a captured visit',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.state.SelectedArea='Changed Area'
 f.check();f.advance(.1);assert(f.queries[1]=='Changed Area' and not f.hub.LostFoundDestination)
end)
test('new auction expires a captured visit',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.hub.IndexAuctionSerial=2
 f.check();f.advance(.1);assert(f.queries[1]=='Selected Area' and not f.hub.LostFoundDestination)
end)
test('Lost Found toggle restart expires a captured visit',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.runIds.LostFound=2
 f.check();f.advance(.1);assert(f.queries[1]=='Selected Area' and not f.hub.LostFoundDestination)
end)
test('slow visit query still claims correct area after collection has settled',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.setDelay(1)
 f.check();f.advance(.6);assert(#f.claims==0)
 f.advance(.5);assert(#f.claims==1 and f.claims[1].area=='Manual Auction Area')
end)
test('changed selection while query yields prevents stale claims',function()
 local f=fixture();assert(f.teleport('Manual Auction Area',true));f.setDelay(.5)
 f.check();f.advance(.1);f.state.SelectedArea='Changed Area';f.advance(.5)
 assert(#f.queries==1 and #f.claims==0)
end)
test('new captured destination prevents old selected-area query from claiming',function()
 local f=fixture();f.setDelay(.5);f.check();f.advance(.1)
 assert(f.teleport('Manual Auction Area',true));f.advance(.5);assert(#f.claims==0)
 f.check();f.advance(.6);assert(#f.claims==1 and f.claims[1].area=='Manual Auction Area')
end)
test('pickup ownership prevents fetching and also cancels in-flight claim eligibility',function()
 local f=fixture();f.setOwns(true);f.check();f.advance(.1);assert(#f.queries==0)
 f.setOwns(false);f.setDelay(.5);f.check();f.advance(.1);f.setOwns(true);f.advance(.5)
 assert(#f.queries==1 and #f.claims==0)
end)
test('unload trip holds Lost Found teleport',function()
 local f=fixture();f.hub.UnloadBusy=true
 assert(not f.teleport('Manual Auction Area',true) and #f.moves==0)
 f.hub.UnloadBusy=false;assert(f.teleport('Manual Auction Area',true))
end)
print('PASS '..count..' Lost & Found visit groups')
'''.replace('__HELPERS__', helpers).replace('__CHECKER__', checker)
with tempfile.TemporaryDirectory(prefix='syndicate-lostfound-') as directory:
    path = Path(directory) / 'lostfound.lua'
    path.write_text(harness)
    subprocess.run([luau, str(path)], check=True)
