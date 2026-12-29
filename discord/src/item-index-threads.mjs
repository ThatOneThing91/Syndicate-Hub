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
const budgetYield=error=>['Thread publisher work budget reached','Item index request budget reached; continuing next update'].includes(String(error?.message||error));

function makeAPI(env,options,deadline,budget){
 const reserve=count=>{
  const shared=typeof options.discordApi.remainingRequests==='function'?options.discordApi.remainingRequests():Infinity;
  if(Date.now()>=deadline||Math.min(budget.remaining,shared)<count)throw Error('Thread publisher work budget reached');
 };
 const call=async(path,method='GET',body)=>{
  reserve(1);budget.remaining--;
  let result;
  try{result=await options.discordApi(env,path,method,body,AbortSignal.timeout(Math.max(1,Math.min(8000,deadline-Date.now()))));}
  catch(error){
   if(Date.now()>=deadline&&['TimeoutError','AbortError'].includes(error?.name))throw Error('Thread publisher work budget reached');
   throw error;
  }
  if(![200,201,204].includes(result.status))throw new ThreadFailure(method+' '+path,result);
  return result.data;
 };
 call.reserve=reserve;
 return call;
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
 if(row.status==='ready'){
  // A new refresh of a completed collection checks even unchanged messages
  // once, so externally removed middle messages are still detected. A partial
  // refresh keeps these per-message marks across later cron invocations.
  const previous=JSON.parse(row.message_state||'[]');
  for(const item of previous)item.verifiedSnapshot=null;
  row={...row,message_state:JSON.stringify(previous)};
  await env.DB.prepare("UPDATE item_index_threads SET message_state=?,status='publishing',last_error=NULL,next_attempt=0,updated_at=? WHERE section_id=?")
   .bind(row.message_state,stamp,section.id).run();
 }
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
 // Actual Discord mutations and their receipts still checkpoint immediately.
 // Read-only checks checkpoint in groups of four and on every normal/error exit.
 let lastSaved=row.message_state||'[]',readbacks=0;
 const save=async()=>{
  const serialized=JSON.stringify(messages);
  if(serialized!==lastSaved){
   await env.DB.prepare('UPDATE item_index_threads SET message_state=?,updated_at=? WHERE section_id=?').bind(serialized,new Date(options.now()).toISOString(),section.id).run();
   lastSaved=serialized;
  }
  readbacks=0;
 };
 const batchVerify=async()=>{if(++readbacks>=4)await save();};
 const fresh=()=>({id:null,hash:null,pendingBody:null,nonce:'idx-'+crypto.randomUUID().replaceAll('-','').slice(0,20)});
 const verified=(item,hash)=>item.id&&item.verifiedAt&&item.verifiedHash===hash&&item.verifiedSnapshot===manifest.snapshot_id&&item.verifiedRevision===options.renderRevision&&!item.rebuildSuffix&&!item.pendingBody;
 const recordVerification=(item,hash,message)=>{
  item.hash=hash;item.pendingBody=null;item.verifiedHash=hash;item.verifiedSnapshot=manifest.snapshot_id;item.verifiedRevision=options.renderRevision;item.verifiedAt=new Date(options.now()).toISOString();
  const pictures=(message.embeds||[]).filter(embed=>embed.thumbnail?.url);
  item.pictureCount=pictures.length;item.resolvedPictures=pictures.filter(embed=>Number(embed.thumbnail.width)>0&&Number(embed.thumbnail.height)>0).length;item.unresolvedPictures=pictures.filter(embed=>!(Number(embed.thumbnail.width)>0&&Number(embed.thumbnail.height)>0)).map(embed=>({name:embed.title||'',url:embed.thumbnail.url}));
 };
 const deleteRecorded=async item=>{
  call.reserve(2);
  try{const old=await call('/channels/'+thread.id+'/messages/'+item.id);if(!owns(old,options.applicationId))throw Error('Table suffix belongs to another author');await call('/channels/'+thread.id+'/messages/'+item.id,'DELETE');}
  catch(error){if(!(error instanceof ThreadFailure&&error.status===404))throw error;}
  item.id=null;item.hash=null;item.verifiedHash=null;item.verifiedAt=null;item.pendingBody=null;await save();
 };
 let history=null;
 const recent=async()=>history||(history=await call('/channels/'+thread.id+'/messages?limit=100'));
 await env.DB.prepare("UPDATE item_index_threads SET status='publishing',updated_at=? WHERE section_id=?").bind(stamp,section.id).run();
 try{
 for(let slot=0;slot<desired.length;slot++){
  const body=desired[slot],hash=await digest(JSON.stringify(body));
  let item=messages[slot]||fresh();
  messages[slot]=item;
  // Successful readbacks are durable progress for this exact message payload
  // and source snapshot. In particular, a new hourly checkedAt only revisits
  // the introduction; it cannot force every continuation to start over.
  if(verified(item,hash))continue;
  let message=null;
  if(item.id&&!item.rebuildSuffix){
   call.reserve(3); // current message, optional edit, edit readback
   try{message=await call('/channels/'+thread.id+'/messages/'+item.id);}
   catch(error){if(!(error instanceof ThreadFailure&&error.status===404))throw error;}
   if(message&&!owns(message,options.applicationId))throw Error('Recorded table message belongs to another author');
   if(!message){
    item.id=null;item.pendingBody=null;item.rebuildSuffix=true;await save();
   }
  }
  if(item.rebuildSuffix){
   // Persist each removed ID so a long missing-middle repair can span batches
   // without repeatedly re-reading or deleting the already removed tail.
   for(let n=messages.length-1;n>slot;n--)if(messages[n]?.id)await deleteRecorded(messages[n]);
   messages=messages.slice(0,slot);item=fresh();messages[slot]=item;await save();history=null;
  }
  if(!message&&item.pendingBody){
   call.reserve(4); // recovery history, possible create/edit, readback
   const entries=await recent();
   const found=entries.filter(m=>owns(m,options.applicationId)&&matches(m,item.pendingBody));
   if(found.length>1)throw Error('Ambiguous table-message recovery');
   if(found.length)message=found[0];
   else if(entries.length>=100)throw Error('Table-message recovery history is incomplete');
   if(message){item.id=message.id;await save();}
  }
  let wrote=false;
  if(!message){
   call.reserve(2); // create plus its independent readback
   item.pendingBody=body;await save();
   message=await call('/channels/'+thread.id+'/messages','POST',{...body,nonce:item.nonce,enforce_nonce:true});
   if(!safeId(message?.id)||!owns(message,options.applicationId))throw Error('Discord did not confirm the new table message');
   item.id=message.id;await save();history=null;wrote=true;
  }
  if(!matches(message,body)){call.reserve(2);message=await call('/channels/'+thread.id+'/messages/'+item.id,'PATCH',body);wrote=true;}
  if(!owns(message,options.applicationId)||!matches(message,body))throw Error('Table message response does not match the rendered rows');
  if(wrote)message=await call('/channels/'+thread.id+'/messages/'+item.id);
  if(!owns(message,options.applicationId)||!matches(message,body))throw Error('Table message readback does not match the rendered rows');
  item.id=message.id;recordVerification(item,hash,message);if(wrote)await save();else await batchVerify();
 }
 for(let slot=messages.length-1;slot>=desired.length;slot--){
  if(messages[slot]?.id)await deleteRecorded(messages[slot]);
  messages.splice(slot,1);await save();
 }
 messages=messages.slice(0,desired.length);
 call.reserve(new Set([0,desired.length-1]).size);
 for(const slot of new Set([0,desired.length-1])){
  try{
   const message=await call('/channels/'+thread.id+'/messages/'+messages[slot].id);
   if(!owns(message,options.applicationId)||!matches(message,desired[slot]))throw Error('Table readback did not match the first or final rows');
   recordVerification(messages[slot],await digest(JSON.stringify(desired[slot])),message);await batchVerify();
  }catch(error){
   if(!budgetYield(error)){messages[slot].verifiedHash=null;messages[slot].verifiedAt=null;await save();}
   throw error;
  }
 }
 }finally{await save();}
 await complete();return true;
}

