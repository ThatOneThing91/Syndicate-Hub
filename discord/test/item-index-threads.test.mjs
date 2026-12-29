import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {maintainItemIndexThreads,readItemIndexThreadDirectory,enrichItemIndexManifest} from '../src/item-index-threads.mjs';

const GUILD='1563067666170646558',APP='1563150574805983252',PARENT='1584161793129848982';
const BASE=Date.parse('2026-12-20T12:00:00Z');
function fixture(){
 const sql=new DatabaseSync(':memory:');
 const prepare=(query,args=[])=>({bind(...values){return prepare(query,values);},async first(){return sql.prepare(query).get(...args)||null;},async all(){return {results:sql.prepare(query).all(...args)};},async run(){return {meta:{changes:sql.prepare(query).run(...args).changes}};}});
 const env={DB:{prepare},DISCORD_BOT_TOKEN:'fixture'};
 const state={now:BASE,calls:[],threads:[],messages:new Map(),nextId:700000000000000001n,loseThread:false,loseMessage:false,badReadback:false,rateLimit:false,version:1};
 const sections=[{id:'Junk_Yard',name:'Junk Yard',group:'Area Items',count:4},{id:'Lost',name:'Lost',group:'Special Item Sources',count:4}];
 const manifest={channelId:PARENT,snapshot_id:'a'.repeat(64),revision:11430,checkedAt:new Date(BASE).toISOString(),sections};
 const makeArea=id=>({...sections.find(s=>s.id===id),items:Array.from({length:4},(_,n)=>({name:'Item '+n,value:'$'+state.version,rarity:'common'})),sourceRevision:11430});
 const options={guildId:GUILD,applicationId:APP,manifest,now:()=>state.now,readArea:async(_env,id)=>makeArea(id),renderRevision:'test-1',
 buildMessages:area=>[0,1].map(n=>({content:'',embeds:[{title:area.name,description:'Chunk '+n+' '+area.items[n].value,footer:{text:'Items '+(n*2+1)+'–'+(n*2+2)}}],components:[],allowed_mentions:{parse:[]}})),
 discordApi:async(_env,path,method='GET',body)=>{
  state.calls.push({path,method,body});
  const ok=data=>({status:200,data:structuredClone(data)});
  if(state.rateLimit){state.rateLimit=false;return {status:429,data:{retry_after:120}};}
  if(path==='/guilds/'+GUILD+'/threads/active')return ok({threads:state.threads.filter(t=>!t.thread_metadata.archived)});
  if(path==='/channels/'+PARENT+'/threads/archived/public?limit=100')return ok({threads:state.threads.filter(t=>t.thread_metadata.archived),has_more:false});
  if(path==='/channels/'+PARENT+'/threads'&&method==='POST'){
   const t={...body,id:String(state.nextId++),parent_id:PARENT,guild_id:GUILD,owner_id:APP,thread_metadata:{archived:false}};state.threads.push(t);state.messages.set(t.id,[]);
   if(state.loseThread){state.loseThread=false;throw Error('Thread accepted but response lost');}return ok(t);
  }
  const match=/^\/channels\/(\d+)(?:\/messages(?:\/(\d+)|\?limit=100)?)?$/.exec(path);
  if(!match)throw Error('Unexpected '+method+' '+path);
  const tid=match[1],mid=match[2],thread=state.threads.find(t=>t.id===tid);
  if(!thread)return {status:404,data:{code:10003}};
  if(!path.includes('/messages')){
   if(method==='PATCH'){if(body.archived!==undefined)thread.thread_metadata.archived=body.archived;if(body.name)thread.name=body.name;}
   return ok(thread);
  }
  const messages=state.messages.get(tid);
  if(path.includes('?limit=100'))return ok([...messages].reverse());
  if(method==='POST'){
   const existing=messages.find(m=>m.nonce===body.nonce);if(existing)return ok(existing);
   const m={...body,id:String(state.nextId++),author:{id:APP},channel_id:tid};messages.push(m);
   if(state.loseMessage){state.loseMessage=false;throw Error('Message accepted but response lost');}return ok(m);
  }
  const message=messages.find(m=>m.id===mid);if(!message)return {status:404,data:{code:10008}};
  if(method==='DELETE'){messages.splice(messages.indexOf(message),1);return {status:204,data:null};}
  if(method==='PATCH')Object.assign(message,body);
  const value=structuredClone(message);
  if(method==='GET'&&state.badReadback)value.embeds[0].description='unexpected readback';
  return ok(value);
 }};
 return {sql,env,state,options,manifest,run:()=>maintainItemIndexThreads(env,options)};
}

