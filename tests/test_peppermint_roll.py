"""Exercise the actual peppermint auto-roll controller and Event-tab wiring.

Usage: python tests/test_peppermint_roll.py /path/to/luau [candidate.lua]
Roblox remotes and scheduling are mocked; production controller code is used.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from seasonal_source import read_source, section


LUAU = sys.argv[1] if len(sys.argv) > 1 else "luau"
source = read_source(sys.argv[2] if len(sys.argv) > 2 else None)
controller = section(
    source,
    "local function createPeppermintRoller(deps)",
    "-- End peppermint roll controller.",
)
wiring = section(
    source,
    "-- SYNDICATE_PEPPERMINT_ROLL_BEGIN",
    "-- SYNDICATE_PEPPERMINT_ROLL_END",
)

tests = r'''
local checks=0
local function check(name,callback)
 callback();checks+=1;print('PASS '..name)
end
local function fixture()
 local clock,serial,queue=0,0,{}
 local f={live=true,remote={},calls={},reports={},stops=0,resolves=0,active=0,maxActive=0}
 local function schedule(at,thread)
  serial+=1;queue[#queue+1]={at=at,thread=thread,serial=serial}
 end
 local function spawn(fn) schedule(clock,coroutine.create(fn)) end
 local function wait(seconds)
  assert(type(seconds)=='number' and seconds==seconds and seconds>0 and seconds<math.huge,'invalid wait')
  return coroutine.yield(seconds)
 end
 function f.advance(seconds)
  local finish=clock+seconds;local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.serial<b.serial end)
   local next=queue[1]
   if not next or next.at>finish+1e-8 then break end
   table.remove(queue,1);clock=next.at
   local ok,seconds=coroutine.resume(next.thread);assert(ok,seconds)
   if coroutine.status(next.thread)~='dead' then schedule(clock+seconds,next.thread) end
   steps+=1;assert(steps<10000,'controller spun without waiting')
  end
  clock=finish
 end
 f.now=function() return clock end
 f.wait=wait
 f.pending=function() return #queue end
 local deps={
  now=f.now,wait=wait,spawn=spawn,
  alive=function() return f.live end,
  resolveRemote=function()
   f.resolves+=1
   if f.resolve then return f.resolve() end
   return f.remote
  end,
  invoke=function(remote,quantity)
   assert(remote==f.remote,'invoked a stale or foreign remote')
   assert(quantity==1 or quantity==5,'invalid roll quantity')
   f.calls[#f.calls+1]={at=clock,quantity=quantity}
   local call=f.calls[#f.calls]
   f.active+=1;f.maxActive=math.max(f.maxActive,f.active)
   local ok,result=pcall(function()
    if f.respond then return f.respond(#f.calls,quantity) end
    return {ok=true}
   end)
   f.active-=1;call.finished=clock
   if not ok then error(result) end
   return result
  end,
  report=function(message) f.reports[#f.reports+1]=tostring(message) end,
  stopped=function() f.stops+=1 end,
 }
 f.controller=createPeppermintRoller(deps)
 return f
end

check('disabled by default with no idle remote discovery or worker',function()
 local f=fixture();f.advance(30)
 assert(#f.calls==0 and f.resolves==0 and f.pending()==0)
end)

check('one-roll default and repeat requests are paced',function()
 local f=fixture();f.controller:SetEnabled(true);f.advance(3.2)
 assert(#f.calls>=2 and f.calls[1].quantity==1)
 assert(f.maxActive==1)
 for i=2,#f.calls do
  assert(f.calls[i].at-f.calls[i-1].finished>=1-1e-6,'roll requests bypassed minimum delay')
 end
 f.controller:SetEnabled(false);f.advance(1)
 local count=#f.calls;f.advance(30)
 assert(#f.calls==count and f.pending()==0)
end)

check('five-roll selection is preserved and repeated enabling does not duplicate workers',function()
 local f=fixture();f.controller:SetQuantity(5)
 for _=1,6 do f.controller:SetEnabled(true) end
 f.advance(2.2)
 assert(#f.calls>=2 and #f.calls<=3 and f.maxActive==1)
 for _,call in ipairs(f.calls) do assert(call.quantity==5) end
end)

check('selection changes apply to the next request and never mutate an in-flight roll',function()
 local f=fixture();f.controller:SetQuantity(5)
 f.respond=function(index) if index==1 then f.wait(2) end;return {ok=true} end
 f.controller:SetEnabled(true);f.advance(.2);f.controller:SetQuantity(1)
 f.advance(3.1)
 assert(#f.calls==2 and f.calls[1].quantity==5 and f.calls[2].quantity==1)
 assert(f.maxActive==1)
end)

check('invalid quantities cannot reach the server',function()
 local f=fixture();f.controller:SetQuantity(5)
 for _,value in ipairs({0,2,6,-1,'5',false,{}}) do f.controller:SetQuantity(value) end
 f.controller:SetEnabled(true);f.advance(.1)
 assert(#f.calls==1 and f.calls[1].quantity==5)
end)

check('switching off during InvokeServer prevents all later requests',function()
 local f=fixture();f.respond=function() f.wait(2);return {ok=true} end
 f.controller:SetEnabled(true);f.advance(.2);f.controller:SetEnabled(false);f.advance(20)
 assert(#f.calls==1 and f.active==0 and f.pending()==0)
end)

check('OFF ON during a slow response serializes requests and ignores stale full state',function()
 local f=fixture();f.respond=function(index)
  if index==1 then f.wait(2);return {InventoryFull=true} end
  return {ok=true}
 end
 f.controller:SetEnabled(true);f.advance(.2)
 f.controller:SetEnabled(false);f.controller:SetEnabled(true)
 f.advance(1.7);assert(#f.calls==1 and f.maxActive==1)
 f.advance(2.2)
 assert(#f.calls>=2 and f.maxActive==1 and f.stops==0)
 assert(f.calls[2].at-f.calls[1].finished>=1-1e-6)
end)

check('OFF ON cannot skip the minimum roll interval',function()
 local f=fixture();f.controller:SetEnabled(true);f.advance(.1)
 for _=1,10 do f.controller:SetEnabled(false);f.controller:SetEnabled(true) end
 f.advance(.7);assert(#f.calls==1)
 f.advance(.5);assert(#f.calls==2 and f.calls[2].at>=1)
end)

check('missing remote retries at a bounded rate and wakes when it appears',function()
 local f=fixture();local remote=f.remote;f.remote=nil
 f.controller:SetEnabled(true);f.advance(2.8)
 assert(#f.calls==0 and f.resolves==1)
 f.remote=remote;f.advance(.5)
 assert(#f.calls==1 and f.calls[1].at>=3-1e-6)
 f.controller:SetEnabled(false);f.advance(1)
 local resolves=f.resolves;f.advance(30)
 assert(f.resolves==resolves and f.pending()==0)
end)

check('transport errors back off and a later good response recovers',function()
 local f=fixture();f.respond=function(index)
  if index<=4 then error('network unavailable') end
  return {ok=true}
 end
 f.controller:SetEnabled(true);f.advance(31)
 assert(#f.calls>=5 and #f.calls<=7)
 for index,minimum in ipairs({2,4,8,15}) do
  assert(f.calls[index+1].at-f.calls[index].finished>=minimum-1e-6)
 end
 assert(f.maxActive==1 and f.stops==0)
end)

check('not enough peppermints waits before retrying and remains enabled',function()
 local f=fixture();f.respond=function(index)
  if index==1 then return {success=false,message='Not enough peppermints'} end
  return {success=true}
 end
 f.controller:SetEnabled(true);f.advance(9.8)
 assert(#f.calls==1 and f.stops==0)
 f.advance(.5)
 assert(#f.calls==2 and f.calls[2].at>=10-1e-6)
end)

check('explicit inventory full stops the toggle and no further requests follow',function()
 local f=fixture();f.respond=function() return {InventoryFull=true} end
 f.controller:SetEnabled(true);f.advance(30)
 assert(#f.calls==1 and f.stops==1 and f.pending()==0)
end)

check('server cooldown is honored without probing another request format',function()
 local f=fixture();f.respond=function() return {ok=false,message='Busy',RetryAfter=6} end
 f.controller:SetEnabled(true);f.advance(5.9)
 assert(#f.calls==1)
 f.advance(.3)
 assert(#f.calls==2 and f.calls[2].at>=6-1e-6)
end)

check('unknown response does not claim a completed roll',function()
 local f=fixture();f.respond=function() return nil end
 f.controller:SetEnabled(true);f.advance(.1)
 assert(#f.calls==1)
 for _,message in ipairs(f.reports) do
  local lower=message:lower()
  assert(not lower:find('completed',1,true) and not lower:find('success',1,true),'unknown result claimed success')
 end
end)

check('contradictory result flags never claim a completed roll',function()
 for _,result in ipairs({{ok=true,success=false},{success=true,Success=false}}) do
  local f=fixture();f.respond=function() return result end
  f.controller:SetEnabled(true);f.advance(.1)
  assert(#f.calls==1)
  for _,message in ipairs(f.reports) do
   assert(not message:lower():find('completed',1,true),'negative result flag was ignored')
  end
  f.advance(1.7);assert(#f.calls==1,'contradictory rejection bypassed backoff')
  f.advance(.5);assert(#f.calls==2)
 end
end)

check('explicit error fields dominate success flags and informational messages',function()
 for _,result in ipairs({
  {success=true,error='failed'},
  {success=true,message='Rolled successfully',error='failed'},
  {ok=true,Message='Rolled successfully',Error='failed'},
 }) do
  local f=fixture();f.respond=function() return result end
  f.controller:SetEnabled(true);f.advance(.1)
  assert(#f.calls==1)
  for _,message in ipairs(f.reports) do
   assert(not message:lower():find('completed',1,true),'explicit error field was ignored')
  end
  f.advance(1.7);assert(#f.calls==1,'explicit error bypassed backoff')
  f.advance(.5);assert(#f.calls==2)
 end
end)

check('informational success message preserves an explicit successful result',function()
 local f=fixture();f.respond=function() return {success=true,message='Rolled successfully'} end
 f.controller:SetEnabled(true);f.advance(.1)
 local completed=false
 for _,message in ipairs(f.reports) do
  if message:lower():find('completed',1,true) then completed=true end
 end
 assert(completed,'informational message overrode explicit success')
 f.advance(1.1);assert(#f.calls==2,'successful result entered failure backoff')
end)

check('malformed retry fields do not crash or leave the worker waiting forever',function()
 local cases={{value=nil},{value={}},{value=0/0},{value=math.huge},{value=-math.huge}}
 for _,field in ipairs({'RetryAfter','retryAfter','Cooldown','cooldown'}) do
  for _,case in ipairs(cases) do
   local f=fixture();f.respond=function() return {success=true,[field]=case.value} end
   f.controller:SetEnabled(true);f.advance(2.2)
   assert(#f.calls>=2 and #f.calls<=3 and f.maxActive==1,'malformed retry blocked or spammed requests')
   f.controller:SetEnabled(false);f.advance(1)
   assert(f.pending()==0)
  end
 end
end)

check('destroy during a slow request prevents late statuses and new requests',function()
 local f=fixture();f.respond=function() f.wait(2);return {InventoryFull=true} end
 f.controller:SetEnabled(true);f.advance(.2);f.controller:Destroy()
 local reports=#f.reports
 f.advance(30)
 assert(#f.calls==1 and f.stops==0 and #f.reports==reports and f.pending()==0)
 f.controller:SetEnabled(true);f.advance(3)
 assert(#f.calls==1)
end)

check('loss of GUI liveness ends the worker without new remote requests',function()
 local f=fixture();f.controller:SetEnabled(true);f.advance(.2);f.live=false;f.advance(30)
 assert(#f.calls==1 and f.pending()==0)
end)

print('PASS peppermint controller cases: '..checks)
'''

wiring_prelude = r'''
local checks=0
local function check(name,callback) callback();checks+=1;print('PASS '..name) end
local function fixture()
 local clock,serial,queue=0,0,{}
 local f={calls={},toggles={},dropdowns={},destroyHandlers={},remotePresent=true,remoteClass='RemoteFunction'}
 local function schedule(at,thread)
  serial+=1;queue[#queue+1]={at=at,thread=thread,serial=serial}
 end
 local task={}
 function task.spawn(callback) schedule(clock,coroutine.create(callback)) end
 function task.wait(seconds) return coroutine.yield(seconds) end
 function f.advance(seconds)
  local finish=clock+seconds;local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.serial<b.serial end)
   local next=queue[1];if not next or next.at>finish+1e-8 then break end
   table.remove(queue,1);clock=next.at
   local ok,seconds=coroutine.resume(next.thread);assert(ok,seconds)
   if coroutine.status(next.thread)~='dead' then schedule(clock+seconds,next.thread) end
   steps+=1;assert(steps<10000)
  end
  clock=finish
 end
 local os={clock=function() return clock end}
 local HubDestroyed=false
 local gui={Parent={}}
 gui.Destroying={Connect=function(_,callback)
  local connection={connected=true,callback=callback}
  function connection:Disconnect() self.connected=false end
  f.destroyHandlers[#f.destroyHandlers+1]=connection
  return connection
 end}
 function f.destroy()
  for _,connection in ipairs(f.destroyHandlers) do
   if connection.connected then connection.callback() end
  end
  gui.Parent=nil
 end
 local page={};local tabs={Event={page=page}}
 local rowSpecs={}
 local function section(parent,title) assert(parent==page);f.section=title end
 local function row(parent,title,description,height)
  assert(parent==page)
  local item={};rowSpecs[item]={description={Text=description}}
  f.status=rowSpecs[item].description;f.statusTitle=title
  return item
 end
 local toggleSetters={}
 local function toggle(parent,title,description,default,callback)
  assert(parent==page and not f.toggles[title])
  local state={value=default,description=description};f.toggles[title]=state
  toggleSetters[title]=function(value)
   if state.value~=value then state.value=value;callback(value) end
  end
 end
 local function dropdown(parent,title,description,options,callback,initial)
  assert(parent==page and not f.dropdowns[title])
  f.dropdowns[title]={options=options,initial=initial,set=callback}
 end
 f.toggle=function(value) toggleSetters['Auto Vending Machine'](value) end
 f.select=function(value) f.dropdowns['Vending Machine Rolls'].set(value) end
 local UDim2={new=function(...) return {...} end}
 local remote={}
 function remote:IsA(name) return name==f.remoteClass end
 function remote:InvokeServer(...)
  local args=table.pack(...)
  assert(args.n==2 and args[1]=='Roll' and (args[2]==1 or args[2]==5),'wrong request signature')
  f.calls[#f.calls+1]={action=args[1],quantity=args[2]}
  if f.respond then return f.respond() end
  return {ok=true}
 end
 local events={FindFirstChild=function(_,name)
  assert(name=='PeppermintRoll','probed an unconfirmed remote')
  return f.remotePresent and remote or nil
 end}
 local replicated={FindFirstChild=function(_,name)
  assert(name=='Events');return events
 end}
 local game={GetService=function(_,name)
  assert(name=='ReplicatedStorage','vending machine unexpectedly used another service')
  return replicated
 end}
 local workspace=setmetatable({}, {__index=function() error('vending machine must not move the player') end})
'''

wiring_tests = r'''
 return f
end
check('Event controls mount once with one OFF toggle and the 1x default',function()
 local f=fixture();f.advance(10)
 assert(f.toggles['Auto Vending Machine'] and not f.toggles['Auto Vending Machine'].value)
 local count=0;for _ in pairs(f.toggles) do count+=1 end;assert(count==1)
 local dropdown=f.dropdowns['Vending Machine Rolls']
 assert(dropdown.initial=='1x' and #dropdown.options==2)
 assert(dropdown.options[1]=='1x' and dropdown.options[2]=='5x')
 assert(f.statusTitle=='Vending machine status' and #f.calls==0)
 f.toggle(true);f.advance(.1)
 assert(#f.calls==1 and f.calls[1].action=='Roll' and f.calls[1].quantity==1)
end)
check('5x control invokes exactly the supplied PeppermintRoll action and count',function()
 local f=fixture();f.select('5x');f.toggle(true);f.advance(.1)
 assert(#f.calls==1 and f.calls[1].action=='Roll' and f.calls[1].quantity==5)
end)
check('full response switches the real toggle off and explains the stop',function()
 local f=fixture();f.respond=function() return {InventoryFull=true} end
 f.toggle(true);f.advance(10)
 assert(#f.calls==1 and not f.toggles['Auto Vending Machine'].value)
 assert(f.status.Text:lower():find('full',1,true))
end)
check('absent or wrong-class remotes never send a request',function()
 local f=fixture();f.remotePresent=false;f.toggle(true);f.advance(3.1)
 assert(#f.calls==0)
 f.remotePresent=true;f.remoteClass='RemoteEvent';f.advance(3.1)
 assert(#f.calls==0)
 f.remoteClass='RemoteFunction';f.advance(3.1)
 assert(#f.calls==1)
end)
check('GUI destruction owns cleanup and disconnects the destruction listener',function()
 local f=fixture();f.toggle(true);f.advance(.1);f.destroy();f.advance(10)
 assert(#f.calls==1)
 for _,connection in ipairs(f.destroyHandlers) do assert(not connection.connected) end
end)
print('PASS peppermint Event wiring cases: '..checks)
'''

with tempfile.TemporaryDirectory() as directory:
    candidate = Path(directory) / "peppermint-controller.luau"
    candidate.write_text(controller + tests)
    subprocess.run([LUAU, str(candidate)], check=True)
    candidate = Path(directory) / "peppermint-wiring.luau"
    candidate.write_text(wiring_prelude + wiring + wiring_tests)
    subprocess.run([LUAU, str(candidate)], check=True)