async function auditPictures(env,options,manifest,call){
 const report={checked:0,collections:0,pictureCount:0,resolvedPictures:0,errors:[],cooldownUntil:0};
 const rows=(await env.DB.prepare('SELECT * FROM item_index_threads').all()).results||[];
 const bySection=new Map(rows.map(row=>[row.section_id,row]));
 const current=manifest.sections.map(section=>bySection.get(section.id));
 if(current.some(row=>!row||row.status!=='ready'||row.snapshot_id!==manifest.snapshot_id||row.checked_at!==(manifest.checkedAt||null)||row.render_revision!==options.renderRevision))return report;
 const now=options.now(),stamp=new Date(now).toISOString(),groups=[];
 for(const row of current){
  if(String(row.guild_id)!==String(options.guildId)||String(row.parent_id)!==String(manifest.channelId))continue;
  const messages=JSON.parse(row.message_state||'[]');
  const eligible=messages.map((item,slot)=>({item,slot})).filter(({item})=>safeId(item.id)&&Number(item.pictureCount)>Number(item.resolvedPictures||0)&&
   now-Date.parse(item.verifiedAt||'')>=30_000&&(!item.pictureAuditAt||now-Date.parse(item.pictureAuditAt)>=5*MINUTE));
  if(eligible.length)groups.push({row,messages,eligible,oldest:Math.min(...eligible.map(({item})=>Date.parse(item.pictureAuditAt||'')||0))});
 }
 // First audits take priority over retries, so a large directory cannot leave
 // later collections waiting behind repeatedly unresolved early collections.
 groups.sort((a,b)=>a.oldest-b.oldest);
 for(const {row,messages,eligible} of groups){
  if(report.checked>=options.maxPictureAudits||report.collections>=options.maxPictureAuditCollections)break;
  const selected=eligible.sort((a,b)=>(Date.parse(a.item.pictureAuditAt||'')||0)-(Date.parse(b.item.pictureAuditAt||'')||0)).slice(0,options.maxPictureAudits-report.checked);
  let dirty=false;
  const save=async()=>{if(dirty)await env.DB.prepare('UPDATE item_index_threads SET message_state=? WHERE section_id=?').bind(JSON.stringify(messages),row.section_id).run();};
  try{
   call.reserve(1);
   const area=await options.readArea(env,row.section_id,manifest.snapshot_id);
   if(!area)throw Error('Picture audit source snapshot is unavailable');
   const desired=options.buildMessages(area,{checkedAt:manifest.checkedAt,lastError:manifest.lastError,revision:area.sourceRevision??manifest.revision,manifest,supplementalTables:manifest.supplementalTables});
   const history=await call('/channels/'+row.thread_id+'/messages?limit=100');
   if(!Array.isArray(history))throw Error('Picture audit history is not an array');
   report.collections++;
   const byId=new Map(history.map(message=>[String(message.id),message]));
   for(const {item,slot} of selected){
    try{
     const message=byId.get(String(item.id))||await call('/channels/'+row.thread_id+'/messages/'+item.id);
     if(!owns(message,options.applicationId)||String(message.channel_id)!==String(row.thread_id)||String(message.id)!==String(item.id)||!desired[slot]||!matches(message,desired[slot]))throw Error('Picture audit message did not match its recorded collection');
     const pictures=(message.embeds||[]).filter(embed=>embed.thumbnail?.url);
     item.pictureCount=pictures.length;item.resolvedPictures=pictures.filter(embed=>Number(embed.thumbnail.width)>0&&Number(embed.thumbnail.height)>0).length;item.unresolvedPictures=pictures.filter(embed=>!(Number(embed.thumbnail.width)>0&&Number(embed.thumbnail.height)>0)).map(embed=>({name:embed.title||'',url:embed.thumbnail.url}));
     item.pictureAuditError=null;
    }catch(error){
     if(budgetYield(error))throw error;
     item.pictureAuditError=String(error.message||error).slice(0,300);
     report.errors.push({section:row.section_id,messageId:item.id,error:item.pictureAuditError});
     if(error.status===429)report.cooldownUntil=options.now()+error.retryAfter;
    }
    item.pictureAuditAt=stamp;report.checked++;
    report.pictureCount+=Number(item.pictureCount||0);report.resolvedPictures+=Number(item.resolvedPictures||0);
    dirty=true;
    if(report.cooldownUntil)break;
   }
  }catch(error){
   if(budgetYield(error))break;
   const detail=String(error.message||error).slice(0,300);
   for(const {item} of selected)if(item.pictureAuditAt!==stamp){item.pictureAuditAt=stamp;item.pictureAuditError=detail;report.checked++;}
   dirty=true;report.errors.push({section:row.section_id,error:detail});
   if(error.status===429)report.cooldownUntil=options.now()+error.retryAfter;
   break;
  }finally{await save();}
  if(report.cooldownUntil)break;
 }
 return report;
}

