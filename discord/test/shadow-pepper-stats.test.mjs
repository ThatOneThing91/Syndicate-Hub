import assert from 'node:assert/strict';
import {test} from 'node:test';
import {DatabaseSync} from 'node:sqlite';
import {buildPepperStatsPanel,ensurePepperStatsTables,handlePepperStatsInteraction,PEPPER_STATS_CHANNEL_ID} from '../src/shadow-pepper-stats.mjs';

const GUILD='1481877784413606041',APP='1563150574805983252',USER='600000000000000002',OTHER='600000000000000003';
function fixture() {
  const sql=new DatabaseSync(':memory:');
  const prepare=(query,args=[])=>({
    bind(...values){return prepare(query,values);},
    async run(){return {meta:{changes:sql.prepare(query).run(...args).changes}};},
    async first(){return sql.prepare(query).get(...args)||null;}
  });
  const calls=[],pending=[];
  return {sql,calls,env:{DB:{prepare}},ctx:{waitUntil(p){pending.push(p);}},services:{applicationId:APP,async discordApi(env,path,method,body){calls.push({path,method,body});return {status:200,data:{}};}},
    async settle(){for (let j=0;j<pending.length;j++) await pending[j];pending.length=0;}};
}
const click=(action,overrides={})=>({type:3,guild_id:GUILD,channel_id:PEPPER_STATS_CHANNEL_ID,token:'test-token',member:{user:{id:USER}},data:{component_type:2,custom_id:'pepper:stats:'+action},...overrides});
const submission=(platform='xbl',playerName='Fake War Story',overrides={})=>click('unused',{
  type:5,data:{custom_id:'pepper:stats:save:'+USER,components:[
    {type:18,component:{type:3,custom_id:'platform',values:[platform]}},
    {type:18,component:{type:4,custom_id:'player_name',value:playerName}}
  ]},...overrides
});
const invoke=async(f,i)=>{const r=await handlePepperStatsInteraction(i,f.env,f.ctx,f.services);return r?await r.json():null;};
const latest=f=>f.calls.at(-1)?.body;

test('public panel opens an owner-bound native platform/name form without database or API work',async()=>{
  const f=fixture(),panel=buildPepperStatsPanel();
  assert.deepEqual(panel.allowed_mentions,{parse:[]});
  assert.deepEqual(panel.components[0].components.map(c=>c.custom_id),['pepper:stats:setup','pepper:stats:profile','pepper:stats:help']);
  const modal=await invoke(f,click('setup'));
  assert.equal(modal.type,9);assert.equal(modal.data.custom_id,'pepper:stats:save:'+USER);
  assert.equal(modal.data.components.length,2);
  assert.deepEqual(modal.data.components[0].component.options.map(c=>c.value),['ubi','psn','xbl']);
  assert.equal(modal.data.components[1].component.max_length,64);
  assert.equal(f.calls.length,0);
  assert.equal(f.sql.prepare("SELECT name FROM sqlite_master WHERE name='shadow_pepper_stats_profiles'").get(),undefined);
  f.sql.close();
});

test('profile is persisted, recalled without retyping, safely linked, and prefilled for editing',async()=>{
  const f=fixture();
  const saved=await invoke(f,submission());
  assert.deepEqual(saved,{type:5,data:{flags:64}});await f.settle();
  assert.equal(f.sql.prepare('SELECT player_name FROM shadow_pepper_stats_profiles WHERE user_id=?').get(USER).player_name,'Fake War Story');
  assert.equal(latest(f).components[0].components[0].url,'https://r6.tracker.network/r6siege/profile/xbl/Fake%20War%20Story');
  assert.match(latest(f).embeds[0].description,/does not link or verify/);
  assert.deepEqual(latest(f).allowed_mentions,{parse:[]});
  await invoke(f,click('profile'));await f.settle();
  assert.equal(latest(f).embeds[0].title,'Your R6 profile');
  const modal=await invoke(f,click('edit:'+USER,{message:{author:{id:APP},...latest(f)}}));
  assert.equal(modal.type,9);assert.equal(modal.data.components[1].component.value,'Fake War Story');
  assert.equal(modal.data.components[0].component.options.find(x=>x.value==='xbl').default,true);
  assert.ok(f.calls.every(c=>c.method==='PATCH'&&c.path===`/webhooks/${APP}/test-token/messages/@original`));
  f.sql.close();
});

