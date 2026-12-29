import assert from 'node:assert/strict';
import test from 'node:test';
import {DatabaseSync} from 'node:sqlite';
import {handlePepperSquadInteraction,buildPepperSquadPanel,buildPepperSquadModal,maintainPepperSquads,nextPepperSquadAlarm,PEPPER_SQUAD_ALARM_NAME} from '../src/shadow-pepper-squads.mjs';

const G='1481877784413606041',APP='1563150574805983252';
const HOST='11111111111111111',A='22222222222222222',B='33333333333333333',STAFF='44444444444444444';
const REFS={ranked:'1584840785948442754',casual:'1584840789199159350',customs:'1584840792391024682',voice_lobby:'1584840796312707266',voice_ranked_1:'1584840800594960415',voice_ranked_2:'1584840804382412891',voice_casual:'1584840807687524354',voice_customs:'1584840811038777357'};

function fixture() {
  const sqlite=new DatabaseSync(':memory:');
  const prepare=sql=>{
    let params=[];
    const p={bind(...args){params=args;return p;},async run(){const r=sqlite.prepare(sql).run(...params);return {meta:{changes:Number(r.changes)}};},async first(){return sqlite.prepare(sql).get(...params)||null;},async all(){return {results:sqlite.prepare(sql).all(...params)};}};
    return p;
  };
  const env={DB:{prepare,async batch(xs){return Promise.all(xs.map(x=>x.run()));}}};
  sqlite.exec('CREATE TABLE shadow_pepper_refs(key TEXT PRIMARY KEY,id TEXT NOT NULL,kind TEXT)');
  for(const [key,id]of Object.entries(REFS))sqlite.prepare('INSERT INTO shadow_pepper_refs VALUES(?,?,?)').run(key,id,'channel');
  let nextMessage=80000000000000000n,nextInteraction=90000000000000000n;
  const state={messages:[],replies:new Map(),calls:[],alarms:[],failAfterPost:false,beforePatch:null,patchStatus:0};
  env.MEMBER_JOIN_GATEWAY={getByName(name){
    assert.equal(name,PEPPER_SQUAD_ALARM_NAME);
    return {async fetch(url,opts){
      assert.equal(url,'https://internal/pepper-squad-alarm');assert.equal(opts.method,'POST');
      state.alarms.push(Number(opts.body));return new Response(null,{status:204});
    }};
  }};
  const discordApi=async(_env,path,method='GET',body)=>{
    state.calls.push({path,method,body});
    const route=path.split('?')[0];
    if(route.startsWith(`/webhooks/${APP}/`)) {
      state.replies.set(route.split('/')[3],structuredClone(body));
      return {status:200,data:{id:'77777777777777777'}};
    }
    let m=route.match(/^\/channels\/(\d+)\/messages$/);
    if(m&&method==='GET')return {status:200,data:state.messages.filter(x=>x.channel_id===m[1]).map(x=>structuredClone(x))};
    if(m&&method==='POST') {
      let message=state.messages.find(x=>x.channel_id===m[1]&&x.nonce===body.nonce);
      if(!message){message={id:String(++nextMessage),channel_id:m[1],author:{id:APP},...structuredClone(body)};state.messages.push(message);}
      if(state.failAfterPost){state.failAfterPost=false;return {status:500,data:{message:'simulated accepted response failure'}};}
      return {status:200,data:structuredClone(message)};
    }
    m=route.match(/^\/channels\/(\d+)\/messages\/(\d+)$/);
    if(m&&method==='DELETE'){
      if(state.deleteStatus)return {status:state.deleteStatus,data:{message:'simulated deletion failure'}};
      const index=state.messages.findIndex(x=>x.id===m[2]&&x.channel_id===m[1]);
      if(index<0)return {status:404,data:{message:'already gone'}};
      state.messages.splice(index,1);
      return {status:204,data:null};
    }
    if(m&&method==='PATCH') {
      if(state.patchStatus)return {status:state.patchStatus,data:{message:'simulated failure'}};
      const message=state.messages.find(x=>x.id===m[2]&&x.channel_id===m[1]);
      if(!message)return {status:404,data:{message:'missing'}};
      if(state.beforePatch)await state.beforePatch(body);
      Object.assign(message,structuredClone(body));return {status:200,data:structuredClone(message)};
    }
    throw Error('Unexpected route '+method+' '+path);
  };
  const make=(action,user=HOST,mode='ranked',options={})=>{
    const id=String(++nextInteraction);
    return {id,type:action==='form'?5:3,guild_id:G,channel_id:REFS[mode],member:{user:{id:user},permissions:options.permissions||'0'},message:options.message||{id:'77777777777777777',author:{id:APP}},token:'interaction-'+id,data:{custom_id:'pepper:squad:'+action+':'+(options.squadId||mode),...(action==='form'?{components:[
      {type:18,component:{type:3,custom_id:'platform',values:[options.platform||'pc']}},
      {type:18,component:{type:3,custom_id:'region',values:['na']}},
      {type:18,component:{type:3,custom_id:'slots',values:[String(options.slots||2)]}},
      {type:18,component:{type:3,custom_id:'rank',values:['any']}},
      {type:18,component:{type:4,custom_id:'notes',value:options.notes||''}}
    ]}:{})}};
  };
  const start=async i=>{
    const pending=[];
    const r=await handlePepperSquadInteraction(i,env,{waitUntil:p=>pending.push(p)},{discordApi,applicationId:APP});
    return {r:r?await r.json():null,pending};
  };
  const perform=async i=>{const begun=await start(i);await Promise.all(begun.pending);return {...begun,reply:state.replies.get(i.token)};};
  const action=(what,squad,user=HOST,opts={})=>make(what,user,squad.mode,{...opts,squadId:squad.id,message:{id:squad.message_id,author:{id:APP}}});
  const squad=()=>sqlite.prepare('SELECT * FROM shadow_pepper_squads ORDER BY created_at DESC,id DESC LIMIT 1').get();
  const roster=id=>sqlite.prepare('SELECT user_id FROM shadow_pepper_squad_members WHERE squad_id=?').all(id);
  return {env,sqlite,state,make,start,perform,action,squad,roster,maintain:()=>maintainPepperSquads(env,{discordApi,applicationId:APP})};
}

