local function fixture()
 local now=0
 local jobs={}
 local target={label='own-active-gavel-a'}
 local guid='dynamic-a'
 local response={fixtureReady=false}
 local blocked=false
 local permitted=true
 local transportError=false
 local calls={}
 local active,peak=0,0
 local function step(seconds)
  now+=seconds or .1
  local ready=jobs;jobs={}
  for _,thread in ipairs(ready) do
   local ok,err=coroutine.resume(thread);assert(ok,err)
   if coroutine.status(thread)~='dead' then table.insert(jobs,thread) end
  end
 end
 local remote={}
 function remote:InvokeServer(mode,currentGuid)
  assert(mode=='status','unverified transport mode')
  active+=1;peak=math.max(peak,active);assert(active==1,'overlapping status reads')
  table.insert(calls,{mode=mode,guid=currentGuid,at=now})
  local captured=response
  while blocked do coroutine.yield() end
  active-=1
  if transportError then error('status transport failed') end
  return captured
 end
 local gate=StatusGate.new({
  now=function() return now end,
  spawn=function(fn) table.insert(jobs,coroutine.create(fn)) end,
  resolveTarget=function() return target,guid end,
  remote=function() return remote end,
  canRead=function() return permitted end,
  -- Fixture-only parser: these fields are invented test data, NOT game fields.
  parseStatus=function(data) return data.fixtureReady,data.fixtureToken end,
 })
 return {gate=gate,calls=calls,step=step,
  target=function(value,id) target=value;guid=id end,
  response=function(value) response=value end,
  blocked=function(value) blocked=value end,
  permit=function(value) permitted=value end,
  fail=function(value) transportError=value end,
  peak=function() return peak end,
 }
end
local tests=0
local function test(name,fn) fn();tests+=1;print('PASS '..name) end

test('not-ready and unknown schemas never authorize travel',function()
 local e=fixture();e.gate:SetEnabled(true);e.step()
 assert(#e.calls==1 and e.gate:GetReadyTarget()==nil)
 e.response({Ready=true});e.step(5);e.gate:RequestCheck();e.step()
 assert(e.gate:GetReadyTarget()==nil and e.gate.phase=='status-unconfirmed')
end)
test('parser-confirmed fresh readiness exposes only the current dynamic target',function()
 local e=fixture();e.response({fixtureReady=true,fixtureToken='verified-cycle'})
 e.gate:SetEnabled(true);e.step()
 local target,guid,token=e.gate:GetReadyTarget()
 assert(target and guid=='dynamic-a' and token=='verified-cycle')
 e.step(16);assert(e.gate:GetReadyTarget()==nil,'stale readiness authorized travel')
end)
test('hourly deadline is a status read, with no travel or claim transport',function()
 local e=fixture();e.gate:SetEnabled(true);e.step();e.gate:MarkAttempt()
 e.step(3599);e.gate:Tick();e.step(.1);assert(#e.calls==1)
 e.step(1);e.gate:Tick();e.step();assert(#e.calls==2)
 for _,call in ipairs(e.calls) do assert(call.mode=='status') end
end)
test('notification bursts are throttled and never overlap pending reads',function()
 local e=fixture();e.blocked(true);e.gate:SetEnabled(true);e.step()
 for _=1,20 do e.gate:RequestCheck();e.gate:Tick();e.step(.1) end
 assert(#e.calls==1 and e.peak()==1)
 e.blocked(false);e.step();e.gate:Tick();e.step();assert(#e.calls==1)
 e.step(3);e.gate:Tick();e.step();assert(#e.calls==2 and e.peak()==1)
end)
test('timed-out status retains RPC lock and discards its late ready reply',function()
 local e=fixture();e.response({fixtureReady=true});e.blocked(true)
 e.gate:SetEnabled(true);e.step();e.step(9);e.gate:Tick()
 assert(e.gate:IsBusy() and e.gate.phase=='status-timeout' and e.gate:GetReadyTarget()==nil)
 for _=1,10 do e.gate:RequestCheck();e.gate:Tick();e.step() end
 assert(#e.calls==1)
 e.blocked(false);e.step();assert(not e.gate:IsBusy() and e.gate:GetReadyTarget()==nil)
end)
test('target switch discards old GUID status and next read uses newly resolved GUID',function()
 local e=fixture();e.response({fixtureReady=true});e.blocked(true)
 e.gate:SetEnabled(true);e.step()
 local replacement={label='own-active-gavel-b'}
 e.target(replacement,'dynamic-b');e.gate:Tick();e.blocked(false);e.step()
 assert(e.gate:GetReadyTarget()==nil)
 e.step(31);e.gate:Tick();e.step()
 local target,guid=e.gate:GetReadyTarget()
 assert(target==replacement and guid=='dynamic-b' and e.calls[2].guid=='dynamic-b')
end)
test('target change between scheduling and invocation prevents stale GUID request',function()
 local e=fixture();e.gate:SetEnabled(true)
 local replacement={label='own-active-gavel-b'}
 e.target(replacement,'dynamic-b');e.step() -- No intervening gate Tick.
 assert(#e.calls==0 and not e.gate:IsBusy(),'queued request sent a stale target GUID')
 e.step(5);e.gate:Tick();e.step()
 assert(#e.calls==1 and e.calls[1].guid=='dynamic-b')
end)
test('disable and re-enable cannot overlap or reuse an old status response',function()
 local e=fixture();e.response({fixtureReady=true});e.blocked(true)
 e.gate:SetEnabled(true);e.step();e.gate:SetEnabled(false);e.gate:SetEnabled(true)
 e.gate:Tick();e.step();assert(#e.calls==1)
 e.blocked(false);e.step();assert(e.gate:GetReadyTarget()==nil)
 e.step(31);e.gate:Tick();e.step();assert(#e.calls==2 and e.peak()==1)
end)
test('controller busy guard serializes status transport with claim transport',function()
 local e=fixture();e.permit(false);e.gate:SetEnabled(true);e.step()
 assert(#e.calls==0)
 e.permit(true);e.gate:Tick();e.permit(false);e.step()
 assert(#e.calls==0 and not e.gate:IsBusy(),'queued status ignored claim starting before invocation')
 e.permit(true);e.step(5);e.gate:Tick();e.step();assert(#e.calls==1)
end)
test('claim attempt invalidates readiness and preserves hourly polling deadline',function()
 local e=fixture();e.response({fixtureReady=true});e.gate:SetEnabled(true);e.step()
 assert(e.gate:GetReadyTarget())
 e.gate:MarkAttempt();assert(e.gate:GetReadyTarget()==nil)
 e.step(20);e.gate:Tick();e.step();assert(#e.calls==1)
end)
test('status failures retry without authorizing movement',function()
 local e=fixture();e.fail(true);e.gate:SetEnabled(true);e.step()
 assert(e.gate:GetReadyTarget()==nil and e.gate.phase=='status-error')
 e.step(20);e.gate:Tick();e.step();assert(#e.calls==1)
 e.fail(false);e.step(11);e.gate:Tick();e.step();assert(#e.calls==2)
end)
print('PASS '..tests..' parser-injected status gate scenarios; no live readiness schema assumed')