function largeCollection(f,{chunks=12,timestamps=false}={}){
 f.manifest.sections=f.manifest.sections.filter(s=>s.id==='Lost');
 f.options.maxAreas=1;f.options.maxRequests=12;
 f.options.buildMessages=(area,opts)=>Array.from({length:chunks},(_,n)=>({content:n===0&&timestamps?'Wiki checked '+opts.checkedAt:'',
  embeds:[{title:area.name,description:'Chunk '+n+' '+area.items[0].value,footer:{text:'Items '+(n*10+1)+'–'+((n+1)*10)}}],components:[],allowed_mentions:{parse:[]}}));
}

function pictureCollection({chunks=1,allSections=false}={}){
 const f=fixture();if(!allSections)f.manifest.sections=f.manifest.sections.filter(s=>s.id==='Lost');
 f.options.buildMessages=area=>Array.from({length:chunks},(_,n)=>({embeds:[{title:area.name,description:'Picture item '+n,thumbnail:{url:'https://wiki.test/picture-'+n+'.png'}}],components:[],allowed_mentions:{parse:[]}}));
 const api=f.options.discordApi;f.state.pictureDimensions=false;f.state.auditFault=null;
 f.options.discordApi=async(...args)=>{
  const result=await api(...args);
  if((args[2]||'GET')==='GET'&&/^\/channels\/\d+\/messages(?:\/\d+|\?limit=100)$/.test(args[1])){
   const messages=Array.isArray(result.data)?result.data:[result.data];
   for(let n=0;n<messages.length;n++){
    if(f.state.auditFault){const altered=f.state.auditFault({status:result.status,data:messages[n]});if(altered.status!==200)return altered;messages[n]=altered.data;}
    if(f.state.pictureDimensions&&messages[n]?.embeds?.[0]?.thumbnail)Object.assign(messages[n].embeds[0].thumbnail,{width:64,height:48,proxy_url:'https://images.discord.test/picture.png'});
   }
   result.data=Array.isArray(result.data)?messages:messages[0];
  }
  return result;
 };
 f.messageState=(section='Lost')=>JSON.parse(f.sql.prepare('SELECT message_state FROM item_index_threads WHERE section_id=?').get(section).message_state);
 return f;
}

test('publishes full collections in bot-owned threads, prioritizes special sources and skips unchanged ticks',async()=>{
 const f=fixture();const result=await f.run();assert.equal(result.ready,2);assert.equal(result.total,2);assert.equal(result.directoryChanged,true);assert.deepEqual(result.errors,[]);
 assert.equal(f.state.threads[0].name,'📚 Lost');assert.equal(f.state.threads.length,2);
 for(const list of f.state.messages.values()){assert.equal(list.length,2);assert.deepEqual(list[0].allowed_mentions,{parse:[]});assert.equal(list[0].enforce_nonce,true);}
 const directory=await readItemIndexThreadDirectory(f.env);assert.equal(directory.Lost.threadStatus,'ready');assert.match(directory.Lost.threadUrl,/discord\.com\/channels\/1563067666170646558\/\d+\/\d+$/);
 const enriched=await enrichItemIndexManifest(f.env,f.manifest);assert.equal(enriched.threadsReady,2);assert.equal(enriched.sections[0].threadReady,true);
 const calls=f.state.calls.length;await f.run();assert.equal(f.state.calls.length,calls);f.sql.close();
});

test('bounded batches resume into remaining collections without duplicate threads',async()=>{
 const f=fixture();f.options.maxAreas=1;assert.equal((await f.run()).ready,1);assert.equal((await f.run()).ready,2);assert.equal(f.state.threads.length,2);f.sql.close();
});

