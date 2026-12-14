"""Exercise the actual phone-performance UI gates and cleanup ownership.

python tests/test_phone_performance_ui.py /path/to/luau [protected-build]
python tests/test_phone_performance_ui.py /path/to/luau --decoded /path/to/source.lua

Roblox objects and scheduling are mocked; the mode controls, animation gate,
preview cleanup, layout, grading scheduler and Thanksgiving demand worker
are extracted from the candidate rather than reimplemented in the tests.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile


luau = sys.argv[1]
if len(sys.argv) > 2 and sys.argv[2] == "--decoded":
    source = Path(sys.argv[3]).read_text()
else:
    build = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "StorageHunters"
    wrapper = build.read_text()
    encoded = base64.b64decode("".join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b"SYNDICATE40"
    source = bytes((byte - key[i % len(key)] - (i + 1) % 251) % 256 for i, byte in enumerate(encoded)).decode()


def block(start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


mode_init = block("local performanceMode=", "\nlocal toggleDraws")
mode_setter = block("local function setPerformanceMode(value)", "\n-- Bright aurora")
appearance_controls = block("toggle(appearance,'Animated sky'", "\nlocal closePrompt")
mode_control = next(line for line in source.splitlines() if line.startswith("toggle(settings,'Performance Mode'"))
animation = block("local elapsed,accumulator=0,0", "\n-- Drag freely;")
tint = block("local function tint(", "\nlocal function frame")
preview = block(" local preview,summaryLabel,previewScroll,previewEmpty", "\n if isQuickSell then\n  preview=newBlock")
captions = block(" local function refreshFilterCaptions()", "\n local function newBlock")
layout = block(" layoutFilter=function(width)", "\n table.insert(resizeHooks,layoutFilter)")
preview_due = block(" local reading=false\n local inventoryReadAt, inventoryReadRevision", "\n local function readInventorySnapshot")
grading = block("  local lastGradingDisplayAt=", "\n end\n\n if isQuickSell then\n  section(target,'QUICK SELL HELPERS')")
legacy_demand = block("    ThisHubInstance.NeedsThanksgivingTarget = function()", "\n    local function CopyList")
thanksgiving = block(" local function thanksgivingTargetNeeded()", "\n section(event,'PARADE FLOAT')")

signal_mock = r'''
local function signal()
 local listeners={}
 local result={}
 function result:Connect(callback)
  local connection={Connected=true}
  function connection:Disconnect() self.Connected=false end
  listeners[#listeners+1]={connection=connection,callback=callback}
  return connection
 end
 function result:Fire(...)
  local snapshot=table.clone(listeners)
  for _,entry in ipairs(snapshot) do
   if entry.connection.Connected then entry.callback(...) end
  end
 end
 return result
end
'''

dimension_mock = r'''
local UDim2={
 new=function(xs,xo,ys,yo) return {X={Scale=xs,Offset=xo},Y={Scale=ys,Offset=yo}} end,
 fromOffset=function(x,y) return {X={Scale=0,Offset=x},Y={Scale=0,Offset=y}} end,
 fromScale=function(x,y) return {X={Scale=x,Offset=0},Y={Scale=y,Offset=0}} end,
}
local Vector2={new=function(x,y) return {X=x,Y=y} end}
'''

harnesses = {}
harnesses["mode-preferences"] = r'''
local function make(saved)
 local backendEnv={__SyndicatePerformanceMode=saved}
 local Backend={}
''' + mode_init + r'''
 local animatedSky,showStars=true,true
 local sky={Visible=not performanceMode}
 local starLayer={Visible=showStars}
 local callbacks,defaults={},{}
 local appearance,settings={},{}
 local function toggle(_,name,description,default,callback)
  defaults[name]=default;callbacks[name]=callback
 end
''' + mode_setter + "\n" + appearance_controls + "\n" + mode_control + r'''
 return {
  mode=function(value) callbacks['Performance Mode'](value) end,
  sky=function(value) callbacks['Animated sky'](value) end,
  stars=function(value) callbacks['Pixel stars'](value) end,
  snapshot=function()
   return {
    mode=performanceMode,skyVisible=sky.Visible,starsVisible=starLayer.Visible,
    animated=animatedSky,stars=showStars,saved=backendEnv.__SyndicatePerformanceMode,
    backend=Backend.PerformanceModeEnabled,default=defaults['Performance Mode'],
   }
  end,
 }
end
local e=make(nil)
local s=e.snapshot()
assert(not s.mode and not s.default and s.skyVisible and not s.backend,'fresh mode must be off')
e.mode(true);s=e.snapshot()
assert(s.mode and not s.skyVisible and s.animated and s.stars and s.backend and s.saved,
 'mode must hide decoration without replacing appearance preferences')
e.sky(false);e.stars(false);e.mode(false);s=e.snapshot()
assert(not s.mode and s.skyVisible and not s.animated and not s.stars and not s.starsVisible,
 'turning mode off must honor appearance changes made while it was on')
assert(not s.saved and not s.backend)
e.sky(true);e.stars(true);e.mode(true);e.mode(false);s=e.snapshot()
assert(s.animated and s.stars and s.starsVisible,'on/off must preserve enabled appearance')
s=make(true).snapshot()
assert(s.mode and s.default and not s.skyVisible and s.backend,'same-session preference must load')
assert(not make('true').snapshot().mode,'only a boolean preference enables mode')
print('PASS mode defaults, same-session preference, backend sync and appearance restoration')
'''

harnesses["animation-visibility"] = dimension_mock + r'''
local writes=0
local function tracked()
 local values={}
 return setmetatable({},{
  __index=values,
  __newindex=function(_,key,value) writes+=1;values[key]=value end,
 })
end
local root={Visible=false}
local gui={Enabled=true}
local animatedSky,showStars,performanceMode=true,true,false
local dust,stars,nebulae={},{},{}
local meteor,skyGradient=tracked(),tracked()
local heartbeat
local RunService={Heartbeat={}}
local function connect(_,callback) heartbeat=callback end
''' + animation + r'''
heartbeat(.1);assert(writes==0,'minimized sky must do no decorative writes')
root.Visible=true;gui.Enabled=false;heartbeat(.1);assert(writes==0,'disabled GUI must not animate')
gui.Enabled=true;performanceMode=true;heartbeat(.1);assert(writes==0,'performance mode must not animate')
performanceMode=false;animatedSky=false;heartbeat(.1);assert(writes==0,'appearance preference must still work')
animatedSky=true;heartbeat(.01);assert(writes==0,'normal mode must retain the animation rate cap')
heartbeat(.05);assert(writes>0,'normal visible appearance must resume animation')
print('PASS minimized, disabled, performance-mode and appearance animation gates')
'''

harnesses["preview-ownership"] = signal_mock + dimension_mock + r'''
local accent='purple'
local themes,connections={},{}
local gui={Destroying=signal()}
local created=0
local function node(host,props)
 created+=1
 local result=table.clone(props or {})
 result.Parent=host;result.children={};result.Activated=signal()
 if host and host.children then host.children[#host.children+1]=result end
 function result:Destroy()
  for _,child in ipairs(self.children) do child:Destroy() end
  self.Parent=nil
 end
 return result
end
local function frame(host,props) return node(host,props) end
local function label(host,text,props) local result=node(host,props);result.Text=text;return result end
local function button(host,text,props) return label(host,text,props) end
local function make(_,props,host) return node(host,props) end
local function connect(event,callback)
 local c=event:Connect(callback);connections[#connections+1]=c;return c
end
local Color3={fromRGB=function(...) return {...} end}
local Enum={TextTruncate={AtEnd='end'},TextXAlignment={Right='right'}}
local UDim={new=function(scale,offset) return {Scale=scale,Offset=offset} end}
local isQuickSell=true
local results={}
local manualSaleExclusions={}
''' + tint + preview + r'''
previewScroll={CanvasPosition=Vector2.new(0,0),AbsoluteSize={Y=80}}
previewEmpty={Size=UDim2.fromOffset(100,46)}
local untouched={}
tint(untouched,'TextColor3')
local untouchedConnection=signal():Connect(function() end)
connections[#connections+1]=untouchedConnection
local stale={}
for revision=1,50 do
 results={}
 for i=1,3 do
  results[i]={guid=tostring(revision)..'-'..i,name='Item '..i,value=i*10,rarity='Rare',mutations='Gold',status='Would sell'}
 end
 for _,connection in ipairs(previewConnections) do stale[#stale+1]=connection end
 showResults()
 assert(#previewRows==3 and #previewConnections==3,'current rows must own exactly their callbacks')
 assert(#themes==4 and #connections==1,'rebuilds must not accumulate global theme or connection entries')
 local createdBefore=created
 local first=previewRows[1]
 showResults()
 assert(created==createdBefore and previewRows[1]==first,'unchanged results must reuse the current preview')
end
for _,connection in ipairs(stale) do assert(not connection.Connected,'old preview callbacks must disconnect') end
local remove
for _,child in ipairs(previewRows[1].children) do if child.Text=='×' then remove=child end end
assert(remove,'manual exclusion button must be present')
remove.Activated:Fire()
assert(manualSaleExclusions['50-1'] and #previewRows==2 and #themes==3,'manual exclusion must rebuild safely')
gui.Destroying:Fire()
assert(#previewRows==0 and #previewConnections==0 and #themes==1,'teardown must release all preview ownership')
assert(themes[1][1]==untouched and untouchedConnection.Connected and #connections==1,
 'preview cleanup must preserve unrelated controls')
print('PASS repeated preview rebuilds, unchanged reuse, manual exclusion and scoped teardown')
'''

harnesses["layout-only"] = dimension_mock + r'''
local groups={'Mutations','Rarity'}
local settings={Selected={Mutations={gold=true},Rarity={}}}
local options={Mutations={{},{}},Rarity={{}}}
local paints=0
local blocks={}
for _,name in ipairs(groups) do
 blocks[name]={caption={},list={},content={},block={},grid={},expanded=false,
  buttons={{paint=function() paints+=1 end}}}
end
local accent='purple'
local introText,intro={},{}
local layoutWidth=0
local layoutFilter
local function refreshPreview() error('Layout-only resize must not reclassify inventory') end
''' + captions + layout + r'''
layoutFilter(500)
assert(layoutWidth==500 and blocks.Mutations.caption.Text=='+ Mutations  (1/2)')
assert(not blocks.Mutations.content.Visible and blocks.Mutations.block.Size.Y.Offset==52)
blocks.Mutations.expanded=true
layoutFilter(300)
assert(blocks.Mutations.content.Visible and blocks.Mutations.block.Size.Y.Offset==320)
assert(blocks.Mutations.caption.Text=='- Mutations  (1/2)')
assert(blocks.Mutations.grid.CellSize.X.Scale==1 and paints==4)
assert(intro.Size.Y.Offset==108)
print('PASS resize/expand updates layout and counts without inventory classification')
'''

harnesses["preview-read-gates"] = r'''
local Backend={InventoryRevision=1}
local target={Visible=true}
local root={Visible=true}
local gui={Enabled=true}
local performanceMode=false
''' + preview_due + r'''
inventoryReadAt=0;inventoryReadRevision=0
assert(not previewReadDue(1.99) and previewReadDue(2),'normal changed inventory cadence must remain')
root.Visible=false;assert(not previewReadDue(100))
root.Visible=true;target.Visible=false;assert(not previewReadDue(100))
target.Visible=true;gui.Enabled=false;assert(not previewReadDue(100))
gui.Enabled=true;reading=true;assert(not previewReadDue(100))
reading=false;performanceMode=true
assert(not previewReadDue(4.99) and previewReadDue(5),'performance mode may slow preview reads only')
inventoryReadRevision=1
assert(not previewReadDue(29.99) and previewReadDue(30),'unchanged preview fallback must still recover')
performanceMode=false
assert(not previewReadDue(14.99) and previewReadDue(15),'normal fallback must restore')
print('PASS preview visibility, concurrency, revision and mode-specific display cadence')
'''

harnesses["grading-display-only"] = r'''
local now=0
local os={clock=function() return now end}
local worker
local task={spawn=function(callback) worker=coroutine.create(callback) end,wait=coroutine.yield}
local gui={Parent=true,Enabled=true}
local root={Visible=false}
local active='Grading'
local performanceMode=true
local gradingMode='Grade Selected'
local gradingDesired=true
local matcherInstalled=false
local function gradingMatcher() return true end
local gradingStatus,gradingSlots,gradingLog={},{},{}
local calls={matcher=0,mode=0,enabled=0,snapshot=0}
local mode,enabled='Grade All',false
local controller={
 SetMatcher=function(_,fn) calls.matcher+=1;assert(fn==gradingMatcher) end,
 SetMode=function(_,value) calls.mode+=1;mode=value end,
 GetMode=function() return mode end,
 SetEnabled=function(_,value) calls.enabled+=1;enabled=value end,
 GetEnabled=function() return enabled end,
 GetSnapshot=function()
  calls.snapshot+=1;return {status='Working',slots='One slot',messages={'Current status'}}
 end,
}
local Backend={GradingController=controller}
''' + grading + r'''
local function tick(at)
 now=at
 local ok,delay=coroutine.resume(worker)
 assert(ok,delay)
 return delay
end
assert(tick(0)==1)
assert(calls.matcher==1 and mode=='Grade Selected' and enabled and calls.snapshot==0,
 'hidden display must not prevent matcher/mode/enabled synchronization')
gradingMode='Grade All';gradingDesired=false;tick(1)
assert(mode=='Grade All' and not enabled and calls.snapshot==0)
root.Visible=true;tick(2)
assert(calls.snapshot==1 and gradingStatus.Text=='Working' and gradingLog.Text=='Current status')
tick(3);assert(calls.snapshot==1,'performance display cadence must be reduced')
tick(5);assert(calls.snapshot==2)
performanceMode=false;tick(6);assert(calls.snapshot==3,'normal display cadence must restore')
gui.Enabled=false;gradingDesired=true;tick(7)
assert(enabled and calls.snapshot==3,'disabled display must still synchronize grading control')
gui.Parent=nil;tick(8);assert(coroutine.status(worker)=='dead')
print('PASS grading control remains synchronized while cosmetic snapshots are gated')
'''

harnesses["thanksgiving-demand"] = r'''
local ThisHubInstance={}
local QuickSell={AutoInventory=false,AutoRate=false}
local Gui={Enabled=false}
local Main={Visible=true}
local TestsPage={Visible=true}
''' + legacy_demand + r'''
assert(not ThisHubInstance.NeedsThanksgivingTarget())
Gui.Enabled=true;assert(ThisHubInstance.NeedsThanksgivingTarget())
TestsPage.Visible=false;assert(not ThisHubInstance.NeedsThanksgivingTarget())
for _,key in ipairs({'AutoInventory','AutoRate','Selling'}) do
 QuickSell[key]=true;assert(ThisHubInstance.NeedsThanksgivingTarget());QuickSell[key]=false
end
local Backend=ThisHubInstance
local event={Visible=false}
local root={Visible=false}
local gui={Parent=true,Enabled=true}
local autoFeed=false
local now=0
local os={clock=function() return now end}
local worker
local task={spawn=function(fn) worker=coroutine.create(fn) end,wait=coroutine.yield}
local reads=0
local function refreshThanksgivingTarget() reads+=1 end
''' + thanksgiving + r'''
local function tick(at)
 now=at;local ok,delay=coroutine.resume(worker);assert(ok,delay);return delay
end
for i=0,10 do assert(tick(i)==1) end
assert(reads==0,'OFF and minimized must not poll inventory for Thanksgiving')
root.Visible=true;event.Visible=true;tick(11);assert(reads==1)
tick(18);assert(reads==1);tick(19);assert(reads==2,'visible refresh cadence must remain bounded')
root.Visible=false;tick(20);assert(reads==2)
autoFeed=true;tick(21);assert(reads==3,'auto feed must retain background refresh')
autoFeed=false;tick(22)
QuickSell.AutoRate=true;tick(23);assert(reads==4,'legacy active Quick Sell must retain target protection')
QuickSell.AutoRate=false;tick(24)
Backend.NeedsThanksgivingTarget=function() error('Backend unavailable') end
assert(not thanksgivingTargetNeeded(),'a missing backend demand read must fail closed')
tick(25);assert(reads==4)
gui.Parent=nil;tick(26);assert(coroutine.status(worker)=='dead')
print('PASS idle Thanksgiving request suppression and visible/feed/legacy-sell demand')
'''

with tempfile.TemporaryDirectory(prefix="syndicate_performance_ui_") as temp:
    for name, harness in harnesses.items():
        path = Path(temp) / (name + ".luau")
        path.write_text(harness)
        subprocess.run([luau, str(path)], check=True)
