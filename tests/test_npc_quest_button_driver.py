"""Native GUI gesture, delivery, readiness and mobile hit-testing regressions."""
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
a = source.index('local function createNpcQuestButtonDriver(deps)')
b = source.index('\nend', source.index(' return {Press=press,Cancel=cancel,Destroy=cancel}', a)) + 4
helper = source[a:b]
harness = r'''
local Enum={UserInputType={MouseButton1='MouseButton1'},ScreenInsets={None='None'}}
local game={}
local cases=0
local function check(name,fn) fn();cases+=1;print('PASS '..name) end
local function signal()
 local s={connections={}}
 function s:Connect(fn)
  local c={Enabled=true,Function=fn};function c:Disconnect() self.Enabled=false end
  function c:Fire(...) if self.Enabled then return self.Function(...) end end
  self.connections[#self.connections+1]=c;return c
 end
 function s:Fire(...) for _,c in ipairs(table.clone(self.connections)) do c:Fire(...) end end
 return s
end
local function node(kind,parent)
 local o={ClassName=kind,Parent=parent,Visible=true,Enabled=true,Active=false,Interactable=true}
 function o:IsA(k) return k==self.ClassName or k=='GuiObject' and (kind=='Frame' or kind=='TextLabel' or kind=='TextButton') or k=='GuiButton' and kind=='TextButton' end
 function o:IsDescendantOf(other) local at=self.Parent;while at do if at==other then return true end;at=at.Parent end;return false end
 return o
end
''' + helper + r'''
local function fixture()
 local f={clock=0,current=true,calls={},jobs={},visuals=0,accepts=0,delay=.01,held=false,focused=nil}
 f.world=node('Workspace',nil);f.world.CurrentCamera={ViewportSize={X=1000,Y=700}}
 f.pg=node('PlayerGui',f.world);f.hub=node('ScreenGui',f.pg)
 f.button=node('TextButton',f.pg);f.button.Active=true
 f.button.AbsolutePosition={X=200,Y=100};f.button.AbsoluteSize={X=100,Y=40}
 for _,name in ipairs({'MouseButton1Click','Activated','MouseButton1Down','MouseButton1Up','InputBegan','InputEnded'}) do f.button[name]=signal() end
 f.button.MouseButton1Click:Connect(function() f.visuals+=1 end)
 f.button.Activated:Connect(function(input,count) assert(input.UserInputType=='MouseButton1' and count==0);f.accepts+=1 end)
 f.gui={MenuIsOpen=false}
 f.rect={Min={X=0,Y=0},Max={X=1000,Y=700}}
 function f.gui:GetInsetArea() return f.rect end
 f.input={}
 function f.input:GetFocusedTextBox() return f.focused end
 function f.input:IsMouseButtonPressed() return f.held end
 function f.pg:GetGuiObjectsAtPosition()
  if f.hitError then error('blocked') end
  if f.occluder and (not f.occluder:IsDescendantOf(f.hub) or f.hub.Enabled) then return {f.occluder,f.button} end
  return {f.caption or f.button,f.button}
 end
 f.vim={}
 function f.vim:SendMouseButtonEvent(x,y,button,down)
  f.calls[#f.calls+1]={x=x,y=y,down=down,hub=f.hub.Enabled}
  if f.onSend then f.onSend(down) end
  if f.failDown and down or f.failUp and not down then error('uncertain input') end
  if not down and not f.noDelivery then
   f.jobs[#f.jobs+1]={at=f.clock+f.delay,run=function()
    if f.occluder and f.occluder:IsDescendantOf(f.hub) and f.hub.Enabled then f.covered=true;return end
    f.button.MouseButton1Click:Fire();f.button.Activated:Fire({UserInputType='MouseButton1'},0)
   end}
  end
 end
 f.services={GuiService=f.gui,UserInputService=f.input,Workspace=f.world,VirtualInputManager=f.vim}
 f.deps={playerGui=f.pg,hubGui=f.hub,alive=function() return true end,now=function() return f.clock end,
  getService=function(name) return f.services[name] end,
  connections=function(sig) local list={};for _,c in ipairs(sig.connections) do if c.Enabled then list[#list+1]=c end end;return list end,
  wait=function(seconds)
   f.clock+=seconds
   if f.onWait then f.onWait() end
   for _,job in ipairs(f.jobs) do if not job.done and job.at<=f.clock then job.done=true;job.run() end end
  end,
 }
 f.driver=createNpcQuestButtonDriver(f.deps)
 function f:Press() return self.driver.Press(self.button,function() return self.current end) end
 function f:observers() local n=0;for _,name in ipairs({'MouseButton1Click','Activated'}) do for _,c in ipairs(self.button[name].connections) do if c.Enabled then n+=1 end end end;return n end
 return f
end
check('one gesture delivers cosmetic Click and real Activated with native arguments',function()
 local f=fixture();local ok,r=f:Press()
 assert(ok and r.state=='sent' and not r.pending and #f.calls==2 and f.calls[1].down and not f.calls[2].down)
 assert(f.visuals==1 and f.accepts==1 and f:observers()==2)
end)
check('known unbound reply remains retryable until the game connects it',function()
 local f=fixture()
 for _,name in ipairs({'MouseButton1Click','Activated'}) do for _,c in ipairs(f.button[name].connections) do c:Disconnect() end end
 local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0)
 f.button.Activated:Connect(function() f.accepts+=1 end)
 ok,r=f:Press();assert(ok and r.state=='sent' and f.accepts==1 and #f.calls==2)
end)
check('notches on both sides do not reject a valid edge button',function()
 local f=fixture();f.rect={Min={X=-59,Y=-58},Max={X=792,Y=334}}
 f.world.CurrentCamera.ViewportSize={X=733,Y=313}
 f.button.AbsolutePosition={X=680,Y=280};f.button.AbsoluteSize={X=40,Y=20}
 local ok,r=f:Press();assert(ok and r.state=='sent' and f.calls[1].x==759 and f.calls[1].y==348)
end)
check('caption hit belongs to its intended button',function()
 local f=fixture();f.caption=node('TextLabel',f.button)
 assert(f:Press() and f.accepts==1)
end)
check('another game interface is never hidden or clicked through',function()
 local f=fixture();f.occluder=node('TextButton',f.pg);f.occluder.Active=true
 local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0 and f.occluder.Visible)
end)
check('own hub is restored only after the asynchronous input reached the reply',function()
 local f=fixture();f.occluder=node('TextButton',f.hub);f.occluder.Active=true;f.delay=.1
 local ok,r=f:Press();assert(ok and r.state=='sent' and f.accepts==1 and not f.covered)
 assert(f.hub.Enabled and f.clock>=.15 and f.calls[1].hub==false and f.calls[2].hub==false)
end)
check('cancelling during temporary hub hiding restores it without input',function()
 local f=fixture();f.occluder=node('TextButton',f.hub);f.occluder.Active=true
 f.onWait=function() f.driver.Cancel() end
 local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0 and f.hub.Enabled)
end)
check('new input during the hub hide frame defers the reply',function()
 for _,kind in ipairs({'held','focus','menu','activity'}) do
  local f=fixture();f.occluder=node('TextButton',f.hub);f.occluder.Active=true
  local ready=true;f.deps.ready=function() return ready end
  f.onWait=function() if kind=='held' then f.held=true elseif kind=='focus' then f.focused={} elseif kind=='menu' then f.gui.MenuIsOpen=true else ready=false end end
  local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0 and f.hub.Enabled)
 end
end)
check('changed geometry during hub hiding is not clicked with stale coordinates',function()
 local f=fixture();f.occluder=node('TextButton',f.hub);f.occluder.Active=true
 f.onWait=function() f.button.AbsolutePosition={X=900,Y=500} end
 local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0 and f.hub.Enabled)
end)
check('disabled hidden zero-size offscreen and cancelled replies send nothing',function()
 for _,kind in ipairs({'inactive','disabled','hidden','size','offscreen','cancel'}) do
  local f=fixture()
  if kind=='inactive' then f.button.Active=false elseif kind=='disabled' then f.button.Interactable=false elseif kind=='hidden' then f.button.Visible=false
  elseif kind=='size' then f.button.AbsoluteSize={X=0,Y=0} elseif kind=='offscreen' then f.button.AbsolutePosition={X=1001,Y=0} else f.current=false end
  local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0)
 end
end)
check('inactive world surfaces defer until interactive under PlayerGui',function()
 for _,kind in ipairs({'BillboardGui','SurfaceGui'}) do
  local f=fixture();local surface=node(kind,f.pg);surface.Adornee=node('Part',f.world)
  f.button.Parent=surface
  local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0)
  surface.Active=true
  ok,r=f:Press();assert(ok and r.state=='sent' and f.accepts==1 and #f.calls==2)
 end
end)
check('workspace-only world surfaces never dispatch or change ancestry',function()
 for _,kind in ipairs({'BillboardGui','SurfaceGui'}) do
  local f=fixture();local surface=node(kind,f.world);surface.Active=true;f.button.Parent=surface
  local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0 and surface.Parent==f.world)
 end
end)
check('phase cancellation or destruction after DOWN still releases exactly once',function()
 for _,kind in ipairs({'phase','destroy'}) do
  local f=fixture();f.occluder=node('TextButton',f.hub);f.occluder.Active=true
  f.onSend=function(down)
   if down then if kind=='phase' then f.current=false else f.driver.Destroy() end end
  end
  local ok,r=f:Press();assert(ok and r.state=='sent' and #f.calls==2 and not f.calls[2].down)
  assert(f.hub.Enabled and f:observers()==2 and not r.pending)
  local sentAgain,again=f.driver.Press(f.button,function() return false end)
  assert(not sentAgain and again.state=='notSent' and #f.calls==2)
 end
end)
check('missing native input capability is explicitly not sent',function()
 local f=fixture();f.services.VirtualInputManager=nil
 local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0)
end)
check('input API errors remain uncertain and never select an alternate action',function()
 for _,which in ipairs({'down','up'}) do
  local f=fixture();f.failDown=which=='down';f.failUp=which=='up'
  local ok,r=f:Press();assert(ok and r.state=='uncertain' and #f.calls==2 and not r.pending and f:observers()==2)
 end
end)
check('unobserved input is uncertain with bounded observation and complete cleanup',function()
 local f=fixture();f.noDelivery=true;local start=f.clock
 local ok,r=f:Press();assert(ok and r.state=='uncertain' and #f.calls==2 and f.accepts==0 and f:observers()==2)
 assert(f.clock-start>=.25 and f.clock-start<.3)
end)
check('active input text entry and current activity defer before native input',function()
 for _,kind in ipairs({'held','focus','menu','activity'}) do
  local f=fixture()
  if kind=='held' then f.held=true elseif kind=='focus' then f.focused={} elseif kind=='menu' then f.gui.MenuIsOpen=true else f.deps.ready=function() return false,'Fishing' end end
  local ok,r=f:Press();assert(not ok and r.state=='notSent' and #f.calls==0)
 end
end)
print('NPC quest button driver cases: '..cases)
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'driver.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)