test('lost thread-create receipt is recovered by exact bot-owned parent/name before any second create',async()=>{
 const f=fixture();f.options.maxAreas=1;f.state.loseThread=true;let result=await f.run();assert.equal(result.ready,0);assert.equal(f.state.threads.length,1);
 f.state.now+=60001;result=await f.run();assert.equal(result.ready,1);assert.equal(f.state.threads.length,1);assert.equal(f.state.calls.filter(c=>c.method==='POST'&&c.path.endsWith('/threads')).length,1);f.sql.close();
});

test('lost message receipt is adopted and a changed source updates that same message',async()=>{
 const f=fixture();f.options.maxAreas=1;f.state.loseMessage=true;await f.run();const tid=f.state.threads[0].id,mid=f.state.messages.get(tid)[0].id;
 assert.equal(f.state.messages.get(tid).length,1);f.state.version=2;f.manifest.snapshot_id='b'.repeat(64);f.state.now+=60001;
 const result=await f.run();assert.equal(result.ready,1);assert.equal(f.state.messages.get(tid).length,2);assert.equal(f.state.messages.get(tid)[0].id,mid);assert.match(f.state.messages.get(tid)[0].embeds[0].description,/\$2/);f.sql.close();
});

test('changed source edits messages in place and only unarchives the thread when publishing changes',async()=>{
 const f=fixture();await f.run();const ids=f.state.threads.map(t=>t.id),messageIds=[...f.state.messages.values()].map(ms=>ms.map(m=>m.id));
 for(const thread of f.state.threads)thread.thread_metadata.archived=true;
 const before=f.state.calls.length;await f.run();assert.equal(f.state.calls.length,before);
 f.state.version=2;f.manifest.snapshot_id='b'.repeat(64);f.manifest.checkedAt=new Date(BASE+3600000).toISOString();f.state.now+=3600000;await f.run();
 assert.deepEqual(f.state.threads.map(t=>t.id),ids);assert.deepEqual([...f.state.messages.values()].map(ms=>ms.map(m=>m.id)),messageIds);
 assert.ok(f.state.threads.every(t=>t.thread_metadata.archived===false));assert.ok([...f.state.messages.values()].every(ms=>ms.every(m=>m.embeds[0].description.endsWith('$2'))));f.sql.close();
});

test('failed readback never claims a new thread ready; retry verifies the same messages',async()=>{
 const f=fixture();f.options.maxAreas=1;f.state.badReadback=true;let result=await f.run();assert.equal(result.ready,0);assert.equal(result.errors.length,1);assert.equal((await readItemIndexThreadDirectory(f.env)).Lost.threadReady,false);
 const ids=f.state.messages.get(f.state.threads[0].id).map(m=>m.id);f.state.badReadback=false;f.state.now+=60001;result=await f.run();assert.equal(result.ready,1);const verified=f.state.messages.get(f.state.threads[0].id);assert.deepEqual(verified.slice(0,ids.length).map(m=>m.id),ids);assert.equal(verified.length,2);f.sql.close();
});

test('Discord 429 imposes a publisher-wide cooldown and an active lease prevents concurrent writes',async()=>{
 const f=fixture();f.state.rateLimit=true;await f.run();let count=f.state.calls.length;f.state.now+=60000;await f.run();assert.equal(f.state.calls.length,count);
 f.state.now+=60001;f.sql.prepare('UPDATE item_index_thread_job SET lease_token=?,lease_until=? WHERE id=1').run('other',f.state.now+60000);await f.run();assert.equal(f.state.calls.length,count);
 f.state.now+=60001;assert.equal((await f.run()).ready,2);f.sql.close();
});

test('directory reads safely before initialization',async()=>{
 const f=fixture();assert.deepEqual(await readItemIndexThreadDirectory(f.env),{});assert.equal((await enrichItemIndexManifest(f.env,f.manifest)).threadsReady,0);f.sql.close();
});


