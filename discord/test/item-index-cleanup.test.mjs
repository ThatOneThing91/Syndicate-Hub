import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {ensureItemIndexThreadTables} from '../src/item-index-threads.mjs';
import {maintainItemIndexCleanup} from '../src/item-index-cleanup.mjs';

const GUILD='1563067666170646558',APP='1563150574805983252',PARENT='1584161793129848982',MAIN='1584161793129848983',OTHER='1563150574805983253';
const BASE=Date.parse('2026-12-20T12:00:00Z');
const TITLES={special:'✨ Special sources • Item Index',limited:'🎃 Limited & markets • Item Index',admin:'🥒 Admin events • Item Index'};
const copy=value=>structuredClone(value);

async function fixture({threadCount=3,categories=true,chunks=2}={}){
 const sql=new DatabaseSync(':memory:');
 const prepare=(query,args=[])=>({bind(...values){return prepare(query,values);},async first(){return sql.prepare(query).get(...args)||null;},async all(){return {results:sql.prepare(query).all(...args)};},async run(){return {meta:{changes:sql.prepare(query).run(...args).changes}};}});
 const env={DB:{prepare},DISCORD_BOT_TOKEN:'fixture'};
 await ensureItemIndexThreadTables(env);
 sql.exec('CREATE TABLE item_index_category_panels(category_id TEXT PRIMARY KEY,message_id TEXT,nonce TEXT NOT NULL,payload_hash TEXT,last_error TEXT,verified_at TEXT)');
 const state={now:BASE,calls:[],threads:new Map(),messages:new Map([[PARENT,[]]]),nextId:1700000000000000000n,loseDelete:false,rateLimit:false,mutateAfterDelete:false,notices:new Map(),categoryIds:[],protectedIds:[],deleted:[]};
 const manifest={channelId:PARENT,messageId:MAIN,snapshot_id:'a'.repeat(64),checkedAt:new Date(BASE).toISOString(),sections:[]};
 const put=(channel,body)=>{const message={id:String(state.nextId++),channel_id:channel,author:{id:APP},type:0,content:'',embeds:[],components:[],...body};state.messages.get(channel).push(message);return message;};
 const main=put(PARENT,{id:MAIN,embeds:[{title:'📚 Storage Hunters • Item Index',description:'Choose a collection below.'}],components:Array.from({length:4},(_,n)=>({type:1,components:[{type:3,custom_id:'item_index:area:'+n,options:[{label:'Collection',value:'section-'+n}]}]}))});
 const addThread=(name='Collection '+state.threads.size)=>{
  const id=String(state.nextId++),section='section-'+state.threads.size;
  const thread={id,type:11,guild_id:GUILD,parent_id:PARENT,owner_id:APP,name:'📚 '+name,thread_metadata:{archived:false}};state.threads.set(id,thread);state.messages.set(id,[]);
  const table=Array.from({length:chunks},(_,n)=>put(id,{embeds:[{title:name,description:'Item '+n+' | $100 | Common',footer:{text:'Source wiki'}}],allowed_mentions:{parse:[]}}));
  const notice=put(PARENT,{type:18,content:thread.name,message_reference:{guild_id:GUILD,channel_id:id}});state.notices.set(notice.id,id);
  sql.prepare(`INSERT INTO item_index_threads(section_id,guild_id,parent_id,thread_id,thread_name,message_state,source_hash,snapshot_id,status,verified_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)`).run(section,GUILD,PARENT,id,thread.name,JSON.stringify(table.map(m=>({id:m.id,hash:'fixture'}))),'fixture',manifest.snapshot_id,'ready',new Date(BASE).toISOString(),new Date(BASE).toISOString());
  manifest.sections.push({id:section,name,group:'Area Items',threadId:id,threadReady:true});return {thread,table,notice};
 };
 for(let n=0;n<threadCount;n++)addThread();
 if(categories)for(const [id,title]of Object.entries(TITLES)){
  const message=put(PARENT,{embeds:[{title,description:'Old category panel'}]});state.categoryIds.push(message.id);
  sql.prepare('INSERT INTO item_index_category_panels(category_id,message_id,nonce,verified_at) VALUES(?,?,?,?)').run(id,message.id,'nonce-'+id,new Date(BASE).toISOString());
 }
 const knownThread=state.threads.keys().next().value;
 for(const body of [
  {author:{id:OTHER},content:'A member message'},
  {content:'An unrelated bot message'},
  {type:21,content:'A thread starter'},
  {type:18,content:'An unrelated thread',message_reference:{guild_id:GUILD,channel_id:'1999999999999999999'}},
  {type:18,author:{id:OTHER},message_reference:{guild_id:GUILD,channel_id:knownThread}},
  {type:18,message_reference:{guild_id:OTHER,channel_id:knownThread}}
 ])state.protectedIds.push(put(PARENT,body).id);
 const options={manifest,guildId:GUILD,applicationId:APP,layoutRevision:'compact-directory-v1',maxDeletes:4,maxRequests:32,maxMillis:20000,now:()=>state.now,
  discordApi:async(_env,path,method='GET',body)=>{
   state.calls.push({path,method,body});const ok=data=>({status:200,data:copy(data)});
   if(state.rateLimit){state.rateLimit=false;return {status:429,data:{retry_after:120}};}
   const url=new URL(path,'https://discord.test');
   const match=/^\/channels\/(\d+)(?:\/messages(?:\/(\d+))?)?$/.exec(url.pathname);
   assert.ok(match,'Unexpected cleanup endpoint: '+path);
   const [,channel,id]=match;
   if(!url.pathname.includes('/messages')){assert.equal(method,'GET','Cleanup must never mutate a thread channel');return state.threads.has(channel)?ok(state.threads.get(channel)):{status:404,data:{code:10003}};}
   const messages=state.messages.get(channel);if(!messages)return {status:404,data:{code:10003}};
   if(!id){assert.equal(method,'GET');const before=url.searchParams.get('before');return ok([...messages].sort((a,b)=>BigInt(a.id)>BigInt(b.id)?-1:1).filter(m=>!before||BigInt(m.id)<BigInt(before)).slice(0,Number(url.searchParams.get('limit')||100)));}
   const message=messages.find(m=>m.id===id);
   if(!message)return {status:404,data:{code:10008}};
   if(method==='DELETE'){
    assert.equal(channel,PARENT,'Only parent-channel notices/panels may be deleted');assert.notEqual(id,MAIN,'Main panel must survive');
    messages.splice(messages.indexOf(message),1);state.deleted.push(id);
    if(state.mutateAfterDelete&&state.notices.has(id)){state.mutateAfterDelete=false;state.messages.get(state.notices.get(id))[0].embeds[0].description='Unexpected table change';}
    if(state.loseDelete){state.loseDelete=false;throw Error('Delete accepted but receipt lost');}
    return {status:204,data:null};
   }
   assert.equal(method,'GET','Cleanup must not edit messages');return ok(message);
  }};
 const run=()=>maintainItemIndexCleanup(env,options);
 const finish=async()=>{let result;for(let n=0;n<20;n++){result=await run();if(result.complete)return result;state.now+=60001;}assert.fail('Cleanup did not finish in bounded retries: '+JSON.stringify(result));};
 return {sql,env,state,manifest,options,main,addThread,put,run,finish};
}

