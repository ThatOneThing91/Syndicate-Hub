import { readItemIndex, readItemIndexArea } from './item-index-service.mjs';
import { buildAreaThreadMessages, TABLE_RENDER_REVISION } from './item-index-tables.mjs';

const MINUTE=60_000;
const safeId=value=>/^\d{15,22}$/.test(String(value||''));
const digest=async value=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value)))].map(x=>x.toString(16).padStart(2,'0')).join('');
const threadName=section=>'📚 '+String(section.name||section.id).replace(/[\r\n\t]/g,' ').slice(0,94);
function contains(actual,expected){
 if(Array.isArray(expected))return Array.isArray(actual)&&actual.length===expected.length&&expected.every((value,n)=>contains(actual[n],value));
 if(expected&&typeof expected==='object')return !!actual&&Object.entries(expected).every(([key,value])=>contains(actual[key],value));
 return actual===expected;
}
const matches=(message,body)=>String(message?.content||'')===String(body?.content||'')&&contains(message?.embeds||[],body?.embeds||[])&&contains(message?.components||[],body?.components||[]);
const owns=(message,app)=>String(message?.author?.id||'')===String(app);

export async function ensureItemIndexThreadTables(env){
 await env.DB.prepare(`CREATE TABLE IF NOT EXISTS item_index_threads(
  section_id TEXT PRIMARY KEY,guild_id TEXT NOT NULL,parent_id TEXT NOT NULL,
  thread_id TEXT,thread_name TEXT NOT NULL,message_state TEXT NOT NULL DEFAULT '[]',
  source_hash TEXT,snapshot_id TEXT,checked_at TEXT,render_revision TEXT,
  status TEXT NOT NULL DEFAULT 'pending',last_error TEXT,next_attempt INTEGER NOT NULL DEFAULT 0,
  create_attempted INTEGER NOT NULL DEFAULT 0,verified_at TEXT,updated_at TEXT NOT NULL
 )`).run();
 await env.DB.prepare(`CREATE TABLE IF NOT EXISTS item_index_thread_job(
  id INTEGER PRIMARY KEY CHECK(id=1),lease_token TEXT,lease_until INTEGER NOT NULL DEFAULT 0,
  cooldown_until INTEGER NOT NULL DEFAULT 0
 )`).run();
 await env.DB.prepare('INSERT OR IGNORE INTO item_index_thread_job(id) VALUES(1)').run();
}

export async function readItemIndexThreadDirectory(env){
 let rows;
 try{rows=(await env.DB.prepare('SELECT * FROM item_index_threads').all()).results||[];}
 catch(error){if(/no such table.*item_index_threads/i.test(String(error)))return {};throw error;}
 return Object.fromEntries(rows.map(row=>{
  const messages=JSON.parse(row.message_state||'[]'),firstId=messages[0]?.id;
  return [row.section_id,{threadId:row.thread_id||null,threadName:row.thread_name,threadStatus:row.status,
   threadReady:!!(row.thread_id&&row.verified_at),threadUrl:row.thread_id&&row.verified_at?'https://discord.com/channels/'+row.guild_id+'/'+row.thread_id+(firstId?'/'+firstId:''):null,
   firstMessageId:firstId||null,messageIds:messages.map(m=>m.id).filter(Boolean),verifiedAt:row.verified_at,
   snapshotId:row.snapshot_id,lastError:row.last_error,nextAttempt:row.next_attempt}];
 }));
}

export async function enrichItemIndexManifest(env,manifest){
 if(!manifest)return manifest;
 const directory=await readItemIndexThreadDirectory(env);
 const sections=manifest.sections.map(section=>({...section,...(directory[section.id]||{threadId:null,threadStatus:'pending',threadReady:false,threadUrl:null})}));
 return {...manifest,sections,threadsReady:sections.filter(s=>s.threadReady).length,threadsTotal:sections.length};
}

class ThreadFailure extends Error{
 constructor(action,result){super(action+' HTTP '+result.status+(result.data?.code?' (Discord '+result.data.code+')':''));this.status=result.status;this.retryAfter=result.status===429?Math.max(1000,Math.ceil(Number(result.data?.retry_after||result.retryAfter||60)*1000)):MINUTE;}
}

