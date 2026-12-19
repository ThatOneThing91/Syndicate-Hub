"""Deterministic all-NPC quest queue regression tests.

Run: python tests/test_npc_quests.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/candidate.lua (or isolated controller).
"""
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

start = source.index('local function createNpcQuestController(deps)')
ending = '\n return self\nend'
controller = source[start:source.index(ending, start)+len(ending)]
harness = controller + r'''
local function fixture(options)
 options=options or {}
 local clock,sequence=0,0
 local queue={}
 local f={calls={},popups={},cancelled=0,reports={},live=true,travel=true,available={},nextReady=false}
 local function enqueue(at,thread)
  sequence+=1;table.insert(queue,{at=at,sequence=sequence,thread=thread})
 end
 local function spawn(fn) enqueue(clock,coroutine.create(fn)) end
 local function delay(seconds,fn) enqueue(clock+seconds,coroutine.create(fn)) end
 local function wait(seconds) return coroutine.yield(seconds) end
 function f:run(seconds)
  local untilTime=clock+seconds
  local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.sequence<b.sequence end)
   local event=queue[1]
   if not event or event.at>untilTime then break end
   table.remove(queue,1);clock=event.at
   local ok,seconds=coroutine.resume(event.thread);assert(ok,seconds)
   if coroutine.status(event.thread)~='dead' then enqueue(clock+(seconds or 0),event.thread) end
   steps+=1;assert(steps<10000,'scheduler spin')
  end
  clock=untilTime
 end
 f.wait=wait;f.delay=delay;f.now=function() return clock end
 f.controller=createNpcQuestController({
  requireSelection=options.requireSelection,
  readyForNext=options.withNextReady and function(name)
   if f.nextReadyError then error("readiness unavailable") end
   return f.nextReady and (not f.nextReadyName or name==f.nextReadyName)
  end or nil,
  isAvailable=options.withAvailability and function(name)
   if f.availabilityError then error('lookup failed') end
   return f.available[string.lower(name)]~=false
  end or nil,
  alive=function() return f.live end,
  now=function() return clock end,spawn=spawn,delay=delay,wait=wait,
  canTravel=function()
   f.lease=f.travel and 'held' or 'pending'
   if f.onCanTravel then f.onCanTravel() end
   return f.travel
  end,
  report=function(message) table.insert(f.reports,message) end,
  popup=function(npc,name) table.insert(f.popups,{npc,name}) end,
  cancelPopup=function() f.cancelled+=1 end,
  cancelTravel=function() f.cancelled+=1;f.lease=nil end,
  prompt=function(npc,shouldSend,continueVisit,reason)
   f.lastReason=reason
   if f.beforePrompt then f.beforePrompt(npc) end
   if not shouldSend() then return false end
   table.insert(f.calls,npc)
   if f.onPrompt then return f.onPrompt(npc,continueVisit,shouldSend) end
   return true
  end,
 })
 return f,f.controller
end
local function state(npc,index,name,progress,tasks)
 return {[npc]={QuestIndex=index,QuestName=name,TaskProgress=progress or {},CompletedItems={},
  RequiredTasks=tasks or {{Key='wins',Target=5},{Key='finds',Target=65}}}}
end
local function record(c,npc) return c.records[string.lower(npc)] end
local cases=0
local function check(name,fn) fn();cases+=1;print('PASS '..name) end

check('empty or incomplete quests do not trigger remote polling',function()
 local f,c=fixture();c:SetEnabled(true);f:run(120)
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=4,finds=65}));f:run(120)
 assert(#f.calls==0 and #f.popups==0)
end)

check('initial visible markers and server changes cover arbitrary NPC names',function()
 local f,c=fixture()
 c:OnMark('Surfer',true);c:OnMark('Miner',true);c:OnMark('Future NPC',true)
 f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end
 c:SetEnabled(true);f:run(30)
 assert(#f.calls==3 and #f.popups==0)
 assert(not record(c,'Future NPC').need)
end)

check('same-NPC keys are case-insensitive and repeated markers are inert',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnMark('Surfer',true);c:OnMark('SURFER',true);c:OnMark('surfer',true)
 f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end
 f:run(30);assert(#f.calls==1)
end)

check('ready tasks permit turn-in but never claim completion locally',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65}))
 f.onPrompt=function(npc) c:OnMark(npc,false) end
 f:run(10)
 assert(#f.calls==1 and #f.popups==0 and record(c,'Surfer').lastCompleted==nil)
end)

check('unknown, partial, empty and nonnumeric progress remain inert',function()
 local variants={{wins=5},{wins='5',finds=65},{wins=0/0,finds=65},{wins=4,finds=66}}
 for _,progress in ipairs(variants) do
  local f,c=fixture();c:SetEnabled(true)
  c:OnStateSync(state('Surfer',1,'Beach Captain',progress));f:run(30)
  assert(#f.calls==0)
 end
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Empty',1,'Empty',{},{}))
 c:OnStateSync(state('Unknown',1,'Unknown',{wins=5},{{Target=5}}))
 c:OnStateSync({Other={TaskProgress={wins=100}}})
 f:run(30);assert(#f.calls==0)
end)

check('partial sync omission never erases another NPC quest',function()
 local f,c=fixture();c:OnStateSync(state('Surfer',1,'Beach Captain'))
 c:OnStateSync(state('Miner',2,'Deep Dig'));c:OnStateSync({});c:SetEnabled(true);f:run(10)
 assert(record(c,'Surfer').activeKey=='1|Beach Captain' and #f.calls==0)
end)

check('readiness withdrawn before travel cancels a queued turn-in',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65}))
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=4,finds=65}))
 f:run(20);assert(#f.calls==0)
end)

check('scoped completion collects once and queues the next acceptance',function()
 local f,c=fixture();c:OnStateSync(state('Surfer',1,'Beach Captain'));c:SetEnabled(true)
 f.onPrompt=function(npc)
  c:OnStateSync(state(npc,2,'Beach Master'));c:OnMark(npc,false)
 end
 c:OnCompleted('Surfer',1,'Beach Captain');c:OnCompleted('Surfer',1,'Beach Captain')
 f:run(10);assert(#f.calls==1 and #f.popups==1 and record(c,'Surfer').activeKey=='2|Beach Master')
 c:OnCompleted('Surfer',1,'Beach Captain');f:run(10)
 assert(#f.calls==1 and #f.popups==1)
end)

check('multiple NPC completions queue while a physical prompt is yielding',function()
 local f,c=fixture();c:SetEnabled(true)
 f.onPrompt=function(npc)
  if #f.calls==1 then f.wait(4) end
  c:OnAccepted(npc..' next quest');c:OnMark(npc,false)
 end
 c:OnCompleted('Surfer',1,'Beach Captain');f:run(1)
 c:OnCompleted('Miner',2,'Dig');c:OnCompleted('Mime',22,'Encore');f:run(30)
 assert(#f.calls==3 and #f.popups==3 and not c.busy)
end)

check('turn-in completion during the prompt preserves the next acceptance',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnMark('Surfer',true)
 f.onPrompt=function(npc)
  if #f.calls==1 then
   c:OnCompleted(npc,1,'Beach Captain');c:OnMark(npc,false)
  else c:OnStateSync(state(npc,2,'Beach Master'));c:OnMark(npc,false) end
 end
 f:run(20)
 assert(#f.calls==2 and #f.popups==1 and not record(c,'Surfer').need)
end)

check('unscoped acceptance alone and remote return never confirm a quest',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Surfer',true)
 f.onPrompt=function() c:OnAccepted('Another NPC Quest') end
 f:run(120);assert(#f.calls==3 and record(c,'Surfer').need and #f.popups==0)
 for _=1,10 do c:OnMark('Surfer',true) end
 f:run(600);assert(#f.calls==3)
end)

check('same-identity acceptance needs corroborating scoped fresh state in either order',function()
 for _,first in ipairs({true,false}) do
  local f,c=fixture();c:OnStateSync(state('Mime',22,'Encore'));c:SetEnabled(true)
  f.onPrompt=function(npc)
   if first then c:OnAccepted('Encore') end
   c:OnStateSync(state(npc,22,'Encore'))
   if not first then c:OnAccepted('Encore') end
  end
  c:OnCompleted('Mime',22,'Encore');f:run(15)
  assert(#f.calls==1 and not record(c,'Mime').need)
  c:OnCompleted('Mime',22,'Encore');f:run(15)
  assert(#f.calls==2 and #f.popups==2)
 end
end)

check('old snapshots after completion do not cancel next acceptance',function()
 local f,c=fixture();c:OnStateSync(state('Surfer',1,'Beach Captain'));c:SetEnabled(true)
 c:OnCompleted('Surfer',1,'Beach Captain')
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65}))
 f.onPrompt=function(npc) c:OnMark(npc,false) end
 f:run(10);assert(#f.calls==1)
end)

check('repeatable same-identity tasks can become ready again after fresh acceptance',function()
 local f,c=fixture();c:OnStateSync(state('Mime',22,'Encore'));c:SetEnabled(true)
 f.onPrompt=function(npc)
  c:OnAccepted('Encore');c:OnStateSync(state(npc,22,'Encore'));c:OnMark(npc,false)
 end
 c:OnCompleted('Mime',22,'Encore');f:run(10)
 c:OnStateSync(state('Mime',22,'Encore',{wins=5,finds=65}));f:run(10)
 assert(#f.calls==2)
end)

check('OFF cancels scheduled work, restoration and popup watches',function()
 local f,c=fixture();c:OnMark('Surfer',true);c:SetEnabled(true);c:SetEnabled(false);f:run(30)
 assert(#f.calls==0 and f.cancelled==2)
end)

check('OFF/ON does not release the lock of a yielding InvokeServer',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Surfer',true)
 f.onPrompt=function(npc) if #f.calls==1 then f.wait(5) else c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end end
 f:run(1);assert(#f.calls==1 and c.busy)
 c:SetEnabled(false);c:SetEnabled(true);f:run(1)
 assert(#f.calls==1 and c.busy)
 f:run(20);assert(#f.calls==2 and not c.busy)
end)

check('disable during travel prevents the request and close cancels delayed work',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Surfer',true)
 f.beforePrompt=function() c:SetEnabled(false) end
 f:run(20);assert(#f.calls==0)
 local g,d=fixture();d:SetEnabled(true);d:OnMark('Surfer',true)
 g.onPrompt=function() g.wait(5) end
 g:run(1);d:Destroy();g:run(120)
 d:OnMark('Miner',true);d:OnCompleted('Miner',1,'Dig')
 assert(#g.calls==1 and #g.popups==0 and d.destroyed and not d.busy)
end)

check('busy gameplay defers travel without burning retry budget',function()
 local f,c=fixture();f.travel=false;c:SetEnabled(true);c:OnMark('Surfer',true);f:run(20)
 assert(#f.calls==0 and record(c,'Surfer').attempts==0)
 f.travel=true;f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end;f:run(5)
 assert(#f.calls==1)
end)

check('missing NPC attempts are bounded and cannot starve other NPCs',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnMark('Absent',true);c:OnMark('Surfer',true)
 f.beforePrompt=function(npc) if npc=='Absent' then error('NPC not loaded') end end
 f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end
 f:run(120)
 assert(#f.calls==1 and f.calls[1]=='Surfer' and record(c,'Absent').attempts==3)
end)

check('manually accepted quests while OFF remove stale pending actions',function()
 local f,c=fixture();c:OnMark('Surfer',true);c:OnMark('Surfer',false)
 c:OnStateSync(state('Surfer',1,'Beach Captain'));c:SetEnabled(true);f:run(20)
 assert(#f.calls==0)
end)

check('acquired lease releases when availability is withdrawn before the spawned prompt',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Surfer',true)
 f.onCanTravel=function() f.delay(0,function() c:OnMark('Surfer',false) end) end
 f:run(5)
 assert(#f.calls==0 and not c.busy and f.lease==nil,'pre-send withdrawn availability leaked acquired lease')
end)

check('deferred reservation releases when marker or state cancels the queue',function()
 for _,viaMarker in ipairs({true,false}) do
  local f,c=fixture();f.travel=false;c:SetEnabled(true)
  if viaMarker then c:OnMark('Surfer',true)
  else c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65})) end
  f:run(.5);assert(f.lease=='pending')
  if viaMarker then c:OnMark('Surfer',false)
  else c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=4,finds=65})) end
  f:run(2)
  assert(f.lease==nil and #f.calls==0,'cancelled deferred action leaked reservation')
 end
end)

check('initial incomplete sync cannot erase an observed ready marker before sending',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Surfer',true)
 c:OnStateSync(state('Surfer',1,'Beach Captain'))
 assert(record(c,'Surfer').need,'unmatched initial state cancelled the visible marker')
 f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end
 f:run(5);assert(#f.calls==1 and f.lease==nil)
end)

check('lease cleanup never releases the lease of a still-yielding physical worker',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Surfer',true)
 f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false);f.wait(5) end
 f:run(1);assert(c.busy and f.lease=='held')
 c:OnMark('Miner',true);c:OnMark('Miner',false)
 f:run(1);assert(c.busy and f.lease=='held')
 f:run(5);assert(not c.busy and f.lease==nil)
end)

check('unknown same-quest task snapshots preserve known readiness and queued turn-in',function()
 local partialStates={
  {QuestIndex=1,QuestName='Beach Captain'},
  {QuestIndex=1,QuestName='Beach Captain',TaskProgress={wins=5}},
  {QuestIndex=1,QuestName='Beach Captain',RequiredTasks={{Key='wins',Target=5},{Key='finds',Target=65}},TaskProgress={wins=5}},
  {QuestIndex=1,QuestName='Beach Captain',RequiredTasks={{Key='wins',Target=5}},TaskProgress={wins='5'}},
  {QuestIndex=1,QuestName='Beach Captain',RequiredTasks={},TaskProgress={}},
 }
 for _,partial in ipairs(partialStates) do
  local f,c=fixture();f.travel=false;c:SetEnabled(true)
  c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65}));f:run(.5)
  c:OnStateSync({Surfer=partial})
  assert(record(c,'Surfer').ready and record(c,'Surfer').need,'unknown snapshot erased known readiness')
  f.travel=true;f.onPrompt=function(npc) c:OnMark(npc,false) end
  f:run(10);assert(#f.calls==1)
 end
end)

check('unknown readiness for a new quest never inherits the previous quest readiness',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65}))
 c:OnStateSync({Surfer={QuestIndex=2,QuestName='Beach Master'}})
 assert(not record(c,'Surfer').ready and not record(c,'Surfer').need)
 f:run(10);assert(#f.calls==0)
end)

check('positive incomplete evidence cancels readiness even with other progress missing',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65}))
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=4}))
 assert(not record(c,'Surfer').ready and not record(c,'Surfer').need)
 f:run(10);assert(#f.calls==0)
end)

check('unknown same-quest snapshots do not renew an exhausted retry budget',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65}));f:run(120)
 assert(#f.calls==3)
 for _=1,5 do
  c:OnStateSync({Surfer={QuestIndex=1,QuestName='Beach Captain'}})
  c:OnStateSync(state('Surfer',1,'Beach Captain',{wins=5,finds=65}))
 end
 f:run(120);assert(#f.calls==3 and record(c,'Surfer').attempts==3)
end)

check('actual lookup and dialogue failures remain visible during bounded retries',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
 f.onPrompt=function() error('Quest dialogue did not appear',0) end
 f:run(60)
 assert(#f.calls==3 and not c.busy and f.lease==nil)
 assert(string.find(f.reports[#f.reports],'Quest dialogue did not appear',1,true))
 assert(string.find(f.reports[#f.reports],'Toggle off/on to retry.',1,true))
end)

check('reward collection and next acceptance retain one physical visit',function()
 local f,c=fixture();c:OnStateSync(state('Sam',1,'Old Quest',{wins=5,finds=65}));c:SetEnabled(true)
 local phases=0
 f.onPrompt=function(npc,continueVisit,firstSend)
  phases+=1
  c:OnCompleted(npc,1,'Old Quest')
  assert(not firstSend(),'completed phase must stop its own dialogue')
  local nextSend=continueVisit(function() return f.live end)
  assert(type(nextSend)=='function' and f.lease=='held' and #f.calls==1)
  assert(c.pending and c.pending.reason=='next' and not c.pending.sent)
  assert(nextSend());phases+=1
  c:OnAccepted('New Quest');c:OnStateSync(state(npc,2,'New Quest'));c:OnMark(npc,false)
  assert(not nextSend() and continueVisit(function() return true end)==nil)
  assert(f.lease=='held','controller released the physical visit between phases')
 end
 f:run(10)
 assert(phases==2 and #f.calls==1 and #f.popups==1 and not c.busy and f.lease==nil)
 assert(not record(c,'Sam').need and record(c,'Sam').activeKey=='2|New Quest')
end)

check('completion arriving just after marker false chains before returning',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
 f.onPrompt=function(npc,continueVisit,firstSend)
  c:OnMark(npc,false)
  assert(firstSend(),'marker hiding must not finish the reward dialogue')
  f.delay(.2,function() c:OnCompleted(npc,1,'Old Quest') end)
  while firstSend() do f.wait(.05) end -- The native dialogue waits for completion.
  local nextSend=continueVisit(function() return true end)
  assert(nextSend and nextSend() and #f.calls==1 and f.lease=='held')
  c:OnStateSync(state(npc,2,'New Quest'));c:OnMark(npc,false)
 end
 f:run(10)
 assert(#f.calls==1 and #f.popups==1 and not record(c,'Sam').need and f.lease==nil)
end)

check('late reward marker false cannot erase an unsent next-quest phase',function()
 for _,beforePhase in ipairs({true,false}) do
  local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
  f.onPrompt=function(npc,continueVisit)
   c:OnCompleted(npc,1,'Old Quest');c:OnMark(npc,true)
   if beforePhase then f.delay(.1,function() c:OnMark(npc,false) end) end
   local nextSend=continueVisit(function() return true end)
   assert(nextSend and record(c,npc).need)
   if not beforePhase then c:OnMark(npc,false) end
   f.wait(.2) -- Reward-popup dismissal gate owned by the physical adapter.
   assert(record(c,npc).need and not c.pending.sent,'old false marker cancelled unsent acceptance')
   assert(nextSend());c:OnStateSync(state(npc,2,'New Quest'));c:OnMark(npc,false)
  end
  f:run(10);assert(#f.calls==1 and not record(c,'Sam').need and f.lease==nil)
 end
end)

check('manual scoped acceptance during popup handoff prevents another Talk',function()
 local f,c=fixture();c:OnStateSync(state('Sam',1,'Old Quest'));c:SetEnabled(true);c:OnMark('Sam',true)
 f.onPrompt=function(npc,continueVisit)
  c:OnCompleted(npc,1,'Old Quest')
  local nextSend=continueVisit(function() return true end)
  assert(nextSend and not c.pending.sent)
  c:OnAccepted('New Quest');c:OnStateSync(state(npc,2,'New Quest'));c:OnMark(npc,false)
  assert(not nextSend(),'manual acceptance should cancel the queued native Talk')
 end
 f:run(10);assert(#f.calls==1 and not record(c,'Sam').need)
end)

check('late reward marker false after second Talk opens cannot confirm next acceptance alone',function()
 for _,acceptedFirst in ipairs({true,false}) do
  local f,c=fixture();c:OnStateSync(state('Sam',1,'Old Quest'));c:SetEnabled(true);c:OnMark('Sam',true)
  f.onPrompt=function(npc,continueVisit)
   c:OnCompleted(npc,1,'Old Quest')
   local nextSend=continueVisit(function() return true end);assert(nextSend and nextSend())
   c:OnMark(npc,false)
   assert(record(c,npc).need and nextSend(),'late reward marker falsely completed the new Talk')
   f.wait(.2);assert(record(c,npc).need)
   if acceptedFirst then
    c:OnAccepted('New Quest')
   else
    c:OnStateSync(state(npc,2,'New Quest'))
   end
   assert(not nextSend(),'actual acceptance evidence did not finish the next quest')
  end
  f:run(10);assert(#f.calls==1 and not record(c,'Sam').need and f.lease==nil)
 end
end)

check('same-identity manual acceptance during handoff needs fresh scoped corroboration',function()
 local f,c=fixture();c:OnStateSync(state('Mime',22,'Encore'));c:SetEnabled(true);c:OnMark('Mime',true)
 f.onPrompt=function(npc,continueVisit)
  c:OnCompleted(npc,22,'Encore')
  local nextSend=continueVisit(function() return true end)
  assert(nextSend and not c.pending.sent)
  c:OnAccepted('Encore');assert(record(c,npc).need)
  c:OnStateSync(state(npc,22,'Encore'))
  assert(not nextSend(),'fresh scoped repeatable acceptance was not recognized')
 end
 f:run(10);assert(#f.calls==1 and not record(c,'Mime').need)
end)

check('same-identity manual acceptance during the initial handoff delay avoids duplicate Talk',function()
 local f,c=fixture();c:OnStateSync(state('Mime',22,'Encore'));c:SetEnabled(true);c:OnMark('Mime',true)
 f.onPrompt=function(npc,continueVisit)
  c:OnCompleted(npc,22,'Encore')
  f.delay(.1,function()
   c:OnAccepted('Encore');c:OnStateSync(state(npc,22,'Encore'));c:OnMark(npc,false)
  end)
  assert(continueVisit(function() return true end)==nil)
 end
 f:run(10);assert(#f.calls==1 and not record(c,'Mime').need)
end)

check('OFF during same-visit handoff prevents next acceptance and releases reservation',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
 f.onPrompt=function(npc,continueVisit)
  c:OnCompleted(npc,1,'Old Quest')
  f.delay(.1,function() c:SetEnabled(false) end)
  assert(continueVisit(function() return true end)==nil)
 end
 f:run(10);assert(#f.calls==1 and not c.busy and f.lease==nil)
end)

check('one next-accept continuation is bounded and other NPCs retain queue order',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true);c:OnMark('Miner',true)
 f.onPrompt=function(npc,continueVisit)
  if npc=='Sam' and #f.calls==1 then
   c:OnCompleted(npc,1,'Old Quest')
   local nextSend=continueVisit(function() return true end);assert(nextSend and nextSend())
   c:OnCompleted(npc,2,'Immediately Finished')
   assert(continueVisit(function() return true end)==nil,'visit chained more than one acceptance')
  else c:OnAccepted(npc..' next quest');c:OnMark(npc,false) end
 end
 f:run(10)
 assert(#f.calls==3 and f.calls[1]=='Sam' and f.calls[2]=='Miner' and f.calls[3]=='Sam')
end)

check('late first completion after scoped new quest closes reward once without reopening acceptance',function()
 local f,c=fixture();c:OnStateSync(state('Sam',1,'Old Quest'));c:SetEnabled(true);c:OnMark('Sam',true)
 f.onPrompt=function(npc) c:OnStateSync(state(npc,2,'New Quest'));c:OnMark(npc,false) end
 f:run(5);assert(#f.calls==1 and not record(c,'Sam').need)
 c:OnCompleted('Sam',1,'Old Quest');c:OnCompleted('Sam',1,'Old Quest')
 f:run(5)
 assert(#f.calls==1 and #f.popups==1 and not record(c,'Sam').need)
 assert(record(c,'Sam').activeKey=='2|New Quest' and record(c,'Sam').lastCompleted==nil)
end)

check('NPC reload renews exhausted known work once without requiring a toggle',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
 f.beforePrompt=function() error('NPC not loaded') end
 f:run(90);assert(record(c,'Sam').attempts==3 and #f.calls==0)
 c:OnMark('Sam',true);f:run(30);assert(record(c,'Sam').attempts==3)
 assert(c:OnNpcAvailable('SAM'));assert(not c:OnNpcAvailable('Sam'))
 f.beforePrompt=nil;f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end
 f:run(10);assert(#f.calls==1 and not record(c,'Sam').need)
end)

check('NPC discovery cannot invent quests or disturb nonexhausted work',function()
 local f,c=fixture();c:SetEnabled(true)
 assert(not c:OnNpcAvailable('Decoration') and c.records.decoration==nil)
 c:OnMark('Sam',true)
 local before=record(c,'Sam').readyAt
 assert(not c:OnNpcAvailable('Sam') and record(c,'Sam').readyAt==before)
 f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end
 f:run(5);assert(not c:OnNpcAvailable('Sam') and #f.calls==1)
end)

check('NPC reload while off only readies existing work for the next enable',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
 f.beforePrompt=function() error('NPC not loaded') end
 f:run(90);c:SetEnabled(false)
 assert(c:OnNpcAvailable('Sam'));f:run(10);assert(#f.calls==0)
 f.beforePrompt=nil;f.onPrompt=function(npc) c:OnAccepted(npc..' accepted quest');c:OnMark(npc,false) end
 c:SetEnabled(true);f:run(10);assert(#f.calls==1)
end)

check('NPC discovery during the third active attempt cannot reset or overlap it',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
 f.onPrompt=function() if #f.calls==3 then f.wait(5) end end
 f:run(23)
 assert(c.busy and record(c,'Sam').attempts==3 and #f.calls==3)
 assert(not c:OnNpcAvailable('Sam') and record(c,'Sam').attempts==3)
 f:run(60);assert(#f.calls==3 and not c.busy)
end)

check('optional indices match delayed superseded completions in either direction',function()
 for _,oldIndex in ipairs({false,1,'1'}) do
  for _,newIndex in ipairs({false,2}) do
   for _,completedIndex in ipairs({false,1,'1'}) do
    local f,c=fixture();c:SetEnabled(true)
    c:OnStateSync(state('Sam',oldIndex or nil,'Old | Quest',{wins=0,finds=0}))
    c:OnStateSync(state('Sam',newIndex or nil,'New | Quest',{wins=0,finds=0}))
    c:OnCompleted('Sam',completedIndex or nil,'Old | Quest')
    local replayIndex
    if not completedIndex then replayIndex=1 end
    c:OnCompleted('Sam',replayIndex,'Old | Quest')
    assert(not record(c,'Sam').need and record(c,'Sam').completionRevision==0)
    assert(record(c,'Sam').active.QuestName=='New | Quest' and #f.popups==1)
    f:run(2);assert(#f.calls==0)
   end
  end
 end
end)

check('optional-index enrichment is not evidence of new acceptance',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Sam',nil,'Repeatable',{wins=0,finds=0}));c:OnMark('Sam',true)
 local key=record(c,'Sam').activeKey
 c:OnStateSync(state('Sam',7,'Repeatable',{wins=0,finds=0}))
 assert(record(c,'Sam').need and record(c,'Sam').activeKey==key)
 assert(record(c,'Sam').activeIdentity.index=='7' and next(record(c,'Sam').supersededKeys)==nil)
 c:OnStateSync({Sam={QuestName='Repeatable'}})
 assert(record(c,'Sam').need and record(c,'Sam').activeIdentity.index=='7')
 assert(record(c,'Sam').activeKey==key,'indexless snapshot invented a quest transition')
end)

check('known index survives partial same-quest snapshots and preserves readiness',function()
 local f,c=fixture();f.travel=false;c:SetEnabled(true)
 c:OnStateSync(state('Sam',8,'Ready Quest',{wins=5,finds=65}))
 local cycle,key=record(c,'Sam').cycle,record(c,'Sam').activeKey
 c:OnStateSync({Sam={QuestName='Ready Quest'}})
 assert(record(c,'Sam').ready and record(c,'Sam').need and record(c,'Sam').cycle==cycle)
 assert(record(c,'Sam').activeKey==key and record(c,'Sam').activeIdentity.index=='8')
 c:OnCompleted('Sam',nil,'Ready Quest')
 assert(record(c,'Sam').lastCompleted=='8|Ready Quest')
 c:OnCompleted('Sam',8,'Ready Quest')
 assert(#f.popups==1,'optional index duplicated the same completion')
end)

check('explicit conflicting indices distinguish same-name quests while current optional completion wins',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Sam',1,'Repeatable',{wins=0,finds=0}))
 c:OnStateSync(state('Sam',2,'Repeatable',{wins=0,finds=0}))
 c:OnStateSync({Sam={QuestName='Repeatable'}})
 c:OnCompleted('Sam',1,'Repeatable')
 assert(not record(c,'Sam').need and record(c,'Sam').completionRevision==0 and #f.popups==1)
 c:OnCompleted('Sam',nil,'Repeatable')
 assert(record(c,'Sam').need and record(c,'Sam').reason=='next')
 assert(record(c,'Sam').lastCompleted=='2|Repeatable' and record(c,'Sam').completionRevision==1)
 c:OnCompleted('Sam',2,'Repeatable')
 assert(#f.popups==2,'current repeatable completion was swallowed or duplicated')
end)

check('unmatched explicit index is not discarded merely for a superseded same-name quest',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Sam',1,'Repeatable',{wins=0,finds=0}))
 c:OnStateSync(state('Sam',2,'Repeatable',{wins=0,finds=0}))
 c:OnCompleted('Sam',3,'Repeatable')
 assert(record(c,'Sam').need and record(c,'Sam').lastCompleted=='3|Repeatable' and #f.popups==1)
end)

check('same-name repeatable acceptance remains completable across optional-index snapshots',function()
 for _,initialIndex in ipairs({false,22}) do
  local f,c=fixture();c:OnStateSync(state('Mime',initialIndex or nil,'Encore'));c:SetEnabled(true)
  f.onPrompt=function(npc)
   c:OnAccepted('Encore');c:OnStateSync(state(npc,nil,'Encore'));c:OnMark(npc,false)
  end
  c:OnCompleted('Mime',22,'Encore');f:run(5)
  assert(#f.calls==1 and not record(c,'Mime').need)
  c:OnCompleted('Mime',nil,'Encore');f:run(5)
  assert(#f.calls==2 and #f.popups==2 and not record(c,'Mime').need)
 end
end)


check('first Talk marker hiding never confirms acceptance before a real quest update',function()
 for _,viaState in ipairs({false,true}) do
  local f,c=fixture();c:SetEnabled(true);c:OnMark('Mime',true)
  f.onPrompt=function(npc,_,shouldSend)
   c:OnMark(npc,false)
   assert(record(c,npc).need and shouldSend(),'Talk marker hiding stopped first acceptance')
   assert(not record(c,npc).acceptedSinceCompletion and not c.pending.confirmed)
   f.wait(2)
   assert(shouldSend(),'dialogue must wait for its delayed acceptance choice')
   if viaState then
    c:OnStateSync(state(npc,22,'Encore'))
    assert(shouldSend(),'first snapshot after Talk was mistaken for a new acceptance')
   end
   c:OnAccepted('Encore')
   assert(not shouldSend(),'accepted quest did not finish the first Talk')
  end
  f:run(5)
  assert(#f.calls==1 and not record(c,'Mime').need and not c.busy)
 end
end)

check('ready reward dialogue survives bare marker hiding until scoped completion',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Mime',22,'Encore',{wins=5,finds=65}))
 f.onPrompt=function(npc,continueVisit,shouldSend)
  c:OnMark(npc,false);f.wait(.2)
  assert(record(c,npc).need and shouldSend() and #f.popups==0)
  c:OnCompleted(npc,22,'Encore')
  assert(not shouldSend(),'scoped completion did not finish reward phase')
  local nextSend=continueVisit(function() return true end);assert(nextSend and nextSend())
  c:OnAccepted('Encore');c:OnStateSync(state(npc,22,'Encore'));c:OnMark(npc,false)
 end
 f:run(5)
 assert(#f.calls==1 and #f.popups==1 and not record(c,'Mime').need)
end)

check('a marker false cannot erase queued next acceptance before a visit starts',function()
 local f,c=fixture();f.travel=false;c:SetEnabled(true)
 c:OnCompleted('Mime',22,'Encore');c:OnMark('Mime',true);c:OnMark('Mime',false)
 f:run(2)
 assert(record(c,'Mime').need and record(c,'Mime').reason=='next' and #f.calls==0)
 f.travel=true
 f.onPrompt=function(npc) c:OnAccepted('Encore');c:OnMark(npc,false) end
 f:run(5)
 assert(#f.calls==1 and not record(c,'Mime').need)
end)

check('withdrawn unsent markers do not fabricate acceptance or cancel scoped readiness',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Mime',true);c:OnMark('Mime',false)
 assert(not record(c,'Mime').need and not record(c,'Mime').acceptedSinceCompletion)
 for _,message in ipairs(f.reports) do assert(not message:find('action confirmed',1,true)) end
 c:OnStateSync(state('Mime',22,'Encore',{wins=5,finds=65}))
 c:OnMark('Mime',true);c:OnMark('Mime',false)
 assert(record(c,'Mime').need and record(c,'Mime').ready,'marker hiding erased scoped turn-in readiness')
end)
check('progress reset during a claim waits for delayed completion before the next acceptance',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Mime',22,'Encore',{wins=5,finds=65}))
 f.onPrompt=function(npc,continueVisit,shouldSend)
  c:OnMark(npc,false)
  c:OnStateSync(state(npc,22,'Encore',{wins=0,finds=0}))
  assert(record(c,npc).need and shouldSend(),'progress reset cancelled the unfinished reward claim')
  f.wait(2)
  assert(shouldSend() and #f.popups==0,'claim completed without a completion event')
  c:OnCompleted(npc,22,'Encore')
  local nextSend=continueVisit(function() return true end);assert(nextSend and nextSend())
  c:OnAccepted('Encore');c:OnStateSync(state(npc,22,'Encore'));c:OnMark(npc,false)
 end
 f:run(6)
 assert(#f.calls==1 and #f.popups==1 and not record(c,'Mime').need)
 assert(f.lastReason=='ready','physical visit did not receive its initial quest purpose')
end)

check('complete tasks permit interaction before claim availability changes',function()
 local f,c=fixture();c:SetEnabled(true)
 local snapshot=state('Sam',1,'Ready After Talk',{wins=5,finds=65})
 snapshot.Sam.ReadyToClaim=false
 c:OnStateSync(snapshot)
 assert(record(c,'Sam').ready and record(c,'Sam').need and record(c,'Sam').reason=='ready')
 f.onPrompt=function(npc) c:OnMark(npc,false) end
 f:run(2)
 assert(#f.calls==1 and #f.popups==0 and record(c,'Sam').lastCompleted==nil)
 local g,d=fixture();d:SetEnabled(true)
 d:OnStateSync({Sam={QuestName='Unknown Tasks',ReadyToClaim=false}});g:run(2)
 assert(#g.calls==0,'false availability must not invent task completion')
end)

check('scoped readiness upgrades an earlier marker before it disappears',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
 c:OnStateSync(state('Sam',1,'Ready Quest',{wins=5,finds=65}))
 c:OnMark('Sam',false)
 assert(record(c,'Sam').need and record(c,'Sam').reason=='ready')
 f:run(2);assert(#f.calls==1 and #f.popups==0)
end)

check('qualified quest NPCs receive one bootstrap interaction per enable',function()
 local f,c=fixture()
 assert(not c:OnNpcAvailable('Sam',true),'discovery must not travel while disabled')
 assert(c.records.sam and record(c,'Sam').discoveryEligible)
 assert(not c:OnNpcAvailable('Shopkeeper') and not c.records.shopkeeper)
 f.onPrompt=function() return 'unavailable' end
 c:SetEnabled(true);f:run(120)
 assert(#f.calls==1 and f.lastReason=='discover' and not record(c,'Sam').need)
 assert(not record(c,'Sam').acceptedSinceCompletion and #f.popups==0)
 for _,message in ipairs(f.reports) do assert(not message:find('action confirmed',1,true)) end
 for _=1,5 do c:OnNpcAvailable('Sam',true) end
 f:run(120);assert(#f.calls==1,'repeated discovery started periodic Talk polling')
 c:SetEnabled(false);c:SetEnabled(true);f:run(2)
 assert(#f.calls==2,'re-enable should permit one fresh discovery interaction')
end)

check('a discovery state snapshot alone never fabricates quest acceptance',function()
 local f,c=fixture();c:SetEnabled(true);c:OnNpcAvailable('Sam',true)
 f.onPrompt=function(npc,_,shouldSend)
  c:OnStateSync(state(npc,1,'Already Active',{wins=0,finds=0}))
  assert(record(c,npc).need and shouldSend(),'initial active status was mistaken for acceptance')
  assert(not c.pending.confirmed and not record(c,npc).acceptedSinceCompletion)
  return 'unavailable'
 end
 f:run(10)
 assert(#f.calls==1 and not record(c,'Sam').need and #f.popups==0)
 c:OnNpcAvailable('Sam',true);f:run(10)
 assert(#f.calls==1,'known active quest must wait for a real readiness update')
 c:OnStateSync(state('Sam',1,'Already Active',{wins=5,finds=65}))
 f.onPrompt=function() return true end;f:run(2)
 assert(#f.calls==2 and record(c,'Sam').reason=='ready')
end)

check('explicit inactive dialogue defers discovery readiness without confirming it',function()
 local f,c=fixture();c:SetEnabled(true);c:OnNpcAvailable('Sam',true)
 f.onPrompt=function(npc)
  c:OnStateSync(state(npc,1,'Ready Now',{wins=5,finds=65}))
  c:OnMark(npc,false)
  return 'unavailable'
 end
 f:run(2)
 assert(#f.calls==1 and not record(c,'Sam').need and record(c,'Sam').deferred and record(c,'Sam').reason=='ready')
 assert(not record(c,'Sam').acceptedSinceCompletion and #f.popups==0)
end)

check('discovery upgraded by a real marker still needs normal acceptance confirmation',function()
 local f,c=fixture();c:SetEnabled(true);c:OnNpcAvailable('Sam',true)
 c:OnMark('Sam',true)
 assert(record(c,'Sam').reason=='marker')
 f.onPrompt=function(npc) c:OnAccepted('First Quest');c:OnMark(npc,false) end
 f:run(2)
 assert(#f.calls==1 and not record(c,'Sam').need and record(c,'Sam').acceptedSinceCompletion)
end)

check('explicit unavailable replies defer every phase and immediately release other NPCs',function()
 for _,reason in ipairs({'discover','marker','ready','next'}) do
  local f,c=fixture();c:SetEnabled(true)
  if reason=='discover' then c:OnNpcAvailable('Sam',true)
  elseif reason=='marker' then c:OnMark('Sam',true)
  elseif reason=='ready' then c:OnStateSync(state('Sam',1,'Ready Quest',{wins=5,finds=65}))
  else c:OnCompleted('Sam',1,'Old Quest') end
  local acceptedBefore=record(c,'Sam').acceptedSinceCompletion
  f.onPrompt=function(npc)
   if npc=='Sam' then
    if #f.calls==1 then c:OnMark('Miner',true) end
    return 'unavailable'
   end
   c:OnAccepted('Dig');c:OnMark('Miner',false)
  end
  f:run(1)
  assert(#f.calls==2 and f.calls[1]=='Sam' and f.calls[2]=='Miner','unavailable phase delayed the queue: '..reason)
  assert(not record(c,'Sam').need and record(c,'Sam').deferred and record(c,'Sam').acceptedSinceCompletion==acceptedBefore)
  f:run(120);assert(#f.calls==2,'unavailable reply was repeatedly retried: '..reason)
  c:SetEnabled(false);c:SetEnabled(true);f:run(1)
  assert(#f.calls==3,'explicit re-enable did not retry deferred '..reason)
 end
end)

check('deferred turn-in resumes after a real new progress transition',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnStateSync(state('Sam',1,'Ready Quest',{wins=5,finds=65}))
 f.onPrompt=function() return 'unavailable' end
 f:run(2);assert(#f.calls==1 and record(c,'Sam').deferred)
 c:OnStateSync(state('Sam',1,'Ready Quest',{wins=5,finds=65}));f:run(2)
 assert(#f.calls==1,'identical stale readiness repeatedly reopened dialogue')
 c:OnStateSync(state('Sam',1,'Ready Quest',{wins=4,finds=65}))
 c:OnStateSync(state('Sam',1,'Ready Quest',{wins=5,finds=65}))
 assert(record(c,'Sam').need and not record(c,'Sam').deferred)
 f:run(2);assert(#f.calls==2)
end)

check('same-name repeated quest accepts marker and acceptance events in either order',function()
 for _,markerFirst in ipairs({true,false}) do
  local f,c=fixture();c:OnStateSync(state('Mime',22,'Encore'));c:SetEnabled(true)
  f.onPrompt=function(npc)
   if markerFirst then c:OnMark(npc,false) end
   c:OnAccepted('Encore')
   if not markerFirst then c:OnMark(npc,false) end
   c:OnStateSync(state(npc,22,'Encore',{wins=0,finds=0}))
  end
  for cycle=1,3 do
   c:OnCompleted('Mime',22,'Encore');f:run(2)
   assert(#f.calls==cycle and #f.popups==cycle and not record(c,'Mime').need)
   assert(record(c,'Mime').acceptedSinceCompletion)
  end
 end
end)

check('manual new quest acceptance clears a previously deferred action while off',function()
 local f,c=fixture();c:OnStateSync(state('Sam',1,'Old Quest'));c:SetEnabled(true)
 c:OnCompleted('Sam',1,'Old Quest')
 f.onPrompt=function() return 'unavailable' end
 f:run(2);assert(#f.calls==1 and record(c,'Sam').deferred)
 c:SetEnabled(false);c:OnStateSync(state('Sam',2,'New Quest',{wins=0,finds=0}))
 assert(not record(c,'Sam').deferred and not record(c,'Sam').need)
 c:SetEnabled(true);f:run(5)
 assert(#f.calls==1,'manual acceptance left a stale deferred visit')
end)

check('first marker-triggered Talk snapshot establishes state without accepting it',function()
 for _,markerHidden in ipairs({false,true}) do
  local f,c=fixture();c:SetEnabled(true);c:OnMark('Sam',true)
  f.onPrompt=function(npc,_,shouldSend)
   if markerHidden then c:OnMark(npc,false) end
   c:OnStateSync(state(npc,1,'Already Active',{wins=0,finds=0}))
   assert(record(c,npc).need and shouldSend() and not c.pending.confirmed)
   assert(not record(c,npc).acceptedSinceCompletion)
   f.wait(.5)
   assert(shouldSend(),'initial state ended an unaccepted conversation')
   c:OnAccepted('Already Active')
   assert(not shouldSend(),'matching accepted event failed to corroborate scoped state')
  end
  f:run(2);assert(#f.calls==1 and not record(c,'Sam').need)
 end
end)

check('known completed identity distinguishes the next quest from an initial status snapshot',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnCompleted('Sam',1,'Old Quest')
 f.onPrompt=function(npc,_,shouldSend)
  c:OnStateSync(state(npc,2,'New Quest',{wins=0,finds=0}))
  assert(not shouldSend(),'known old-to-new quest transition was lost')
 end
 f:run(2);assert(#f.calls==1 and not record(c,'Sam').need)
end)

check('selection-required controller never moves or closes popups without a choice',function()
 local f,c=fixture({requireSelection=true});c:SetEnabled(true)
 c:OnNpcAvailable('Sam',true);c:OnMark('Miner',true)
 c:OnStateSync(state('Surfer',1,'Complete',{wins=5,finds=65}))
 c:OnCompleted('Mime',22,'Encore');f:run(120)
 assert(#f.calls==0 and #f.popups==0 and not c.busy and c:GetTarget()==nil)
 assert(record(c,'Miner').need and record(c,'Mime').reason=='next','unselected state was discarded')
 assert(f.reports[#f.reports]:find('Choose an NPC',1,true))
end)

check('only selected NPC receives queued interactions or completion popup actions',function()
 local f,c=fixture({requireSelection=true});c:SetTarget('Sam');c:SetEnabled(true)
 c:OnMark('Miner',true);c:OnCompleted('Mime',22,'Encore')
 c:OnCompleted('Sam',1,'Old Quest')
 f.onPrompt=function(npc) if npc=='Sam' then c:OnAccepted('New Quest');c:OnMark(npc,false) end end
 f:run(20)
 assert(#f.calls==1 and f.calls[1]=='Sam' and #f.popups==1 and f.popups[1][1]=='Sam')
 assert(record(c,'Miner').need and record(c,'Mime').reason=='next')
 assert(c:SetTarget('Mime'));f:run(40)
 assert(#f.calls==4,'selected Mime should exhaust only its own bounded unconfirmed attempts')
 for i=2,#f.calls do assert(f.calls[i]=='Mime') end
end)

check('selected Sam refreshes stale incomplete state once per enable without false acceptance',function()
 local f,c=fixture({requireSelection=true})
 c:OnStateSync(state('Sam',1,'Old Status',{wins=0,finds=0}))
 c:SetTarget('Sam')
 f.onPrompt=function(npc,_,shouldSend)
  assert(npc=='Sam' and f.lastReason=='discover')
  c:OnStateSync(state(npc,1,'Old Status',{wins=0,finds=0}))
  assert(shouldSend() and not c.pending.confirmed,'old state ended selected refresh')
  return 'unavailable'
 end
 c:SetEnabled(true);f:run(120)
 assert(#f.calls==1 and record(c,'Sam').deferred)
 assert(not c:SetTarget('sam') and not c:SetTarget(' Sam '))
 for _=1,5 do c:OnNpcAvailable('Sam',true) end
 f:run(120);assert(#f.calls==1,'repeated enabled prompt caused a refresh loop')
 c:SetEnabled(false);c:SetEnabled(true);f:run(2);assert(#f.calls==2)
end)

check('selected refresh preserves ready and next phases rather than replacing the chain',function()
 for _,reason in ipairs({'ready','next'}) do
  local f,c=fixture({requireSelection=true})
  c:OnStateSync(state('Sam',1,'Old Quest',{wins=5,finds=65}))
  if reason=='next' then c:OnCompleted('Sam',1,'Old Quest') end
  c:SetTarget('Sam');c:SetEnabled(true)
  f.onPrompt=function(npc)
   assert(f.lastReason==reason,'explicit refresh overwrote '..reason)
   c:OnStateSync(state(npc,2,'New Quest',{wins=0,finds=0}))
  end
  f:run(2);assert(#f.calls==1 and not record(c,'Sam').need)
  c:OnNpcAvailable('Sam',true);f:run(20)
  assert(#f.calls==1,'prompt re-enabling after success repeated the visit')
 end
end)

check('target switch invalidates the old phase while preserving its physical busy lock',function()
 local f,c=fixture({requireSelection=true});c:SetTarget('Sam');c:SetEnabled(true)
 local oldStopped=false
 f.onPrompt=function(npc,_,shouldSend)
  if npc=='Sam' then
   f.wait(5);oldStopped=not shouldSend();return false
  end
  c:OnAccepted('Next Quest');c:OnMark(npc,false)
 end
 f:run(1);assert(#f.calls==1 and c.busy)
 c:SetTarget('Miner');c:OnMark('Miner',true);f:run(1)
 assert(#f.calls==1 and c.busy,'target switch overlapped yielding Talk requests')
 c:OnCompleted('Sam',1,'Late Reward');assert(#f.popups==0,'old target reward was auto-dismissed')
 f:run(10)
 assert(oldStopped and #f.calls==2 and f.calls[2]=='Miner' and not c.busy)
 assert(c:GetTarget()=='Miner')
end)

check('clearing selection cancels a visit and never falls back to queued NPCs',function()
 local f,c=fixture({requireSelection=true});c:SetTarget('Sam');c:SetEnabled(true);c:OnMark('Miner',true)
 f.onPrompt=function(_,_,shouldSend) f.wait(3);assert(not shouldSend());return false end
 f:run(1);c:SetTarget(nil);f:run(20)
 assert(#f.calls==1 and c:GetTarget()==nil and not c.busy)
 c:OnCompleted('Miner',1,'Dig');f:run(120)
 assert(#f.calls==1 and #f.popups==0)
end)

check('unavailable selected NPC never falls back or burns attempts and resumes on availability',function()
 local f,c=fixture({requireSelection=true,withAvailability=true});f.available.sam=false
 c:SetTarget('Sam');c:SetEnabled(true);c:OnMark('Sam',true);c:OnMark('Miner',true);f:run(120)
 assert(#f.calls==0 and record(c,'Sam').attempts==0 and c:GetTarget()=='Sam')
 f.available.sam=true
 f.onPrompt=function(npc) assert(npc=='Sam');c:OnAccepted('Work');c:OnMark(npc,false) end
 c:OnNpcAvailable('Sam',true);f:run(2)
 assert(#f.calls==1 and not record(c,'Sam').need)
end)

check('native prompt disabling during selected dialogue does not cancel its reward chain',function()
 local f,c=fixture({requireSelection=true,withAvailability=true})
 c:OnStateSync(state('Sam',1,'Old Quest',{wins=5,finds=65}));c:SetTarget('Sam');c:SetEnabled(true)
 f.onPrompt=function(npc,continueVisit,shouldSend)
  f.available.sam=false
  assert(shouldSend(),'native Talk disabling cancelled current phase')
  c:OnCompleted(npc,1,'Old Quest')
  local nextSend=continueVisit(function() return true end)
  assert(nextSend and nextSend(),'disabled prompt cancelled same-visit acceptance')
  c:OnStateSync(state(npc,2,'New Quest',{wins=0,finds=0}))
 end
 f:run(3)
 assert(#f.calls==1 and #f.popups==1 and not record(c,'Sam').need and not c.busy)
 f.available.sam=true;c:OnNpcAvailable('Sam',true);f:run(10)
 assert(#f.calls==1)
end)

check('availability lookup failure prevents new travel without overriding selection',function()
 local f,c=fixture({requireSelection=true,withAvailability=true});f.availabilityError=true
 c:SetTarget('Sam');c:SetEnabled(true);c:OnMark('Sam',true);f:run(20)
 assert(#f.calls==0 and c:GetTarget()=='Sam' and record(c,'Sam').attempts==0)
 f.availabilityError=false
 f.onPrompt=function() return 'unavailable' end
 c:OnNpcAvailable('Sam',true);f:run(2);assert(#f.calls==1)
end)

check('target switched after lease acquisition cannot start the previous NPC',function()
 local f,c=fixture({requireSelection=true});c:SetTarget('Sam');c:SetEnabled(true)
 f.onCanTravel=function() f.onCanTravel=nil;c:SetTarget('Miner') end
 f.onPrompt=function(npc) assert(npc=='Miner');c:OnAccepted('Dig');c:OnMark(npc,false) end
 f:run(10)
 assert(#f.calls==1 and f.calls[1]=='Miner' and not c.busy and f.lease==nil)
end)

check('known-ready next quest skips the fixed half-second handoff without accepting twice',function()
 local f,c=fixture({withNextReady=true});c:SetEnabled(true)
 c:OnStateSync(state('Sam',1,'Old Quest',{wins=5,finds=65}))
 local phases=0
 f.onPrompt=function(npc,continueVisit,oldPhase)
  phases+=1;f.nextReady=true;f.nextReadyName=npc
  local completedAt=f.now()
  c:OnCompleted(npc,1,'Old Quest')
  assert(not oldPhase())
  local nextPhase=continueVisit(function() return true end)
  assert(nextPhase and f.now()==completedAt,'known ready choice waited for the fixed cooldown')
  assert(nextPhase());phases+=1
  c:OnStateSync(state(npc,2,'New Quest',{wins=0,finds=0}))
  assert(not nextPhase() and not continueVisit(function() return true end))
 end
 f:run(2)
 assert(#f.calls==1 and phases==2 and #f.popups==1 and not record(c,'Sam').need)
end)

check('next quest keeps its normal delay when readiness is unknown or lookup fails',function()
 for _,failed in ipairs({false,true}) do
  local f,c=fixture({withNextReady=true});f.nextReadyError=failed;c:SetEnabled(true)
  c:OnStateSync(state('Sam',1,'Old Quest',{wins=5,finds=65}))
  f.onPrompt=function(npc,continueVisit)
   local completedAt=f.now();c:OnCompleted(npc,1,'Old Quest')
   local nextPhase=continueVisit(function() return true end)
   assert(nextPhase and f.now()-completedAt>=0.499,'unknown readiness bypassed normal grace')
   assert(nextPhase());c:OnStateSync(state(npc,2,'New Quest'))
  end
  f:run(2);assert(#f.calls==1 and not record(c,'Sam').need)
 end
end)

check('ready acknowledgement arriving during handoff ends only the remaining cooldown',function()
 local f,c=fixture({withNextReady=true});c:SetEnabled(true)
 c:OnStateSync(state('Sam',1,'Old Quest',{wins=5,finds=65}))
 f.onPrompt=function(npc,continueVisit)
  local completedAt=f.now();c:OnCompleted(npc,1,'Old Quest')
  f.delay(.12,function() f.nextReady=true;f.nextReadyName=npc end)
  local nextPhase=continueVisit(function() return true end)
  local elapsed=f.now()-completedAt
  assert(nextPhase and elapsed>=.12 and elapsed<.25,'late known-ready acknowledgement still waited full cooldown')
  assert(nextPhase() and record(c,npc).need,'readiness must not imply acceptance')
  c:OnStateSync(state(npc,2,'New Quest'));assert(not nextPhase())
 end
 f:run(2);assert(#f.calls==1 and not record(c,'Sam').need)
end)

check('queued completed quest starts immediately only when next action is already known ready',function()
 for _,ready in ipairs({false,true}) do
  local f,c=fixture({withNextReady=true});f.nextReady=ready;c:SetEnabled(true)
  f.onPrompt=function(npc) c:OnStateSync(state(npc,2,'New Quest')) end
  c:OnCompleted('Sam',1,'Old Quest');f:run(.1)
  assert(#f.calls==(ready and 1 or 0),'queued completion used wrong readiness delay')
  f:run(1);assert(#f.calls==1 and #f.popups==1)
 end
end)

check('queued post-completion readiness becoming available avoids the remaining handoff delay',function()
 local f,c=fixture({withNextReady=true});c:SetEnabled(true)
 f.onPrompt=function(npc)
  assert(f.now()>=.12 and f.now()<.25,'queued ready acknowledgement waited full cooldown')
  c:OnStateSync(state(npc,2,'New Quest'))
 end
 c:OnCompleted('Sam',1,'Old Quest')
 f.delay(.12,function() f.nextReady=true end)
 f:run(.3);assert(#f.calls==1 and not record(c,'Sam').need)
end)

check('known-ready handoff never bypasses a failed-request retry cooldown',function()
 local f,c=fixture({withNextReady=true});f.nextReady=true;c:SetEnabled(true)
 f.onPrompt=function() return false end
 c:OnCompleted('Sam',1,'Old Quest');f:run(.1);assert(#f.calls==1)
 f:run(7);assert(#f.calls==1,'known-ready hint retried the same failed action immediately')
 f:run(2);assert(#f.calls==2,'normal bounded retry was lost')
end)
print('PASS all-NPC quest lifecycle cases: '..cases)
'''
with tempfile.TemporaryDirectory() as temporary:
    script = Path(temporary) / 'npc_quests.luau'
    script.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(script)], check=True)
    subprocess.run([sys.argv[1], str(script)], check=True)