test('removes only recorded notices and exact old category panels, preserving threads, tables and member messages',async()=>{
 const f=await fixture();const tables=copy([...f.state.messages].filter(([id])=>id!==PARENT));const threads=copy([...f.state.threads]);
 const result=await f.finish();assert.equal(result.complete,true);assert.equal(f.state.deleted.length,6);
 assert.deepEqual(new Set(f.state.deleted),new Set([...f.state.notices.keys(),...f.state.categoryIds]));
 assert.deepEqual([...f.state.threads],threads);assert.deepEqual([...f.state.messages].filter(([id])=>id!==PARENT),tables);
 assert.deepEqual(new Set(f.state.messages.get(PARENT).map(m=>m.id)),new Set([MAIN,...f.state.protectedIds]));
 const first=f.state.calls.findIndex(c=>c.method==='DELETE'),noticeId=f.state.calls[first].path.split('/').at(-1),threadId=f.state.notices.get(noticeId);
 assert.ok(threadId,'A verified thread notice is the first deletion');
 const nextDelete=f.state.calls.findIndex((c,n)=>n>first&&c.method==='DELETE');
 const after=f.state.calls.slice(first+1,nextDelete<0?undefined:nextDelete);
 assert.ok(after.some(c=>c.path==='/channels/'+threadId&&c.method==='GET'),'Canary thread is checked before deleting another notice');
 for(const message of f.state.messages.get(threadId))assert.ok(after.some(c=>c.path==='/channels/'+threadId+'/messages/'+message.id),'Canary tables are checked before the next deletion');
 assert.ok(f.sql.prepare('SELECT audit_json FROM item_index_cleanup_job WHERE id=1').get().audit_json);
 assert.equal(f.sql.prepare('SELECT count(*) AS n FROM item_index_cleanup_journal').get().n,6);
 assert.deepEqual(new Set(f.sql.prepare("SELECT message_id FROM item_index_cleanup_journal WHERE kind='category'").all().map(r=>r.message_id)),new Set(f.state.categoryIds));f.sql.close();
});