test('a removed middle table chunk recreates only the missing suffix in correct order',async()=>{
 const f=fixture();f.options.maxAreas=1;await f.run();const thread=f.state.threads[0],old=f.state.messages.get(thread.id).map(m=>m.id);
 f.state.messages.get(thread.id).splice(0,1);f.manifest.checkedAt=new Date(BASE+3600000).toISOString();f.manifest.snapshot_id='b'.repeat(64);f.state.version=2;f.state.now+=3600000;
 const result=await f.run();assert.equal(result.ready,1);const messages=f.state.messages.get(thread.id);assert.equal(messages.length,2);assert.ok(messages.every(m=>!old.includes(m.id)));assert.match(messages[0].embeds[0].description,/Chunk 0/);assert.match(messages[1].embeds[0].description,/Chunk 1/);f.sql.close();
});

test('a twelve-message collection finishes in bounded batches without rereading verified continuations',async()=>{
 const f=fixture();largeCollection(f);let result,completed=false,sawPartial=false,sawVerifiedPrefix=false;
 for(let batch=0;batch<12;batch++){
  const oldRow=f.sql.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='item_index_threads'").get()
   ?f.sql.prepare("SELECT message_state FROM item_index_threads WHERE section_id='Lost'").get():null;
  const previous=(oldRow?JSON.parse(oldRow.message_state):[]).filter(m=>m.id&&m.verifiedHash&&m.verifiedAt).map(m=>m.id);
  if(previous.length)sawVerifiedPrefix=true;
  const before=f.state.calls.length;result=await f.run();const calls=f.state.calls.slice(before);
  assert.ok(calls.length<=12,'Exceeded the per-batch Discord request cap');assert.deepEqual(result.errors,[]);
  const thread=f.state.threads[0],messages=f.state.messages.get(thread.id),endpoints=new Set([messages[0]?.id,messages[11]?.id]);
  for(const id of previous)if(calls.some(c=>c.method==='GET'&&c.path==='/channels/'+thread.id+'/messages/'+id)){
   assert.equal(result.ready,1,'A verified prefix was reread before final completion');assert.ok(endpoints.has(id),'A verified continuation was reread');
  }
  if(result.ready===1){completed=true;break;}
  sawPartial=true;const row=f.sql.prepare("SELECT status,next_attempt,last_error FROM item_index_threads WHERE section_id='Lost'").get();
  assert.equal(row.status,'publishing');assert.equal(row.next_attempt,0);assert.equal(row.last_error,null);
 }
 assert.ok(sawPartial);assert.ok(sawVerifiedPrefix,'Verified per-message progress was not persisted');assert.ok(completed,'Collection failed to advance across bounded batches');assert.equal(f.state.threads.length,1);
 const messages=f.state.messages.get(f.state.threads[0].id);assert.equal(messages.length,12);assert.equal(new Set(messages.map(m=>m.id)).size,12);
 assert.deepEqual(messages.map(m=>m.embeds[0].description),Array.from({length:12},(_,n)=>'Chunk '+n+' $1'));f.sql.close();
});

test('expanding an existing collection from two messages to twelve keeps its IDs and remains accessible while publishing',async()=>{
 const f=fixture();f.manifest.sections=f.manifest.sections.filter(s=>s.id==='Lost');await f.run();
 const threadId=f.state.threads[0].id,oldIds=f.state.messages.get(threadId).map(m=>m.id);
 largeCollection(f);f.options.renderRevision='expanded-image-layout';
 let completed=false;
 for(let batch=0;batch<12;batch++){
  const before=f.state.calls.length,result=await f.run();assert.ok(f.state.calls.length-before<=12);assert.deepEqual(result.errors,[]);
  const directory=await readItemIndexThreadDirectory(f.env);assert.equal(directory.Lost.threadReady,true);assert.equal(directory.Lost.threadId,threadId);assert.ok(directory.Lost.threadUrl.endsWith('/'+oldIds[0]));
  assert.deepEqual(f.state.messages.get(threadId).slice(0,2).map(m=>m.id),oldIds);
  if(directory.Lost.threadStatus==='ready'){completed=true;break;}
 }
 assert.ok(completed);assert.equal(f.state.threads.length,1);assert.equal(f.state.messages.get(threadId).length,12);f.sql.close();
});

