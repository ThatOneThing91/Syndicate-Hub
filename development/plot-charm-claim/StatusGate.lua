-- Transport contract verified: CharmClaim:InvokeServer('status', currentGUID).
-- The returned data schema is deliberately delegated to parseStatus.
local StatusGate={}
StatusGate.__index=StatusGate

function StatusGate.new(deps,options)
 options=options or {}
 for _,name in ipairs({'now','spawn','resolveTarget','remote','parseStatus','canRead'}) do
  assert(type(deps[name])=='function','Missing status dependency: '..name)
 end
 return setmetatable({deps=deps,enabled=false,generation=0,flight=nil,cache=nil,
  target=nil,guid=nil,nextPoll=0,nextAllowed=0,recheck=false,
  interval=options.intervalSeconds or 3600,minGap=options.minPollSeconds or 5,
  retry=options.errorRetrySeconds or 30,timeout=options.timeoutSeconds or 8,
  freshFor=options.readyFreshSeconds or 15,phase='disabled'},StatusGate)
end

function StatusGate:_target()
 local ok,target,guid=pcall(self.deps.resolveTarget)
 if not ok or target==nil or type(guid)~='string' or guid=='' then target=nil;guid=nil end
 if target~=self.target or guid~=self.guid then
  self.target=target;self.guid=guid;self.cache=nil;self.generation+=1
  self.nextPoll=self.deps.now()
 end
 return target,guid
end

function StatusGate:SetEnabled(value)
 value=value==true
 if value==self.enabled then return end
 self.enabled=value;self.generation+=1;self.cache=nil;self.recheck=false
 self.phase=value and 'waiting' or 'disabled'
 if value then self.nextPoll=self.deps.now();self:Tick() end
 -- A pending invocation keeps its physical flight lock while disabled.
end

function StatusGate:RequestCheck()
 if not self.enabled then return end
 if self.flight then self.recheck=true;return end
 self.nextPoll=self.deps.now()
 self:Tick()
end

function StatusGate:MarkAttempt()
 -- Called by the claim controller before travelling/claiming, whether or not
 -- the eventual claim is confirmed. A stale ready cache cannot trigger a trip.
 self.cache=nil;self.generation+=1;self.recheck=false
 self.nextPoll=self.deps.now()+self.interval
end

function StatusGate:IsBusy() return self.flight~=nil end

function StatusGate:GetReadyTarget()
 if not self.enabled or self.flight then return nil end
 local target,guid=self:_target()
 local cache=self.cache
 if cache and cache.ready==true and cache.target==target and cache.guid==guid
  and self.deps.now()-cache.at<=self.freshFor then
  return target,guid,cache.token
 end
 return nil
end

function StatusGate:Tick()
 if not self.enabled then return end
 local now=self.deps.now()
 local target,guid=self:_target()
 if self.flight then
  if not self.flight.expired and now-self.flight.started>=self.timeout then
   self.flight.expired=true;self.cache=nil;self.phase='status-timeout'
  end
  return
 end
 if not target or now<self.nextPoll or now<self.nextAllowed or not self.deps.canRead() then return end
 local remote=self.deps.remote()
 if not remote then self.nextPoll=now+self.retry;self.phase='waiting-for-remote';return end
 local flight={target=target,guid=guid,generation=self.generation,started=now}
 self.flight=flight;self.cache=nil;self.phase='reading-status'
 self.nextAllowed=now+self.minGap
 self.nextPoll=now+self.interval
 self.deps.spawn(function()
  -- Discovery can change after scheduling even without another Tick.
  local queuedTarget,queuedGuid=self:_target()
  if not self.enabled or flight.generation~=self.generation or queuedTarget~=flight.target
   or queuedGuid~=flight.guid or not self.deps.canRead() then
   if self.flight==flight then self.flight=nil;self.nextPoll=self.deps.now() end
   return
  end
  local ok,response=pcall(function() return remote:InvokeServer('status',flight.guid) end)
  -- Resolve again: a target switch, disable or timeout invalidates old replies.
  local current,currentGuid=self:_target()
  if self.flight~=flight then return end
  self.flight=nil
  local valid=self.enabled and not flight.expired and flight.generation==self.generation
   and current==flight.target and currentGuid==flight.guid
  if valid and ok then
   local parsed,ready,token=pcall(self.deps.parseStatus,response,flight.guid,flight.target)
   if parsed and (ready==true or ready==false) then
    self.cache={target=current,guid=currentGuid,ready=ready,at=self.deps.now(),
     token=type(token)=='string' and token~='' and token or nil}
    self.phase=ready and 'verified-ready' or 'verified-not-ready'
   else
    self.cache=nil;self.phase='status-unconfirmed'
    if not parsed then self.nextPoll=self.deps.now()+self.retry end
   end
  elseif valid then
   self.cache=nil;self.phase='status-error';self.nextPoll=self.deps.now()+self.retry
  elseif self.enabled then
   self.cache=nil;self.phase='waiting';self.nextPoll=self.deps.now()+self.retry
  end
  if self.recheck and self.enabled then self.nextPoll=self.deps.now() end
  self.recheck=false
 end)
end

return StatusGate
