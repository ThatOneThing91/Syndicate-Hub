"""Exercise effective auction UI visibility and confirmed-win completion.

python tests/test_auction_panel_visibility.py /path/to/luau [--decoded source.lua]
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if len(sys.argv) > 2:
    assert sys.argv[2] == '--decoded' and len(sys.argv) == 4
    source = Path(sys.argv[3]).read_text()
else:
    wrapper = (ROOT / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((b-key[i % len(key)]-(i+1) % 251) % 256 for i, b in enumerate(raw)).decode()


def block(start, end):
    first = source.index(start)
    return source[first:source.index(end, first+len(start))]


ui_start = 'ThisHubInstance.AuctionGuiVisible = function(' if 'ThisHubInstance.AuctionGuiVisible = function(' in source else 'local function GetAuctionContainer()'
ui = block(ui_start, 'local AuctionEvents = ReplicatedStorage')
completion = block('ThisHubInstance.HasCompletedAuction = function(', '\ndo\n    -- Only one source can finish an auction.')
harness = r'''
local function node(class,name,parent)
 local object={ClassName=class,Name=name,Parent=parent,children={},Visible=true,Enabled=true,Active=true}
 if parent then table.insert(parent.children,object) end
 function object:IsA(kind)
  return kind==self.ClassName or kind=='GuiObject' and (self.ClassName=='Frame' or self.ClassName=='TextButton')
   or kind=='GuiButton' and self.ClassName=='TextButton'
 end
 function object:FindFirstChild(wanted,recursive)
  for _,child in ipairs(self.children) do
   if child.Parent==self and child.Name==wanted then return child end
   if child.Parent==self and recursive then local found=child:FindFirstChild(wanted,true);if found then return found end end
  end
 end
 return object
end
local function fixture(options)
 options=options or {}
 local LocalPlayer=node('Player','TestPlayer')
 local playerGui=node('PlayerGui','PlayerGui',LocalPlayer)
 local ui=node(options.controllerClass or 'ScreenGui','UIControllerGui',playerGui)
 local container=node('Frame','AuctionBiddingContainer',ui)
 local buttonParent=node('Frame','Controls',container)
 local button=node('TextButton','BidButton',buttonParent)
 ui.AbsolutePosition={X=0,Y=36};ui.AbsoluteSize={X=1024,Y=700}
 container.AbsolutePosition={X=100,Y=400};container.AbsoluteSize={X=500,Y=200}
 buttonParent.AbsolutePosition={X=100,Y=400};buttonParent.AbsoluteSize={X=500,Y=200}
 button.AbsolutePosition={X=150,Y=450};button.AbsoluteSize={X=100,Y=50}
 local garage={Name='Admin Storage Unit 1'}
 local HubDestroyed=false
 local State={Farming=false,AutoPickupWonItems=true,LostFoundUnloader=false}
 local ThisHubInstance={IndexAuctionSerial=1,ActiveAuctionAreaOpen=true,ActiveAuctionAreaGarage=garage}
 local FarmingCurrentGarage=garage
 local pickupBegins=0
 function ThisHubInstance.ReleasePickupHandoff(g,serial,outcome)
  assert(g==garage and serial==1 and outcome=='won')
 end
 function ThisHubInstance.BeginWonPickup(g,serial)
  assert(g==garage and serial==1);pickupBegins+=1
 end
'''+ui+completion+r'''
 return {player=LocalPlayer,playerGui=playerGui,ui=ui,container=container,buttonParent=buttonParent,button=button,
  garage=garage,hub=ThisHubInstance,get=GetAuctionContainer,open=AuctionIsOpen,bid=GetBidButton,
  confirm=function() ThisHubInstance.PendingAuctionCompletion={garage=garage,serial=1} end,
  begins=function() return pickupBegins end}
end
local count=0
local function test(name,body) body();count+=1;print('PASS '..name) end

test('visible bidding blocks confirmed completion until hidden',function()
 local f=fixture()
 assert(f.get()==f.container and f.open() and f.bid()==f.button)
 f.confirm()
 assert(not f.hub.HasCompletedAuction() and f.begins()==0 and f.open(),'visible bidding completed early')
 f.container.Visible=false
 assert(f.hub.HasCompletedAuction() and f.begins()==1 and not f.open() and f.bid()==nil)
 assert(f.hub.HasCompletedAuction() and f.begins()==1,'duplicate completion started pickup twice')
end)

test('hidden controller frame resolves pending win with raw child Visible true',function()
 local f=fixture({controllerClass='Frame'})
 f.confirm();f.ui.Visible=false
 assert(f.container.Visible,'fixture must keep raw child visible')
 assert(f.get()==nil,'hidden parent still exposes auction panel')
 assert(f.hub.HasCompletedAuction() and f.begins()==1,'hidden parent stranded confirmed Admin win')
end)

test('disabled controller screen resolves pending win with raw child Visible true',function()
 local f=fixture()
 f.confirm();f.ui.Enabled=false
 assert(f.container.Visible and f.get()==nil,'disabled ScreenGui still exposes child')
 assert(f.hub.HasCompletedAuction() and f.begins()==1,'disabled screen stranded confirmed Admin win')
end)

test('a confirmed win completes after the visible panel slides fully below the screen',function()
 local f=fixture();f.confirm()
 f.container.AbsolutePosition={X=100,Y=700}
 assert(f.get()==f.container and not f.hub.HasCompletedAuction(),'partially visible countdown completed early')
 f.container.AbsolutePosition={X=100,Y=736}
 assert(f.container.Visible and f.ui.Enabled,'slide must not toggle visibility')
 assert(f.get()==nil and f.bid()==nil,'offscreen panel is still treated as active')
 assert(f.hub.HasCompletedAuction() and f.begins()==1,'offscreen panel stranded confirmed win')
end)

test('screen bounds include safe-area origin and all four edges',function()
 for _,position in ipairs({{X=-500,Y=100},{X=1024,Y=100},{X=100,Y=-164},{X=100,Y=736}}) do
  local f=fixture();f.container.AbsolutePosition=position
  assert(f.get()==nil and not f.hub.HasCompletedAuction() and f.begins()==0,'offscreen UI invented a win')
 end
 local f=fixture();f.container.AbsolutePosition={X=100,Y=-163}
 assert(f.get()==f.container,'one pixel inside the inset screen must remain visible')
 f.container.AbsolutePosition={X=100,Y=735};assert(f.get()==f.container)
 f.ui.AbsoluteSize={X=1024,Y=650};assert(f.get()==nil,'resized screen retained stale geometry')
end)

test('only clipping ancestors hide an otherwise onscreen bidding panel',function()
 local f=fixture({controllerClass='Frame'})
 local clip=f.ui
 clip.AbsolutePosition={X=0,Y=36};clip.AbsoluteSize={X=80,Y=700}
 assert(f.get()==f.container,'unclipped parent bounds hid its protruding child')
 clip.ClipsDescendants=true;assert(f.get()==nil,'fully clipped panel was considered visible')
 clip.AbsoluteSize.X=101;assert(f.get()==f.container,'partially clipped panel must block completion')
end)

test('unknown zero-size and rotated geometry cannot prove that a countdown ended',function()
 for _,mode in ipairs({'missing','zero','rotated'}) do
  local f=fixture();f.confirm();f.container.AbsolutePosition={X=100,Y=900}
  if mode=='missing' then f.container.AbsoluteSize=nil
  elseif mode=='zero' then f.container.AbsoluteSize={X=0,Y=0}
  else f.container.AbsoluteRotation=45 end
  assert(f.get()==f.container and not f.hub.HasCompletedAuction() and f.begins()==0)
 end
end)

test('hidden UI alone cannot invent a win',function()
 for _,mode in ipairs({'container','controller','screen'}) do
  local f=fixture({controllerClass=mode=='controller' and 'Frame' or 'ScreenGui'})
  if mode=='container' then f.container.Visible=false elseif mode=='controller' then f.ui.Visible=false else f.ui.Enabled=false end
  assert(f.get()==nil and not f.open() and f.bid()==nil)
  assert(not f.hub.HasCompletedAuction() and f.begins()==0,'hidden UI invented own-win proof')
 end
end)

test('hidden bid-button ancestors suppress bids without hiding active countdown',function()
 local f=fixture()
 f.buttonParent.Visible=false
 assert(f.get()==f.container and f.open(),'controls visibility hid the whole auction')
 assert(f.bid()==nil,'hidden Controls still exposed its bid button')
 f.buttonParent.Visible=true;assert(f.bid()==f.button)
 f.button.Visible=false;assert(f.bid()==nil)
 f.button.Visible=true;f.button.Active=false;assert(f.bid()==nil)
end)

test('missing detached and replaced UI never returns cached nodes',function()
 local f=fixture()
 f.ui.Parent=nil;assert(f.get()==nil and f.bid()==nil)
 local replacement=node('ScreenGui','UIControllerGui',f.playerGui)
 local container=node('Frame','AuctionBiddingContainer',replacement)
 local button=node('TextButton','BidButton',container)
 assert(f.get()==container and f.bid()==button)
 container.Parent=nil;assert(f.get()==nil)
 f.playerGui.Parent=nil;assert(f.get()==nil)
end)

test('visibility helper rejects detached or unrelated ancestry and supports default PlayerGui',function()
 local f=fixture()
 assert(f.hub.AuctionGuiVisible(f.container))
 assert(not f.hub.AuctionGuiVisible(nil))
 local other=node('PlayerGui','Other')
 assert(not f.hub.AuctionGuiVisible(f.container,other))
 f.container.Parent=nil;assert(not f.hub.AuctionGuiVisible(f.container))
end)

print('PASS '..count..' auction panel visibility groups')
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'auction-panel-visibility.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
