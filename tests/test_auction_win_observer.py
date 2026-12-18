"""Exercise the cached, context-bound AuctionWinBanner observer.

python tests/test_auction_win_observer.py /path/to/luau [--decoded /path/to/source.lua]
python tests/test_auction_win_observer.py /path/to/luau --snippet /path/to/observer.lua
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) > 2 and sys.argv[2] in ('--decoded', '--snippet'):
    source = Path(sys.argv[3]).read_text()
else:
    wrapper = (Path(__file__).resolve().parents[1] / 'StorageHunters').read_text()
    encoded = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((value-key[i % len(key)]-(i+1) % 251) % 256 for i, value in enumerate(encoded)).decode()
start = source.index('-- Auction win banner observer:')
observer = source[start:source.index('-- End auction win banner observer.', start)]
visibility = ''
if 'ThisHubInstance.AuctionGuiVisible = function(' in source:
    start = source.index('ThisHubInstance.AuctionGuiVisible = function(')
    visibility = source[start:source.index('local function GetAuctionContainer()', start)]

harness = r'''
local function signal()
 local result={connections={}}
 function result:Connect(callback)
  local connection={Connected=true,callback=callback}
  function connection:Disconnect() self.Connected=false end
  table.insert(self.connections,connection);return connection
 end
 function result:Fire(...)
  for _,connection in ipairs(table.clone(self.connections)) do
   if connection.Connected then connection.callback(...) end
  end
 end
 function result:count()
  local n=0;for _,connection in ipairs(self.connections) do if connection.Connected then n+=1 end end
  return n
 end
 return result
end
local function fixture(options)
 options=options or {}
 local reads,scans=0,0
 local methods={}
 local function node(name,class,parent)
  local object=setmetatable({Name=name,ClassName=class,Parent=parent,Visible=true,Enabled=true,
   children={},DescendantAdded=signal(),DescendantRemoving=signal()},{__index=methods})
  if parent then table.insert(parent.children,object) end
  return object
 end
 function methods:IsA(class)
  return self.ClassName==class or class=='GuiObject' and (self.ClassName=='Frame' or self.ClassName=='TextLabel')
 end
 function methods:FindFirstChild(name)
  reads+=1
  for _,child in ipairs(self.children) do if child.Name==name then return child end end
 end
 function methods:GetDescendants()
  scans+=1;local all={}
  local function visit(parent)
   for _,child in ipairs(parent.children) do table.insert(all,child);visit(child) end
  end
  visit(self);return all
 end
 local player=node('Player','Player')
 local gui=node('PlayerGui','PlayerGui',player)
 local controller=node('UIControllerGui','ScreenGui',gui)
 local holder=node('Results','Frame',controller)
 local banner=node('AuctionWinBanner','Frame',holder);banner.Visible=options.visible==true
 local unrelated=node('OtherAuctionWinBanner','Frame',holder);unrelated.Visible=false
 local garage={Name='Admin Storage Unit 1'}
 local State={AutoPickupWonItems=options.pickup~=false,LostFoundUnloader=options.lostFound==true}
 local HubDestroyed=false
 local calls={}
 local ThisHubInstance={IndexAuctionSerial=1,ActiveAuctionAreaOpen=true,ActiveAuctionAreaGarage=garage}
 ThisHubInstance.ObserveAuctionCompletion=function(kind,which)
  table.insert(calls,{kind=kind,garage=which,serial=ThisHubInstance.IndexAuctionSerial})
 end
 local LocalPlayer=player
'''+visibility+observer+r'''
 return {hub=ThisHubInstance,state=State,garage=garage,controller=controller,holder=holder,banner=banner,
  unrelated=unrelated,calls=calls,observe=ThisHubInstance.ObserveAuctionWinUI,
  counts=function() return reads,scans end,
  destroy=function() HubDestroyed=true end,
  close=function() ThisHubInstance.ActiveAuctionAreaOpen=false;ThisHubInstance.ActiveAuctionAreaGarage=nil
   ThisHubInstance.ClosedAuctionContext={serial=ThisHubInstance.IndexAuctionSerial,garage=garage} end,
  rebuild=function(visible)
   controller.Parent=nil;table.clear(gui.children)
   local replacement=node('UIControllerGui','ScreenGui',gui)
   local fresh=node('AuctionWinBanner','Frame',replacement);fresh.Visible=visible
   return replacement,fresh
  end,
  add=function(name,visible)
   local object=node(name,'Frame',holder);object.Visible=visible
   controller.DescendantAdded:Fire(object);return object
  end,
  remove=function(object)
   controller.DescendantRemoving:Fire(object);object.Parent=nil
  end}
end
local cases=0
local function test(name,fn) fn();cases+=1;print('PASS '..name) end

test('disabled observer avoids all UI reads and scans',function()
 local f=fixture({pickup=false})
 for _=1,100 do assert(not f.observe()) end
 local reads,scans=f.counts();assert(reads==0 and scans==0)
 assert(f.controller.DescendantAdded:count()==0)
end)
test('fresh banner confirms exact current garage once with either consumer',function()
 for _,options in ipairs({{}, {pickup=false,lostFound=true}}) do
  local f=fixture(options);f.observe();f.banner.Visible=true
  assert(f.observe() and #f.calls==1)
  assert(f.calls[1].kind=='banner' and f.calls[1].garage==f.garage and f.calls[1].serial==1)
  for _=1,100 do assert(not f.observe()) end
  f.banner.Visible=false;f.observe();f.banner.Visible=true;assert(not f.observe())
  local _,scans=f.counts();assert(scans==1,'polling rescanned descendants')
 end
end)
test('already visible banner is suppressed on initial or late enable',function()
 for _,disabled in ipairs({false,true}) do
  local f=fixture({visible=true,pickup=not disabled});f.observe()
  f.state.AutoPickupWonItems=true;assert(not f.observe() and #f.calls==0)
  f.banner.Visible=false;f.observe();f.banner.Visible=true
  assert(f.observe() and #f.calls==1)
 end
end)
test('missing controller and absent named banner remain harmless',function()
 local f=fixture();f.controller.Name='Unavailable'
 for _=1,10 do assert(not f.observe()) end
 local _,scans=f.counts();assert(scans==0 and #f.calls==0)
 f.controller.Name='UIControllerGui';f.banner.Name='Unrelated'
 for _=1,10 do assert(not f.observe()) end
 _,scans=f.counts();assert(scans==1 and #f.calls==0)
end)
test('new serial cannot inherit visible or unobserved old banner edge',function()
 local f=fixture();f.observe();f.banner.Visible=true;f.observe()
 f.hub.IndexAuctionSerial=2;f.hub.ActiveAuctionAreaGarage={Name='Admin Storage Unit 2'}
 assert(not f.observe() and #f.calls==1)
 f.banner.Visible=false;f.observe();f.banner.Visible=true
 assert(f.observe() and #f.calls==2 and f.calls[2].serial==2)
 local pending=fixture();pending.observe();pending.banner.Visible=true
 pending.hub.IndexAuctionSerial=2
 assert(not pending.observe() and #pending.calls==0,'edge crossed serial boundary')
end)
test('closed context is accepted but missing or different context is not',function()
 local f=fixture();f.observe();f.close();f.observe();f.banner.Visible=true
 assert(f.observe() and f.calls[1].garage==f.garage)
 local missing=fixture();missing.hub.ActiveAuctionAreaOpen=false;missing.observe()
 missing.banner.Visible=true;assert(not missing.observe() and #missing.calls==0)
 local changed=fixture();changed.observe();changed.banner.Visible=true
 changed.hub.ActiveAuctionAreaGarage={Name='Another Garage'}
 assert(not changed.observe() and #changed.calls==0)
end)
test('hidden ancestors and disabled screen suppress banner visibility',function()
 for _,property in ipairs({'holder','controller'}) do
  local f=fixture();f.observe()
  if property=='holder' then f.holder.Visible=false else f.controller.Enabled=false end
  f.banner.Visible=true;assert(not f.observe() and #f.calls==0)
  f.banner.Visible=false;f.observe()
  f.holder.Visible=true;f.controller.Enabled=true;f.banner.Visible=true
  assert(f.observe() and #f.calls==1)
 end
end)
test('a banner sliding onscreen with Visible unchanged creates one fresh win edge',function()
 local f=fixture({visible=true})
 f.controller.AbsolutePosition={X=0,Y=36};f.controller.AbsoluteSize={X=1024,Y=700}
 f.banner.AbsolutePosition={X=100,Y=736};f.banner.AbsoluteSize={X=500,Y=100}
 assert(not f.observe() and #f.calls==0,'offscreen initial banner was treated as visible')
 f.banner.AbsolutePosition.Y=400
 assert(f.banner.Visible and f.observe() and #f.calls==1,'onscreen animation failed to confirm current win')
 assert(f.calls[1].garage==f.garage and f.calls[1].serial==1)
 f.banner.AbsolutePosition.Y=736;assert(not f.observe())
 f.banner.AbsolutePosition.Y=400;assert(not f.observe() and #f.calls==1,'animation duplicated win')
 local _,scans=f.counts();assert(scans==1,'geometry polling rescanned the GUI')
end)
test('a fully clipped banner cannot confirm a win before entering its clipping region',function()
 local f=fixture({visible=true})
 f.holder.ClipsDescendants=true
 f.holder.AbsolutePosition={X=0,Y=0};f.holder.AbsoluteSize={X=100,Y=100}
 f.banner.AbsolutePosition={X=120,Y=0};f.banner.AbsoluteSize={X=200,Y=100}
 assert(not f.observe() and #f.calls==0)
 f.banner.AbsolutePosition.X=90
 assert(f.observe() and #f.calls==1,'partially visible banner did not create edge')
end)
test('exact name and dynamic tree changes avoid rescanning',function()
 local f=fixture();f.observe();f.unrelated.Visible=true
 assert(not f.observe());local added=f.add('AuctionWinBanner',false)
 added.Visible=true;assert(f.observe() and #f.calls==1)
 f.remove(added);f.hub.IndexAuctionSerial=2;f.observe();added.Visible=true
 assert(not f.observe() and #f.calls==1)
 local _,scans=f.counts();assert(scans==1)
 local fresh=fixture();fresh.observe();fresh.add('AuctionWinBanner',true)
 assert(fresh.observe() and #fresh.calls==1,'new visible banner insertion was missed')
end)
test('rebuild disconnects old tree and suppresses existing visible replacement',function()
 local f=fixture();f.observe();local controller,banner=f.rebuild(true)
 assert(not f.observe() and #f.calls==0)
 assert(f.controller.DescendantAdded:count()==0 and f.controller.DescendantRemoving:count()==0)
 assert(controller.DescendantAdded:count()==1 and controller.DescendantRemoving:count()==1)
 banner.Visible=false;f.observe();banner.Visible=true;assert(f.observe())
 local _,scans=f.counts();assert(scans==2)
end)
test('disable and destruction tear down bindings and reject later callbacks',function()
 for _,mode in ipairs({'disable','destroy'}) do
  local f=fixture();f.observe()
  if mode=='disable' then f.state.AutoPickupWonItems=false else f.destroy() end
  assert(not f.observe())
  assert(f.controller.DescendantAdded:count()==0 and f.controller.DescendantRemoving:count()==0)
  f.add('AuctionWinBanner',true);f.banner.Visible=true;assert(not f.observe() and #f.calls==0)
 end
end)
print('PASS '..cases..' AuctionWinBanner observer groups')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'auction-win-observer.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
