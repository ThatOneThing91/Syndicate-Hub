import assert from 'node:assert/strict';
import {test} from 'node:test';
import {DatabaseSync} from 'node:sqlite';
import {
  ITEM_INDEX_API,ITEM_INDEX_CHANNEL_NAME,maintainItemIndex,
  readItemIndex,readItemIndexArea,getItemIndexStatus,
} from '../src/item-index-service.mjs';

const GUILD='1563067666170646558',APP='1563150574805983252';
const CHANNEL='600000000000000001',MESSAGE='600000000000000002',CATEGORY='600000000000000003';
const BASE=Date.parse('2026-12-20T05:00:00Z');
const catalog=()=>({schemaVersion:1,sourceURL:'https://storagehunters.fandom.com/wiki/Items',revision:11430,
  fetchedAt:new Date(BASE).toISOString(),totalItems:3,totalSections:2,sourceGridCount:2,supplementalTables:[],
  sections:[{id:'Junk_Yard',name:'Junk Yard',group:'Area Items',sourceURL:'https://storagehunters.fandom.com/wiki/Items#Junk_Yard',columns:4,
    items:[{name:'Tire',value:'$10',rarity:'common',imageURL:null,itemURL:null,sortPrice:10},{name:'Lamp',value:'$20',rarity:'rare',imageURL:null,itemURL:null,sortPrice:20}]},
    {id:'Suburbs',name:'Suburbs',group:'Area Items',sourceURL:'https://storagehunters.fandom.com/wiki/Items#Suburbs',columns:4,
      items:[{name:'Desk',value:'$30',rarity:'common',imageURL:null,itemURL:null,sortPrice:30}]}],
});

function fixture() {
  const sql=new DatabaseSync(':memory:');
  const state={now:BASE,wikiCalls:0,wikiHTTP:200,catalog:catalog(),channels:[
    {id:CATEGORY,type:4,name:'Welcome to the Society',permission_overwrites:[{id:GUILD,type:0,allow:'0',deny:'1024'},{id:'600000000000000009',type:0,allow:'3072',deny:'0'}]},
    {id:'1576732060825952339',type:0,name:'🧬・mutations',parent_id:CATEGORY,position:3},
  ],messages:[],calls:[],failBatch:false,invalidReadback:false,uncertainPost:false,rateLimit:false};
  const prepare=(query,args=[])=>({query,args,
    bind(...values){return prepare(query,values);},
    async first(){return sql.prepare(query).get(...args)||null;},
    async all(){return {results:sql.prepare(query).all(...args)};},
    async run(){return {meta:{changes:sql.prepare(query).run(...args).changes}};},
  });
  const env={DISCORD_BOT_TOKEN:'fixture',DB:{prepare,async batch(statements){
    sql.exec('BEGIN');
    try {const result=[];for(let n=0;n<statements.length;n++) {
      if(state.failBatch && n===1)throw new Error('Simulated database batch failure');
      result.push(await statements[n].run());
    }sql.exec('COMMIT');return result;}catch(error){sql.exec('ROLLBACK');throw error;}
  }}};
  const options={guildId:GUILD,applicationId:APP,now:()=>state.now,
    fetcher:async(url,request)=>{assert.equal(url,ITEM_INDEX_API);assert.equal(request.redirect,"manual");state.wikiCalls++;return new Response(JSON.stringify(state.catalog),{status:state.wikiHTTP});},
    parseCatalog:(payload,{fetchedAt})=>({...payload,fetchedAt}),
    validateCatalog:(next,previous)=>next.totalSections===2 && next.totalItems===3 && next.sections.every(s=>s.items.length) ? null : 'Incomplete wiki snapshot.',
    buildLanding:(manifest,{checkedAt,lastError})=>({embeds:[{title:'📚 Storage Hunters • Item Index',description:String(manifest.totalItems)+(lastError?' • delayed':''),timestamp:checkedAt,color:0x8855dd}],components:[{type:1,components:[{type:2,style:1,label:'Areas',custom_id:'item_index:category:areas'}]}]}),
    discordApi:async(_env,path,method='GET',body)=>{
      state.calls.push({path,method,body});
      if(state.rateLimit)return {status:429,data:{retry_after:120},retryAfter:'120'};
      if(path==='/guilds/'+GUILD+'/channels'){
        if(method==='GET')return {status:200,data:structuredClone(state.channels)};
        assert.equal(method,'POST');
        const channel={...body,id:CHANNEL,guild_id:GUILD};state.channels.push(channel);return {status:201,data:structuredClone(channel)};
      }
      if(path==='/channels/'+CHANNEL){
        const channel=state.channels.find(c=>c.id===CHANNEL);if(method==='PATCH')Object.assign(channel,body);return {status:200,data:structuredClone(channel)};
      }
      if(path==='/channels/'+CHANNEL+'/messages?limit=100')return {status:200,data:structuredClone(state.messages)};
      if(path==='/channels/'+CHANNEL+'/messages' && method==='POST'){
        const message={...body,id:MESSAGE,author:{id:APP}};state.messages.push(message);
        if(state.uncertainPost){state.uncertainPost=false;throw new Error('Response lost after Discord accepted message');}
        return {status:200,data:structuredClone(message)};
      }
      if(path==='/channels/'+CHANNEL+'/messages/'+MESSAGE){
        const message=state.messages.find(x=>x.id===MESSAGE);
        if(!message)return {status:404,data:{}};
        if(method==='PATCH')Object.assign(message,body);
        const answer=structuredClone(message);
        if(method==='GET'){
          answer.components[0].id=1;answer.components[0].components[0].id=2;
          answer.embeds[0].timestamp=answer.embeds[0].timestamp.replace('.000Z','+00:00');
          if(state.invalidReadback)answer.components=[];
        }
        return {status:200,data:answer};
      }
      throw new Error('Unexpected Discord call '+method+' '+path);
    },
  };
  return {sql,env,options,state,run:()=>maintainItemIndex(env,options)};
}

