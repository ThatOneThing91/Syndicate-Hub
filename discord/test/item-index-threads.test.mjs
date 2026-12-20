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
 const ids=f.state.messages.get(f.state.threads[0].id).map(m=>m.id);f.state.badReadback=false;f.state.now+=60001;result=await f.run();assert.equal(result.ready,1);assert.deepEqual(f.state.messages.get(f.state.threads[0].id).map(m=>m.id),ids);f.sql.close();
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
