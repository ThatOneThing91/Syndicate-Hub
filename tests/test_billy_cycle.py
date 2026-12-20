"""Billy's turn-in, reward and next offer through the shipped NPC wiring.

Run with the same luau, luau-compile and optional --decoded arguments as
test_npc_quest_cycle.py. Only the simulated game UI and event timing change.
"""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile

base = Path(__file__).with_name('test_npc_quest_cycle.py')
setup = []
for statement in ast.parse(base.read_text(), filename=str(base)).body:
    if isinstance(statement, ast.With):
        break
    setup.append(statement)
namespace = {'__file__': str(base), '__name__': 'npc_cycle_fixture'}
exec(compile(ast.Module(body=setup, type_ignores=[]), str(base), 'exec'), namespace)
harness = namespace['harness'].split('\nlocal function complete(f)', 1)[0]


def replace_once(old, new):
    global harness
    assert harness.count(old) == 1, ('fixture changed', old, harness.count(old))
    harness = harness.replace(old, new, 1)


for key in ('helpers', 'wiring'):
    replace_once(namespace[key], '-- PRODUCTION_' + key)

replace_once("local function check(name,fn) fn();cases+=1;print('PASS '..name) end", """
local failures=0
local function check(name,fn)
 local ok,err=pcall(fn)
 if ok then cases+=1;print('PASS '..name)
 else failures+=1;print('FAIL '..name..': '..tostring(err)) end
end
""")

# The speech and answers can be different billboards. Both go away when
# the native choice is made. A previous local answer and another NPC's
# newly created answers remain visible and must never be pressed.
replace_once(' local function hideDialogue(dialog)', """
 local panels={}
 local function decoy(anchor)
  local panel=node('BillboardGui','Replies',parent,{Adornee=anchor})
  for _,label in ipairs({'Thanks!',"I'm in."}) do
   local other=node('TextButton','Choice',panel,{Text=label})
   other.MouseButton1Click:Connect(function() f.foreignReply=true end)
  end
 end
 if options.decoys then decoy(f.root) end
 local function hideDialogue(dialog)
  if panels[dialog] then panels[dialog].Enabled=false end""")

# The little nameplate may belong to the NPC model, separate from the two
# lines of dialogue. Use a generic button name and put the decline first in
# the child list so neither position nor button name identifies the reply.
start = harness.index('  local body=options.mimeOffer')
end = harness.index('  f.dialog=questDialog;', start)
replace_once(harness[start:end], """
  local turnIn=text=='Thanks!'
  node('TextLabel','Line',questDialog,{Text=turnIn and "Knew you had it in ya, partner!"
   or "Yard's got lockers to win and finds to dig up, partner. You up for it?"})
  node('TextLabel','Body',questDialog,{Text=turnIn
   and "Take your reward - and some auction power-ups to boot. X-Rays, Calculators, and Kicks. Fire 'em off from the Powers panel when the biddin' heats up."
   or "The job: Win 15 Junk yard auctions · Find 5 Legendary Junk yard items · Find 40 Epic Junk yard items · Find 125 Rare Junk yard items · Sell 95 Junk yard items in your shop"})
  if options.decoys then decoy(f.extraNpc:FindFirstChild('HumanoidRootPart')) end
  local answers=questDialog
  if options.split then
   answers=node('BillboardGui','Replies',parent,{Adornee=f.root})
   panels[questDialog]=answers
  end
  if not turnIn then
   local decline=node('TextButton','Choice',answers,{Text='Maybe later.'})
   decline.MouseButton1Click:Connect(function() f.declined=true end)
   text=options.reply or "I'm in."
   if options.lateCompletion then
    task.delay(.5,function()
     if dialogueOpen() then f.lateCompletionAt=clock end
     emit('QuestCompleted',npcName,1,'Sam Reward')
    end)
   end
  end
  if options.childLabels then
   choice=node('ImageButton','Choice',answers)
   node('TextLabel','Caption',choice,{Text=text})
  else
   choice=node('TextButton','Choice',answers,{Text=text})
  end
""")
replace_once("  f.rewardPopup=rewardPopup", """
  node('TextLabel','Hint',rewardPopup,{Text='Drink it from your inventory before an auction for a luck boost. Use them from the Powers panel during auctions.'})
  f.popupAt=clock
  f.rewardPopup=rewardPopup""")