test('hourly checkedAt changes during a partial publish do not starve continuation messages',async()=>{
 const f=fixture();largeCollection(f,{timestamps:true});const snapshot=f.manifest.snapshot_id;let completed=false;
 for(let batch=0;batch<20;batch++){
  f.state.now+=3600000;f.manifest.checkedAt=new Date(f.state.now).toISOString();
  const before=f.state.calls.length,result=await f.run();assert.ok(f.state.calls.length-before<=12);assert.deepEqual(result.errors,[]);
  assert.equal(f.manifest.snapshot_id,snapshot);
  if(result.ready===1){completed=true;break;}
 }
 assert.ok(completed,'Changing only the check timestamp prevented continuation progress');
 const messages=f.state.messages.get(f.state.threads[0].id);assert.equal(messages.length,12);assert.equal(messages[0].content,'Wiki checked '+f.manifest.checkedAt);
 assert.ok(messages.slice(1).every(m=>m.content===''));assert.equal(f.state.calls.filter(c=>c.method==='POST'&&c.path.endsWith('/messages')).length,12);f.sql.close();
});

test('a shared request budget exhausted after POST resumes verification without duplicate messages',async()=>{
 const f=fixture();largeCollection(f);f.options.maxRequests=24;
 const api=f.options.discordApi;let limited=true,exhausted=false;
 f.options.discordApi=async(...args)=>{
  if(limited&&exhausted)throw Error('Item index request budget reached; continuing next update');
  const result=await api(...args);
  if(limited&&args[2]==='POST'&&args[1].endsWith('/messages'))exhausted=true;
  return result;
 };
 const first=await f.run();assert.deepEqual(first.errors,[]);assert.equal(first.ready,0);
 const threadId=f.state.threads[0].id,firstId=f.state.messages.get(threadId)[0].id;
 assert.equal(f.state.messages.get(threadId).length,1);
 let row=f.sql.prepare("SELECT status,next_attempt,last_error FROM item_index_threads WHERE section_id='Lost'").get();assert.equal(row.status,'publishing');assert.equal(row.next_attempt,0);assert.equal(row.last_error,null);
 limited=false;let completed=false;
 for(let batch=0;batch<8;batch++){
  const before=f.state.calls.length,result=await f.run();assert.ok(f.state.calls.length-before<=24);assert.deepEqual(result.errors,[]);
  if(result.ready===1){completed=true;break;}
 }
 assert.ok(completed);assert.equal(f.state.threads.length,1);assert.equal(f.state.messages.get(threadId).length,12);assert.equal(f.state.messages.get(threadId)[0].id,firstId);
 assert.equal(f.state.calls.filter(c=>c.method==='POST'&&c.path.endsWith('/messages')).length,12);f.sql.close();
});

test('an intermediate message must pass explicit readback before the whole collection is ready',async()=>{
 const f=fixture();largeCollection(f);f.options.maxRequests=100;
 const api=f.options.discordApi;let corrupt=true;
 f.options.discordApi=async(...args)=>{
  const result=await api(...args);
  if(corrupt&&(args[2]||'GET')==='GET'&&/^\/channels\/\d+\/messages\/\d+$/.test(args[1])&&result.data?.embeds?.[0]?.description==='Chunk 4 $1')result.data.embeds[0].description='Unexpected middle table content';
  return result;
 };
 const failed=await f.run();assert.equal(failed.ready,0);assert.equal(failed.errors.length,1);
 const threadId=f.state.threads[0].id,ids=f.state.messages.get(threadId).map(m=>m.id);
 assert.equal((await readItemIndexThreadDirectory(f.env)).Lost.threadReady,false);
 corrupt=false;f.state.now+=60001;const recovered=await f.run();assert.deepEqual(recovered.errors,[]);assert.equal(recovered.ready,1);
 assert.deepEqual(f.state.messages.get(threadId).slice(0,ids.length).map(m=>m.id),ids);assert.equal(f.state.messages.get(threadId).length,12);f.sql.close();
});

test('explicit collection priorities override category order without republishing an already finished collection',async()=>{
 const f=fixture();f.options.priorityIds=['Junk_Yard'];f.options.maxAreas=1;
 assert.equal((await f.run()).ready,1);assert.equal(f.state.threads[0].name,'📚 Junk Yard');
 assert.equal((await f.run()).ready,2);assert.equal(f.state.threads[1].name,'📚 Lost');assert.equal(f.state.threads.length,2);f.sql.close();
});

