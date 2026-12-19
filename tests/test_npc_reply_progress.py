"""Exercise native reply dispatch and quest progression together.

Reuse the Roblox/scheduler fixture from the full cycle suite, replacing only
mock native UI bindings and input delivery. Production driver, controller,
dialogue, reward closer, directory, adapter and wiring remain real source.
Run with the same luau/luau-compile and optional --decoded arguments.
"""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = Path(__file__).with_name('test_npc_quest_cycle.py')
tree = ast.parse(BASE.read_text(), filename=str(BASE))
setup = []
for statement in tree.body:
    if isinstance(statement, ast.With):
        break
    setup.append(statement)
namespace = {'__file__': str(BASE), '__name__': 'npc_cycle_fixture'}
exec(compile(ast.Module(body=setup, type_ignores=[]), str(BASE), 'exec'), namespace)
harness = namespace['harness'].split('\nlocal function complete(f)', 1)[0]


def replace_once(old, new):
    global harness
    assert harness.count(old) == 1, ('fixture changed', old, harness.count(old))
    harness = harness.replace(old, new, 1)


replace_once("local function check(name,fn) fn();cases+=1;print('PASS '..name) end", """
local failures=0
local function check(name,fn)
 local ok,err=pcall(fn)
 if ok then cases+=1;print('PASS '..name)
 else failures+=1;print('FAIL '..name..': '..tostring(err)) end
end
""")

# Bind realistic native event variants without replacing production dispatch.
replace_once(' local bindAcceptance\n', ''' local bindAcceptance
 local function bindReply(button,callback,kind)
  local first=button
  local function bind(target)
   if not target.Parent then return end
   local event=options.replyEvent or 'MouseButton1Click'
   if options.cosmeticClick then
    target.MouseButton1Click:Connect(function() f.cosmeticClicks=(f.cosmeticClicks or 0)+1 end)
   end
   target[event]:Connect(function(input,count)
    if options.requireInput then
     assert(input and input.UserInputType==Enum.UserInputType.MouseButton1 and count==1,
      'native Activated handler requires the actual input object and click count')
    end
    f.nativeReplyAt=f.now()
    if options.replyNativeYield then task.wait(options.replyNativeYield) end
    return callback()
   end)
   f.boundAt=f.now()
  end
  if options.replyBindingDelay then task.delay(options.replyBindingDelay,function() bind(button) end)
  else bind(button) end
  if options.rebuildReplyAt and kind=='accept' then
   task.delay(options.rebuildReplyAt,function()
    if not button.Parent then return end
    local replacement=node('TextButton',button.Name,button.Parent,{Text=button.Text})
    button.Parent=nil;button=replacement;f.rebuiltAt=f.now()
    if not options.replyBindingDelay or f.now()>=(f.choiceAt or 0)+options.replyBindingDelay then bind(button) end
   end)
  end
 end
''')
replace_once('   accept.MouseButton1Click:Connect(function()\n    f.accepts+=1', "   bindReply(accept,function()\n    f.accepts+=1")
replace_once('    if options.acceptPostConfirmDelay then task.wait(options.acceptPostConfirmDelay) end\n   end)',
             "    if options.acceptPostConfirmDelay then task.wait(options.acceptPostConfirmDelay) end\n   end,'accept')")
replace_once('   thanks.MouseButton1Click:Connect(function()', "   bindReply(thanks,function()")
replace_once('    if options.completionDelay then task.delay(options.completionDelay,finishReward) else finishReward() end\n   end)',
             "    if options.completionDelay then task.delay(options.completionDelay,finishReward) else finishReward() end\n   end,'thanks')")

