import assert from 'node:assert/strict';
import {test} from 'node:test';
import {DatabaseSync} from 'node:sqlite';
import {buildPepperRolePanel,buildPepperRoleHub,buildPepperRankPanel,handlePepperRoleInteraction,ensurePepperRoleTables} from '../src/shadow-pepper-roles.mjs';

const G='1481877784413606041',APP='1563150574805983252',USER='11111111111111111',CHANNEL='1584840544696139796';
const BOT_ROLE='99999999999999999',PC='66666666666666666',XBOX='77777777777777777',UNRELATED='88888888888888888';
const COPPER='1487787000336744488',GOLD='1487791617959006381',CHAMPION='1487796142296269050';
const config=()=>({channel_id:CHANNEL,groups:{platform:{label:'Platform',mode:'multi',roles:{pc:PC,xbox:XBOX},labels:{pc:'PC',xbox:'Xbox'}},rank:{label:'Siege rank',mode:'single',roles:{copper_v:COPPER,gold_ii:GOLD,champion:CHAMPION},labels:{copper_v:'Copper V',gold_ii:'Gold II',champion:'Champion'},tiers:{copper:{label:'Copper',values:['copper_v']},gold:{label:'Gold',values:['gold_ii']},champion:{label:'Champion',values:['champion']}}}}});

function database() {
  const raw=new DatabaseSync(':memory:');
  raw.exec('CREATE TABLE shadow_pepper_config(id INTEGER PRIMARY KEY,role_config TEXT)');
  const prepare=sql=>{
    let params=[];
    const statement={bind(...args){params=args;return statement;},async run(){const result=raw.prepare(sql).run(...params);return {meta:{changes:Number(result.changes)}};},async first(){return raw.prepare(sql).get(...params)||null;},async all(){return {results:raw.prepare(sql).all(...params)}}};
    return statement;
  };
  return {raw,prepare};
}

async function fixture() {
  const DB=database(),env={DB};
  await DB.prepare('INSERT INTO shadow_pepper_config VALUES(1,?)').bind(JSON.stringify(config())).run();
  const state={held:[XBOX,UNRELATED],calls:[],answers:[],roles:[{id:G,permissions:'0',position:0},{id:BOT_ROLE,permissions:'8',position:100,managed:true},...[[PC,'PC',5],[XBOX,'Xbox',6],[COPPER,'Copper V',55],[GOLD,'Gold II',37],[CHAMPION,'Champion',20]].map(([id,name,position])=>({id,name,position,managed:false,permissions:'0'}))],botRoles:[BOT_ROLE]};
  const discordApi=async(env,path,method='GET',body)=>{
    state.calls.push({path,method,body});
    if(path===`/guilds/${G}/roles`)return {status:200,data:state.roles};
    if(path===`/guilds/${G}/members/${APP}`)return {status:200,data:{user:{id:APP},roles:state.botRoles}};
    if(path===`/guilds/${G}/members/${USER}`)return {status:200,data:{user:{id:USER},roles:[...state.held]}};
    if(path.startsWith(`/guilds/${G}/members/${USER}/roles/`)){
      const id=path.split('/').at(-1);
      if(method==='PUT')state.held=[...new Set([...state.held,id])];
      else if(method==='DELETE')state.held=state.held.filter(x=>x!==id);
      else throw Error('Unexpected role method');
      return {status:204,data:null};
    }
    if(path.startsWith(`/webhooks/${APP}/`)&&method==='PATCH'){state.answers.push(body);return {status:200,data:{id:'mock'}};}
    throw Error('Unexpected route '+path);
  };
  const interaction=(custom,values)=>({guild_id:G,channel_id:CHANNEL,type:3,member:{user:{id:USER}},token:'test-interaction',data:{custom_id:custom,...(values===undefined?{}:{values})}});
  const invoke=async(custom,values,override={})=>{
    const waits=[];
    const result=await handlePepperRoleInteraction({...interaction(custom,values),...override},env,{waitUntil:p=>waits.push(p)},{discordApi,applicationId:APP});
    if(result)assert.equal((await result.json()).type,5);
    await Promise.all(waits);
    return state.answers.at(-1);
  };
  return {DB,env,state,discordApi,interaction,invoke};
}

