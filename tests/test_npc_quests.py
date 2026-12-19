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
local function fixture()
 local clock,sequence=0,0
 local queue={}
 local f={calls={},popups={},cancelled=0,reports={},live=true,travel=true}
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
 f.wait=wait;f.delay=delay
 f.controller=createNpcQuestController({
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
  prompt=function(npc,shouldSend)
   if f.beforePrompt then f.beforePrompt(npc) end
   if not shouldSend() then return false end
   table.insert(f.calls,npc)
   if f.onPrompt then return f.onPrompt(npc) end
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
 f.onPrompt=function(npc) c:OnMark(npc,false) end
 c:SetEnabled(true);f:run(30)
 assert(#f.calls==3 and #f.popups==0)
 assert(not record(c,'Future NPC').need)
end)

check('same-NPC keys are case-insensitive and repeated markers are inert',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnMark('Surfer',true);c:OnMark('SURFER',true);c:OnMark('surfer',true)
 f.onPrompt=function(npc) c:OnMark(npc,false) end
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
  c:OnMark(npc,false)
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
 f.onPrompt=function(npc) if #f.calls==1 then f.wait(5) else c:OnMark(npc,false) end end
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
 f.travel=true;f.onPrompt=function(npc) c:OnMark(npc,false) end;f:run(5)
 assert(#f.calls==1)
end)

check('missing NPC attempts are bounded and cannot starve other NPCs',function()
 local f,c=fixture();c:SetEnabled(true)
 c:OnMark('Absent',true);c:OnMark('Surfer',true)
 f.beforePrompt=function(npc) if npc=='Absent' then error('NPC not loaded') end end
 f.onPrompt=function(npc) c:OnMark(npc,false) end
 f:run(120)
 assert(#f.calls==1 and f.calls[1]=='Surfer' and record(c,'Absent').attempts==3)
end)

check('manually accepted quests while OFF remove stale pending actions',function()
 local f,c=fixture();c:OnMark('Surfer',true);c:OnMark('Surfer',false)
 c:OnStateSync(state('Surfer',1,'Beach Captain'));c:SetEnabled(true);f:run(20)
 assert(#f.calls==0)
end)

check('acquired lease releases when confirmation arrives before the spawned prompt',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Surfer',true)
 f.onCanTravel=function() f.delay(0,function() c:OnMark('Surfer',false) end) end
 f:run(5)
 assert(#f.calls==0 and not c.busy and f.lease==nil,'pre-send confirmed action leaked acquired lease')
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
 f.onPrompt=function(npc) c:OnMark(npc,false) end
 f:run(5);assert(#f.calls==1 and f.lease==nil)
end)

check('lease cleanup never releases the lease of a still-yielding physical worker',function()
 local f,c=fixture();c:SetEnabled(true);c:OnMark('Surfer',true)
 f.onPrompt=function(npc) c:OnMark(npc,false);f.wait(5) end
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

print('PASS all-NPC quest lifecycle cases: '..cases)
'''
with tempfile.TemporaryDirectory() as temporary:
    script = Path(temporary) / 'npc_quests.luau'
    script.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(script)], check=True)
    subprocess.run([sys.argv[1], str(script)], check=True)