# A completed-quest Thanks receipt may only close the native conversation. It
# need not emit a new completion event when that event preceded hub startup.
replace_once("    f.thanks+=1;f.rewardAt=clock;f.stage='popup'", """
    f.thanks+=1;f.rewardAt=clock;f.stage='popup'
    if options.receiptThanks then
     if options.receiptCompletionEvent then emit('QuestCompleted',npcName,1,'Sam Reward') end
     if options.inlineReceiptOffer then
      showInlineOffer()
     else
      task.delay(options.receiptCloseDelay or .1,function()
       hideDialogue(questDialog);f.receiptClosedAt=clock
       f.stage=options.distinctCompletionReceipts and f.thanks<2 and 'reward' or 'offer'
       setMark(true)
      end)
     end
     return
    end
""")
replace_once("  local bodyLabel=node('TextLabel','Body',questDialog,{Text=body})", """
  if options.receiptThanks and text=='Thanks!' then
   body='You finished the quest! Your reward is ready.'
   if options.distinctCompletionReceipts then
    node('TextLabel','QuestName',questDialog,{Text=f.thanks==0 and 'First Delivery' or 'Second Delivery'})
   end
  end
  local bodyLabel=node('TextLabel','Body',questDialog,{Text=body})
""")
replace_once("  choice.Parent=nil\n  choice=node('TextButton','Choice',questDialog,{Text=\"I'll do it.\"})", """
  if options.reuseReplyButton then
   for _,sig in ipairs({choice.MouseButton1Click,choice.Activated}) do
    for _,connection in ipairs(sig.connections) do connection:Disconnect() end
   end
   choice.Text="I'll do it."
  else
   choice.Parent=nil
   choice=node('TextButton','Choice',questDialog,{Text="I'll do it."})
  end
""")
replace_once("    f.continueAt=clock;rewardPopup.Visible=false", """
    f.continueAt=clock;rewardPopup.Visible=false
    if options.popupReusesRoot then
     rewardPopup.Visible=true
     rewardPopup:FindFirstChild('Title').Text='I have a job for you.'
     questDialog=rewardPopup
     local nextReply
     if options.popupReusesButton then
      for _,sig in ipairs({cont.MouseButton1Click,cont.Activated}) do
       for _,connection in ipairs(sig.connections) do connection:Disconnect() end
      end
      cont.Text="I'll do it.";nextReply=cont
     else
      cont.Parent=nil;nextReply=node('TextButton','Choice',rewardPopup,{Text="I'll do it."})
     end
     bindAcceptance(nextReply)
    end
""")
replace_once("options.rewardDialogOkay and 'QuestDialog' or 'RewardPopup'", "options.rewardRootName or (options.rewardDialogOkay and 'QuestDialog' or 'RewardPopup')")

