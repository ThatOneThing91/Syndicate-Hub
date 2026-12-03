-- Draft only: all live-game targeting, readiness and claim semantics belong to
-- the adapter. This controller contains no remote names or model attributes.
local Controller = {}
Controller.__index = Controller

local function nonempty(value)
 return type(value)=='string' and value~=''
end

function Controller.new(deps,options)
 options=options or {}
 for _,name in ipairs({'now','spawn','delay','targetResolver','character','travel','claim','restore','verifiedReady'}) do
  assert(type(deps[name])=='function','Missing controller dependency: '..name)
 end
 local self=setmetatable({},Controller)
 self.deps=deps
 self.hour=options.intervalSeconds or 3600
 self.timeout=options.claimTimeoutSeconds or 8
 self.resolveRetry=options.resolveRetrySeconds or 5
 assert(self.hour>0 and self.timeout>0 and self.resolveRetry>0,'Invalid controller timing')
 self.enabled=false
 self.destroyed=false
 self.generation=0
 self.selection=options.selection
 self.active=nil
 self.pendingReady=nil
 self.seenReady={}
 self.phase='disabled'
 self.lastAttemptAt=nil
 self.lastError=nil
 self.nextResolveAt=0
 -- An initial fallback is an attempt, never a fabricated readiness signal.
 -- Integrators may disable it and wait for verified readiness or the first hour.
 self.nextFallbackAt=deps.now()+(options.initialAttempt==false and self.hour or 0)
 return self
end

function Controller:_report(phase,message)
 self.phase=phase
 if self.deps.report then pcall(self.deps.report,phase,message) end
end

function Controller:_valid(attempt)
 return self.active==attempt and not attempt.cancelled and not self.destroyed
  and self.enabled and self.generation==attempt.generation
end

function Controller:_restore(attempt)
 if attempt.restored or not attempt.travelStarted then return end
 attempt.restored=true
 local ok,current=pcall(self.deps.character)
 -- character() must return nil for a dead/unusable character. Identity must
 -- match the captured character, so a respawn can never inherit its old pose.
 if not ok or current~=attempt.character then
  attempt.restoreOutcome='character-changed'
  return
 end
 local restored,result=pcall(self.deps.restore,attempt.character,attempt.origin)
 if not restored or result==false then
  attempt.restoreOutcome='failed'
  self.lastError='Could not restore the original position: '..tostring(result)
 else attempt.restoreOutcome='restored' end
end

function Controller:_cancel(reason)
 local attempt=self.active
 if not attempt or attempt.cancelled then return end
 attempt.cancelled=true
 attempt.cancelReason=reason
 self:_restore(attempt)
 -- Keep the physical lock until the yielding worker actually exits.
end

function Controller:_observeReady(payload)
 local ok,token,targetId=pcall(self.deps.verifiedReady,self.selection,payload)
 if not ok then
  self.lastError='Readiness check failed: '..tostring(token)
  return false
 end
 if not nonempty(token) or not nonempty(targetId) then return false end
 local key=targetId..'\0'..token
 if self.seenReady[key] then return false end
 local attempt=self.active
 if attempt and not attempt.cancelled and attempt.generation==self.generation and attempt.targetId==targetId then
  -- A notification arriving during an already-started trip describes the
  -- current ready cycle; it must not schedule a duplicate trip on completion.
  self.seenReady[key]=true
  return false
 end
 if self.pendingReady and self.pendingReady.key==key then return false end
 self.pendingReady={key=key,targetId=targetId,generation=self.generation}
 return true
end

function Controller:NotifyReady(payload)
 if not self.enabled or self.destroyed then return false end
 local observed=self:_observeReady(payload)
 if observed then self:Tick(false) end
 return observed
end

function Controller:SetEnabled(value)
 value=value==true
 if self.destroyed or self.enabled==value then return end
 self.enabled=value
 self.generation+=1
 self.pendingReady=nil
 self.nextResolveAt=0
 if not value then
  self:_cancel('disabled')
  self:_report('disabled')
 else
  self:_report(self.active and 'waiting-for-request' or 'waiting')
  self:Tick()
 end
end

function Controller:SetSelection(selection)
 if self.destroyed or selection==self.selection then return end
 self.selection=selection
 self.generation+=1
 self.pendingReady=nil
 self.nextResolveAt=0
 self:_cancel('selection-changed')
 if self.enabled then
  self:_report(self.active and 'waiting-for-request' or 'waiting')
  self:Tick()
 end