test('public role hubs are compact; 36 rank choices fit in a tier picker',()=>{
  const cfg=config();
  const panel=buildPepperRolePanel('platform',cfg.groups.platform);
  assert.equal(panel.components[0].components[0].custom_id,'pepper:role:open:platform');
  assert.deepEqual(panel.allowed_mentions,{parse:[]});
  const hub=buildPepperRoleHub(cfg,['platform','rank']);
  assert.equal(hub.components[0].components.length,2);
  const rank={mode:'single',label:'Siege rank',roles:{},labels:{},tiers:{}};
  for(const tier of ['copper','bronze','silver','gold','platinum','emerald','diamond']){
    const values=[];
    for(let n=5;n>0;n--){const key=tier+'_'+n;rank.roles[key]=String(80000000000000000n+BigInt(Object.keys(rank.roles).length));rank.labels[key]=tier+' '+n;values.push(key);}
    rank.tiers[tier]={label:tier,values};
  }
  rank.roles.champion='80000000000000099';rank.tiers.champion={label:'Champion',values:['champion']};
  const ranks=buildPepperRankPanel('rank',rank);
  assert.equal(Object.keys(rank.roles).length,36);
  assert.equal(ranks.components[0].components[0].options.length,8);
  assert.equal(ranks.components[1].components[0].custom_id,'pepper:role:clear:rank');
});

test('opening a category shows current choices and does not mutate roles',async()=>{
  const f=await fixture();
  const answer=await f.invoke('pepper:role:open:platform');
  assert.match(answer.content,/Current: Xbox/);
  assert.deepEqual(answer.components[0].components[0].options.map(x=>[x.value,x.default]),[['pc',false],['xbox',true]]);
  assert.equal(f.state.calls.filter(x=>x.method==='PUT'||x.method==='DELETE').length,0);
});

test('multi-select replacement and legacy selectors preserve unrelated roles',async()=>{
  const f=await fixture();
  const answer=await f.invoke('pepper:roles:platform',['pc']);
  assert.match(answer.content,/Platform.*saved.*PC/);
  assert.deepEqual(new Set(f.state.held),new Set([PC,UNRELATED]));
  const mutations=f.state.calls.filter(x=>x.method==='PUT'||x.method==='DELETE');
  assert.equal(mutations.length,2);
  assert.ok(mutations.every(x=>x.path.includes('/members/'+USER+'/roles/')));
  await f.invoke('pepper:role:clear:platform');
  assert.deepEqual(f.state.held,[UNRELATED]);
});

test('rank tier selection opens a private division picker; new tier replaces all old ranks',async()=>{
  const f=await fixture();f.state.held=[COPPER,CHAMPION,UNRELATED];
  const choice=await f.invoke('pepper:role:tier:rank',['gold']);
  assert.equal(choice.components[0].components[0].custom_id,'pepper:role:choose:rank:gold');
  assert.deepEqual(choice.components[0].components[0].options.map(x=>x.value),['gold_ii']);
  await f.invoke('pepper:role:choose:rank:gold',['gold_ii']);
  assert.deepEqual(new Set(f.state.held),new Set([GOLD,UNRELATED]));
  const mutations=f.state.calls.filter(x=>x.method==='PUT'||x.method==='DELETE');
  assert.deepEqual(mutations.map(x=>[x.method,x.path.split('/').at(-1)]),[['DELETE',COPPER],['DELETE',CHAMPION],['PUT',GOLD]]);
  await f.invoke('pepper:role:clear:rank');
  assert.deepEqual(f.state.held,[UNRELATED]);
});

test('multiple historic ranks do not create invalid single-select defaults',async()=>{
  const f=await fixture();f.state.held=[COPPER,GOLD,CHAMPION];
  const answer=await f.invoke('pepper:role:open:rank');
  assert.equal(answer.components[0].components[0].options.filter(x=>x.default).length,1);
});