cases = r'''
local function accepted(f,seconds)
 f.advance(seconds or 15)
 assert(f.accepts==1 and f.acceptedAt,'accept reply did not finish: '..f.status.Text)
 assert(f.nativeTalks==1 and #f.moves==2 and f.moves[2].at>=f.acceptedAt,'acceptance replayed Talk or returned early')
 assert(f.root.Position.x==0 and not f.held and not f.controller.busy)
end
check('Activated-only native reply is supported',function()
 accepted(fixture({startOffer=true,replyEvent='Activated'}))
end)
check('cosmetic Click listener cannot consume the real Activated reply with input arguments',function()
 local f=fixture({startOffer=true,replyEvent='Activated',cosmeticClick=true,requireInput=true})
 accepted(f)
 assert(f.cosmeticClicks==1,'one physical gesture should deliver Click once')
 assert(f.engineClicks==1,'reply must use one physical gesture')
end)
check('an unbound visible reply waits for native listeners and then submits once',function()
 local f=fixture({startOffer=true,replyBindingDelay=1.5})
 f.advance(1)
 assert(f.accepts==0 and #f.moves==1 and f.held,'unbound button invented acceptance')
 accepted(f)
 assert(f.acceptClickAt>=f.boundAt,'reply fired before native listener binding')
 assert(f.acceptClickAt-f.boundAt<=.5,'ready native binding waited through a long retry delay')
end)
check('a reply rebuilt before its native listener binds remains actionable',function()
 local f=fixture({startOffer=true,replyBindingDelay=2,rebuildReplyAt=.5})
 accepted(f)
 assert(f.rebuiltAt and f.acceptClickAt>=f.boundAt,'rebuilt reply used a stale button')
 assert(f.acceptClickAt-f.boundAt<=.5,'rebuilt ready reply waited through a long retry delay')
end)
check('a real pending native submit is not replayed when the visible reply is rebuilt',function()
 local f=fixture({startOffer=true,acceptCallbackDelay=4,acceptDelay=8,rebuildReplyAt=1})
 f.advance(10)
 assert(f.accepts==1 and not f.acceptedAt and #f.moves==1 and f.held,'rebuilt UI duplicated an already-sent request')
 f.advance(10)
 assert(f.accepts==1 and f.acceptedAt and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(f.nativeTalks==1 and not f.held and not f.controller.busy)
end)
check('completed Thanks receipt closes then talks again and accepts without a new completion event',function()
 local f=fixture({receiptThanks=true,identifyDialogue=true,receiptCloseDelay=1})
 f.advance(20)
 assert(f.thanks==1 and f.accepts==1 and f.acceptedAt,'Thanks receipt was mistaken for final acceptance: '..f.status.Text)
 assert(f.nativeTalks==2 and f.talkAttempts==2 and f.acceptClickAt>=f.receiptClosedAt)
 for _,event in ipairs(f.events) do assert(event.name~='QuestCompleted') end
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and not f.held and not f.controller.busy)
end)
check('a completion receipt replaced inline by its next offer continues without reopening Talk',function()
 local f=fixture({receiptThanks=true,identifyDialogue=true,inlineReceiptOffer=true})
 f.advance(20)
 assert(f.thanks==1 and f.accepts==1 and f.acceptedAt,'inline receipt-to-offer stalled: '..f.status.Text)
 assert(f.nativeTalks==1 and f.talkAttempts==1 and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(not f.held and not f.controller.busy)
end)
check('two distinct completed quest receipts each acknowledge once before accepting the next offer',function()
 local f=fixture({receiptThanks=true,identifyDialogue=true,distinctCompletionReceipts=true,receiptCloseDelay=.3})
 f.advance(20)
 assert(f.thanks==2 and f.accepts==1 and f.acceptedAt,'second named completion was suppressed by the first receipt: '..f.status.Text)
 assert(f.nativeTalks==3 and f.talkAttempts==3,'distinct receipts replayed or skipped Talk')
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and not f.held and not f.controller.busy)
end)
check('same-root offer after completion packet is not mistaken for an undismissed reward',function()
 local f=fixture({receiptThanks=true,identifyDialogue=true,inlineReceiptOffer=true,receiptCompletionEvent=true})
 f.advance(20)
 assert(f.thanks==1 and f.accepts==1 and f.acceptedAt,'completion packet closer held the ready offer: '..f.status.Text)
 assert(f.nativeTalks==1 and f.talkAttempts==1 and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(not f.held and not f.controller.busy)
end)
check('a yielding native receipt handler is not clicked again while its completion surface remains open',function()
 local f=fixture({receiptThanks=true,identifyDialogue=true,replyNativeYield=2,receiptCloseDelay=1})
 f.advance(2)
 assert(f.thanks==0 and f.accepts==0 and f.nativeTalks==1 and #f.moves==1 and f.held,'gesture completion was mistaken for native handler completion')
 f.advance(20)
 assert(f.thanks==1 and f.accepts==1 and f.acceptedAt,'yielding native handler was repeated or abandoned: '..f.status.Text)
 assert(f.nativeTalks==2 and f.acceptClickAt>=f.receiptClosedAt and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(not f.held and not f.controller.busy)
end)
check('the same completion reply button can be relabeled into its next acceptance action',function()
 local f=fixture({receiptThanks=true,identifyDialogue=true,inlineReceiptOffer=true,reuseReplyButton=true})
 f.advance(20)
 assert(f.thanks==1 and f.accepts==1 and f.acceptedAt,'reused reply button did not advance: '..f.status.Text)
 assert(f.engineClicks==2 and f.nativeTalks==1 and f.talkAttempts==1,'reused reply button duplicated acknowledgement or Talk')
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and not f.held and not f.controller.busy)
end)
check('a server-armed ordinary reward popup reused for the next offer is no longer a pending reward',function()
 local f=fixture({rewardOkay=true,popupReusesRoot=true})
 f.advance(20)
 assert(f.continues==1 and f.accepts==1 and f.acceptedAt,'reused RewardPopup stalled: OK='..f.continues..' accept='..f.accepts..' status='..f.status.Text)
 assert(f.nativeTalks==1 and f.talkAttempts==1 and f.engineClicks==2,'reused RewardPopup reopened Talk or duplicated a reply')
 assert(#f.moves==2 and f.moves[2].at>=f.acceptedAt and not f.held and not f.controller.busy)
end)
check('a Workspace-owned BillboardGui does not invent native input support',function()
 local f=fixture({startOffer=true,worldDialogue=true,workspaceBillboard=true})
 f.advance(10)
 assert(f.accepts==0 and not f.engineClicks and f.nativeTalks==1 and #f.moves==1 and f.held,'Workspace BillboardGui received a nonphysical reply')
 f.enable(false);f.advance(1)
 assert(#f.moves==2 and not f.held and not f.controller.busy)
end)
check('a retired completion gate cannot resubmit its reused OK button while acceptance is pending',function()
 local f=fixture({rewardOkay=true,popupReusesRoot=true,popupReusesButton=true,rewardRootName='QuestCompleted',acceptCallbackDelay=12})
 f.advance(8)
 assert(f.continues==1 and f.accepts==1 and not f.acceptedAt,'retired gate progression failed: OK='..f.continues..' accept='..f.accepts..' status='..f.status.Text)
 assert(f.engineClicks==2 and f.nativeTalks==1 and #f.moves==1 and f.held,'pending reused button was clicked or returned early')
 f.advance(12)
 assert(f.accepts==1 and f.acceptedAt and f.engineClicks==2 and #f.moves==2 and f.moves[2].at>=f.acceptedAt)
 assert(not f.held and not f.controller.busy)
end)
print('PASS integrated NPC reply progress cases: '..cases)
assert(failures==0,tostring(failures)..' integrated NPC reply cases failed')
'''

with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'npc_reply_progress.luau'
    path.write_text(harness + cases)
    subprocess.run([sys.argv[2], '--null', str(path)], check=True)
    subprocess.run([sys.argv[1], str(path)], check=True)
