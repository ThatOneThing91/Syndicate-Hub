local function fixture(options)
 local now=0
 local jobs={}
 local character={pose='home',alive=true}
 local current=character
 local target={name='gavel-a'}
 local targetId='target-a'
 local polledReady=nil
 local released=true
 local claimResult=true
 local claimError=false
 local travelError=false
 local restoreError=false
 local claims,travel,restores,reports={},{},{},{}
 local inFlight,peak=0,0
 local function schedule(fn,wake) table.insert(jobs,{thread=coroutine.create(fn),wake=wake}) end
 local function step(seconds)
  now+=seconds or .1
  local ready=jobs;jobs={}
  for _,job in ipairs(ready) do
   if job.wake<=now then
    local ok,delay=coroutine.resume(job.thread);assert(ok,delay)
    if coroutine.status(job.thread)~='dead' then job.wake=now+(delay or 0);table.insert(jobs,job) end
   else table.insert(jobs,job) end
  end
 end
 local function run(seconds)
  local deadline=now+seconds
  while now<deadline do step(math.min(.1,deadline-now)) end
 end
 local deps={
  now=function() return now end,
  spawn=function(fn) schedule(fn,now) end,
  delay=function(seconds,fn) schedule(fn,now+seconds) end,
  targetResolver=function() return target,targetId end,
  character=function() if current and current.alive then return current,current.pose end end,
  travel=function(destination,who)
   table.insert(travel,{target=destination,character=who,at=now})
   who.pose=destination.name
   if travelError then error('travel failed after movement') end
  end,
  claim=function(destination,who,selection)
   inFlight+=1;peak=math.max(peak,inFlight)
   assert(inFlight==1,'overlapping claims')
   table.insert(claims,{target=destination,character=who,selection=selection,at=now})
   while not released do coroutine.yield(.1) end
   inFlight-=1
   if claimError then error('claim failed') end
   return claimResult
  end,
  restore=function(who,pose)
   table.insert(restores,{character=who,pose=pose,at=now})
   if restoreError then error('restore failed') end
   who.pose=pose
  end,
  verifiedReady=function(_,payload)
   local data=payload or polledReady
   if data and data.verified==true then return data.token,data.targetId end
  end,
  report=function(phase,message) table.insert(reports,{phase=phase,message=message}) end,
 }
 options=options or {};options.claimTimeoutSeconds=options.claimTimeoutSeconds or 1
 local controller=Controller.new(deps,options)
 return {
  controller=controller,step=step,run=run,claims=claims,travel=travel,restores=restores,reports=reports,
  character=character,
  now=function() return now end,
  blocked=function(value) released=not value end,
  result=function(value) claimResult=value end,
  claimError=function(value) claimError=value end,
  travelError=function(value) travelError=value end,
  restoreError=function(value) restoreError=value end,
  ready=function(token,id) polledReady=token and {verified=true,token=token,targetId=id or targetId} or nil end,
  notify=function(token,id) return controller:NotifyReady({verified=true,token=token,targetId=id or targetId}) end,
  target=function(value,id) target=value;targetId=id end,
  replaceCharacter=function(value) current=value end,
  peak=function() return peak end,
 }
end
local count=0
local function test(name,fn) fn();count+=1;print('PASS '..name) end