test('spoofed rank divisions, choices, duplicates and foreign channels cannot change roles',async()=>{
  const f=await fixture();
  const attempts=[['pepper:role:choose:rank:gold',['copper_v']],['pepper:roles:platform',['administrator']],['pepper:roles:platform',['pc','pc']],['pepper:role:choose:rank',['gold_ii']],['pepper:role:choose:rank:gold',['gold_ii','champion']],['pepper:role:clear:rank:gold',[]],['pepper:role:tier:rank',['staff']],['pepper:roles:does_not_exist',[]]];
  for(const [custom,values]of attempts)await f.invoke(custom,values);
  await f.invoke('pepper:roles:platform',['pc'],{channel_id:'22222222222222222'});
  assert.equal(f.state.calls.filter(x=>x.method==='PUT'||x.method==='DELETE').length,0);
  assert.deepEqual(f.state.held,[XBOX,UNRELATED]);
  assert.ok(f.state.answers.every(x=>x.content&&x.allowed_mentions.parse.length===0));
});

test('roles that become privileged or managed and insufficient bot hierarchy are rejected',async()=>{
  for(const mutate of [f=>{f.state.roles.find(x=>x.id===PC).permissions='8';},f=>{f.state.roles.find(x=>x.id===PC).managed=true;},f=>{f.state.roles.find(x=>x.id===BOT_ROLE).position=5;},f=>{f.state.roles.find(x=>x.id===BOT_ROLE).permissions='0';}]){
    const f=await fixture();mutate(f);
    const answer=await f.invoke('pepper:roles:platform',['pc']);
    assert.equal(f.state.calls.filter(x=>x.method==='PUT'||x.method==='DELETE').length,0);
    assert.match(answer.content,/staff|Staff|Manage Roles/);
  }
});

test('overlapping groups fail closed instead of removing another category’s role',async()=>{
  const f=await fixture(),cfg=config();cfg.groups.other={mode:'multi',roles:{same:XBOX}};
  await f.DB.prepare('UPDATE shadow_pepper_config SET role_config=? WHERE id=1').bind(JSON.stringify(cfg)).run();
  const answer=await f.invoke('pepper:roles:platform',['pc']);
  assert.match(answer.content,/overlap/);
  assert.equal(f.state.calls.filter(x=>x.method==='PUT'||x.method==='DELETE').length,0);
});

test('simultaneous rank changes cannot grant two ranks',async()=>{
  const f=await fixture();f.state.held=[COPPER,UNRELATED];
  const answers=await Promise.all([f.invoke('pepper:role:choose:rank:gold',['gold_ii']),f.invoke('pepper:role:choose:rank:champion',['champion'])]);
  assert.equal(f.state.held.filter(id=>[COPPER,GOLD,CHAMPION].includes(id)).length,1);
  assert.ok(f.state.answers.some(x=>/still updating/.test(x.content)));
  assert.equal((await f.DB.prepare('SELECT count(*) AS n FROM shadow_pepper_role_locks').first()).n,0);
});

test('unrelated guilds and unrelated components are not handled',async()=>{
  const f=await fixture();
  for(const changes of [{guild_id:'22222222222222222'},{data:{custom_id:'pepper:stats:setup'}},{type:5}]){
    const tasks=[];
    const response=await handlePepperRoleInteraction({...f.interaction('pepper:role:open:platform'),...changes},f.env,{waitUntil:p=>tasks.push(p)},{discordApi:f.discordApi,applicationId:APP});
    assert.equal(response,null);assert.equal(tasks.length,0);
  }
});

test('an active selection lease blocks a stale retry and an expired lease recovers',async()=>{
  const f=await fixture();await ensurePepperRoleTables(f.env);
  await f.DB.prepare('INSERT INTO shadow_pepper_role_locks VALUES(?,?,?,?)').bind(USER,'platform','previous',Date.now()+60000).run();
  let answer=await f.invoke('pepper:roles:platform',['pc']);
  assert.match(answer.content,/still updating/);
  assert.deepEqual(f.state.held,[XBOX,UNRELATED]);
  await f.DB.prepare('UPDATE shadow_pepper_role_locks SET lease_until=0').run();
  answer=await f.invoke('pepper:roles:platform',['pc']);
  assert.match(answer.content,/saved/);
  assert.deepEqual(new Set(f.state.held),new Set([PC,UNRELATED]));
});