test('creates one verified read-only index channel and panel; within-hour ticks do no network work',async()=>{
  const f=fixture();const status=await f.run();
  assert.equal(status.ready,true);assert.equal(status.totalItems,3);assert.equal(status.messageId,MESSAGE);
  const channel=f.state.channels.find(c=>c.id===CHANNEL);
  assert.equal(channel.name,ITEM_INDEX_CHANNEL_NAME);assert.equal(channel.parent_id,CATEGORY);
  const everyone=channel.permission_overwrites.find(p=>p.id===GUILD);
  assert.equal(BigInt(everyone.deny)&1024n,1024n,'private category view restriction preserved');
  assert.equal(BigInt(everyone.deny)&2048n,2048n);
  const memberRole=channel.permission_overwrites.find(p=>p.id==='600000000000000009');
  assert.equal(BigInt(memberRole.allow)&1024n,1024n);assert.equal(BigInt(memberRole.allow)&2048n,0n);
  const bot=channel.permission_overwrites.find(p=>p.id===APP);assert.equal(BigInt(bot.allow)&2048n,2048n);
  assert.deepEqual(f.state.messages[0].allowed_mentions,{parse:[]});assert.equal(f.state.messages[0].enforce_nonce,true);
  const callCount=f.state.calls.length;f.state.now+=60_000;await f.run();
  assert.equal(f.state.calls.length,callCount);assert.equal(f.state.wikiCalls,1);
  const manifest=await readItemIndex(f.env);assert.equal(manifest.sections[0].count,2);assert.match(manifest.snapshot_id,/^[0-9a-f]{64}$/);
  assert.equal((await readItemIndexArea(f.env,'Junk_Yard')).items[1].name,'Lamp');f.sql.close();
});

test('same Items revision with changed transcluded item data creates a complete new generation',async()=>{
  const f=fixture();await f.run();const old=await readItemIndex(f.env);
  f.state.now+=3_600_000;f.state.catalog.sections[0].items[1].value='$25';await f.run();
  const current=await readItemIndex(f.env);assert.equal(current.revision,old.revision);
  assert.notEqual(current.snapshot_id,old.snapshot_id);assert.equal(f.state.wikiCalls,2);
  assert.equal((await readItemIndexArea(f.env,'Junk_Yard',current.snapshot_id)).items[1].value,'$25');
  assert.equal((await readItemIndexArea(f.env,'Junk_Yard',old.snapshot_id)).items[1].value,'$20','old chart URL serves its exact retained generation');
  assert.equal(f.state.messages.length,1);assert.ok(current.syncedAt>old.syncedAt);f.sql.close();
});

