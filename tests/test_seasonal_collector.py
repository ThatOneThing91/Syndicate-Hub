"""Behavior checks for the reusable seasonal batch coordinator."""
from pathlib import Path
import subprocess
import sys
import tempfile
from seasonal_source import read_source, section

HERE = Path(__file__).resolve().parent
LUAU = sys.argv[1] if len(sys.argv) > 1 else "luau"
COMPILER = sys.argv[2] if len(sys.argv) > 2 else "luau-compile"
source = read_source(sys.argv[3] if len(sys.argv) > 3 else None)
if "-- End seasonal collection controller." in source:
    source = section(source,"local function createSeasonalCollector(deps)","-- End seasonal collection controller.")
harness = r'''
local checks=0
local function check(name,fn)
 fn();checks+=1;print('PASS '..name)
end
local function fixture(count,options)
 options=options or {}
 local f={items={},rootObject={position=10},characterObject={},live=true,idle=true,
  acquireAllowed=true,acquires=0,leases=0,releases=0,restores=0,aborts=0,prepares=0,
  calls={},reports={},summaries={},callbacks=0,maxCallbacks=0,reads=0}
 local clock,serial=0,0
 local queue={}
 local function schedule(at,thread)
  serial+=1;queue[#queue+1]={at=at,thread=thread,serial=serial}
 end
 local function spawn(fn) schedule(clock,coroutine.create(fn)) end
 local function delay(seconds,fn) schedule(clock+seconds,coroutine.create(fn)) end
 local function wait(seconds) return coroutine.yield(seconds or .03) end
 function f.advance(seconds)
  local stop=clock+seconds;local steps=0
  while true do
   table.sort(queue,function(a,b) return a.at<b.at or a.at==b.at and a.serial<b.serial end)
   local next=queue[1]
   if not next or next.at>stop then break end
   table.remove(queue,1);clock=next.at
   local ok,seconds=coroutine.resume(next.thread);assert(ok,seconds)
   if coroutine.status(next.thread)~='dead' then schedule(clock+(seconds or .03),next.thread) end
   steps+=1;assert(steps<10000,'scheduler did not yield')
  end
  clock=stop
 end
 function f.add(id)
  local item={id=id,present=true};f.items[#f.items+1]=item;return item
 end
 for i=1,count do f.add(i) end
 f.wait=wait;f.delay=delay;f.now=function() return clock end
 f.pending=function() return #queue end
 local deps={now=f.now,wait=wait,spawn=spawn,delay=delay,
  alive=function() return f.live end,
  items=function() f.reads+=1;return table.clone(f.items) end,
  available=function(item) return item.present and table.find(f.items,item)~=nil end,
  limit=function() return options.limit or 5 end,
  root=function() return f.rootObject end,character=function() return f.characterObject end,
  home=function(root) return root.position end,
  restore=function(root,home,character)
   assert(root==f.rootObject and character==f.characterObject,'restored a different character')
   f.restores+=1;root.position=home
  end,
  acquire=function(owner)
   f.acquires+=1
   if not f.acquireAllowed or f.owner then return false end
   f.owner=owner;f.leases+=1;return true
  end,
  release=function(owner)
   assert(f.owner==owner,'released a foreign lease');f.owner=nil;f.releases+=1
  end,
  otherIdle=function() return f.idle end,
  prepare=function(isCurrent)
   f.prepares+=1
   if f.prepareCallback then return f.prepareCallback(isCurrent) end
   return true
  end,
  collect=function(item,isCurrent,ordinal)
   assert(isCurrent() and f.owner,'collection without current lease')
   f.callbacks+=1;f.maxCallbacks=math.max(f.maxCallbacks,f.callbacks)
   f.calls[#f.calls+1]={item=item,at=clock,ordinal=ordinal}
   f.rootObject.position=item.id
   local ok,outcome,reason=pcall(function()
    if f.collectCallback then return f.collectCallback(item,isCurrent,ordinal) end
    wait(.05);return 'success'
   end)
   f.callbacks-=1
   if not ok then error(outcome) end
   return outcome,reason
  end,
  abort=function() f.aborts+=1 end,
  report=function(message) f.reports[#f.reports+1]=message end,
  summary=function(stats)
   f.summaries[#f.summaries+1]=table.clone(stats)
   return ('%d confirmed / %d touched'):format(stats.success,stats.touched)
  end}
 f.deps=deps;f.controller=createSeasonalCollector(deps)
 return f
end

check('five sequential gifts share one lease and one return position',function()
 local f=fixture(5);f.controller:SetEnabled(true);f.advance(2)
 assert(#f.calls==5 and f.maxCallbacks==1 and f.leases==1 and f.releases==1)
 assert(f.restores==1 and f.rootObject.position==10 and not f.controller:Busy())
 for i,call in ipairs(f.calls) do assert(call.item.id==i and call.ordinal==i) end
 assert(f.summaries[1].success==5 and f.summaries[1].processed==5)
end)
check('ten persistent touch targets count separately from confirmed rewards',function()
 local f=fixture(12,{limit=10})
 f.collectCallback=function() f.wait(.01);return 'touched' end
 f.controller:SetEnabled(true);f.advance(1)
 assert(#f.calls==10 and f.restores==1 and f.rootObject.position==10)
 assert(f.summaries[1].touched==10 and f.summaries[1].success==0)
 assert(f.summaries[1].processed==10 and f.pending()==0)
end)
check('finished personal gifts remain skipped while their models remain',function()
 local f=fixture(5);f.controller:SetEnabled(true);f.advance(2)
 f.controller:Wake();f.advance(2)
 f.controller:SetEnabled(false);f.controller:SetEnabled(true);f.advance(2)
 assert(#f.calls==5 and f.restores==1 and f.leases==1)
 local reads=f.reads;f.advance(30);assert(f.reads==reads and f.pending()==0)
end)
check('late replicated items join the active settling window',function()
 local f=fixture(1)
 f.delay(.2,function() f.add(2);f.add(3);f.controller:Wake() end)
 f.delay(.5,function() f.add(4);f.add(5);f.controller:Wake() end)
 f.controller:SetEnabled(true);f.advance(2)
 assert(#f.calls==5 and f.leases==1 and f.restores==1)
 assert(f.summaries[1].success==5)
end)
check('a future drop wake during the final gift survives the completed batch limit',function()
 local f=fixture(5)
 f.collectCallback=function(item)
  f.wait(.05)
  if item.id==5 then
   f.add(6);f.controller:Wake();f.wait(.1)
  end
  return 'success'
 end
 f.controller:SetEnabled(true);f.advance(3)
 assert(#f.calls==6 and f.calls[6].item.id==6,'future drop wake was lost at the batch handoff')
 assert(f.leases==2 and f.releases==2 and f.restores==2 and f.maxCallbacks==1)
 assert(f.rootObject.position==10 and not f.controller:Busy())
 f.controller:Wake();f.advance(30)
 assert(#f.calls==6 and f.leases==2,'completed presents were restarted by a later wake')
end)
check('separate future drops reuse an enabled collector without resetting successful items',function()
 local f=fixture(0);f.controller:SetEnabled(true);f.advance(60)
 for drop=1,3 do
  for n=1,5 do f.add((drop-1)*5+n) end
  f.controller:Wake();f.advance(2)
  assert(#f.calls==drop*5 and f.leases==drop and f.restores==drop)
  f.advance(60)
  assert(#f.calls==drop*5 and f.rootObject.position==10 and not f.controller:Busy())
 end
 f.controller:Destroy()
end)
check('no candidates produces no movement or recurring polling',function()
 local f=fixture(0);f.controller:SetEnabled(true);f.advance(1)
 assert(f.leases==0 and f.pending()==0 and #f.calls==0)
 local reads=f.reads;f.advance(20);assert(f.reads==reads)
 f.add(1);f.controller:Wake();f.advance(1)
 assert(#f.calls==1 and f.restores==1)
end)
check('lease contention stays pending without reporting Busy',function()
 local f=fixture(1);f.acquireAllowed=false
 f.controller:SetEnabled(true);f.advance(1.2)
 assert(f.acquires==3 and f.leases==0 and #f.calls==0 and not f.controller:Busy())
 f.acquireAllowed=true;f.advance(1)
 assert(#f.calls==1 and f.leases==1 and f.restores==1)
end)
check('pending contention stops when items disappear or toggle stops',function()
 local f=fixture(1);f.acquireAllowed=false
 f.controller:SetEnabled(true);f.advance(.1)
 f.items[1].present=false;f.advance(2)
 assert(f.acquires==1 and f.pending()==0)
 f.items[1].present=true;f.controller:Wake();f.advance(.1)
 f.controller:SetEnabled(false);local calls=f.acquires;f.advance(3)
 assert(f.acquires==calls and f.pending()==0)
end)
check('active work blocks another trip but idle toggles do not deadlock',function()
 local f=fixture(1);f.idle=false
 f.controller:SetEnabled(true);f.advance(1)
 assert(not f.controller:Busy() and f.acquires==0)
 f.idle=true;f.advance(1)
 assert(#f.calls==1 and f.restores==1)
end)
check('failed starts retry three times with delays and never report success',function()
 local f=fixture(1)
 f.collectCallback=function() return 'retry','Prompt did not open' end
 f.controller:SetEnabled(true);f.advance(2)
 assert(#f.calls==3 and f.calls[2].at-f.calls[1].at>=.25)
 assert(f.calls[3].at-f.calls[2].at>=.5)
 assert(f.summaries[1].failed==1 and f.summaries[1].success==0)
 f.controller:Wake();f.advance(2);assert(#f.calls==3 and f.restores==1)
end)
check('adapter errors are bounded and cleanup returns home',function()
 local f=fixture(1);f.collectCallback=function() error('adapter failed') end
 f.controller:SetEnabled(true);f.advance(2)
 assert(#f.calls==3 and f.restores==1 and f.releases==1 and not f.controller:Busy())
 assert(f.summaries[1].failed==1 and f.rootObject.position==10)
end)
check('gone and failed targets consume the cap without false success',function()
 local f=fixture(8)
 f.collectCallback=function(item) return item.id%2==0 and 'gone' or 'failed' end
 f.controller:SetEnabled(true);f.advance(1)
 assert(#f.calls==5 and f.summaries[1].processed==5 and f.summaries[1].success==0)
 assert(f.summaries[1].gone==2 and f.summaries[1].failed==3 and f.restores==1)
end)
check('disable promptly aborts, restores and releases during a yielding callback',function()
 local f=fixture(1)
 f.collectCallback=function() f.wait(.5);return 'success' end
 f.controller:SetEnabled(true);f.advance(.1);assert(f.controller:Busy())
 f.controller:SetEnabled(false)
 assert(f.aborts==1 and f.restores==1 and f.releases==1 and not f.controller:Busy())
 assert(f.rootObject.position==10)
 f.advance(2);assert(#f.calls==1 and #f.summaries==0 and f.restores==1)
end)
check('rapid OFF ON cannot overlap the previous yielding callback',function()
 local f=fixture(1)
 f.collectCallback=function() f.wait(.5);return 'success' end
 f.controller:SetEnabled(true);f.advance(.1)
 f.controller:SetEnabled(false);f.controller:SetEnabled(true);f.advance(.1)
 assert(#f.calls==1 and not f.controller:Busy())
 f.advance(2)
 assert(#f.calls==2 and f.maxCallbacks==1 and f.leases==2 and f.releases==2)
 assert(f.restores==2 and #f.summaries==1 and f.summaries[1].success==1)
end)
check('respawn invalidates the old trip without moving the new character',function()
 local f=fixture(2)
 f.collectCallback=function() f.wait(.5);return 'success' end
 f.controller:SetEnabled(true);f.advance(.1)
 f.rootObject={position=500};f.characterObject={}
 f.advance(2)
 assert(#f.calls==1 and f.rootObject.position==500 and f.restores==0)
 assert(f.releases==1 and f.aborts==1 and not f.controller:Busy() and #f.summaries==0)
end)
check('explicit cancellation and destruction suppress stale completions',function()
 local f=fixture(1)
 f.collectCallback=function() f.wait(.5);return 'success' end
 f.controller:SetEnabled(true);f.advance(.1);f.controller:Cancel('Manual travel')
 assert(f.restores==1 and f.aborts==1 and f.releases==1)
 f.controller:Destroy();f.controller:SetEnabled(true);f.controller:Wake();f.advance(3)
 assert(#f.calls==1 and #f.summaries==0 and not f.controller:Busy())
end)
check('despawning candidate is unavailable, not successful',function()
 local f=fixture(2)
 f.collectCallback=function(item)
  if item.id==1 then f.items[2].present=false end
  return 'success'
 end
 f.controller:SetEnabled(true);f.advance(1)
 assert(#f.calls==1 and f.summaries[1].success==1 and f.restores==1)
end)
check('failed preparation is bounded and releases each attempt',function()
 local f=fixture(1);f.prepareCallback=function() return false,'Cannot prepare' end
 f.controller:SetEnabled(true);f.advance(3)
 assert(f.prepares==3 and #f.calls==0 and f.leases==3 and f.releases==3)
 assert(f.restores==3 and f.pending()==0 and #f.summaries==0)
end)
check('cancellation during a yielding lease acquisition does not start a trip',function()
 local f=fixture(1)
 local originalAcquire=f.deps.acquire
 f.deps.acquire=function(owner)
  f.wait(.5);return originalAcquire(owner)
 end
 f.controller:SetEnabled(true);f.advance(.1);f.controller:Cancel('Manual travel')
 f.advance(2)
 assert(#f.calls==0 and f.leases==1 and f.releases==1 and f.restores==0)
 assert(f.pending()==0 and not f.controller:Busy())
end)
check('preparation errors close owned work and release the lease',function()
 local f=fixture(1);f.prepareCallback=function() error('preparation failed') end
 f.controller:SetEnabled(true);f.advance(1)
 assert(#f.calls==0 and f.leases==1 and f.releases==1 and f.restores==1)
 assert(f.aborts==1 and f.pending()==0 and not f.controller:Busy())
end)
check('Forget reactivates an observed reused instance without concurrent duplication',function()
 local f=fixture(1)
 f.collectCallback=function() f.wait(.2);return 'touched' end
 f.controller:SetEnabled(true);f.advance(.1)
 f.controller:Forget(f.items[1]);f.controller:Wake();f.advance(2)
 assert(#f.calls==2 and f.maxCallbacks==1 and f.restores==2)
 f.controller:Wake();f.advance(1);assert(#f.calls==2)
end)
check('removal followed by readdition permits a reused model in a later batch',function()
 local f=fixture(1);local item=f.items[1]
 f.controller:SetEnabled(true);f.advance(1)
 f.items={};f.controller:Wake();f.advance(.1)
 f.items={item};f.controller:Wake();f.advance(1)
 assert(#f.calls==2 and f.restores==2)
end)
check('retained backend reservation reuses one token until auction finishes',function()
 local f=fixture(1)
 local requested,held
 local requestTokens={}
 f.deps.acquire=function(owner)
  requestTokens[#requestTokens+1]=owner
  if requested and requested~=owner then return false end
  requested=owner
  if f.now()<1.2 then return false end
  held=owner;f.owner=owner;f.leases+=1;return true
 end
 f.deps.release=function(owner)
  if requested==owner then requested=nil end
  if held==owner then held=nil;f.owner=nil;f.releases+=1 end
 end
 f.controller:SetEnabled(true);f.advance(3)
 assert(#requestTokens>=4 and #f.calls==1 and f.restores==1)
 for _,token in ipairs(requestTokens) do assert(token==requestTokens[1],'pending owner changed') end
 assert(requested==nil and held==nil and f.releases==1)
end)
check('cancel releases a pending reservation before it becomes a held lease',function()
 local f=fixture(1)
 local requested
 f.deps.acquire=function(owner) requested=requested or owner;return false end
 f.deps.release=function(owner) if requested==owner then requested=nil end end
 f.controller:SetEnabled(true);f.advance(.1)
 assert(requested and not f.controller:Busy())
 f.controller:SetEnabled(false)
 assert(requested==nil)
 f.advance(2);assert(#f.calls==0 and not f.controller:Busy())
end)
check('empty folder or conflicting activity releases pending backend reservation',function()
 for _,mode in ipairs({'empty','activity'}) do
  local f=fixture(1)
  local requested
  f.deps.acquire=function(owner) requested=requested or owner;return false end
  f.deps.release=function(owner) if requested==owner then requested=nil end end
  f.controller:SetEnabled(true);f.advance(.1);assert(requested)
  if mode=='empty' then f.items={} else f.idle=false end
  f.advance(.6);assert(requested==nil and #f.calls==0)
  f.controller:Destroy()
 end
end)
print('PASS seasonal collection behavior cases: '..checks)
'''
with tempfile.TemporaryDirectory() as temp:
    script = Path(temp) / "seasonal_collector_test.luau"
    script.write_text(source + "\n" + harness)
    subprocess.run([COMPILER, "--null", str(script)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([LUAU, str(script)], check=True)
