"""Exercise the event-driven Mime quest lifecycle with a deterministic scheduler.

Run: python tests/test_mime_quests.py /path/to/luau /path/to/luau-compile
Preview: append --decoded /path/to/candidate.lua (or the isolated controller).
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

start = source.index('local function createMimeQuestController(deps)')
ending = '\n return self\nend'
controller = source[start:source.index(ending, start)+len(ending)]

frontend = source[source.index('-- SYNDICATE HUB / STORAGE HUNTERS UI'):] if '-- SYNDICATE HUB / STORAGE HUNTERS UI' in source else source
root_match = re.search(r'local function questRoot\(\)\n.*?\nend', frontend, re.S)
quest_root = root_match.group() if root_match else ''

harness = controller + r'''
local function newFixture()
 local clock,sequence=0,0
 local queue={}
 local fixture={prompts=0,popups=0,cancelledPopups=0,reports={},travel=true,live=true,send=true}
 local function enqueue(at,thread)
  sequence+=1
  table.insert(queue,{at=at,sequence=sequence,thread=thread})
 end
 local function spawn(fn) enqueue(clock,coroutine.create(fn)) end
 local function delay(seconds,fn) enqueue(clock+seconds,coroutine.create(fn)) end
 local function wait(seconds) return coroutine.yield(seconds) end
 function fixture:run(seconds)
  local untilTime=clock+seconds
  local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.sequence<b.sequence end)
   local event=queue[1]
   if not event or event.at>untilTime then break end
   table.remove(queue,1)
   clock=event.at
   local ok,waitFor=coroutine.resume(event.thread)
   assert(ok,waitFor)
   if coroutine.status(event.thread)~='dead' then enqueue(clock+(waitFor or 0),event.thread) end
   steps+=1
   assert(steps<10000,'worker did not yield or scheduler looped')
  end
  clock=untilTime
 end
 fixture.wait=wait
 fixture.delay=delay
 fixture.now=function() return clock end
 fixture.controller=createMimeQuestController({
  alive=function() return fixture.live end,
  now=fixture.now,spawn=spawn,delay=delay,wait=wait,
  report=function(message) table.insert(fixture.reports,message) end,
  canTravel=function() return fixture.travel end,
  popup=function() fixture.popups+=1 end,
  cancelPopup=function() fixture.cancelledPopups+=1 end,
  prompt=function(shouldSend,attempt)
   if fixture.beforePrompt then fixture.beforePrompt() end
   if not shouldSend() then return false end
   fixture.prompts+=1
   if fixture.onPrompt then return fixture.onPrompt(attempt) end
   return fixture.send
  end,
 })
 return fixture,fixture.controller
end
local function state(index,name,progress)
 return {Mime={QuestIndex=index,QuestName=name,TaskProgress=progress or {},CompletedItems={},
  RequiredTasks={{Target=150,Type='carnival_tickets',Key='tickets_any',DisplayName='Win 150 tickets from carnival games'},
   {Target=3,Type='carnival_round',Key='round_any_10',MinTickets=10,DisplayName='Win 10 tickets in one game, 3 times'}}}}
end
local cases=0
local function check(name,fn)
 fn();cases+=1;print('PASS '..name)
end

check('known active quest and progress stay idle without server polling',function()
 local f,c=newFixture()
 c:OnStateSync(state(22,'Encore'))
 c:SetEnabled(true)
 c:OnStateSync(state(22,'Encore',{tickets_any=100}))
 f:run(120)
 assert(f.prompts==0 and c.active.QuestName=='Encore' and c.active.TaskProgress.tickets_any==100)
end)

check('late initial scoped sync cancels the scheduled initial visit',function()
 local f,c=newFixture()
 c:SetEnabled(true)
 c:OnStateSync(state(22,'Encore'))
 f:run(120)
 assert(f.prompts==0 and not c.needAccept)
end)

check('missing Mime in partial sync and unscoped acceptance are inert',function()
 local f,c=newFixture()
 c:OnStateSync(state(22,'Encore'))
 c:SetEnabled(true)
 c:OnStateSync({Miner={QuestName='Other',QuestIndex=7}})
 c:OnAccepted('Other')
 c:OnMark('Miner',true)
 c:OnCompleted('Miner',7,'Other')
 f:run(120)
 assert(c.activeKey=='22|Encore' and f.prompts==0 and f.popups==0)
end)

check('completion auto-reward advances dynamically and coalesces duplicate events',function()
 local f,c=newFixture()
 c:OnStateSync(state(22,'Encore'));c:SetEnabled(true)
 f.onPrompt=function()
  c:OnAccepted('Final Act')
  c:OnStateSync(state(23,'Final Act'))
  c:OnMark('Mime',false)
 end
 c:OnCompleted('Mime',22,'Encore')
 c:OnCompleted('Mime',22,'Encore')
 f:run(30)
 assert(f.prompts==1 and f.popups==1 and c.activeKey=='23|Final Act' and not c.needAccept)
 c:OnCompleted('Mime',22,'Encore') -- delayed stale completion of the previous quest
 f:run(30)
 assert(f.prompts==1 and f.popups==1)
end)

check('stale same-quest sync after completion does not cancel next acceptance',function()
 local f,c=newFixture()
 c:OnStateSync(state(22,'Encore'));c:SetEnabled(true)
 c:OnCompleted('Mime',22,'Encore')
 c:OnStateSync(state(22,'Encore',{tickets_any=150}))
 f.onPrompt=function() c:OnMark('Mime',false) end
 f:run(1)
 assert(f.prompts==1 and not c.needAccept)
end)

check('same identity repeat requires fresh acceptance evidence',function()
 local f,c=newFixture()
 c:OnStateSync(state(22,'Encore'));c:SetEnabled(true)
 f.onPrompt=function()
  c:OnAccepted('Encore')
  c:OnStateSync(state(22,'Encore'))
 end
 c:OnCompleted('Mime',22,'Encore');f:run(10)
 assert(f.prompts==1 and not c.needAccept)
 c:OnCompleted('Mime',22,'Encore');f:run(10)
 assert(f.prompts==2 and f.popups==2)
end)

check('acceptance and scoped sync tolerate either event order',function()
 for _,acceptedFirst in ipairs({false,true}) do
  local f,c=newFixture()
  c:OnStateSync(state(22,'Encore'));c:SetEnabled(true)
  f.onPrompt=function()
   if acceptedFirst then c:OnAccepted('Encore') end
   c:OnStateSync(state(22,'Encore'))
   if not acceptedFirst then c:OnAccepted('Encore') end
  end
  c:OnCompleted('Mime',22,'Encore');f:run(30)
  assert(f.prompts==1 and not c.needAccept)
 end
end)

check('unscoped acceptance alone cannot confirm Mime and retries are bounded',function()
 local f,c=newFixture()
 f.onPrompt=function() c:OnAccepted('Other') end
 c:SetEnabled(true);f:run(120)
 assert(f.prompts==3 and c.needAccept and not c.busy)
 f:run(600)
 assert(f.prompts==3,'unconfirmed requests continued in background')
end)

check('OFF stops scheduled work and popup watches',function()
 local f,c=newFixture()
 c:SetEnabled(true);c:SetEnabled(false);f:run(30)
 assert(f.prompts==0 and f.cancelledPopups==1)
end)

check('OFF/ON keeps the physical request lock until yielding invoke returns',function()
 local f,c=newFixture()
 f.onPrompt=function()
  if f.prompts==1 then f.wait(5) else c:OnMark('Mime',false) end
 end
 c:SetEnabled(true);f:run(.2)
 assert(f.prompts==1 and c.busy)
 c:SetEnabled(false);c:SetEnabled(true);f:run(1)
 assert(f.prompts==1 and c.busy,'overlapping InvokeServer after OFF/ON')
 f:run(10)
 assert(f.prompts==2 and not c.busy and not c.needAccept)
end)

check('cancellation during travel prevents sending the request',function()
 local f,c=newFixture()
 f.beforePrompt=function() c:SetEnabled(false) end
 c:SetEnabled(true);f:run(30)
 assert(f.prompts==0 and not c.busy)
end)

check('destroy cancels yielded callbacks, retries and popup work',function()
 local f,c=newFixture()
 f.onPrompt=function() f.wait(5) end
 c:SetEnabled(true);f:run(.2);c:Destroy();f:run(120)
 c:OnCompleted('Mime',22,'Encore');c:OnMark('Mime',true)
 assert(f.prompts==1 and f.popups==0 and not c.busy and c.destroyed)
end)

check('movement hold delays travel without spending attempts or invoking remotes',function()
 local f,c=newFixture()
 f.travel=false;c:SetEnabled(true);f:run(10)
 assert(f.prompts==0 and c.attempts==0)
 f.travel=true;f.onPrompt=function() c:OnMark('Mime',false) end
 f:run(5)
 assert(f.prompts==1 and not c.needAccept)
end)

check('completed and manually accepted repeat while off clears old dedupe',function()
 local f,c=newFixture()
 c:OnStateSync(state(22,'Encore'))
 c:OnCompleted('Mime',22,'Encore')
 c:OnMark('Mime',true);c:OnMark('Mime',false)
 c:OnStateSync(state(22,'Encore'));c:SetEnabled(true);f:run(10)
 assert(f.prompts==0 and not c.needAccept)
 f.onPrompt=function() c:OnMark('Mime',false) end
 c:OnCompleted('Mime',22,'Encore');f:run(10)
 assert(f.prompts==1 and f.popups==1)
end)

check('duplicate availability packets do not restart the bounded worker',function()
 local f,c=newFixture()
 c:OnStateSync(state(22,'Encore'));c:SetEnabled(true)
 c:OnMark('Mime',true)
 c:OnMark('Mime',true)
 f.onPrompt=function() c:OnMark('Mime',false) end
 f:run(30)
 assert(f.prompts==1)
end)

print('PASS Mime quest lifecycle cases: '..cases)
'''

with tempfile.TemporaryDirectory() as temporary:
    script = Path(temporary) / 'mime_quests.luau'
    script.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(script)], check=True)
    subprocess.run([sys.argv[1], str(script)], check=True)

    adapter_start = source.find(' local visiting=false', start)
    if adapter_start != -1:
        adapter = source[adapter_start:source.index(' MimeQuests=createMimeQuestController({', adapter_start)]
        adapter_harness = r'''
local function fixture()
 local now,sequence=0,0
 local queue={}
 local f={calls=0,reports={},invokeWait=0}
 local function schedule(at,thread)
  sequence+=1;table.insert(queue,{at=at,sequence=sequence,thread=thread})
 end
 local task={}
 function task.spawn(fn) schedule(now,coroutine.create(fn)) end
 function task.delay(seconds,fn) schedule(now+seconds,coroutine.create(fn)) end
 function task.wait(seconds) coroutine.yield(seconds) end
 function f.run(seconds)
  local untilTime=now+seconds
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.sequence<b.sequence end)
   local event=queue[1]
   if not event or event.at>untilTime then break end
   table.remove(queue,1);now=event.at
   local ok,delay=coroutine.resume(event.thread);assert(ok,delay)
   if coroutine.status(event.thread)~='dead' then schedule(now+(delay or 0),event.thread) end
  end
  now=untilTime
 end
 local vectorMeta={}
 local function vec(x) return setmetatable({x=x,Magnitude=math.abs(x)},vectorMeta) end
 vectorMeta.__add=function(a,b) return vec(a.x+b.x) end
 vectorMeta.__sub=function(a,b) return vec(a.x-b.x) end
 vectorMeta.__mul=function(a,b) return vec(a.x*b) end
 local function cf(x) return {Position=vec(x),LookVector=vec(1)} end
 local Vector3={zero=vec(0)}
 local CFrame={lookAt=function(position) return cf(position.x) end}
 local function makeRoot(x)
  return setmetatable({frame=cf(x),Parent=true,moves={},IsA=function(_,kind) return kind=='BasePart' end}, {
   __index=function(root,key)
    if key=='CFrame' then return root.frame end
    if key=='Position' then return root.frame.Position end
   end,
   __newindex=function(root,key,value)
    if key=='CFrame' then root.frame=value;table.insert(root.moves,value.Position.x)
    else rawset(root,key,value) end
   end,
  })
 end
 f.makeRoot=makeRoot;f.root=makeRoot(0)
 local function character(root)
  return {FindFirstChild=function(_,name) if name=='HumanoidRootPart' then return root end end}
 end
 local player={Character=character(f.root)}
 f.character=character
 local gui={Parent=true}
 f.player=player;f.gui=gui
 local target={Position=vec(10),CFrame=cf(10),Parent=true}
 local npc={IsA=function(_,kind) return kind=='Model' end,
  FindFirstChild=function(_,name) if name=='HumanoidRootPart' then return target end end}
 local remote={IsA=function(_,kind) return kind=='RemoteFunction' end}
 function remote:InvokeServer(actual)
  assert(actual==npc);f.calls+=1
  if f.invokeWait>0 then task.wait(f.invokeWait) end
  if f.throw then error('fixture remote failed') end
  return true
 end
 local function folder(name,child)
  return {FindFirstChild=function(_,key) if key==name then return child end end}
 end
 local workspace=folder('Areas',folder('Carnanval',folder('NPC',folder('Mime',npc))))
 local replicated=folder('Events',folder('UI',folder('QuestPromptTriggered',remote)))
 local game={GetService=function(_,name) assert(name=='ReplicatedStorage');return replicated end}
 local function report(text) table.insert(f.reports,text) end
 local MimeQuests={enabled=true}
''' + quest_root + '\n' + adapter + r'''
 f.visit=visitMime
 f.cancel=function() restoreVisit(visitRecord) end
 f.start=function(check)
  task.spawn(function() f.ok,f.result=pcall(visitMime,check or function() return true end) end)
 end
 return f
end

do
 local f=fixture();f.invokeWait=5
 f.start();f.run(.3)
 assert(f.calls==1 and f.root.Position.x==13.5)
 assert(f.visit(function() return true end)==false,'shared manual/auto visit lock failed')
 f.cancel()
 assert(f.root.Position.x==0,'toggle off must restore the original position')
 assert(f.visit(function() return true end)==false,'cancel must retain physical invoke lock')
 f.run(6)
 assert(f.ok and f.calls==1 and #f.root.moves==2,'late response teleported again')
 print('PASS adapter shared physical lock, cancellation restoration and late response')
end
do
 local f=fixture();f.invokeWait=20
 f.start();f.run(13)
 assert(f.calls==1 and f.root.Position.x==0,'stalled request stranded character')
 assert(f.visit(function() return true end)==false,'timeout released physical request lock')
 f.run(10)
 assert(f.ok and #f.root.moves==2)
 print('PASS adapter timeout restores position without starting overlapping requests')
end
do
 local f=fixture();f.invokeWait=5
 f.start();f.run(.3)
 f.root=f.makeRoot(900);f.player.Character=f.character(f.root)
 f.cancel();f.run(6)
 assert(f.root.Position.x==900 and #f.root.moves==0,'old visit moved respawned character')
 print('PASS adapter respawn does not restore an obsolete character position')
end
do
 local f=fixture();local allowed=true
 f.start(function() return allowed end);f.run(.1);allowed=false;f.run(1)
 assert(f.ok and f.result==false and f.calls==0 and f.root.Position.x==0)
 print('PASS adapter cancellation during teleport prevents remote invocation')
end
do
 local f=fixture();f.throw=true
 f.start();f.run(1)
 assert(not f.ok and f.calls==1 and f.root.Position.x==0)
 print('PASS adapter remote exception restores position and releases the visit lock')
end
do
 local f=fixture();f.player.Character=nil
 f.start();f.run(1)
 assert(not f.ok and f.calls==0 and #f.root.moves==0)
 assert(tostring(f.result):find('Waiting for the character',1,true),'missing character must report readiness, not nil-call')
 f.root=f.makeRoot(75);f.player.Character=f.character(f.root)
 f.start();f.run(1)
 assert(f.ok and f.calls==1 and f.root.Position.x==75 and #f.root.moves==2)
 print('PASS real questRoot resolves a character that loads after the first Mime attempt')
end
'''
        script = Path(temporary) / 'mime_adapter.luau'
        script.write_text(adapter_harness)
        subprocess.run([sys.argv[2], '--null', str(script)], check=True)
        subprocess.run([sys.argv[1], str(script)], check=True)