test('unchanged data advances checkedAt without changing its generation or sync time',async()=>{
  const f=fixture();await f.run();const old=await readItemIndex(f.env);
  f.state.now+=3_600_000;await f.run();const current=await readItemIndex(f.env);
  assert.equal(current.snapshot_id,old.snapshot_id);assert.equal(current.syncedAt,old.syncedAt);assert.ok(current.checkedAt>old.checkedAt);
  assert.equal(f.sql.prepare('SELECT COUNT(*) n FROM item_index_sections').get().n,2);f.sql.close();
});

test('failed or incomplete wiki update retains the last good generation and retries after cooldown',async()=>{
  const f=fixture();await f.run();const old=await readItemIndex(f.env);
  f.state.now+=3_600_000;f.state.catalog.totalItems=0;await f.run();
  let current=await readItemIndex(f.env);assert.equal(current.snapshot_id,old.snapshot_id);assert.equal(current.checkedAt,old.checkedAt);
  assert.match(current.lastError,/Incomplete/);f.state.now+=60_000;await f.run();assert.equal(f.state.wikiCalls,2);
  f.state.now+=900_000;f.state.catalog=catalog();f.state.wikiHTTP=403;await f.run();
  current=await readItemIndex(f.env);assert.equal(current.snapshot_id,old.snapshot_id);assert.match(current.lastError,/HTTP 403/);f.sql.close();
});

test('an initial source failure respects retry time and creates no empty channel',async()=>{
  const f=fixture();f.state.wikiHTTP=403;await f.run();f.state.now+=60_000;await f.run();
  assert.equal(f.state.wikiCalls,1);assert.equal(f.state.calls.length,0);assert.equal(await readItemIndex(f.env),null);f.sql.close();
});

test('database batch failure cannot publish half a new snapshot',async()=>{
  const f=fixture();await f.run();const old=await readItemIndex(f.env);f.state.now+=3_600_000;
  f.state.catalog.sections[0].items[0].value='$999';f.state.failBatch=true;await f.run();
  const current=await readItemIndex(f.env);assert.equal(current.snapshot_id,old.snapshot_id);assert.match(current.lastError,/batch failure/);
  assert.equal(f.sql.prepare('SELECT COUNT(*) n FROM item_index_sections').get().n,2);
  assert.equal((await readItemIndexArea(f.env,'Junk_Yard')).items[0].value,'$10');f.sql.close();
});

test('uncertain message creation is adopted on retry without a duplicate post',async()=>{
  const f=fixture();f.state.uncertainPost=true;await f.run();assert.equal(f.state.messages.length,1);
  f.state.now+=60_000;const status=await f.run();assert.equal(status.ready,true);assert.equal(status.messageId,MESSAGE);
  assert.equal(f.state.calls.filter(c=>c.path==='/channels/'+CHANNEL+'/messages'&&c.method==='POST').length,1);f.sql.close();
});

test('failed readback keeps the message ID for retry and does not claim delivery',async()=>{
  const f=fixture();f.state.invalidReadback=true;let status=await f.run();
  assert.equal(status.ready,false);assert.equal(status.messageId,MESSAGE);assert.match(status.panelError,/readback/);
  f.state.invalidReadback=false;f.state.now+=60_000;status=await f.run();assert.equal(status.ready,true);assert.equal(f.state.messages.length,1);f.sql.close();
});

test('Discord rate-limit cooldown is honored and another worker cannot claim the active lease',async()=>{
  const f=fixture();f.state.rateLimit=true;let status=await f.run();assert.match(status.panelError,/HTTP 429/);
  const count=f.state.calls.length;f.state.now+=60_000;await f.run();assert.equal(f.state.calls.length,count);
  f.state.now+=60_000;f.state.rateLimit=false;f.sql.prepare('UPDATE item_index_state SET lease_token=?,lease_until=?').run('other-worker',f.state.now+60_000);
  await f.run();assert.equal(f.state.calls.length,count);f.state.now+=60_001;status=await f.run();assert.equal(status.ready,true);f.sql.close();
});

test('read APIs are safe before the first scheduled initialization',async()=>{
  const f=fixture();assert.equal(await readItemIndex(f.env),null);assert.equal(await readItemIndexArea(f.env,'Junk_Yard'),null);
  assert.deepEqual(await getItemIndexStatus(f.env),{ready:false});f.sql.close();
});
