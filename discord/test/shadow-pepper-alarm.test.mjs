import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {PEPPER_SQUAD_ALARM_NAME} from '../src/shadow-pepper-squads.mjs';

const source=readFileSync(new URL('../src/index.js',import.meta.url),'utf8');
const classname=source.slice(source.indexOf('export class MemberJoinGateway'),source.indexOf('// Automatically maintained Discord status boards.')).replace('export class','class');
function fixture(name){
 let alarmAt=null, next=null, calls=0, gatewayCalls=0;
 const ctx={id:{name},storage:{async getAlarm(){return alarmAt;},async setAlarm(at){alarmAt=at;}},async blockConcurrencyWhile(fn){return fn();}};
 const Gateway=runInNewContext(classname+'\nMemberJoinGateway;',{
  DurableObject:class{constructor(ctx,env){this.ctx=ctx;this.env=env;}},
  PEPPER_SQUAD_ALARM_NAME,Date,Request,Response,URL,
  discordApi(){},async maintainPepperSquads(){calls++;},
  async nextPepperSquadAlarm(){return next;},async memberJoinDiag(){},console
 });
 const instance=new Gateway(ctx,{});
 instance.connect=async()=>{gatewayCalls++;};
 return {instance,arm:at=>instance.fetch(new Request('https://internal/pepper-squad-alarm',{method:'POST',body:String(at)})),
  get alarmAt(){return alarmAt;},get calls(){return calls;},get gatewayCalls(){return gatewayCalls;},set next(v){next=v;},
  async fire(){alarmAt=null;await instance.alarm();}};
}
test('a separate named squad object arms the earliest deadline and stops when idle',async()=>{
 const f=fixture(PEPPER_SQUAD_ALARM_NAME), earlier=Date.now()+100000,later=earlier+200000;
 assert.equal((await f.arm(later)).status,204);assert.equal(f.alarmAt,later);
 await f.arm(earlier);assert.equal(f.alarmAt,earlier);
 await f.arm(later);assert.equal(f.alarmAt,earlier);assert.equal(f.calls,0);
 f.next=later;await f.fire();assert.equal(f.calls,1);assert.equal(f.alarmAt,later);
 f.next=null;await f.fire();assert.equal(f.calls,2);assert.equal(f.alarmAt,null);assert.equal(f.gatewayCalls,0);
});
test('the original gateway object still connects and does not run squad jobs',async()=>{
 const f=fixture('member-join-listener');
 assert.equal((await f.instance.fetch(new Request('https://internal/start',{method:'POST'}))).status,202);
 await f.instance.alarm();assert.equal(f.gatewayCalls,2);assert.equal(f.calls,0);
});