test('verified message state records thumbnail totals and Discord-resolved picture dimensions',async()=>{
 const f=fixture();f.manifest.sections=f.manifest.sections.filter(s=>s.id==='Lost');
 f.options.buildMessages=area=>[{embeds:[
  {title:area.name,description:'First item',thumbnail:{url:'https://wiki.test/first.png'}},
  {description:'Second item',thumbnail:{url:'https://wiki.test/second.png'}},
  {description:'Item without a thumbnail'}
 ],components:[],allowed_mentions:{parse:[]}}];
 const api=f.options.discordApi;
 f.options.discordApi=async(...args)=>{
  const result=await api(...args);
  if((args[2]||'GET')==='GET'&&/^\/channels\/\d+\/messages\/\d+$/.test(args[1])&&result.data?.embeds?.[0]?.thumbnail)Object.assign(result.data.embeds[0].thumbnail,{width:32,height:24,proxy_url:'https://images.discord.test/first.png'});
  return result;
 };
 const result=await f.run();assert.deepEqual(result.errors,[]);assert.equal(result.ready,1);
 const state=JSON.parse(f.sql.prepare("SELECT message_state FROM item_index_threads WHERE section_id='Lost'").get().message_state)[0];
 assert.equal(state.pictureCount,2);assert.equal(state.resolvedPictures,1);assert.equal(state.verifiedSnapshot,f.manifest.snapshot_id);assert.equal(state.verifiedRevision,f.options.renderRevision);assert.ok(state.verifiedAt);assert.ok(state.verifiedHash);f.sql.close();
});

test('a long missing-middle suffix is repaired across small budgets without revisiting deleted tail messages',async()=>{
 const f=fixture();largeCollection(f);f.options.maxRequests=100;assert.equal((await f.run()).ready,1);
 const threadId=f.state.threads[0].id,original=f.state.messages.get(threadId).map(m=>m.id),missing=4;
 f.state.messages.get(threadId).splice(missing,1);f.state.version=2;f.manifest.snapshot_id='b'.repeat(64);f.options.maxRequests=12;
 const repairStart=f.state.calls.length;let completed=false,partialBatches=0;
 for(let batch=0;batch<20;batch++){
  const before=f.state.calls.length,result=await f.run();assert.ok(f.state.calls.length-before<=12);assert.deepEqual(result.errors,[]);
  const directory=await readItemIndexThreadDirectory(f.env);assert.equal(directory.Lost.threadReady,true);assert.equal(directory.Lost.threadId,threadId);
  if(directory.Lost.threadStatus==='ready'){completed=true;break;}
  partialBatches++;
 }
 assert.ok(completed,'The deleted suffix failed to make resumable progress');assert.ok(partialBatches>=2,'The repair did not exercise multiple bounded batches');
 const messages=f.state.messages.get(threadId);assert.equal(messages.length,12);assert.deepEqual(messages.slice(0,missing).map(m=>m.id),original.slice(0,missing));
 assert.ok(messages.slice(missing).every(m=>!original.includes(m.id)));assert.deepEqual(messages.map(m=>m.embeds[0].description),Array.from({length:12},(_,n)=>'Chunk '+n+' $2'));
 const repairCalls=f.state.calls.slice(repairStart);
 for(const id of original.slice(missing+1)){
  const path='/channels/'+threadId+'/messages/'+id;assert.equal(repairCalls.filter(c=>c.path===path&&c.method==='DELETE').length,1);assert.equal(repairCalls.filter(c=>c.path===path&&c.method==='GET').length,1);
 }
 assert.equal(f.state.threads.length,1);f.sql.close();
});