test('does not delete anything until the exact owned compact main panel is verified',async()=>{
 for(const change of [m=>m.components.pop(),m=>m.author.id=OTHER,m=>m.components[0].components[0].custom_id='unrelated',m=>m.embeds[0].title='Another panel']){
  const f=await fixture();change(f.main);const result=await f.run();assert.ok(result.error);assert.equal(f.state.deleted.length,0);f.sql.close();
 }
});

test('category cleanup rejects altered titles and other authors',async()=>{
 const f=await fixture({threadCount:0});const messages=f.state.messages.get(PARENT);
 messages.find(m=>m.id===f.state.categoryIds[0]).embeds[0].title='Different title';
 messages.find(m=>m.id===f.state.categoryIds[1]).author.id=OTHER;
 await f.run();
 assert.ok(messages.some(m=>m.id===f.state.categoryIds[0]));assert.ok(messages.some(m=>m.id===f.state.categoryIds[1]));
 assert.ok(f.state.deleted.every(id=>id===f.state.categoryIds[2]));f.sql.close();
});

test('a lost deletion receipt resumes from the journal and verifies survival without duplicate deletion',async()=>{
 const f=await fixture({threadCount:2,categories:false});f.options.maxDeletes=1;f.state.loseDelete=true;
 const first=await f.run();assert.ok(first.error);assert.equal(f.state.deleted.length,1);const deleted=f.state.deleted[0],threadId=f.state.notices.get(deleted);
 f.state.now+=60001;await f.finish();assert.equal(f.state.deleted.filter(id=>id===deleted).length,1);
 assert.ok(f.state.threads.has(threadId));assert.equal(f.state.messages.get(threadId).length,2);assert.equal(f.state.deleted.length,2);f.sql.close();
});

test('a successful partial batch is immediately eligible to continue at the next invocation',async()=>{
 const f=await fixture({threadCount:3,categories:false});f.options.maxDeletes=1;
 const first=await f.run();assert.equal(first.error,null);assert.equal(first.complete,false);assert.equal(first.deleted,1);assert.ok(first.pending>0);
 const before=f.state.calls.length;
 const second=await f.run();assert.equal(second.error,null);assert.equal(second.deleted,1);assert.ok(second.requests>0);assert.ok(f.state.calls.length>before);
 assert.equal(f.state.deleted.length,2);assert.equal(new Set(f.state.deleted).size,2);f.sql.close();
});

test('a changed table during lost-receipt recovery is quarantined before any further deletion',async()=>{
 const f=await fixture({threadCount:2,categories:false});f.options.maxDeletes=1;f.state.loseDelete=true;
 await f.run();const deleted=f.state.deleted[0],threadId=f.state.notices.get(deleted),table=f.state.messages.get(threadId)[0],original=table.embeds[0].description;
 table.embeds[0].description='Changed while the deletion receipt was unavailable';f.state.now+=60001;
 const recovered=await f.run();assert.ok(recovered.error);assert.equal(f.state.deleted.length,1);
 assert.equal(f.sql.prepare('SELECT status FROM item_index_cleanup_journal WHERE message_id=?').get(deleted).status,'verification_failed');
 table.embeds[0].description=original;f.state.now+=60001;
 const paused=await f.run();assert.match(paused.error,/paused/i);assert.equal(f.state.deleted.length,1);f.sql.close();
});

