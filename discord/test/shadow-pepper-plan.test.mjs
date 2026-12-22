import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {makePlan,clearlyPublic,readonlyOriginal} from '../tools/plan-shadow-pepper.mjs';
import {PEPPER_GUILD_ID as G,resolvePepperRefs,validatePepperRequest} from '../src/shadow-pepper.mjs';
const copy=JSON.parse(fs.readFileSync(new URL('../shadow-pepper-panels.json',import.meta.url),'utf8'));
const VIEW=1024n,SEND=2048n,HISTORY=65536n;
const id=n=>String(1500000000000000000n+BigInt(n));
const pub=(n,name,type=0,parent=null)=>({id:id(n),guild_id:G,name,type,parent_id:parent,permission_overwrites:[]});

test('unsupported system channels and their parent categories are never mutated or reordered',()=>{
 const inventory=fixture();
 inventory.channels.push(pub(30,'server-hub',20),pub(31,'SYSTEM',4),pub(32,'nested-system',20,id(31)),pub(33,'future-system',99));
 const plan=makePlan(inventory,copy);
 const protectedIds=[id(30),id(31),id(32),id(33)];
 assert.deepEqual(plan.summary.untouched_system_channels.map(c=>c.id),[id(30),id(32),id(33)]);
 assert.deepEqual(plan.summary.untouched_system_categories.map(c=>c.id),[id(31)]);
 for(const protectedId of protectedIds){
   assert.equal(plan.jobs.some(j=>j.spec.path==='/channels/'+protectedId),false);
   assert.equal(plan.refs.some(r=>r.id===protectedId),false);
   assert.equal(plan.jobs.filter(j=>j.spec.path==='/guilds/'+G+'/channels'&&j.spec.method==='PATCH').some(j=>j.spec.body.some(c=>c.id===protectedId)),false);
 }
});

test('optional member policy preserves chat and voice gate while allowing staff information posts',()=>{
 const inventory=fixture();
 inventory.roles.push({id:id(80),name:'Members',permissions:String(SEND)},{id:id(81),name:'Moderators',permissions:'8192'},{id:id(82),name:'Stat Tracker',permissions:'0',managed:true,tags:{bot_id:id(83)}});
 inventory.policy={member_role_id:id(80),staff_post_role_ids:[id(81)],trusted_bot_ids:[id(83)]};
 const plan=makePlan(inventory,copy);
 const find=key=>plan.jobs.find(j=>j.spec.ref===key).spec.body.permission_overwrites;
 const text=find('siege_chat'),voice=find('voice_ranked_1'),info=find('roles');
 const get=(list,target)=>list.find(o=>o.id===target);
 assert.ok((BigInt(get(text,G).deny)&SEND)!==0n);
 assert.ok((BigInt(get(text,id(80)).allow)&SEND)!==0n);
 assert.ok((BigInt(get(voice,G).deny)&1048576n)!==0n);
 assert.ok((BigInt(get(voice,id(80)).allow)&1048576n)!==0n);
 assert.equal(get(info,id(80)),undefined);
 assert.ok((BigInt(get(info,id(81)).allow)&SEND)!==0n);
 assert.ok((BigInt(get(info,id(83)).allow)&SEND)!==0n);
 assert.ok((BigInt(get(text,G).allow)&2147483648n)!==0n);
 inventory.policy.member_role_id=id(999);
 assert.throws(()=>makePlan(inventory,copy),/Unknown policy role/);
 inventory.policy.member_role_id=id(80);inventory.policy.trusted_bot_ids=[id(999)];
 assert.throws(()=>makePlan(inventory,copy),/Unverified trusted bot/);
});
function fixture(){return {guild:{id:G,name:'Shadow Peppers',features:['COMMUNITY']},bot:{user_id:'1563150574805983252',roles:[id(10)]},roles:[{id:G,name:'@everyone',permissions:String(VIEW|SEND|HISTORY)},{id:id(10),name:'Syndicate Hub',permissions:'8',managed:true},{id:id(11),name:'R6 • PC',permissions:'0'}],channels:[pub(1,'OLD COMMUNITY',4),pub(2,'💬・general',0,id(1)),pub(3,'📜・rules',0,id(1)),pub(4,'old-clips',0,id(1)),pub(5,'Old Voice',2,id(1)),{...pub(20,'STAFF',4),permission_overwrites:[{id:G,type:0,allow:'0',deny:String(VIEW)},{id:id(21),type:0,allow:String(VIEW),deny:'0'}]},{...pub(22,'staff-chat',0,id(20)),permission_overwrites:[{id:G,type:0,allow:'0',deny:String(VIEW)},{id:id(21),type:0,allow:String(VIEW),deny:'0'}]}]};}