function makeAPI(env,options,deadline,budget){
 return async(path,method='GET',body)=>{
  if(Date.now()>=deadline||budget.remaining--<=0)throw Error('Thread publisher work budget reached');
  const result=await options.discordApi(env,path,method,body,AbortSignal.timeout(Math.max(1,Math.min(8000,deadline-Date.now()))));
  if(![200,201,204].includes(result.status))throw new ThreadFailure(method+' '+path,result);
  return result.data;
 };
}

async function findThread(call,options,parentId,name){
 const active=await call('/guilds/'+options.guildId+'/threads/active');
 const eligible=t=>t.type===11&&String(t.parent_id)===String(parentId)&&String(t.owner_id)===String(options.applicationId)&&t.name===name;
 const found=(active?.threads||[]).filter(eligible);
 if(found.length>1)throw Error('More than one existing index thread matches this collection');
 if(found.length)return found[0];
 let before='';
 for(let page=0;page<10;page++){
  const data=await call('/channels/'+parentId+'/threads/archived/public?limit=100'+(before?'&before='+encodeURIComponent(before):''));
  const matches=(data?.threads||[]).filter(eligible);
  if(matches.length>1)throw Error('More than one archived index thread matches this collection');
  if(matches.length)return matches[0];
  if(!data?.has_more)return null;
  const last=data.threads?.at(-1)?.thread_metadata?.archive_timestamp;
  if(!last||last===before)throw Error('Archived index thread listing did not advance');
  before=last;
 }
 throw Error('Archived thread search incomplete; refusing a duplicate collection');
}