replace_once("npcName..' gave you your reward'", """npcName..' gave you your <font color="#71c176">reward</font>'""")
replace_once("   local thanks=makeDialogue('Thanks!')", """
   if options.earlyCompletion then
    emit('QuestCompleted',npcName,1,'Sam Reward')
    setMark(false)
    if options.afterPacket then task.wait(options.afterPacket) end
   end
   local thanks=makeDialogue('Thanks!')""")
replace_once("""     emit('QuestCompleted',npcName,1,'Sam Reward')
     if not options.markBeforeComplete then setMark(false) end""", """
     if not options.earlyCompletion then
      if not options.completionPredatesHub and not options.lateCompletion then emit('QuestCompleted',npcName,1,'Sam Reward') end
      if not options.markBeforeComplete then setMark(false) end
     end""")
replace_once("  f.nativeTalks+=1", """
  f.nativeTalks+=1
  if f.nativeTalks==2 then f.secondTalkAt=clock end""")
replace_once("    f.accepts+=1;f.acceptClickAt=clock", """
    if not accept.Visible then f.hiddenAccept=true end
    f.accepts+=1;f.acceptClickAt=clock""")
replace_once("  choice=node('TextButton','Choice',questDialog,{Text=\"I'll do it.\"})", """
  questDialog:FindFirstChild('Body').Text='The job: Win 15 Junk yard auctions'
  choice=node('TextButton','Choice',panels[questDialog] or questDialog,{Text="I'm in."})""")
harness = harness.replace("'Sam Reward'", "'Junk Yard I'").replace("'Pillar of the Bay'", "'Junk Yard II'")
for key in ('helpers', 'wiring'):
    replace_once('-- PRODUCTION_' + key, namespace[key])