test('unresolved pictures get a delayed read-only audit after thirty seconds',async()=>{
 const f=pictureCollection({chunks:3});assert.equal((await f.run()).ready,1);
 assert.ok(f.messageState().every(m=>m.pictureCount===1&&m.resolvedPictures===0&&!m.pictureAuditAt));
 const verifiedAt=f.messageState().map(m=>m.verifiedAt);
 const before=f.state.calls.length;f.state.now+=29000;await f.run();assert.equal(f.state.calls.length,before);
 f.state.pictureDimensions=true;f.state.now+=2000;const result=await f.run();assert.equal(result.ready,1);assert.deepEqual(result.errors,[]);
 const calls=f.state.calls.slice(before);assert.equal(calls.length,1);assert.ok(calls.every(c=>c.method==='GET'&&/^\/channels\/\d+\/messages\?limit=100$/.test(c.path)));
 assert.ok(f.messageState().every(m=>m.pictureCount===1&&m.resolvedPictures===1&&m.pictureAuditAt&&!m.pictureAuditError));
 assert.deepEqual(f.messageState().map(m=>m.verifiedAt),verifiedAt);
 const directory=await readItemIndexThreadDirectory(f.env);assert.equal(directory.Lost.threadReady,true);assert.equal(directory.Lost.threadStatus,'ready');f.sql.close();
});

test('missing picture dimensions retain ready status and are audited at most once every five minutes',async()=>{
 const f=pictureCollection({chunks:2});await f.run();f.state.now+=31000;
 const before=f.state.calls.length;await f.run();assert.equal(f.state.calls.length-before,1);const audited=f.state.calls.length;
 assert.ok(f.messageState().every(m=>m.pictureAuditAt&&m.resolvedPictures===0));
 f.state.now+=60000;await f.run();assert.equal(f.state.calls.length,audited);
 f.state.now+=240001;await f.run();assert.equal(f.state.calls.length-audited,1);
 assert.ok(f.state.calls.slice(before).every(c=>c.method==='GET'));const directory=await readItemIndexThreadDirectory(f.env);assert.equal(directory.Lost.threadStatus,'ready');assert.equal(directory.Lost.threadReady,true);f.sql.close();
});

test('picture audits wait until every collection is ready for the current snapshot, renderer and check time',async()=>{
 const f=pictureCollection({allSections:true});assert.equal((await f.run()).ready,2);f.state.now+=31000;f.options.maxAreas=0;
 const row=f.sql.prepare("SELECT * FROM item_index_threads WHERE section_id='Junk_Yard'").get(),before=f.state.calls.length;
 for(const changes of [{status:'publishing'},{render_revision:'old-layout'},{snapshot_id:'old-snapshot'},{checked_at:'2025-01-01T00:00:00Z'}]){
  const changed={...row,...changes};f.sql.prepare("UPDATE item_index_threads SET status=?,render_revision=?,snapshot_id=?,checked_at=? WHERE section_id='Junk_Yard'").run(changed.status,changed.render_revision,changed.snapshot_id,changed.checked_at);
  await f.run();assert.equal(f.state.calls.length,before,'Audit ran while a collection was stale');assert.ok(f.messageState().every(m=>!m.pictureAuditAt));
 }
 f.sql.prepare("UPDATE item_index_threads SET status=?,render_revision=?,snapshot_id=?,checked_at=? WHERE section_id='Junk_Yard'").run(row.status,row.render_revision,row.snapshot_id,row.checked_at);
 await f.run();assert.equal(f.state.calls.length-before,2);f.sql.close();
});

test('maxPictureAudits bounds read-only work and lets later unresolved messages advance',async()=>{
 const f=pictureCollection({chunks:5});await f.run();f.state.now+=31000;f.options.maxPictureAudits=2;
 for(const expected of [2,4,5]){
  const before=f.state.calls.length;const result=await f.run();assert.equal(result.ready,1);assert.equal(f.state.calls.length-before,1);assert.ok(f.state.calls.slice(before).every(c=>c.method==='GET'));assert.equal(f.messageState().filter(m=>m.pictureAuditAt).length,expected);
 }
 assert.equal(f.messageState().filter(m=>m.pictureAuditAt).length,5);assert.ok(f.messageState().every(m=>m.resolvedPictures===0));f.sql.close();
});

test('maxPictureAuditCollections caps grouped history reads across collections',async()=>{
 const f=pictureCollection({allSections:true});await f.run();f.state.now+=31000;f.options.maxPictureAuditCollections=1;
 for(const expected of [1,2]){
  const before=f.state.calls.length;await f.run();assert.equal(f.state.calls.length-before,1);
  assert.equal([...f.messageState('Lost'),...f.messageState('Junk_Yard')].filter(m=>m.pictureAuditAt).length,expected);
 }
 f.sql.close();
});