end

function Controller:_finish(attempt,ok,result)
 self:_restore(attempt)
 if self.active~=attempt then return end
 self.active=nil
 if self.destroyed then return end
 if not self.enabled then self:_report('disabled');return end
 if attempt.cancelled or attempt.generation~=self.generation then
  self:_report('waiting',attempt.cancelReason)
 elseif not ok then
  self.lastError=tostring(result)
  self:_report('claim-error',self.lastError)
 elseif result==true then
  self:_report('claimed')
 elseif result==false then
  self:_report('claim-rejected')
 else
  self:_report('claim-unconfirmed')
 end
 if attempt.restoreOutcome=='failed' then self:_report('restore-error',self.lastError) end
 -- Never recursively launch another trip from a completion. The next Tick or
 -- notification may service a distinct verified ready cycle or hourly deadline.
end

function Controller:_begin(target,targetId,character,origin,ready)
 local now=self.deps.now()
 local attempt={target=target,targetId=targetId,character=character,origin=origin,
  selection=self.selection,generation=self.generation,startedAt=now,
  trigger=ready and 'verified-ready' or 'hourly-check'}
 self.active=attempt
 self.lastAttemptAt=now
 self.nextFallbackAt=now+self.hour
 self.nextResolveAt=0
 self.lastError=nil
 if ready then self.seenReady[ready.key]=true end
 self.pendingReady=nil
 self:_report('travelling',attempt.trigger)
 self.deps.delay(self.timeout,function()
  if self.active~=attempt or attempt.cancelled then return end
  attempt.cancelled=true
  attempt.cancelReason='timeout'
  self:_restore(attempt)
  if self.enabled and not self.destroyed then
   self:_report(attempt.restoreOutcome=='failed' and 'restore-error' or 'request-timeout',self.lastError)
  end
 end)
 self.deps.spawn(function()
  local ok,result=pcall(function()
   if not self:_valid(attempt) then return nil end
   local alive,current=pcall(self.deps.character)
   if not alive or current~=attempt.character then error('Character changed before travel') end
   attempt.travelStarted=true
   local travelled=self.deps.travel(attempt.target,attempt.character)
   if travelled==false then error('Travel was not completed') end
   if not self:_valid(attempt) then return nil end
   local present,afterTravel=pcall(self.deps.character)
   if not present or afterTravel~=attempt.character then error('Character changed before claim') end
   self:_report('claiming')
   -- This is the only dependency allowed to yield. The independent watchdog
   -- can restore the character while its RemoteFunction invocation is pending.
   return self.deps.claim(attempt.target,attempt.character,attempt.selection)
  end)
  self:_finish(attempt,ok,result)
 end)
end

function Controller:Tick(pollReady)
 if not self.enabled or self.destroyed then return end
 if pollReady~=false then self:_observeReady(nil) end
 if self.active then return end
 local now=self.deps.now()
 if now<self.nextResolveAt then return end
 local ready=self.pendingReady
 if ready and ready.generation~=self.generation then self.pendingReady=nil;ready=nil end
 local fallbackDue=now>=self.nextFallbackAt
 if not ready and not fallbackDue then return end
 self.nextResolveAt=now+self.resolveRetry
 local found,target,targetId=pcall(self.deps.targetResolver,self.selection)
 if not found then
  self.lastError='Target lookup failed: '..tostring(target)
  self:_report('target-error',self.lastError)
  return
 end
 if target==nil or not nonempty(targetId) then self:_report('waiting-for-target');return end
 if ready and ready.targetId~=targetId then self.pendingReady=nil;ready=nil end
 if not ready and not fallbackDue then return end
 local alive,character,origin=pcall(self.deps.character)
 if not alive or character==nil or origin==nil then self:_report('waiting-for-character');return end
 self:_begin(target,targetId,character,origin,ready)
end

function Controller:Destroy()
 if self.destroyed then return end
 self.destroyed=true
 self.enabled=false
 self.generation+=1
 self.pendingReady=nil
 self:_cancel('destroyed')
 self:_report('destroyed')
end

function Controller:GetState()
 return {enabled=self.enabled,busy=self.active~=nil,phase=self.phase,
  lastAttemptAt=self.lastAttemptAt,nextFallbackAt=self.nextFallbackAt,
  pendingReady=self.pendingReady~=nil,lastError=self.lastError}
end

return Controller
