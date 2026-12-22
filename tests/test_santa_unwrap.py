"""Exercise the actual Santa unwrap driver with the game's normal press flow.

Usage: python test_santa_unwrap.py /path/to/luau /path/to/santa_unwrap_driver.lua
The fixture models normal Open/Close/press, server round replies, UI focus and
a yielding scheduler. It never rewrites the driver's implementation.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
from seasonal_source import read_source

source = read_source(sys.argv[2] if len(sys.argv)>2 else None)
if 'local function createSantaUnwrapDriver(deps)' not in source:
    raise AssertionError('Expected the Santa unwrap driver factory')
start = source.index('local function createSantaUnwrapDriver(deps)')
if '-- End Santa unwrap driver.' in source[start:]:
    source = source[start:source.index('-- End Santa unwrap driver.', start)]

harness = source + r'''

local function fixture(options)
    options=options or {}
    local now,jobs,order=0,{},0
    local active,visible=nil,false
    local blocked=false
    local position=options.position
    local frozenStamp=false
    local closeError=options.closeError
    local sends,inputs,closed,opened={},{},{},{}
    local function serverTime() return now+100 end
    local function wait(seconds) return coroutine.yield(seconds or 1/60) end
    local function spawn(fn,...)
        local args=table.pack(...)
        order+=1
        local job={at=now,order=order,thread=coroutine.create(function() fn(table.unpack(args,1,args.n)) end)}
        table.insert(jobs,job)
        return job.thread
    end
    local function delay(seconds,fn,...)
        local args=table.pack(...)
        return spawn(function() wait(seconds);fn(table.unpack(args,1,args.n)) end)
    end
    local function advance(seconds)
        local untilAt=now+seconds
        local steps=0
        while true do
            table.sort(jobs,function(a,b) return a.at==b.at and a.order<b.order or a.at<b.at end)
            local job=jobs[1]
            if not job or job.at>untilAt then break end
            table.remove(jobs,1)
            now=job.at
            if active and not frozenStamp and not active.round.finished then active.stamp=serverTime() end
            local ok,seconds=coroutine.resume(job.thread)
            assert(ok,seconds)
            if coroutine.status(job.thread)~='dead' then
                job.at=now+math.max(1/10000,seconds or 1/60)
                order+=1;job.order=order;table.insert(jobs,job)
            end
            steps+=1
            assert(steps<20000,'scheduler failed to settle')
        end
        now=untilAt
    end
    local config={TapInterval=.3,Widths={.2,.2,.2}}
    function config.Position(round,stamp)
        assert(type(stamp)=='number','position did not receive the rendered timestamp')
        if type(position)=='function' then return position(round,stamp) end
        if position~=nil then return position end
        for index,center in ipairs(round.centers) do if not round.hits[index] then return center end end
        return .5
    end
    function config.TargetAt(round,x)
        for index,center in ipairs(round.centers) do
            if not round.hits[index] and math.abs(x-center)<=config.Widths[index]/2 then return index end
        end
        return nil
    end
    local screen={}
    local originalOpen,originalClose
    function screen:Open(session)
        active=session;visible=true
        if not session.stamp then session.stamp=serverTime() end
        table.insert(opened,session)
        return 'opened',nil,session
    end
    function screen:Close()
        if closeError=='before' then error('close failed before hiding the panel') end
        local session=active
        active=nil;visible=false
        table.insert(closed,{session=session,at=now})
        if session and session.closed then session.closed() end
        if closeError=='after' then error('closed callback failed after hiding the panel') end
        return 'closed',nil,session
    end
    originalOpen,originalClose=screen.Open,screen.Close
    local function makeSession(custom)
        custom=custom or {}
        local session={
            round={sequence=1,start=serverTime(),last=nil,finished=false,chances=3,
                centers={.2,.5,.8},hits={false,false,false},count=0},
            remaining=custom.remaining or 5,
        }
        for key,value in pairs(custom.round or {}) do session.round[key]=value end
        if custom.busy then session.busy=true end
        if custom.stamp then session.stamp=custom.stamp end
        if custom.ready then session.ready=custom.ready end
        session.closed=function() session.closedCount=(session.closedCount or 0)+1 end
        session.submit=function(sequence,stamp)
            table.insert(sends,{session=session,sequence=sequence,stamp=stamp,at=now})
            assert(sequence==session.round.sequence,'submitted an obsolete sequence')
            assert(stamp==session.stamp,'changed the timestamp instead of using the rendered stamp')
            if custom.submit then return custom.submit(session,sequence,stamp,wait) end
            if options.submitDelay then wait(options.submitDelay) end
            local prior=session.round
            local reply=table.clone(prior)
            reply.hits=table.clone(prior.hits)
            local target=config.TargetAt(prior,config.Position(prior,stamp))
            assert(target and not prior.hits[target],'normal press submitted outside an unhit zone')
            reply.hits[target]=true
            reply.count+=1
            reply.sequence+=1
            reply.last=stamp
            if reply.count==#reply.centers then reply.finished=true end
            return reply
        end
        return session
    end
    -- Mirrors the supplied game's press control flow. deps.press reports that
    -- input was delivered even if the normal game handler chose to ignore it.
    local function normalPress()
        local session=active
        if not session or session.busy or blocked then return end
        local round,stamp=session.round,session.stamp
        if round.finished then
            if now>(session.ready or math.huge) then screen:Close() end
            return
        end
        if not stamp or stamp<round.start or round.last and stamp-round.last<config.TapInterval then return end
        session.busy=true
        local reply=session.submit(round.sequence,stamp)
        if active~=session then return end
        session.busy=false
        if not reply then screen:Close();return end
        session.round=reply
        if round.sequence==reply.sequence then return end
        if reply.finished then session.ready=now+.35;session.finishedResponseAt=now end
    end
    local deps={
        screen=screen,config=config,now=function() return now end,serverTime=serverTime,
        spawn=spawn,waitFrame=function() wait(1/60) end,
        panelVisible=function() return visible end,inputBlocked=function() return blocked end,
        close=function() screen:Close() end,
        press=function(session)
            table.insert(inputs,{session=session,at=now,finished=session.round.finished,blocked=blocked})
            normalPress()
            return true
        end,
    }
    local driver=createSantaUnwrapDriver(deps)
    local current=true
    local function begin(session,starter)
        local result={}
        spawn(function()
            result.status,result.reason=driver.Run(starter or function()
                screen:Open(session)
                return true
            end,function() return current end)
            result.done=true
        end)
        return result
    end
    return {
        driver=driver,screen=screen,config=config,deps=deps,makeSession=makeSession,begin=begin,
        advance=advance,spawn=spawn,wait=wait,delay=delay,now=function() return now end,
        sends=sends,inputs=inputs,closed=closed,opened=opened,originalOpen=originalOpen,originalClose=originalClose,
        active=function() return active end,visible=function() return visible end,
        position=function(value) position=value end,block=function(value) blocked=value end,
        freezeStamp=function(value) frozenStamp=value end,
        setCloseError=function(value) closeError=value end,
        cancelCurrent=function() current=false end,resetCurrent=function() current=true end,
    }
end

local passed,failed=0,0
local function test(name,callback)
    local ok,problem=pcall(callback)
    if ok then passed+=1;print('PASS '..name)
    else failed+=1;print('FAIL '..name..': '..tostring(problem)) end
end
local function expectSuccess(result)
    assert(result.done and result.status=='success','expected success, got '..tostring(result.status)..' / '..tostring(result.reason))
end

test('only unhit center targets receive input',function()
    local f=fixture({position=.105})
    local session=f.makeSession()
    local result=f.begin(session)
    f.advance(.5)
    assert(#f.inputs==0,'pressed at the edge of an eligible zone')
    f.position(.2);f.advance(.1)
    assert(#f.sends==1 and session.round.hits[1])
    f.advance(.5)
    assert(#f.sends==1,'pressed an already-hit zone')
    f.position(.5);f.advance(.4)
    assert(#f.sends==2 and session.round.hits[2])
    f.position(.8);f.advance(1)
    expectSuccess(result)
    assert(#f.sends==3 and #f.closed==1)
end)
test('round start and TapInterval are respected',function()
    local f=fixture()
    local session=f.makeSession({round={start=101,last=101}})
    local result=f.begin(session)
    f.advance(1.1)
    assert(#f.inputs==0,'pressed before start or tap interval')
    f.advance(.25)
    assert(#f.sends==1 and f.sends[1].stamp>=101.3)
    f.advance(2)
    expectSuccess(result)
end)
test('busy game session receives no competing input',function()
    local f=fixture()
    local session=f.makeSession({busy=true})
    local result=f.begin(session)
    f.advance(.7)
    assert(#f.inputs==0)
    session.busy=false;f.advance(2)
    expectSuccess(result)
end)
test('focused textbox or open menu blocks active-round input',function()
    local f=fixture();f.block(true)
    local result=f.begin(f.makeSession())
    f.advance(.8)
    assert(#f.inputs==0,'sent an unwrap input with UI focus blocked')
    f.block(false);f.advance(2)
    expectSuccess(result)
end)
test('stale or future rendered timestamps do not receive input',function()
    for _,stamp in ipairs({99,105}) do
        local f=fixture();f.freezeStamp(true)
        local session=f.makeSession({stamp=stamp,round={start=98}})
        local result=f.begin(session)
        f.advance(.7)
        assert(#f.inputs==0,'used an untrustworthy rendered timestamp')
        f.freezeStamp(false);f.advance(2)
        expectSuccess(result)
    end
end)
test('boolean target results still exclude hit zones through numeric layout',function()
    local f=fixture({position=.2})
    f.config.TargetAt=function() return true end
    local session=f.makeSession({round={hits={true,false,false},count=1}})
    f.begin(session);f.advance(.6)
    assert(#f.inputs==0,'boolean TargetAt allowed an already-hit zone')
    f.driver.Cancel()
end)
test('numeric target reporting a completed zone is rejected even beside another center',function()
    local f=fixture({position=.5})
    f.config.TargetAt=function() return 1 end
    local session=f.makeSession({round={hits={true,false,false},count=1}})
    f.begin(session);f.advance(.6)
    assert(#f.inputs==0,'ignored the numeric target already being complete')
    f.driver.Cancel()
end)
test('normal round updates drive three hits and one DONE press',function()
    local f=fixture()
    local session=f.makeSession()
    local original=session.round
    local result=f.begin(session)
    f.advance(3)
    expectSuccess(result)
    assert(#f.sends==3 and #f.inputs==4)
    assert(session.round.count==3 and session.round.finished and session.round.sequence==4)
    assert(original.count==0 and not original.hits[1],'driver mutated round data in place')
    assert(session.closedCount==1 and not f.visible())
end)
test('unchanged sequence has five bounded retries rather than endless input',function()
    local f=fixture()
    local session=f.makeSession({submit=function(value) return value.round end})
    local result=f.begin(session)
    f.advance(4)
    assert(result.done and result.status=='failed')
    assert(#f.sends==5,'unchanged sequence retries were not bounded to five')
    for index=2,#f.sends do assert(f.sends[index].at-f.sends[index-1].at>=.35-1e-6) end
    assert(#f.closed==1 and not f.driver.Busy())
end)
test('yielding submissions keep one normal press in flight',function()
    local f=fixture({submitDelay=.4})
    local session=f.makeSession()
    local result=f.begin(session)
    f.advance(.2)
    assert(#f.sends==1 and #f.inputs==1 and session.busy and f.driver.Busy())
    f.advance(3)
    expectSuccess(result)
    assert(#f.sends==3 and #f.inputs==4)
end)
test('DONE input waits strictly beyond the game completion delay',function()
    local f=fixture()
    local session=f.makeSession()
    local result=f.begin(session)
    f.advance(3)
    expectSuccess(result)
    local doneInput=f.inputs[#f.inputs]
    assert(doneInput.finished and doneInput.at>session.finishedResponseAt+.35)
    assert(f.closed[1].at==doneInput.at)
end)
test('finished screen also honors the input focus guard',function()
    local f=fixture()
    local session=f.makeSession({round={finished=true,count=3,hits={true,true,true}},ready=.35})
    f.block(true)
    local result=f.begin(session)
    f.advance(2.3)
    assert(#f.inputs==0,'sent DONE inputs while a textbox/menu blocked the normal handler')
    assert(not result.done,'focus consumed the retry limit for an already successful present')
    f.block(false);f.advance(1)
    expectSuccess(result)
end)
test('queued DONE input rechecks focus before delivering the action',function()
    local f=fixture()
    local spawn=f.deps.spawn
    f.deps.spawn=function(callback) return spawn(function() f.wait(.15);callback() end) end
    local session=f.makeSession({round={finished=true,count=3,hits={true,true,true}},ready=.01})
    local result=f.begin(session)
    f.advance(.05);f.block(true);f.advance(.3)
    assert(#f.inputs==0,'queued DONE action skipped its final focus check')
    f.block(false);f.advance(1)
    expectSuccess(result)
end)
test('missing ready field falls back to normal close only after confirmed success',function()
    local f=fixture()
    local session=f.makeSession({round={finished=true,count=3,hits={true,true,true}}})
    local result=f.begin(session)
    f.advance(3.9)
    assert(not result.done and #f.inputs==0 and #f.closed==0)
    f.advance(.3)
    expectSuccess(result)
    assert(#f.closed==1)
end)
test('ordinary close does not count as a reward',function()
    local f=fixture()
    local session=f.makeSession({submit=function() return nil end})
    local result=f.begin(session)
    f.advance(1)
    assert(result.done and result.status=='failed')
    assert(#f.sends==1 and #f.closed==1 and not session.round.finished)
end)
test('a close callback error after the panel hides cannot leave a stale observed session',function()
    local f=fixture({closeError='after'})
    local first=f.begin(f.makeSession())
    f.advance(5)
    assert(first.done and not f.visible() and not f.driver.Busy())
    f.setCloseError(nil)
    local nextResult=f.begin(f.makeSession())
    f.advance(3)
    expectSuccess(nextResult)
    assert(#f.opened==2,'stale observed session prevented the next present from opening')
end)
test('a close error with the panel still visible cannot confirm completion or release it',function()
    local f=fixture({closeError='before'})
    local session=f.makeSession()
    local first=f.begin(session)
    f.advance(5)
    assert(first.done and first.status=='failed','reported successful closure despite the panel remaining visible')
    assert(f.active()==session and f.visible() and #f.closed==0)
    local blocked=f.begin(f.makeSession());f.advance(.1)
    assert(blocked.done and blocked.status=='retry' and #f.opened==1)
    f.setCloseError(nil);f.screen:Close()
    local nextResult=f.begin(f.makeSession());f.advance(3)
    expectSuccess(nextResult)
end)
test('finished with no chances is failure and never presses DONE',function()
    local f=fixture()
    local session=f.makeSession({submit=function(value)
        local reply=table.clone(value.round)
        reply.sequence+=1;reply.finished=true;reply.chances=0
        return reply
    end})
    local result=f.begin(session)
    f.advance(1)
    assert(result.done and result.status=='failed')
    assert(result.reason:find('chances',1,true))
    assert(#f.inputs==1 and #f.closed==1)
end)
test('five separately opened gifts run in sequence without stale session input',function()
    local f=fixture()
    local sessions,results={},{}
    f.spawn(function()
        for index=1,5 do
            local session=f.makeSession({remaining=6-index})
            sessions[index]=session
            local status,reason=f.driver.Run(function() f.screen:Open(session);return true end,function() return true end)
            results[index]={done=true,status=status,reason=reason}
        end
    end)
    f.advance(10)
    assert(#results==5 and #f.sends==15 and #f.closed==5 and #f.opened==5)
    for index,result in ipairs(results) do
        expectSuccess(result)
        assert(sessions[index].closedCount==1)
        for offset=1,3 do assert(f.sends[(index-1)*3+offset].session==sessions[index]) end
    end
    assert(not f.driver.Busy() and not f.visible())
end)
test('cancellation during submit closes ownership and rejects a second in-flight run',function()
    local f=fixture({submitDelay=.8})
    local session=f.makeSession()
    local original=session.round
    local result=f.begin(session)
    f.advance(.1)
    assert(#f.sends==1 and session.busy)
    f.driver.Cancel();f.advance(.1)
    assert(result.done and result.status=='cancelled' and #f.closed==1)
    local rejected=f.begin(f.makeSession());f.advance(.1)
    assert(rejected.done and rejected.status=='retry' and #f.opened==1)
    f.advance(1)
    assert(session.round==original and not f.driver.Busy(),'late submit changed or retained the cancelled session')
    local nextResult=f.begin(f.makeSession());f.advance(4)
    expectSuccess(nextResult)
end)
test('generation cancellation blocks input and closes only the owned screen',function()
    local f=fixture({position=.105})
    local result=f.begin(f.makeSession())
    f.advance(.1);f.cancelCurrent();f.advance(.2)
    assert(result.done and result.status=='cancelled' and #f.inputs==0 and #f.closed==1)
end)
test('Busy includes the period waiting for an asynchronous Open',function()
    local f=fixture()
    local session=f.makeSession()
    local result=f.begin(session,function()
        f.delay(.5,function() f.screen:Open(session) end)
        return true
    end)
    f.advance(.1)
    assert(f.driver.Busy(),'reported idle while the initiated present was still opening')
    assert(not result.done)
    f.advance(3)
    expectSuccess(result)
end)
test('cancelled late Open callback cannot trigger automatic input',function()
    local f=fixture()
    local session=f.makeSession()
    local result=f.begin(session,function()
        f.delay(.5,function() f.screen:Open(session) end)
        return true
    end)
    f.advance(.1);f.driver.Cancel();f.advance(1)
    assert(result.done and result.status=='cancelled' and #f.inputs==0 and #f.sends==0)
    local rejected=f.begin(f.makeSession());f.advance(.1)
    assert(rejected.done and rejected.status=='retry' and #f.inputs==0)
    f.screen:Close()
end)
test('an unrelated replacement screen is neither driven nor closed',function()
    local f=fixture({position=.105})
    local old=f.makeSession()
    local result=f.begin(old)
    f.advance(.1)
    local manual=f.makeSession()
    f.screen:Open(manual)
    f.advance(.1)
    assert(result.done and result.status=='failed')
    assert(f.active()==manual and #f.inputs==0 and #f.closed==0)
end)
test('a preexisting manual screen is never claimed by a new run',function()
    local f=fixture()
    local manual=f.makeSession();f.screen:Open(manual)
    local started=false
    local result=f.begin(nil,function() started=true;return true end)
    f.advance(.1)
    assert(result.done and result.status=='retry' and not started)
    assert(f.active()==manual and #f.inputs==0 and #f.closed==0)
end)
test('failed start and missing Open leave no active worker',function()
    local f=fixture()
    local rejected=f.begin(nil,function() return false,'prompt disabled' end)
    f.advance(.1)
    assert(rejected.done and rejected.status=='retry' and rejected.reason=='prompt disabled')
    local missing=f.begin(nil,function() return true end)
    f.advance(6.2)
    assert(missing.done and missing.status=='retry' and not f.driver.Busy())
    assert(#f.inputs==0 and #f.closed==0)
end)
test('Open and Close wrappers preserve original multiple return values',function()
    local f=fixture()
    local session=f.makeSession()
    local values=table.pack(f.screen:Open(session))
    assert(values.n==3 and values[1]=='opened' and values[2]==nil and values[3]==session)
    values=table.pack(f.screen:Close())
    assert(values.n==3 and values[1]=='closed' and values[2]==nil and values[3]==session)
end)
test('Destroy restores owned hooks and cancels the active run',function()
    local f=fixture({position=.105})
    local result=f.begin(f.makeSession())
    f.advance(.1);f.driver.Destroy();f.advance(.1)
    assert(result.done and result.status=='cancelled' and #f.closed==1)
    assert(f.screen.Open==f.originalOpen and f.screen.Close==f.originalClose)
    f.driver.Destroy()
    assert(#f.closed==1)
end)
test('Destroy preserves wrappers installed by a later owner',function()
    local f=fixture()
    local wrappedOpen,wrappedClose=f.screen.Open,f.screen.Close
    local laterOpen=function(self,...) return wrappedOpen(self,...) end
    local laterClose=function(self,...) return wrappedClose(self,...) end
    f.screen.Open=laterOpen;f.screen.Close=laterClose
    f.driver.Destroy()
    assert(f.screen.Open==laterOpen and f.screen.Close==laterClose)
    local manual=f.makeSession();f.screen:Open(manual)
    f.advance(.1)
    assert(f.active()==manual and #f.inputs==0)
    f.screen:Close()
    assert(#f.closed==1)
end)

print(string.format('Santa unwrap cases: %d passed, %d failed',passed,failed))
assert(failed==0,'Santa unwrap behavioral failures: '..failed)
'''

with tempfile.TemporaryDirectory(prefix='syndicate-santa-unwrap-') as directory:
    path = Path(directory) / 'santa_unwrap.luau'
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