test('one-button squad modal uses five native controls and supports existing room sizes',async()=>{
  const f=fixture();
  const opened=await f.perform(f.make('create'));
  assert.equal(opened.r.type,9);assert.equal(opened.r.data.components.length,5);
  assert.ok(opened.r.data.components.every(c=>c.type===18&&c.component));
  assert.equal(opened.r.data.components[2].component.options.length,4);
  assert.equal(buildPepperSquadModal('customs').data.components[2].component.options.length,9);
  const panel=buildPepperSquadPanel('ranked',REFS);
  assert.match(panel.embeds[0].description,/short form/);
  assert.match(panel.embeds[0].description,new RegExp(REFS.voice_lobby));
  assert.ok(!panel.embeds[0].description.includes(REFS.voice_ranked_1));
  assert.equal(panel.components[0].components[0].label,'Create squad');
  assert.ok(!JSON.stringify(panel).includes('Copy this'));
  assert.throws(()=>buildPepperSquadModal('__proto__'),/Unknown/);
});

test('submitting a form posts a persistent card with accurate existing-party size and no pings',async()=>{
  const f=fixture(),i=f.make('form',HOST,'ranked',{slots:2,notes:'@everyone <@22222222222222222> **hello**'});
  const done=await f.perform(i);
  assert.equal(done.r.type,5);assert.equal(done.r.data.flags,64);
  assert.equal(f.state.messages.length,1);const s=f.squad(),card=f.state.messages[0];
  assert.equal(s.status,'open');assert.equal(s.open_slots,2);
  assert.equal(card.embeds[0].fields.find(x=>x.name==='Squad').value,'3/5 players');
  assert.equal(card.embeds[0].fields.find(x=>x.name==='Voice lobby').value,`<#${REFS.voice_lobby}>`);
  assert.deepEqual(f.state.alarms,[s.expires_at]);
  assert.match(card.embeds[0].description,/Already with host:\*\* 2 teammates/);
  assert.deepEqual(card.allowed_mentions,{parse:[]});
  const notes=card.embeds[0].fields.find(x=>x.name==='Host notes').value;
  assert.ok(!notes.includes('@everyone'));assert.ok(notes.includes('\\<'));
  assert.match(done.reply.content,new RegExp(s.message_id));
  assert.deepEqual(done.reply.allowed_mentions,{parse:[]});
});