test('updating and removing one member profile preserves other members and guilds',async()=>{
  const f=fixture();await ensurePepperStatsTables(f.env);
  f.sql.prepare('INSERT INTO shadow_pepper_stats_profiles VALUES(?,?,?,?,?)').run(GUILD,OTHER,'ubi','Other.Player','old');
  f.sql.prepare('INSERT INTO shadow_pepper_stats_profiles VALUES(?,?,?,?,?)').run('700000000000000001',USER,'psn','Elsewhere','old');
  await invoke(f,submission('ubi','Case.Sensitive'));await f.settle();
  await invoke(f,submission('psn','Changed_Name'));await f.settle();
  assert.equal(f.sql.prepare('SELECT COUNT(*) AS n FROM shadow_pepper_stats_profiles WHERE guild_id=? AND user_id=?').get(GUILD,USER).n,1);
  assert.equal(f.sql.prepare('SELECT player_name FROM shadow_pepper_stats_profiles WHERE guild_id=? AND user_id=?').get(GUILD,USER).player_name,'Changed_Name');
  const confirm=await invoke(f,click('remove:'+USER));assert.equal(confirm.type,4);
  assert.equal(confirm.data.components[0].components[0].custom_id,'pepper:stats:remove-confirm:'+USER);
  await invoke(f,click('remove-confirm:'+USER));await f.settle();
  assert.equal(f.sql.prepare('SELECT * FROM shadow_pepper_stats_profiles WHERE guild_id=? AND user_id=?').get(GUILD,USER),undefined);
  assert.equal(f.sql.prepare('SELECT COUNT(*) AS n FROM shadow_pepper_stats_profiles').get().n,2);
  await invoke(f,click('profile'));await f.settle();assert.match(latest(f).content,/haven’t saved/);
  f.sql.close();
});

test('rejects cross-user controls, cross-channel requests, spoofed authors and malformed profile submissions',async()=>{
  const f=fixture();
  const attempts=[
    click('remove-confirm:'+OTHER),click('edit:'+OTHER),
    click('setup',{channel_id:'700000000000000001'}),
    click('setup',{message:{author:{id:OTHER}}}),
    click('setup',{member:{user:{id:'bad-id'}}}),
    submission('admin','Player'),submission('ubi','@everyone'),submission('ubi','https://evil.example/Player'),
    submission('xbl','Name\nOther'),submission('ubi','a'.repeat(65)),submission('ubi',''),
    submission('ubi','Valid',{member:{user:{id:OTHER}}}),
    submission('ubi','Valid',{data:{custom_id:'pepper:stats:save:'+USER,components:[
      {type:18,component:{type:3,custom_id:'platform',values:['ubi','xbl']}},
      {type:18,component:{type:4,custom_id:'player_name',value:'Valid'}}
    ]}}),
    submission('ubi','Valid',{data:{custom_id:'pepper:stats:save:'+USER,components:[
      {type:18,component:{type:3,custom_id:'platform',values:['ubi']}},
      {type:18,component:{type:3,custom_id:'platform',values:['xbl']}}
    ]}})
  ];
  for (const attempt of attempts) {const r=await invoke(f,attempt);assert.equal(r.type,4);assert.equal(r.data.flags,64);}
  await f.settle();assert.equal(f.calls.length,0);
  assert.equal(f.sql.prepare("SELECT name FROM sqlite_master WHERE name='shadow_pepper_stats_profiles'").get(),undefined);
  assert.equal(await invoke(f,click('profile',{guild_id:'700000000000000001'})),null);
  assert.equal(await invoke(f,click('other',{data:{component_type:2,custom_id:'pepper:roles:platform'}})),null);
  f.sql.close();
});

test('private help is usable immediately and database failures produce a safe deferred error',async()=>{
  const f=fixture();
  const help=await invoke(f,click('help'));assert.equal(help.type,4);assert.equal(help.data.flags,64);
  assert.match(help.data.embeds[0].description,/Stat Tracker/);assert.match(help.data.embeds[0].description,/\/r6/);
  f.env.DB.prepare=()=>{throw Error('private-database-secret');};
  const r=await invoke(f,click('profile'));assert.equal(r.type,5);await f.settle();
  assert.match(latest(f).content,/could not be updated or loaded/);
  assert.ok(!JSON.stringify(latest(f)).includes('private-database-secret'));
  assert.deepEqual(latest(f).allowed_mentions,{parse:[]});
  f.sql.close();
});
