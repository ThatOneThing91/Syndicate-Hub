"""Exercise the real legacy toggle factory in headless and visible modes.

python tests/test_phone_performance_headless.py /path/to/luau
python tests/test_phone_performance_headless.py /path/to/luau --decoded /path/to/source.lua
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) > 2 and sys.argv[2] == '--decoded':
    source = Path(sys.argv[3]).read_text()
else:
    wrapper = (Path(__file__).resolve().parents[1] / 'StorageHunters').read_text()
    raw = base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
    key = b'SYNDICATE40'
    source = bytes((byte - key[i % len(key)] - (i + 1) % 251) % 256 for i, byte in enumerate(raw)).decode()

start = source.index('local ToggleObjects = {}')
factory = source[start:source.index('local AutoBidStatusLabel', start)]

harness = r'''
local function make(headless, initial)
 local State=table.clone(initial or {})
 local ThisHubInstance={}
 local HubEnvironment={__SyndicateTestGuiHeadless=headless}
 local HubDestroyed=false
 local ButtonBackground,TextColor,ThemeColor,OffColor='background','text','theme','off'
 local Enum={Font={GothamMedium='medium',GothamBold='bold'},TextXAlignment={Left='left'}}
 local UDim2={new=function(...) return {...} end,fromOffset=function(x,y) return {0,x,0,y} end}
 local objects,tracked,jobs={},{},{}
 local task={spawn=function(fn,...) jobs[#jobs+1]={fn=fn,args=table.pack(...)} end}
 local function signal()
  local listeners={}
  return {
   Connect=function(_,fn)
    local connection={Connected=true}
    function connection:Disconnect() self.Connected=false end
    listeners[#listeners+1]={connection=connection,fn=fn}
    return connection
   end,
   Fire=function(_,...)
    for _,listener in ipairs(listeners) do
     if listener.connection.Connected then listener.fn(...) end
    end
   end,
  }
 end
 local function New(class,properties,parent)
  local object={ClassName=class,Parent=parent,children={}}
  for key,value in pairs(properties or {}) do object[key]=value end
  if class=='TextButton' then object.Activated=signal() end
  function object:GetChildren() return table.clone(self.children) end
  if parent then parent.children[#parent.children+1]=object end
  objects[#objects+1]=object
  return object
 end
 local function Corner(parent,radius) return New('UICorner',{CornerRadius=radius},parent) end
 local function TrackConnection(connection) tracked[#tracked+1]=connection;return connection end
''' + factory + r'''
 local parent={children={}}
 return {
  state=State,backend=ThisHubInstance,env=HubEnvironment,objects=objects,tracked=tracked,jobs=jobs,parent=parent,
  create=function(text,key,callback) return CreateToggle(parent,text,key,callback) end,
  flush=function()
   local batch=table.clone(jobs);table.clear(jobs)
   for _,job in ipairs(batch) do job.fn(table.unpack(job.args,1,job.args.n)) end
  end,
  destroy=function() HubDestroyed=true end,
 }
end

local count=0
local function test(name,fn) fn();count+=1;print('PASS '..name) end

test('headless construction retains a real holder and initial state without widget children or listeners',function()
 local h=make(true,{Off=false,On=true})
 local calls={}
 local callback=function(value) calls[#calls+1]=value end
 local off=h.create('Off toggle','Off',callback)
 local on=h.create('On toggle','On')
 assert(off.ClassName=='Frame' and on.ClassName=='Frame')
 assert(off.Parent==h.parent and on.Parent==h.parent and #h.parent.children==2)
 assert(#off:GetChildren()==0 and #on:GetChildren()==0 and #h.objects==2)
 assert(#h.tracked==0 and #h.jobs==0 and #calls==0)
 assert(h.state.Off==false and h.state.On==true and h.backend.State==h.state)
 assert(h.backend.ToggleCallbacks.Off==callback and h.backend.ToggleCallbacks.On==nil)
 off.Name='AutoCompleteIndexToggle';off.LayoutOrder=-100
 on.Name='MinimumStartingBidToggle';on.LayoutOrder=-99
 assert(off.Name=='AutoCompleteIndexToggle' and off.LayoutOrder==-100)
 assert(on.Name=='MinimumStartingBidToggle' and on.LayoutOrder==-99)
 assert(off.Size[2]==-8 and off.Size[4]==42 and off.BorderSizePixel==0)
end)

test('headless SetToggle updates state first and invokes the original callback only on transitions',function()
 local h=make(true,{Feature=false})
 local calls={}
 h.create('Feature','Feature',function(value)
  assert(h.state.Feature==value,'callback observed stale state')
  calls[#calls+1]=value
 end)
 h.env.__SyndicateTestGuiHeadless=nil
 assert(h.backend.SetToggle('Feature',true))
 assert(h.state.Feature==true and #calls==0 and #h.jobs==1)
 h.flush();assert(#calls==1 and calls[1]==true)
 assert(h.backend.SetToggle('Feature',true) and #h.jobs==0 and #calls==1)
 assert(h.backend.SetToggle('Feature',false) and h.state.Feature==false)
 h.flush();assert(#calls==2 and calls[2]==false)
 h.backend.ToggleObjects.Feature(true)
 assert(h.state.Feature==true and #h.jobs==0 and #calls==2,'direct updater must not call the worker')
 assert(h.backend.SetToggle('Feature',1) and h.state.Feature==false,'only boolean true enables')
 h.flush();assert(#calls==3 and calls[3]==false)
 assert(#h.objects==1 and #h.tracked==0,'state changes must not create legacy widgets')
end)

test('headless registration preserves absent initial state, missing-toggle and destruction behavior',function()
 local h=make(true)
 h.create('Unknown initial','Feature')
 assert(h.state.Feature==nil and #h.jobs==0)
 assert(h.backend.SetToggle('Feature',true) and h.state.Feature==true and #h.jobs==0)
 local ok,message=h.backend.SetToggle('Missing',true)
 assert(ok==false and message=='Toggle is not registered: Missing')
 h.destroy()
 ok,message=h.backend.SetToggle('Feature',false)
 assert(ok==false and message=='Hub destroyed' and h.state.Feature==true and #h.jobs==0)
end)

test('visible backend keeps its original decorations, state colors and click behavior',function()
 for _,flag in ipairs({false,'truthy'}) do
  local h=make(flag,{Feature=true})
  local calls={}
  local holder=h.create('Original label','Feature',function(value) calls[#calls+1]=value end)
  assert(#h.objects==5 and #h.tracked==1 and #holder:GetChildren()==3)
  local button,label
  for _,child in ipairs(holder:GetChildren()) do
   if child.ClassName=='TextButton' then button=child end
   if child.ClassName=='TextLabel' then label=child end
  end
  assert(label and label.Text=='Original label')
  assert(button and button.Text=='ON' and button.BackgroundColor3=='theme')
  assert(#button:GetChildren()==1 and button:GetChildren()[1].ClassName=='UICorner')
  assert(#calls==0 and #h.jobs==0)
  button.Activated:Fire()
  assert(h.state.Feature==false and button.Text=='OFF' and button.BackgroundColor3=='off')
  h.flush();assert(#calls==1 and calls[1]==false)
  assert(h.backend.SetToggle('Feature',true))
  assert(button.Text=='ON' and button.BackgroundColor3=='theme')
  h.flush();assert(#calls==2 and calls[2]==true)
  button.Text='stale';button.BackgroundColor3='stale'
  assert(h.backend.SetToggle('Feature',true) and #h.jobs==0)
  assert(button.Text=='ON' and button.BackgroundColor3=='theme','unchanged state must still refresh the old widget')
  h.destroy();button.Activated:Fire()
  assert(h.state.Feature==true and #h.jobs==0)
 end
end)

print('PASS headless toggle suite: '..count..' scenarios')
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'phone-performance-headless.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