test('last-spot racing joins cannot overfill; leave reopens it and only host/staff can close',async()=>{
  const f=fixture();await f.perform(f.make('form',HOST,'ranked',{slots:1}));const s=f.squad();
  const ia=f.action('join',s,A),ib=f.action('join',s,B);
  await Promise.all([f.perform(ia),f.perform(ib)]);
  assert.equal(f.roster(s.id).length,1);
  assert.match(f.state.messages[0].embeds[0].title,/Full/);
  assert.equal(f.state.messages[0].embeds[0].fields.find(x=>x.name==='Squad').value,'5/5 players');
  const joined=f.roster(s.id)[0].user_id;
  const repeat=await f.perform(f.action('join',s,joined));assert.match(repeat.reply.content,/already/);
  assert.equal(f.roster(s.id).length,1);
  const denied=await f.perform(f.action('close',s,joined));assert.match(denied.reply.content,/Only the host/);assert.equal(f.squad().status,'open');
  const ownLeave=await f.perform(f.action('leave',s,HOST));assert.match(ownLeave.reply.content,/host/);
  await f.perform(f.action('leave',s,joined));assert.equal(f.roster(s.id).length,0);assert.match(f.state.messages[0].embeds[0].title,/1 spot open/);
  const closed=await f.perform(f.action('close',s,STAFF,{permissions:'8192'}));assert.equal(f.squad().status,'closed');
  assert.match(closed.reply.content,/listing was removed/);
  assert.equal(f.state.messages.length,0);
});

test('duplicate submissions across channels reuse the owner post and reject unrelated contexts',async()=>{
  const f=fixture(),first=f.make('form'),second=f.make('form',HOST,'casual');
  await Promise.all([f.perform(first),f.perform(second)]);
  assert.equal(f.state.messages.length,1);assert.equal(f.sqlite.prepare("SELECT COUNT(*) n FROM shadow_pepper_squads WHERE status='open'").get().n,1);
  const s=f.squad();await f.perform(first);assert.equal(f.state.messages.length,1);
  const wrong=f.make('form',A);wrong.channel_id=REFS.casual;
  const rejected=await f.perform(wrong);assert.match(rejected.reply.content,/panel for this channel/);assert.equal(f.state.messages.length,1);
  const foreign=f.make('create',A);foreign.guild_id='99999999999999999';assert.equal((await f.perform(foreign)).r,null);
  const forged=f.action('join',s,A);forged.message.id='99999999999999999';
  const rejectedCard=await f.perform(forged);assert.match(rejectedCard.reply.content,/original squad/);assert.equal(f.roster(s.id).length,0);
});

test('My squad recovers accepted-but-unconfirmed posts without posting duplicates',async()=>{
  const f=fixture();f.state.failAfterPost=true;
  await f.perform(f.make('form'));
  assert.equal(f.state.messages.length,1);assert.equal(f.squad().status,'creating');assert.equal(f.squad().message_id,null);
  const recovered=await f.perform(f.make('mine'));
  assert.equal(f.state.messages.length,1);assert.equal(f.squad().status,'open');
  assert.match(recovered.reply.content,/Hosting/);assert.ok(recovered.reply.components[0].components[0].url.endsWith(f.squad().message_id));
  assert.equal(f.state.calls.filter(x=>x.method==='POST').length,1);
});