harness += """
local function billy(options)
 options.npcName='Billy';options.worldDialogue=true;options.initialReady=not options.startOffer
 options.workspaceBillboard=options.split
 options.extraNpc=true;options.popupCloseDelay=.8;options.popupDelay=options.popupDelay or 4.5
 options.offerDelay=1.5;options.acceptDelay=5
 return fixture(options)
end
local function complete(options)
 local f=billy(options)
 f.advance(40)
 local summary=' Talks='..f.nativeTalks..' Thanks='..f.thanks..' Continue='..f.continues..
  ' Accept='..f.accepts..' status='..f.status.Text..' errors='..table.concat(f.errors,' | ')
 assert(not f.declined and not f.hiddenAccept,'clicked Maybe later or a hidden reply'..summary)
 assert(not f.extraTalks and not f.otherContinues and not f.foreignReply,'clicked a stale choice or another NPC'..summary)
 assert(f.thanks==1 and f.continues==1 and f.accepts==1 and f.acceptedAt,'incomplete Billy visit'..summary)
 assert(f.nativeTalks==2 and f.talkAttempts==2 and #f.errors==0,'extra or premature Talk'..summary)
 assert(f.rewardAt<f.popupAt and f.popupAt<=f.continueClickAt and f.continueAt<=f.secondTalkAt
  and f.secondTalkAt<f.choiceAt and f.choiceAt<=f.acceptClickAt,'incorrect native page order'..summary)
 if options.lateCompletion then
  assert(f.lateCompletionAt and f.secondTalkAt<f.lateCompletionAt and f.lateCompletionAt<f.choiceAt,
   'the late completion missed the second open conversation'..summary)
 end
 assert(not f.popupWithoutLease and f.releases==1 and #f.moves==2 and f.moves[2].at>=f.acceptedAt
  and f.root.Position.x==0 and not f.held and not f.controller.busy,'left before server confirmation'..summary)
end
check("Billy Thanks, delayed reward Continue, Talk and confirmed acceptance",function()
 complete({identifyDialogue=true,completionDelay=.7,markBeforeComplete=true,otherCompletion=true})
end)
check('Billy nameplate outside the dialogue, nested reply captions and delayed reward',function()
 complete({childLabels=true,syncFirst=true})
end)
check('Billy QuestCompleted arrives before the Thanks choice',function()
 complete({identifyDialogue=true,earlyCompletion=true,replyDelay=.5})
end)
check('Billy reward title when completion predates the current session',function()
 complete({identifyDialogue=true,completionPredatesHub=true,otherCompletion=true})
end)
check('Billy reward modal is already open when Auto NPC Quests starts',function()
 local f=billy({initialRewardPopup=true})
 f.advance(20)
 assert(f.thanks==0 and f.continues==1 and f.continueAt<=f.acceptClickAt and f.accepts==1
  and f.nativeTalks==1 and f.acceptedAt and #f.moves==2 and f.moves[2].at>=f.acceptedAt,
  'existing named reward did not advance to one confirmed new quest')
end)
check('Billy speaks over the NPC and replies appear over the player beside stale and unrelated replies',function()
 complete({split=true,childLabels=true,decoys=true})
end)
check('Billy completion after Continue cannot interrupt an open second Talk',function()
 complete({identifyDialogue=true,lateCompletion=true})
end)
check('Billy completion precedes both speech and answer panel creation',function()
 complete({earlyCompletion=true,afterPacket=1.8,replyDelay=.2,split=true,decoys=true})
end)
check('Billy explicit reward sequence waits for a modal later than eight seconds',function()
 complete({popupDelay=12,identifyDialogue=true})
end)
check('Billy split panels can change to a new offer without a second Talk',function()
 for _,predates in ipairs({true,false}) do
  local f=billy({split=true,inlineNextOffer=true,decoys=true,completionPredatesHub=predates})
  f.advance(25)
  assert(f.thanks==1 and f.continues==1 and f.accepts==1 and f.nativeTalks==1 and f.acceptedAt
   and not f.declined and not f.foreignReply and #f.moves==2 and f.moves[2].at>=f.acceptedAt,
   'reused split panel stalled or repeated, predates='..tostring(predates)..' '..f.status.Text)
 end
end)
check('Billy respawn cancels a pending reward from the previous character',function()
 local f=billy({popupDelay=2})
 f.advance(1)
 assert(f.thanks==1 and f.held)
 f.player.Character,f.root=f.newRoot(900)
 f.advance(2)
 assert(f.root.Position.x==900 and #f.moves==1 and not f.held and f.continues==0 and f.accepts==0)
end)
check('Billy standalone offer waits for a visible positive reply and server confirmation',function()
 local f=billy({startOffer=true,reply="I’m in."})
 f.advance(4)
 assert(f.accepts==1 and not f.acceptedAt and f.held and #f.moves==1 and not f.declined and not f.hiddenAccept,
  'offer skipped, declined, or prematurely confirmed: '..f.status.Text)
 f.advance(15)
 assert(f.nativeTalks==1 and f.accepts==1 and f.acceptedAt and f.releases==1 and f.root.Position.x==0)
end)
check('Billy waits past a different line and a foreign reply, then stops when disabled',function()
 local f=billy({startOffer=true,reply="I'm interested in something else."})
 local foreign=f.node('BillboardGui','Dialogue',f.pg,{Adornee=f.extraNpc:FindFirstChild('HumanoidRootPart')})
 f.node('TextLabel','Body',foreign,{Text='The job: Find 5 items'})
 local other=f.node('TextButton','Choice',foreign,{Text="I'm in."})
 other.MouseButton1Click:Connect(function() f.foreignAccept=true end)
 f.advance(8)
 assert(f.nativeTalks==1 and f.choiceAt and f.held and f.accepts==0 and not f.declined
  and not f.foreignAccept and not f.extraTalks,'an unrelated choice was treated as consent')
 f.enable(false);f.advance(2)
 assert(f.root.Position.x==0 and not f.held and f.releases==1 and f.accepts==0)
end)
assert(failures==0,failures..' Billy regressions failed')
print('PASS Billy quest cycles: '..cases)
"""
with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'billy_cycle.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)