export async function maintainItemIndexThreads(env,configuration={}){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return {processed:0,ready:0,total:0,errors:[],directoryChanged:false};
 const options={now:()=>Date.now(),readManifest:readItemIndex,readArea:readItemIndexArea,buildMessages:buildAreaThreadMessages,
  renderRevision:TABLE_RENDER_REVISION,maxAreas:10,maxRequests:100,maxMillis:55_000,maxPictureAudits:32,maxPictureAuditCollections:6,...configuration};
 if(typeof options.discordApi!=='function'||!safeId(options.guildId)||!safeId(options.applicationId))throw Error('Thread publisher requires its Discord bot and server context');
 const manifest=options.manifest||await options.readManifest(env);
 if(!manifest?.channelId||!manifest?.sections?.length)return {processed:0,ready:0,total:0,errors:[],directoryChanged:false};
 await ensureItemIndexThreadTables(env);
 const now=options.now(),token=crypto.randomUUID();
 // A fully current catalogue with no picture audits due only needs reads.
 const currentRows=(await env.DB.prepare('SELECT * FROM item_index_threads').all()).results||[];
 const currentBySection=new Map(currentRows.map(row=>[row.section_id,row]));
 const idle=manifest.sections.every(section=>{
  const row=currentBySection.get(section.id);
  if(!row||row.status!=='ready'||row.thread_name!==threadName(section)||String(row.guild_id)!==String(options.guildId)||String(row.parent_id)!==String(manifest.channelId)||
   row.snapshot_id!==manifest.snapshot_id||row.checked_at!==(manifest.checkedAt||null)||row.render_revision!==options.renderRevision)return false;
  const items=JSON.parse(row.message_state||'[]');
  return !items.some(item=>safeId(item.id)&&Number(item.pictureCount)>Number(item.resolvedPictures||0)&&
   now-Date.parse(item.verifiedAt||'')>=30_000&&(!item.pictureAuditAt||now-Date.parse(item.pictureAuditAt)>=5*MINUTE));
 });
 if(idle){
  const directory=await readItemIndexThreadDirectory(env);
  return {processed:0,ready:manifest.sections.filter(s=>directory[s.id]?.threadReady).length,total:manifest.sections.length,errors:[],directoryChanged:false,pictureAudit:{checked:0,collections:0,pictureCount:0,resolvedPictures:0,errors:[],cooldownUntil:0}};
 }
 const claim=await env.DB.prepare('UPDATE item_index_thread_job SET lease_token=?,lease_until=? WHERE id=1 AND lease_until<=? AND cooldown_until<=?').bind(token,now+300_000,now,now).run();
 if(!Number(claim.meta?.changes||0))return {processed:0,ready:Object.values(await readItemIndexThreadDirectory(env)).filter(r=>r.threadReady).length,total:manifest.sections.length,errors:[],directoryChanged:false};
 let processed=0,directoryChanged=false,pictureAudit=null;const errors=[];
 const deadline=Date.now()+Math.max(1000,options.maxMillis),budget={remaining:options.maxRequests};
 const call=makeAPI(env,options,deadline,budget);
 try{
  const priority={'Special Item Sources':0,'Area Items':1,'Limited Items':2,'Admin Event Items':3};
  const preferred=id=>{const n=(options.priorityIds||[]).indexOf(id);return n<0?Infinity:n;};
  const sections=[...manifest.sections].sort((a,b)=>(preferred(a.id)-preferred(b.id))||((priority[a.group]??4)-(priority[b.group]??4)));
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
    if(budgetYield(error)){
     await env.DB.prepare("UPDATE item_index_threads SET status='publishing',last_error=NULL,next_attempt=0,updated_at=? WHERE section_id=?")
      .bind(new Date(options.now()).toISOString(),section.id).run();
     break;
    }
    const delay=error.retryAfter||MINUTE;
    await env.DB.prepare("UPDATE item_index_threads SET status='error',last_error=?,next_attempt=?,updated_at=? WHERE section_id=?")
     .bind(String(error.message||error).slice(0,500),options.now()+delay,new Date(options.now()).toISOString(),section.id).run();
    errors.push({section:section.id,error:String(error.message||error).slice(0,500)});
    if(error.status===429){await env.DB.prepare('UPDATE item_index_thread_job SET cooldown_until=? WHERE id=1 AND lease_token=?').bind(options.now()+delay,token).run();break;}
    if(Date.now()>=deadline||budget.remaining<8)break;
   }
  }
  pictureAudit=await auditPictures(env,options,manifest,call);
  if(pictureAudit.cooldownUntil)await env.DB.prepare('UPDATE item_index_thread_job SET cooldown_until=? WHERE id=1 AND lease_token=?').bind(pictureAudit.cooldownUntil,token).run();
 }finally{await env.DB.prepare('UPDATE item_index_thread_job SET lease_token=NULL,lease_until=0 WHERE id=1 AND lease_token=?').bind(token).run();}
 const directory=await readItemIndexThreadDirectory(env);
 return {processed,ready:manifest.sections.filter(s=>directory[s.id]?.threadReady).length,total:manifest.sections.length,errors,directoryChanged,pictureAudit};
}