test('initial fallback then exactly hourly, preserving deadline across toggles',function()
 local e=fixture();local c=e.controller
 c:SetEnabled(true);e.step()
 assert(#e.claims==1 and e.character.pose=='home' and #e.restores==1)
 assert(c:GetState().nextFallbackAt==3600)
 for _=1,10 do c:Tick() end
 c:SetEnabled(false);c:SetEnabled(true);e.step();assert(#e.travel==1)
 e.step(3599-e.now());c:Tick();e.step(.1);assert(#e.travel==1)
 e.step(3600-e.now());c:Tick();e.step();assert(#e.travel==2 and #e.claims==2)
end)
test('optional delayed initial attempt does not invent readiness',function()
 local e=fixture({initialAttempt=false});local c=e.controller
 c:SetEnabled(true);e.run(.5);assert(#e.travel==0)
 c:NotifyReady({verified=false,token='fake',targetId='target-a'});e.step();assert(#e.travel==0)
 e.notify('ready-1');e.step();assert(#e.claims==1 and e.character.pose=='home')
end)
test('duplicate ready ticks and notifications make one trip per verified cycle',function()
 local e=fixture({initialAttempt=false});local c=e.controller
 e.ready('cycle-1');c:SetEnabled(true);e.step()
 for _=1,10 do c:Tick();e.notify('cycle-1');e.step() end
 assert(#e.claims==1)
 e.ready('cycle-2');c:Tick();e.step();assert(#e.claims==2)
 assert(c:GetState().nextFallbackAt==c:GetState().lastAttemptAt+3600)
end)
test('readiness received during fallback trip cannot cause duplicate travel',function()
 local e=fixture();local c=e.controller
 e.blocked(true);c:SetEnabled(true);e.step()
 e.notify('same-cycle');e.ready('same-cycle')
 e.blocked(false);e.step();c:Tick();e.step()
 assert(#e.travel==1 and #e.claims==1 and #e.restores==1)
end)
test('wrong-target readiness cannot trigger an early trip',function()
 local e=fixture({initialAttempt=false});local c=e.controller
 c:SetEnabled(true);e.notify('ready-other','target-other');e.run(.5)
 assert(#e.travel==0)
end)
test('claim rejection, unconfirmed reply and exceptions restore without trip spam',function()
 for _,mode in ipairs({'reject','unconfirmed','error'}) do
  local e=fixture();local c=e.controller
  if mode=='reject' then e.result(false) elseif mode=='unconfirmed' then e.result(nil) else e.claimError(true) end
  c:SetEnabled(true);e.step()
  assert(e.character.pose=='home' and #e.restores==1 and not c:GetState().busy)
  for _=1,10 do c:Tick();e.step() end
  assert(#e.travel==1 and #e.claims==1)
  assert(c:GetState().phase~='claimed','unconfirmed/error treated as success')
 end
end)
test('partial travel failure restores and never calls claim',function()
 local e=fixture();e.travelError(true);e.controller:SetEnabled(true);e.step()
 assert(#e.travel==1 and #e.claims==0 and #e.restores==1 and e.character.pose=='home')
end)
test('timeout restores while yielding RPC retains physical busy lock',function()
 local e=fixture();local c=e.controller
 e.blocked(true);c:SetEnabled(true);e.step()
 assert(e.character.pose=='gavel-a' and c:GetState().busy)
 e.run(1.1)
 assert(e.character.pose=='home' and #e.restores==1 and c:GetState().busy)
 assert(c:GetState().phase=='request-timeout')
 e.notify('next-cycle');c:Tick();e.run(.5)
 assert(#e.travel==1 and #e.claims==1 and e.peak()==1)
 e.blocked(false);e.step();assert(not c:GetState().busy and #e.restores==1)
 c:Tick();e.step();assert(#e.claims==2 and e.peak()==1)
end)
test('toggle off restores immediately; late RPC completion cannot move again',function()
 local e=fixture();local c=e.controller
 e.blocked(true);c:SetEnabled(true);e.step();c:SetEnabled(false)
 assert(e.character.pose=='home' and #e.restores==1 and c:GetState().busy)
 e.character.pose='manually-moved'
 e.blocked(false);e.step();e.run(2)
 assert(e.character.pose=='manually-moved' and #e.restores==1 and #e.travel==1)
 assert(c:GetState().phase=='disabled' and not c:GetState().busy)
end)
test('toggle off/on cannot overlap or replay a cancelled request',function()
 local e=fixture();local c=e.controller
 e.blocked(true);c:SetEnabled(true);e.step();c:SetEnabled(false);c:SetEnabled(true)
 e.notify('new-cycle');e.run(.3)
 assert(#e.claims==1 and #e.travel==1 and c:GetState().busy)
 e.blocked(false);e.step();c:Tick();e.step()
 assert(#e.claims==2 and e.peak()==1 and #e.restores==2)
end)
test('selection change restores old trip and waits for its RPC to finish',function()
 local e=fixture({selection='a'});local c=e.controller
 e.blocked(true);c:SetEnabled(true);e.step()
 e.target({name='gavel-b'},'target-b');c:SetSelection('b');e.notify('b-ready','target-b')
 assert(#e.restores==1 and e.character.pose=='home')
 e.run(.3);assert(#e.travel==1)
 e.blocked(false);e.step();c:Tick();e.step()
 assert(#e.claims==2 and e.claims[2].selection=='b' and e.claims[2].target.name=='gavel-b')
 assert(e.peak()==1 and e.character.pose=='home')
end)
test('death or respawn never returns a new character to an old pose',function()
 local e=fixture();local c=e.controller
 e.blocked(true);c:SetEnabled(true);e.step();e.character.alive=false
 local replacement={pose='spawn',alive=true};e.replaceCharacter(replacement)
 e.run(1.1)
 assert(#e.restores==0 and replacement.pose=='spawn')
 e.blocked(false);e.step();assert(#e.restores==0 and replacement.pose=='spawn')
end)
test('death before worker starts prevents both travel and claim',function()
 local e=fixture();local c=e.controller
 c:SetEnabled(true);e.character.alive=false;e.step()
 assert(#e.travel==0 and #e.claims==0 and #e.restores==0 and not c:GetState().busy)
end)
test('missing verified target or character waits without consuming hourly attempt',function()
 local e=fixture();local c=e.controller
 e.target(nil,nil);c:SetEnabled(true);e.run(.5);assert(#e.travel==0 and c:GetState().lastAttemptAt==nil)
 e.target({name='gavel-a'},'target-a');e.character.alive=false;e.step(5);c:Tick();e.step()
 assert(#e.travel==0 and c:GetState().lastAttemptAt==nil)
 e.character.alive=true;e.step(5);c:Tick();e.step();assert(#e.claims==1)
end)
test('destroy restores once and disables queued notifications forever',function()
 local e=fixture();local c=e.controller
 e.blocked(true);c:SetEnabled(true);e.step();c:Destroy()
 assert(e.character.pose=='home' and #e.restores==1)
 c:SetEnabled(true);e.notify('ignored');e.blocked(false);e.step();c:Tick();e.run(2)
 assert(#e.claims==1 and #e.travel==1 and #e.restores==1)
 assert(c:GetState().phase=='destroyed')
end)
test('restore adapter failure is explicit and cannot lock the controller',function()
 local e=fixture();e.restoreError(true);e.controller:SetEnabled(true);e.step()
 assert(not e.controller:GetState().busy and e.controller:GetState().phase=='restore-error')
 assert(e.controller:GetState().lastError:find('restore failed',1,true))
end)
print('PASS '..count..' isolated charm-claim lifecycle scenarios; no live game adapter used')