async function publishArea(env,options,manifest,section,row,call){
 const area=await options.readArea(env,section.id,manifest.snapshot_id);
 if(!area?.items?.length)throw Error('Collection snapshot is unavailable');
 const desired=options.buildMessages(area,{checkedAt:manifest.checkedAt,lastError:manifest.lastError,revision:area.sourceRevision??manifest.revision,manifest,supplementalTables:manifest.supplementalTables});
 if(!Array.isArray(desired)||!desired.length||desired.length>50)throw Error('Collection did not render a supported complete table');
 for(const body of desired){body.allowed_mentions={parse:[]};}
 const desiredHash=await digest(JSON.stringify(desired));
 const now=options.now(),stamp=new Date(now).toISOString();
 const complete=async()=>env.DB.prepare(`UPDATE item_index_threads SET source_hash=?,snapshot_id=?,checked_at=?,render_revision=?,
  status='ready',last_error=NULL,next_attempt=0,verified_at=?,updated_at=? WHERE section_id=?`)
  .bind(desiredHash,manifest.snapshot_id,manifest.checkedAt||null,options.renderRevision,stamp,stamp,section.id).run();
 if(row.source_hash===desiredHash&&row.verified_at&&row.status==='ready'){await complete();return false;}
 let thread=null;
 if(row.thread_id){
  try{thread=await call('/channels/'+row.thread_id);}
  catch(error){if(error instanceof ThreadFailure&&error.status===404){
   await env.DB.prepare("UPDATE item_index_threads SET thread_id=NULL,message_state='[]',verified_at=NULL,source_hash=NULL,create_attempted=0 WHERE section_id=?").bind(section.id).run();
   row={...row,thread_id:null,message_state:'[]',verified_at:null,source_hash:null,create_attempted:0};
  }else throw error;}
 }
 if(!thread){
  thread=await findThread(call,options,manifest.channelId,row.thread_name);
  if(!thread){
   await env.DB.prepare("UPDATE item_index_threads SET create_attempted=?,status='publishing',updated_at=? WHERE section_id=?").bind(now,stamp,section.id).run();
   thread=await call('/channels/'+manifest.channelId+'/threads','POST',{name:row.thread_name,type:11,auto_archive_duration:1440});
  }
  if(!safeId(thread?.id))throw Error('Discord did not return an index thread ID');
  await env.DB.prepare('UPDATE item_index_threads SET thread_id=?,updated_at=? WHERE section_id=?').bind(thread.id,stamp,section.id).run();
 }
 if(thread.type!==11||String(thread.parent_id)!==String(manifest.channelId)||String(thread.owner_id)!==String(options.applicationId)||(thread.guild_id&&String(thread.guild_id)!==String(options.guildId)))throw Error('Index thread identity does not match this bot and channel');
 if(thread.thread_metadata?.archived)thread=await call('/channels/'+thread.id,'PATCH',{archived:false});
 if(thread.name!==row.thread_name)thread=await call('/channels/'+thread.id,'PATCH',{name:row.thread_name});
 let messages=JSON.parse(row.message_state||'[]');
 const save=async()=>env.DB.prepare('UPDATE item_index_threads SET message_state=?,updated_at=? WHERE section_id=?').bind(JSON.stringify(messages),new Date(options.now()).toISOString(),section.id).run();
 let history=null;
 const recent=async()=>history||(history=await call('/channels/'+thread.id+'/messages?limit=100'));
 await env.DB.prepare("UPDATE item_index_threads SET status='publishing',updated_at=? WHERE section_id=?").bind(stamp,section.id).run();
 for(let slot=0;slot<desired.length;slot++){
  const body=desired[slot],hash=await digest(JSON.stringify(body));
  let item=messages[slot]||{id:null,hash:null,pendingBody:null,nonce:'idx-'+crypto.randomUUID().replaceAll('-','').slice(0,20)};
  messages[slot]=item;
  let message=null;
  if(item.id){
   try{message=await call('/channels/'+thread.id+'/messages/'+item.id);}
   catch(error){if(!(error instanceof ThreadFailure&&error.status===404))throw error;}
   if(message&&!owns(message,options.applicationId))throw Error('Recorded table message belongs to another author');
   if(!message){
    // Recreate the missing suffix in collection order instead of appending a
    // replacement middle chunk after the end of the table.
    for(let n=slot+1;n<messages.length;n++)if(messages[n]?.id){
     try{const old=await call('/channels/'+thread.id+'/messages/'+messages[n].id);if(!owns(old,options.applicationId))throw Error('Table suffix belongs to another author');await call('/channels/'+thread.id+'/messages/'+messages[n].id,'DELETE');}
     catch(error){if(!(error instanceof ThreadFailure&&error.status===404))throw error;}
    }
    messages=messages.slice(0,slot);item={id:null,hash:null,pendingBody:null,nonce:'idx-'+crypto.randomUUID().replaceAll('-','').slice(0,20)};messages[slot]=item;await save();
   }
  }
  if(!message&&item.pendingBody){
   const entries=await recent();
   const found=entries.filter(m=>owns(m,options.applicationId)&&matches(m,item.pendingBody));
   if(found.length>1)throw Error('Ambiguous table-message recovery');
   if(found.length)message=found[0];
   else if(entries.length>=100)throw Error('Table-message recovery history is incomplete');
   if(message){item.id=message.id;await save();}
  }
  if(!message){
   item.pendingBody=body;await save();
   message=await call('/channels/'+thread.id+'/messages','POST',{...body,nonce:item.nonce,enforce_nonce:true});
   if(!safeId(message?.id)||!owns(message,options.applicationId))throw Error('Discord did not confirm the new table message');
   item.id=message.id;await save();history=null;
  }
  if(!matches(message,body))message=await call('/channels/'+thread.id+'/messages/'+item.id,'PATCH',body);
  if(!owns(message,options.applicationId)||!matches(message,body))throw Error('Table message response does not match the rendered rows');
  item.id=message.id;item.hash=hash;item.pendingBody=null;await save();
 }
 for(let slot=desired.length;slot<messages.length;slot++)if(messages[slot]?.id){
  try{const old=await call('/channels/'+thread.id+'/messages/'+messages[slot].id);if(!owns(old,options.applicationId))throw Error('Obsolete table message belongs to another author');await call('/channels/'+thread.id+'/messages/'+messages[slot].id,'DELETE');}
  catch(error){if(!(error instanceof ThreadFailure&&error.status===404))throw error;}
 }
 messages=messages.slice(0,desired.length);await save();
 for(const slot of new Set([0,desired.length-1])){
  const verified=await call('/channels/'+thread.id+'/messages/'+messages[slot].id);
  if(!owns(verified,options.applicationId)||!matches(verified,desired[slot]))throw Error('Table readback did not match the first or final rows');
 }
 await complete();return true;
}