test('expired cards reject joins and release the host to create again',async()=>{
  const f=fixture();await f.perform(f.make('form'));const old=f.squad();
  f.sqlite.prepare('UPDATE shadow_pepper_squads SET expires_at=? WHERE id=?').run(Date.now()-1,old.id);
  const expired=await f.perform(f.action('join',old,A));assert.match(expired.reply.content,/closed or expired/);
  assert.equal(f.roster(old.id).length,0);assert.ok(f.state.messages[0].components[0].components.every(x=>x.disabled));
  await f.perform(f.make('form'));assert.equal(f.state.messages.length,2);
});

test('a roster mutation during an in-flight card edit is rendered after the old edit',async()=>{
  const f=fixture();await f.perform(f.make('form',HOST,'ranked',{slots:2}));const s=f.squad();
  let started,release;
  const hasStarted=new Promise(r=>{started=r;}),gate=new Promise(r=>{release=r;});
  let patches=0;
  f.state.beforePatch=async()=>{if(++patches===1){started();await gate;}};
  const first=await f.start(f.action('join',s,A));await hasStarted;
  await f.perform(f.action('join',s,B));release();await Promise.all(first.pending);
  assert.equal(f.roster(s.id).length,2);assert.equal(patches,2);
  assert.equal(f.state.messages[0].embeds[0].fields.find(x=>x.name==='Squad').value,'5/5 players');
  const latest=f.squad();assert.equal(latest.rendered_version,latest.version);assert.equal(latest.render_until,0);
});

test('scheduled maintenance disables expired cards without clicks and makes no Discord calls while clean',async()=>{
  const f=fixture();assert.equal((await f.maintain()).refreshed,0);assert.equal(f.state.calls.length,0);
  await f.perform(f.make('form'));const s=f.squad(),before=f.state.calls.length;
  assert.equal((await f.maintain()).refreshed,0);assert.equal(f.state.calls.length,before);
  f.sqlite.prepare('UPDATE shadow_pepper_squads SET expires_at=? WHERE id=?').run(Date.now()-1,s.id);
  const maintained=await f.maintain();assert.equal(maintained.expired,1);assert.equal(maintained.refreshed,1);
  assert.ok(f.state.messages[0].components[0].components.every(x=>x.disabled));
  assert.match(f.state.messages[0].embeds[0].title,/Expired/);
  const after=f.state.calls.length;await f.maintain();assert.equal(f.state.calls.length,after);
});

test('maintenance never reposts deleted cards and backs off permission errors',async()=>{
  const f=fixture();await f.perform(f.make('form'));const s=f.squad();
  f.sqlite.prepare('UPDATE shadow_pepper_squads SET version=version+1 WHERE id=?').run(s.id);f.state.messages=[];
  const gone=await f.maintain();assert.equal(gone.deleted,1);assert.equal(f.squad().status,'closed');
  assert.equal(f.state.calls.filter(x=>x.method==='POST').length,1);
  await f.perform(f.make('form'));const current=f.squad();
  f.sqlite.prepare('UPDATE shadow_pepper_squads SET version=version+1 WHERE id=?').run(current.id);f.state.patchStatus=403;
  const blocked=await f.maintain();assert.equal(blocked.errors,1);assert.ok(f.squad().render_retry_at>Date.now());
  const calls=f.state.calls.length;await f.maintain();assert.equal(f.state.calls.length,calls);
});

test('there is no next background alarm once the last listing expires',async()=>{
  const f=fixture();
  await f.perform(f.make('form'));
  const s=f.squad();
  assert.equal(await nextPepperSquadAlarm(f.env),s.expires_at);
  f.sqlite.prepare('UPDATE shadow_pepper_squads SET expires_at=? WHERE id=?').run(Date.now()-1,s.id);
  await f.maintain();
  assert.equal(f.squad().status,'expired');
  assert.equal(await nextPepperSquadAlarm(f.env),null);
  assert.equal(f.state.alarms.length,1);
});