test('private channels and categories are preserved without permission writes',()=>{
 const inventory=fixture(),plan=makePlan(inventory,copy);
 assert.deepEqual(plan.summary.untouched_private_channels.map(x=>x.id),[id(22)]);
 assert.deepEqual(plan.summary.untouched_private_categories.map(x=>x.id),[id(20)]);
 assert.equal(plan.jobs.some(j=>j.spec.path==='/channels/'+id(22)),false);
 assert.equal(plan.jobs.some(j=>j.spec.path==='/channels/'+id(20)),false);
 assert.equal(plan.summary.active_channels.find(c=>c.key==='general').reused_id,id(2));
 assert.equal(plan.summary.active_channels.find(c=>c.key==='rules').reused_id,null);
 assert.deepEqual(plan.summary.archived_public_channels.map(x=>x.id),[id(3),id(4),id(5)]);
});

test('role-specific view restrictions prevent public reuse',()=>{
 const inventory=fixture();inventory.channels.find(c=>c.id===id(2)).permission_overwrites=[{id:id(99),type:0,allow:'0',deny:String(VIEW)}];
 const plan=makePlan(inventory,copy);
 assert.equal(plan.summary.active_channels.find(c=>c.key==='general').reused_id,null);
 assert.ok(plan.summary.untouched_private_channels.some(c=>c.id===id(2)));
 const gated={permission_overwrites:[{id:id(21),type:0,allow:String(VIEW),deny:'0'}]};
 assert.equal(clearlyPublic(gated,{permissions:'0'}),false);
});

test('new self-service roles cannot adopt colliding old roles',()=>{
 const plan=makePlan(fixture(),copy);
 const creates=plan.jobs.filter(j=>j.spec.path==='/guilds/'+G+'/roles');
 assert.equal(creates.length,10);
 assert.equal(creates.find(j=>j.spec.ref==='role_platform_pc').spec.body.name,'R6 • PC · 2');
 assert.ok(creates.every(j=>j.spec.body.permissions==='0'&&j.spec.body.mentionable===false));
 assert.equal(new Set(creates.map(j=>j.spec.body.name)).size,10);
});

test('archiving preserves visibility and removes role/member write overrides',()=>{
 const source=[{id:G,type:0,allow:String(VIEW|SEND),deny:'0'},{id:id(77),type:1,allow:String(SEND),deny:'0'}];
 const archived=readonlyOriginal(source,true);
 assert.equal(BigInt(archived[0].allow)&VIEW,VIEW);
 assert.ok(archived.every(o=>(BigInt(o.allow)&SEND)===0n&&(BigInt(o.deny)&SEND)!==0n));
 assert.ok(archived.every(o=>(BigInt(o.deny)&1048576n)!==0n));
 assert.equal(source[0].allow,String(VIEW|SEND));
});

test('manifest resolves in order, stays scoped, and preserves server name',()=>{
 const plan=makePlan(fixture(),copy),map=Object.fromEntries(plan.refs.map(r=>[r.key,r.id]));
 let next=1000;
 for(const {spec} of plan.jobs){
  const resolved=resolvePepperRefs(spec,map);
  validatePepperRequest(resolved.method,resolved.path);
  assert.equal(JSON.stringify(resolved).includes('{{'),false);
  if(spec.ref)map[spec.ref]=id(next++);
 }
 assert.doesNotThrow(()=>resolvePepperRefs(plan.role_config_template,map));
 const settings=plan.jobs.at(-1).spec.body;
 assert.equal(settings.name,undefined);
 assert.equal(settings.default_message_notifications,1);
 const messages=plan.jobs.filter(j=>j.spec.path.endsWith('/messages'));
 assert.equal(messages.length,10);
 assert.ok(messages.every(j=>j.spec.ref.length<=18&&j.spec.body.allowed_mentions.parse.length===0));
 assert.equal(plan.jobs.filter(j=>j.spec.path.includes('/pins/')).length,4);
 assert.deepEqual(makePlan(fixture(),copy),plan);
});