export async function maintainItemIndexThreads(env,configuration={}){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return {processed:0,ready:0,total:0,errors:[],directoryChanged:false};
 const options={now:()=>Date.now(),readManifest:readItemIndex,readArea:readItemIndexArea,buildMessages:buildAreaThreadMessages,
  renderRevision:TABLE_RENDER_REVISION,maxAreas:10,maxRequests:100,maxMillis:55_000,...configuration};
 if(typeof options.discordApi!=='function'||!safeId(options.guildId)||!safeId(options.applicationId))throw Error('Thread publisher requires its Discord bot and server context');
 const manifest=options.manifest||await options.readManifest(env);
 if(!manifest?.channelId||!manifest?.sections?.length)return {processed:0,ready:0,total:0,errors:[],directoryChanged:false};
 await ensureItemIndexThreadTables(env);
 const now=options.now(),token=crypto.randomUUID();
 const claim=await env.DB.prepare('UPDATE item_index_thread_job SET lease_token=?,lease_until=? WHERE id=1 AND lease_until<=? AND cooldown_until<=?').bind(token,now+300_000,now,now).run();
 if(!Number(claim.meta?.changes||0))return {processed:0,ready:Object.values(await readItemIndexThreadDirectory(env)).filter(r=>r.threadReady).length,total:manifest.sections.length,errors:[],directoryChanged:false};
 let processed=0,directoryChanged=false;const errors=[];
 const deadline=Date.now()+Math.max(1000,options.maxMillis),budget={remaining:options.maxRequests};
 const call=makeAPI(env,options,deadline,budget);
 try{
  const priority={'Special Item Sources':0,'Area Items':1,'Limited Items':2,'Admin Event Items':3};
  const sections=[...manifest.sections].sort((a,b)=>(priority[a.group]??4)-(priority[b.group]??4));
  for(const section of sections){
   if(processed>=options.maxAreas||Date.now()>=deadline||budget.remaining<8)break;
   await env.DB.prepare(`INSERT OR IGNORE INTO item_index_threads(section_id,guild_id,parent_id,thread_name,updated_at) VALUES(?,?,?,?,?)`)
    .bind(section.id,options.guildId,manifest.channelId,threadName(section),new Date(now).toISOString()).run();
   const row=await env.DB.prepare('SELECT * FROM item_index_threads WHERE section_id=?').bind(section.id).first();
   const desiredName=threadName(section);
   if(row.thread_name!==desiredName){await env.DB.prepare('UPDATE item_index_threads SET thread_name=? WHERE section_id=?').bind(desiredName,section.id).run();row.thread_name=desiredName;}
   if(String(row.guild_id)!==String(options.guildId)||String(row.parent_id)!==String(manifest.channelId))throw Error('Collection directory belongs to another server/channel');
   if(now<row.next_attempt)continue;
   if(row.status==='ready'&&row.snapshot_id===manifest.snapshot_id&&row.checked_at===(manifest.checkedAt||null)&&row.render_revision===options.renderRevision)continue;
   processed++;
   try{if(await publishArea(env,options,manifest,section,row,call))directoryChanged=true;}
   catch(error){
    const delay=error.retryAfter||MINUTE;
    await env.DB.prepare("UPDATE item_index_threads SET status='error',last_error=?,next_attempt=?,updated_at=? WHERE section_id=?")
     .bind(String(error.message||error).slice(0,500),options.now()+delay,new Date(options.now()).toISOString(),section.id).run();
    errors.push({section:section.id,error:String(error.message||error).slice(0,500)});
    if(error.status===429){await env.DB.prepare('UPDATE item_index_thread_job SET cooldown_until=? WHERE id=1 AND lease_token=?').bind(options.now()+delay,token).run();break;}
    if(Date.now()>=deadline||budget.remaining<8)break;
   }
  }
 }finally{await env.DB.prepare('UPDATE item_index_thread_job SET lease_token=NULL,lease_until=0 WHERE id=1 AND lease_token=?').bind(token).run();}
 const directory=await readItemIndexThreadDirectory(env);
 return {processed,ready:manifest.sections.filter(s=>directory[s.id]?.threadReady).length,total:manifest.sections.length,errors,directoryChanged};
}