test('an actual failed card edit arms a retry, and inaccessible old listings do not poll forever',async()=>{
  const f=fixture();await f.perform(f.make('form'));const s=f.squad();
  f.state.patchStatus=403;
  const joined=await f.perform(f.action('join',s,A));
  assert.match(joined.reply.content,/choice is saved/);
  assert.equal(f.state.alarms.length,2);
  assert.ok(f.state.alarms[1]<s.expires_at);
  await f.maintain();
  assert.ok(f.squad().render_retry_at>Date.now());
  assert.equal(await nextPepperSquadAlarm(f.env),f.squad().render_retry_at);
  f.sqlite.prepare("UPDATE shadow_pepper_squads SET status='expired',expires_at=?,render_retry_at=0 WHERE id=?").run(Date.now()-16*60*1000,s.id);
  const calls=f.state.calls.length;
  await f.maintain();
  assert.equal(f.state.calls.length,calls);
  assert.equal(await nextPepperSquadAlarm(f.env),null);
});

test('only the retained finder accepts forms after retired channels are removed',async()=>{
  const f=fixture();
  f.sqlite.prepare("DELETE FROM shadow_pepper_refs WHERE key IN ('casual','customs','voice_ranked_1','voice_ranked_2','voice_casual','voice_customs')").run();
  const retired=await f.perform(f.make('form',HOST,'casual'));
  assert.match(retired.reply.content,/Use the squad controls/);
  assert.equal(f.state.messages.length,0);
  const ranked=await f.perform(f.make('form'));
  assert.match(ranked.reply.content,/Your squad is ready/);
  assert.equal(f.state.messages.length,1);
});

test('closing deletes only the host listing, permits a new listing and tolerates a lost deletion receipt',async()=>{
 const f=fixture();await f.perform(f.make('form'));const first=f.squad();
 await f.perform(f.make('form',A));const other=f.squad();
 f.state.messages=f.state.messages.filter(m=>m.id!==first.message_id); // moderator already deleted it
 const result=await f.perform(f.action('close',first,HOST));
 assert.match(result.reply.content,/listing was removed/);
 assert.deepEqual(f.state.messages.map(m=>m.id),[other.message_id]);
 const closed=f.sqlite.prepare('SELECT * FROM shadow_pepper_squads WHERE id=?').get(first.id);
 assert.equal(closed.status,'closed');assert.equal(closed.rendered_version,closed.version);
 await f.perform(f.make('form',HOST));assert.equal(f.state.messages.length,2);
});

test('a failed close deletion is retried, without reopening the squad',async()=>{
 const f=fixture();await f.perform(f.make('form'));const s=f.squad();
 f.state.deleteStatus=403;
 const closed=await f.perform(f.action('close',s,HOST));
 assert.match(closed.reply.content,/removal will retry/);assert.equal(f.squad().status,'closed');
 assert.equal(f.state.messages.length,1);assert.ok(f.state.alarms.length>=2);
 const join=await f.perform(f.action('join',s,A));assert.match(join.reply.content,/closed or expired/);assert.equal(f.roster(s.id).length,0);
 f.state.deleteStatus=0;
 await f.maintain();assert.equal(f.state.messages.length,0);assert.equal(f.squad().rendered_version,f.squad().version);
 assert.equal(await nextPepperSquadAlarm(f.env),null);
});

test('closing while a join is rendering still removes the listing after the render lease releases',async()=>{
 const f=fixture();await f.perform(f.make('form'));const s=f.squad();
 let release,started;const gate=new Promise(r=>{release=r;}),begun=new Promise(r=>{started=r;});
 f.state.beforePatch=async()=>{started();await gate;};
 const join=await f.start(f.action('join',s,A));await begun;
 const closed=await f.perform(f.action('close',s,HOST));assert.match(closed.reply.content,/removal will retry/);
 release();await Promise.all(join.pending);
 assert.equal(f.squad().status,'closed');assert.equal(f.state.messages.length,0);
 assert.equal(f.squad().version,f.squad().rendered_version);
});
