import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {PEPPER_GUILD_ID as G,ensurePepperTables,resolvePepperRefs,validatePepperRequest,executePepperJob,makePepperApi,runShadowPepper,handleShadowPepperInteraction} from './src/shadow-pepper.mjs';

const BOT_ROLE='99999999999999999';
const APP='1563150574805983252', MEMBER='11111111111111111', FOREIGN='22222222222222222';
function database() {
  const db=new DatabaseSync(':memory:');
  const prepare=sql=>{
    let params=[];
    const s={bind(...args){params=args;return s;},async run(){const r=db.prepare(sql).run(...params);return {meta:{changes:Number(r.changes)}};},async first(){return db.prepare(sql).get(...params)||null;},async all(){return {results:db.prepare(sql).all(...params)};}};
    return s;
  };
  return {prepare,async batch(xs){const results=[];for(const x of xs)results.push(await x.run());return results;}};
}
function fake() {
  let next=80000000000000000n;
  const state={channels:[],roles:[{id:BOT_ROLE,name:'Bot',permissions:'8',position:100,managed:true}],messages:[],calls:[],memberRoles:[],pins:[]};
  const api=async(env,path,method='GET',body)=>{
    state.calls.push({path,method,body});
    const p=path.split('?')[0];let data;
    if(p===`/guilds/${G}`&&method==='GET') data={id:G,name:'Shadow Peppers'};
    else if(p===`/guilds/${G}/channels`&&method==='GET')data=state.channels;
    else if(p===`/guilds/${G}/roles`&&method==='GET')data=state.roles;
    else if(p===`/guilds/${G}/members/${APP}`)data={user:{id:APP},roles:[BOT_ROLE]};
    else if(p===`/guilds/${G}/members/${MEMBER}`&&method==='GET')data={user:{id:MEMBER},roles:state.memberRoles};
    else if(p.startsWith(`/guilds/${G}/members/${MEMBER}/roles/`)) {
      const id=p.split('/').at(-1);
      if(method==='PUT')state.memberRoles.push(id);
      else if(method==='DELETE')state.memberRoles=state.memberRoles.filter(x=>x!==id);
      else throw Error('Unexpected member role method');
      return {status:204,data:null};
    }else if(p===`/guilds/${G}/channels`&&method==='POST') {
      data={id:String(++next),guild_id:G,...body};state.channels.push(data);
    }else if(p===`/guilds/${G}/roles`&&method==='POST'){
      data={id:String(++next),managed:false,permissions:'0',...body};state.roles.push(data);
    }else if(p===`/channels/${FOREIGN}`&&method==='GET')data={id:FOREIGN,guild_id:'33333333333333333'};
    else if(/^\/channels\/\d+$/.test(p)) {
      data=state.channels.find(x=>x.id===p.split('/')[2]);
      if(method==='PATCH')Object.assign(data,body);
    }else if(/^\/channels\/\d+\/messages$/.test(p)) {
      const channel_id=p.split('/')[2];
      if(method==='GET')data=state.messages.filter(x=>x.channel_id===channel_id);
      else if(method==='POST') {data={id:String(++next),channel_id,author:{id:APP},...body};state.messages.push(data);}
    }else if(/^\/channels\/\d+\/messages\/\d+$/.test(p)) {
      data=state.messages.find(x=>x.id===p.split('/').at(-1));
      if(method==='PATCH')Object.assign(data,body);
    }else if(/^\/channels\/\d+\/pins\/\d+$/.test(p)&&method==='PUT') {
      state.pins.push(p.split('/').at(-1));return {status:204,data:null};
    }else if(p.startsWith(`/webhooks/${APP}/`))data={ok:true};
    else throw Error('Unimplemented fake route: '+method+' '+path);
    return data===undefined?{status:404,data:{message:'missing'}}:{status:200,data};
  };
  return {state,api};
}
const env={DB:database(),DISCORD_BOT_TOKEN:'test-only'};
const f=fake();
assert.equal(resolvePepperRefs('/channels/$ref:one/messages/$ref:two',{one:MEMBER,two:FOREIGN}),`/channels/${MEMBER}/messages/${FOREIGN}`);
assert.throws(()=>resolvePepperRefs('$ref:missing',{}),/Unresolved/);
assert.throws(()=>validatePepperRequest('DELETE',`/channels/${MEMBER}`),/Unsupported/);
assert.throws(()=>validatePepperRequest('POST',`/guilds/${FOREIGN}/channels`),/Out-of-scope/);
assert.throws(()=>validatePepperRequest('PATCH',`/channels/${MEMBER}/../${FOREIGN}`),/Invalid/);
assert.equal(validatePepperRequest('GET',`/guilds/${G}/integrations`),null);
assert.throws(()=>validatePepperRequest('POST',`/guilds/${G}/integrations`),/Out-of-scope/);
assert.throws(()=>validatePepperRequest('PATCH',`/guilds/${G}/integrations`),/Out-of-scope/);
assert.throws(()=>validatePepperRequest('GET',`/guilds/${FOREIGN}/integrations`),/Out-of-scope/);