test('bad picture-audit metadata records an audit error without changing collection readiness',async()=>{
 for(const fault of [
  ()=>({status:404,data:{code:10008}}),
  result=>{result.data.author.id='1563150574805983253';return result;},
  result=>{result.data.channel_id=PARENT;return result;},
  result=>{result.data.embeds[0].description='Changed table content';return result;}
 ]){
  const f=pictureCollection();await f.run();const original=structuredClone([...f.state.messages]);f.state.now+=31000;f.state.auditFault=fault;
  const before=f.state.calls.length;await f.run();assert.equal(f.state.calls.length-before,1);assert.ok(f.messageState()[0].pictureAuditError);assert.ok(f.messageState()[0].pictureAuditAt);
  const row=f.sql.prepare("SELECT status,last_error FROM item_index_threads WHERE section_id='Lost'").get();assert.equal(row.status,'ready');assert.equal(row.last_error,null);assert.equal((await readItemIndexThreadDirectory(f.env)).Lost.threadReady,true);
  assert.deepEqual([...f.state.messages],original);const audited=f.state.calls.length;f.state.now+=60000;await f.run();assert.equal(f.state.calls.length,audited);f.sql.close();
 }
});

test('grouped picture audit ignores unrelated history and reads a missing recorded ID directly',async()=>{
 const f=pictureCollection({chunks:2});await f.run();f.state.now+=31000;f.state.pictureDimensions=true;
 const threadId=f.state.threads[0].id,missingId=f.messageState()[0].id,unrelatedId='799999999999999999';
 const api=f.options.discordApi;
 f.options.discordApi=async(...args)=>{
  const result=await api(...args);
  if(args[1]==='/channels/'+threadId+'/messages?limit=100')result.data=[...result.data.filter(m=>m.id!==missingId),{id:unrelatedId,channel_id:threadId,author:{id:'1563150574805983253'},embeds:[{thumbnail:{url:'https://wiki.test/unrelated.png',width:12,height:12}}]}];
  return result;
 };
 const before=f.state.calls.length;await f.run();const calls=f.state.calls.slice(before);
 assert.equal(calls.length,2);assert.ok(calls.every(c=>c.method==='GET'));assert.ok(calls.some(c=>c.path==='/channels/'+threadId+'/messages/'+missingId));assert.ok(calls.every(c=>!c.path.endsWith('/'+unrelatedId)));
 assert.ok(f.messageState().every(m=>m.resolvedPictures===1&&m.pictureAuditAt&&!m.pictureAuditError));assert.equal((await readItemIndexThreadDirectory(f.env)).Lost.threadStatus,'ready');f.sql.close();
});

test('a current directory with no picture audits due performs zero logical writes',async()=>{
 const f=fixture();await f.run();
 const before=f.sql.prepare('SELECT total_changes() AS n').get().n;
 for(let n=0;n<5;n++){f.state.now+=60000;assert.equal((await f.run()).ready,2);}
 assert.equal(f.sql.prepare('SELECT total_changes() AS n').get().n,before);
 f.sql.close();
});

test('read-only hourly verification batches checkpoints without skipping message readbacks',async()=>{
 const f=fixture();largeCollection(f,{chunks:12,timestamps:true});f.options.maxRequests=100;
 assert.equal((await f.run()).ready,1);
 f.state.now+=3600000;f.manifest.checkedAt=new Date(f.state.now).toISOString();
 const before=f.sql.prepare('SELECT total_changes() AS n').get().n,calls=f.state.calls.length;
 assert.equal((await f.run()).ready,1);
 const changes=f.sql.prepare('SELECT total_changes() AS n').get().n-before;
 assert.ok(changes<=10,'Hourly refresh wrote '+changes+' rows');
 const thread=f.state.threads[0],messages=f.state.messages.get(thread.id);
 for(const message of messages)assert.ok(f.state.calls.slice(calls).some(c=>c.method==='GET'&&c.path==='/channels/'+thread.id+'/messages/'+message.id));
 assert.ok(JSON.parse(f.sql.prepare('SELECT message_state FROM item_index_threads').get().message_state).every(m=>m.verifiedAt===new Date(f.state.now).toISOString()));
 f.sql.close();
});