test('a changed table during the canary stops subsequent deletion and records an error',async()=>{
 const f=await fixture();f.state.mutateAfterDelete=true;const result=await f.run();
 assert.equal(f.state.deleted.length,1);assert.ok(result.error);assert.equal(f.sql.prepare('SELECT canary_verified FROM item_index_cleanup_job WHERE id=1').get().canary_verified,0);
 assert.ok(f.sql.prepare('SELECT last_error FROM item_index_cleanup_job WHERE id=1').get().last_error);f.sql.close();
});

test('a referenced thread with changed ownership is never treated as a cleanup target',async()=>{
 const f=await fixture({threadCount:1,categories:false});f.state.threads.values().next().value.owner_id=OTHER;
 const result=await f.run();assert.ok(result.error);assert.equal(f.state.deleted.length,0);assert.equal(f.state.threads.size,1);f.sql.close();
});

test('respects the request cap across bounded resumable batches',async()=>{
 const f=await fixture({threadCount:7});let previous=0;
 for(let n=0;n<20;n++){
  const result=await f.run();const used=f.state.calls.length-previous;assert.ok(used<=32,'Used '+used+' requests');assert.ok(result.requests<=32);previous=f.state.calls.length;
  if(result.complete)break;f.state.now+=60001;
 }
 assert.equal(f.state.deleted.length,10);assert.equal(new Set(f.state.deleted).size,10);assert.equal(f.state.threads.size,7);f.sql.close();
});

test('completed cleanup waits five minutes but new thread IDs trigger an immediate pass',async()=>{
 const f=await fixture({threadCount:1,categories:false});await f.finish();const before=f.state.calls.length;
 f.state.now+=60000;await f.run();assert.equal(f.state.calls.length,before);
 const added=f.addThread('New collection');await f.run();assert.ok(f.state.deleted.includes(added.notice.id));
 await f.finish();const second=f.state.calls.length;f.state.now+=300001;await f.run();assert.ok(f.state.calls.length>second);f.sql.close();
});

test('Discord rate limits delay retries without deleting any messages during cooldown',async()=>{
 const f=await fixture();f.state.rateLimit=true;const result=await f.run();assert.ok(result.error);const before=f.state.calls.length;
 f.state.now+=60000;await f.run();assert.equal(f.state.calls.length,before);assert.equal(f.state.deleted.length,0);
 f.state.now+=60001;await f.finish();assert.equal(f.state.deleted.length,6);f.sql.close();
});

test('shared request-budget exhaustion yields immediately without an error backoff',async()=>{
 const f=await fixture({threadCount:5,categories:false,chunks:1});
 const original=f.options.discordApi;let sharedRemaining=37;
 f.options.maxDeletes=8;f.options.maxRequests=40;
 f.options.discordApi=async(...args)=>{
  if(sharedRemaining--<=0)throw Error('Item index request budget reached; continuing next update');
  return original(...args);
 };
 // Main + history + five fully verified notice deletions use 37 calls. The
 // shared wrapper then yields before the final parent audit can start.
 const first=await f.run();assert.equal(f.state.deleted.length,5);assert.equal(first.error,null);assert.equal(first.complete,false);
 const job=f.sql.prepare('SELECT next_attempt,last_error FROM item_index_cleanup_job WHERE id=1').get();
 assert.ok(job.next_attempt<=f.state.now);assert.equal(job.last_error,null);
 const before=f.state.calls.length;sharedRemaining=40;
 const second=await f.run();assert.ok(f.state.calls.length>before);assert.equal(second.complete,true);assert.equal(second.error,null);
 assert.equal(f.state.deleted.length,5);f.sql.close();
});