const OLD_PC='1488138665124433920',OLD_CONSOLE='1488138620291383356',PLAYSTATION='1584840265850425416';
async function aliasFixture(){
  const f=await fixture(),cfg=config();
  cfg.groups.platform.roles.playstation=PLAYSTATION;
  cfg.groups.platform.labels.playstation='PlayStation';
  cfg.groups.platform.aliases={pc:[OLD_PC],playstation:[OLD_CONSOLE],xbox:[OLD_CONSOLE]};
  cfg.groups.platform.alias_labels={[OLD_CONSOLE]:'Console — choose PlayStation or Xbox below'};
  f.state.roles.push(...[[OLD_PC,'PC'],[OLD_CONSOLE,'Console'],[PLAYSTATION,'R6 • PlayStation']].map(([id,name])=>({id,name,position:10,managed:false,permissions:'0'})));
  await f.DB.prepare('UPDATE shadow_pepper_config SET role_config=? WHERE id=1').bind(JSON.stringify(cfg)).run();
  return {...f,cfg};
}

test('original PC infers its one platform; shared Console displays an honest undecided label',async()=>{
  const f=await aliasFixture();f.state.held=[OLD_PC,UNRELATED];
  let answer=await f.invoke('pepper:role:open:platform');
  assert.match(answer.content,/Current: PC/);
  assert.deepEqual(answer.components[0].components[0].options.filter(x=>x.default).map(x=>x.value),['pc']);
  f.state.held=[OLD_CONSOLE,UNRELATED];
  answer=await f.invoke('pepper:role:open:platform');
  assert.match(answer.content,/Console — choose PlayStation or Xbox below/);
  assert.equal(answer.components[0].components[0].options.filter(x=>x.default).length,0);
  assert.equal(f.state.calls.filter(x=>x.method==='PUT'||x.method==='DELETE').length,0);
});

test('switching console platforms retains the shared alias; clear removes all platform aliases',async()=>{
  const f=await aliasFixture();f.state.held=[OLD_PC,UNRELATED];
  await f.invoke('pepper:role:choose:platform',['playstation']);
  assert.deepEqual(new Set(f.state.held),new Set([PLAYSTATION,OLD_CONSOLE,UNRELATED]));
  const start=f.state.calls.length;
  await f.invoke('pepper:role:choose:platform',['xbox']);
  assert.deepEqual(new Set(f.state.held),new Set([XBOX,OLD_CONSOLE,UNRELATED]));
  assert.equal(f.state.calls.slice(start).filter(x=>(x.method==='PUT'||x.method==='DELETE')&&x.path.endsWith('/'+OLD_CONSOLE)).length,0);
  const answer=await f.invoke('pepper:role:open:platform');
  assert.deepEqual(answer.components[0].components[0].options.filter(x=>x.default).map(x=>x.value),['xbox']);
  assert.doesNotMatch(answer.content,/choose PlayStation or Xbox/);
  await f.invoke('pepper:role:clear:platform');
  assert.deepEqual(f.state.held,[UNRELATED]);
});

test('privileged, unmanageable and cross-category aliases cannot change any role',async()=>{
  for(const scenario of ['privileged','hierarchy','alias-primary-overlap','alias-alias-overlap']){
    const f=await aliasFixture();
    if(scenario==='privileged')f.state.roles.find(r=>r.id===OLD_CONSOLE).permissions='8';
    if(scenario==='hierarchy')f.state.roles.find(r=>r.id===OLD_CONSOLE).position=100;
    if(scenario==='alias-primary-overlap')f.cfg.groups.legacy={mode:'multi',roles:{console:OLD_CONSOLE}};
    if(scenario==='alias-alias-overlap')f.cfg.groups.legacy={mode:'multi',roles:{extra:'99988877766655544'},aliases:{extra:[OLD_CONSOLE]}};
    await f.DB.prepare('UPDATE shadow_pepper_config SET role_config=? WHERE id=1').bind(JSON.stringify(f.cfg)).run();
    const answer=await f.invoke('pepper:role:choose:platform',['playstation']);
    assert.match(answer.content,/staff|Staff|overlap/);
    assert.equal(f.state.calls.filter(x=>x.method==='PUT'||x.method==='DELETE').length,0);
  }
});