const first=await runShadowPepper(env,{discordApi:f.api,applicationId:APP});
assert.equal(first.guild_name,'Shadow Peppers');
assert.equal(f.state.calls.length,4);
assert.equal((await env.DB.prepare('SELECT enabled,inventory_requested FROM shadow_pepper_config').first()).enabled,0);
assert.ok(await env.DB.prepare("SELECT data FROM shadow_pepper_inventory WHERE name='original'").first());
await runShadowPepper(env,{discordApi:f.api,applicationId:APP});
assert.equal(f.state.calls.length,4,'Disabled next tick must make no Discord calls');

const jobs=[
 {method:'POST',path:`/guilds/${G}/channels`,body:{name:'SIEGE HQ',type:4},ref:'hq'},
 {method:'POST',path:`/guilds/${G}/channels`,body:{name:'r6-stats',type:0,parent_id:'$ref:hq'},ref:'stats'},
 {method:'POST',path:'/channels/$ref:stats/messages',body:{embeds:[{title:'Stats',description:'Use /r6.'}]},ref:'stats_guide'},
 {method:'PUT',path:'/channels/$ref:stats/pins/$ref:stats_guide'}
];
for(let n=0;n<jobs.length;n++)await env.DB.prepare('INSERT INTO shadow_pepper_jobs(id,spec) VALUES(?,?)').bind(n+1,JSON.stringify(jobs[n])).run();
await env.DB.prepare('UPDATE shadow_pepper_config SET enabled=1').run();
const done=await runShadowPepper(env,{discordApi:f.api,applicationId:APP});
assert.equal(done.completed,4);
assert.equal(f.state.channels.length,2);
assert.equal(f.state.messages.length,1);
assert.equal(f.state.pins.length,1);
assert.ok(f.state.messages[0].embeds[0].footer.text.includes('stats_guide'));
assert.deepEqual(f.state.messages[0].allowed_mentions,{parse:[]});

// Simulate a crash after Discord creation: erase refs, retry the same specifications.
await env.DB.prepare('DELETE FROM shadow_pepper_refs').run();
await env.DB.prepare("UPDATE shadow_pepper_jobs SET status='pending'").run();
await runShadowPepper(env,{discordApi:f.api,applicationId:APP});
assert.equal(f.state.channels.length,2,'Retry must adopt channel by name/type/parent');
assert.equal(f.state.messages.length,1,'Retry must adopt message marker');
assert.equal((await env.DB.prepare("SELECT COUNT(*) AS n FROM shadow_pepper_jobs WHERE status='done'").first()).n,4);

const before=f.state.calls.length;
await assert.rejects(executePepperJob(env,makePepperApi(env,f.api),{method:'PATCH',path:`/channels/${FOREIGN}`,body:{name:'wrong'}},APP),/another guild/);
assert.equal(f.state.calls.slice(before).filter(x=>x.method!=='GET').length,0);

// Do not edit somebody else's existing post even inside the correct guild.
const channel=f.state.channels.find(c=>c.type===0);
f.state.messages.push({id:'55555555555555555',channel_id:channel.id,author:{id:MEMBER},embeds:[]});
await assert.rejects(executePepperJob(env,makePepperApi(env,f.api),{method:'PATCH',path:`/channels/${channel.id}/messages/55555555555555555`,body:{content:'no'}},APP),/another author/);

// Self-service replaces only the selected group; unrelated member roles survive.
const pc='66666666666666666',xbox='77777777777777777',unrelated='88888888888888888';
f.state.roles.push({id:pc,name:'PC',permissions:'0',position:1,managed:false},{id:xbox,name:'Xbox',permissions:'0',position:2,managed:false});
f.state.memberRoles=[xbox,unrelated];
await env.DB.prepare('UPDATE shadow_pepper_config SET role_config=?').bind(JSON.stringify({channel_id:channel.id,groups:{platform:{mode:'multi',roles:{pc,xbox}}}})).run();
const tasks=[];
const interaction={guild_id:G,type:3,channel_id:channel.id,member:{user:{id:MEMBER}},data:{custom_id:'pepper:roles:platform',values:['pc']},token:'test-interaction'};
const response=await handleShadowPepperInteraction(interaction,env,{waitUntil:p=>tasks.push(p)},{discordApi:f.api,applicationId:APP});
assert.equal((await response.json()).type,5);
await Promise.all(tasks);
assert.deepEqual(new Set(f.state.memberRoles),new Set([pc,unrelated]));
const priorMutations=f.state.calls.filter(x=>/\/members\/.+\/roles\//.test(x.path)).length;
f.state.roles.find(r=>r.id===pc).permissions='8';
const more=[];
await handleShadowPepperInteraction(interaction,env,{waitUntil:p=>more.push(p)},{discordApi:f.api,applicationId:APP});
await Promise.all(more);
assert.equal(f.state.calls.filter(x=>/\/members\/.+\/roles\//.test(x.path)).length,priorMutations,'A role gaining privileges must block self-service');
console.log('PASS: initial read-only inventory, disabled idle, ordered references, crash adoption, guild scope, message ownership, self-role scope and privilege guard');
