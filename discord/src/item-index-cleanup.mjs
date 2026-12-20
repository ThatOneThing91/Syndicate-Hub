// Remove only the old index's verified bot messages. Thread/channel deletion is
// deliberately unavailable here; table messages are read only.
export const CLEANUP_LAYOUT_REVISION='compact-directory-v1';
const MINUTE=60_000;
const safeId=value=>/^\d{15,22}$/.test(String(value||''));
const MAIN_TITLE='📚 Storage Hunters • Item Index';
const CATEGORY_TITLES={special:'✨ Special sources • Item Index',limited:'🎃 Limited & markets • Item Index',admin:'🥒 Admin events • Item Index'};
const canonical=value=>Array.isArray(value)?value.map(canonical):value&&typeof value==='object'?Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
const hash=async value=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(canonical(value)))))].map(x=>x.toString(16).padStart(2,'0')).join('');
const errorText=error=>String(error?.message||error).slice(0,500);
const budgetYield=error=>['Index cleanup request budget reached','Item index request budget reached; continuing next update'].includes(String(error?.message||error));
const owned=(message,options)=>String(message?.author?.id||'')===String(options.applicationId)&&String(message?.channel_id||'')===String(options.manifest.channelId);
const parse=value=>{try{return JSON.parse(value);}catch{return null;}};

export async function ensureItemIndexCleanupTables(env){
 await env.DB.prepare(`CREATE TABLE IF NOT EXISTS item_index_cleanup_job(
  id INTEGER PRIMARY KEY CHECK(id=1),fingerprint TEXT,lease_token TEXT,lease_until INTEGER NOT NULL DEFAULT 0,
  next_attempt INTEGER NOT NULL DEFAULT 0,cooldown_until INTEGER NOT NULL DEFAULT 0,canary_verified INTEGER NOT NULL DEFAULT 0,
  audit_json TEXT,last_error TEXT,updated_at TEXT
 )`).run();
 await env.DB.prepare('INSERT OR IGNORE INTO item_index_cleanup_job(id) VALUES(1)').run();
 await env.DB.prepare(`CREATE TABLE IF NOT EXISTS item_index_cleanup_journal(
  message_id TEXT PRIMARY KEY,kind TEXT NOT NULL,parent_id TEXT NOT NULL,guild_id TEXT NOT NULL,
  thread_id TEXT,category_id TEXT,identity_json TEXT NOT NULL,table_state TEXT,
  status TEXT NOT NULL DEFAULT 'discovered',last_error TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,deleted_at TEXT
 )`).run();
}

async function rowsIfPresent(env,query){
 try{return (await env.DB.prepare(query).all()).results||[];}
 catch(error){if(/no such table/i.test(String(error)))return [];throw error;}
}
function noticeIdentity(message){
 return {id:String(message.id),type:message.type,channel_id:String(message.channel_id),author_id:String(message.author?.id||''),
  reference_channel:String(message.message_reference?.channel_id||''),reference_guild:String(message.message_reference?.guild_id||'')};
}
function noticeThread(message,threads,options){
 if(message?.type!==18||!owned(message,options)||String(message.id)===String(options.manifest.messageId))return null;
 const reference=message.message_reference;
 if(reference?.guild_id&&String(reference.guild_id)!==String(options.guildId))return null;
 return threads.get(String(reference?.channel_id||''))||null;
}
function categoryMatches(message,entry,options){
 return owned(message,options)&&message?.type===0&&String(message.id)===String(entry.message_id)&&
  String(message.id)!==String(options.manifest.messageId)&&message.embeds?.[0]?.title===CATEGORY_TITLES[entry.category_id];
}
function compactPanelMatches(message,options){
 return owned(message,options)&&String(message.id)===String(options.manifest.messageId)&&message.type===0&&message.embeds?.[0]?.title===MAIN_TITLE&&
  message.components?.length===4&&message.components.every((row,n)=>row.type===1&&row.components?.length===1&&row.components[0].type===3&&row.components[0].custom_id==='item_index:area:'+n&&row.components[0].options?.length>0);
}
function tableContent(message){
 // Compare user-visible table content, excluding transport-only proxy URLs and
 // image cache metadata that Discord may add independently of an edit.
 return {content:message.content||'',embeds:(message.embeds||[]).map(e=>({title:e.title||'',description:e.description||'',url:e.url||'',color:e.color??null,
  fields:e.fields||[],footer:e.footer?.text||'',image:e.image?.url||'',thumbnail:e.thumbnail?.url||''})),components:message.components||[],
  attachments:(message.attachments||[]).map(a=>({id:a.id,filename:a.filename,size:a.size}))};
}
function messageIds(row){
 const state=parse(row.message_state||'[]');
 if(!Array.isArray(state)||!state.length||!state.every(m=>safeId(m.id)))throw Error('Recorded table message identities are incomplete');
 return [...new Set([String(state[0].id),String(state.at(-1).id)])];
}

export async function maintainItemIndexCleanup(env,configuration={}){
 const options={layoutRevision:CLEANUP_LAYOUT_REVISION,maxDeletes:4,maxRequests:32,maxMillis:20000,maxHistoryPages:5,now:()=>Date.now(),...configuration};
 const {manifest}=options;
 const empty={deleted:0,pending:0,complete:false,audit:null,error:null,requests:0};
 if(!env.DB||!env.DISCORD_BOT_TOKEN||!manifest?.channelId||!manifest?.messageId)return empty;
 if(!safeId(options.guildId)||!safeId(options.applicationId)||!safeId(manifest.channelId)||!safeId(manifest.messageId)||typeof options.discordApi!=='function')throw Error('Index cleanup requires verified bot, guild, channel and landing identities');
 await ensureItemIndexCleanupTables(env);
 const directory=await rowsIfPresent(env,'SELECT * FROM item_index_threads');
 const threads=new Map(directory.filter(row=>safeId(row.thread_id)&&String(row.guild_id)===String(options.guildId)&&String(row.parent_id)===String(manifest.channelId)&&row.verified_at).map(row=>[String(row.thread_id),row]));
 const categories=(await rowsIfPresent(env,'SELECT category_id,message_id FROM item_index_category_panels WHERE message_id IS NOT NULL'))
  .filter(row=>CATEGORY_TITLES[row.category_id]&&safeId(row.message_id)&&String(row.message_id)!==String(manifest.messageId));
 const fingerprint=await hash({layout:options.layoutRevision,parent:manifest.channelId,main:manifest.messageId,threads:[...threads.keys()].sort(),categories:categories.map(row=>[row.category_id,String(row.message_id)]).sort()});
 let job=await env.DB.prepare('SELECT * FROM item_index_cleanup_job WHERE id=1').first();
 const clock=options.now();
 if(clock<job.cooldown_until||(job.fingerprint===fingerprint&&clock<job.next_attempt))return {...empty,audit:parse(job.audit_json),pending:Number(parse(job.audit_json)?.pending||0),error:job.last_error,complete:!!parse(job.audit_json)?.complete};
 const token=crypto.randomUUID(),claim=await env.DB.prepare('UPDATE item_index_cleanup_job SET lease_token=?,lease_until=? WHERE id=1 AND lease_until<=? AND cooldown_until<=?')
  .bind(token,clock+120000,clock,clock).run();
 if(!Number(claim.meta?.changes||0))return empty;
 const deadline=Date.now()+Math.max(1000,options.maxMillis);
 let requests=0,deleted=0,audit=parse(job.audit_json),failure=null;
 const remaining=()=>options.maxRequests-requests;
 const stamp=()=>new Date(options.now()).toISOString();
 const call=async(path,method='GET')=>{
  if(method!=='GET'&&method!=='DELETE')throw Error('Unsupported index cleanup operation');
  if(method==='DELETE'){
   const expected=new RegExp('^/channels/'+manifest.channelId+'/messages/(\\d{15,22})$').exec(path);
   if(!expected||expected[1]===String(manifest.messageId))throw Error('Index cleanup refused a protected deletion');
  }
  if(remaining()<=0||Date.now()>=deadline)throw Error('Index cleanup request budget reached');
  requests++;
  const result=await options.discordApi(env,path,method,undefined,AbortSignal.timeout(Math.max(1,Math.min(8000,deadline-Date.now()))));
  if([200,204,404].includes(result.status))return result;
  const error=Error('Index cleanup '+method+' HTTP '+result.status);error.status=result.status;
  error.retryMs=result.status===429?Math.max(1000,Math.ceil(Number(result.data?.retry_after||result.retryAfter||60)*1000)):MINUTE;
  throw error;
 };
 const get=async path=>{const result=await call(path);if(result.status!==200)throw Error('Index cleanup readback HTTP '+result.status);return result.data;};
 const parentPath='/channels/'+manifest.channelId+'/messages';
 const history=async()=>{
  const messages=[];let before='';
  for(let page=0;page<options.maxHistoryPages&&remaining()>0&&Date.now()<deadline;page++){
   const values=await get(parentPath+'?limit=100'+(before?'&before='+before:''));
   if(!Array.isArray(values))throw Error('Parent channel history was not an array');
   messages.push(...values);
   if(values.length<100)return {messages,complete:true,pages:page+1};
   const last=String(values.at(-1)?.id||'');
   if(!safeId(last)||last===before)throw Error('Parent history pagination did not advance');
   before=last;
  }
  return {messages,complete:false,pages:Math.ceil(messages.length/100)};
 };
 const verifyTables=async(row,expected)=>{
  const thread=await get('/channels/'+row.thread_id);
  if(String(thread.id)!==String(row.thread_id)||thread.type!==11||String(thread.parent_id)!==String(manifest.channelId)||String(thread.owner_id)!==String(options.applicationId)||String(thread.guild_id)!==String(options.guildId))throw Error('Cleanup thread identity did not match the index');
  const ids=messageIds(row);
  if(expected&&JSON.stringify(expected.map(m=>m.id))!==JSON.stringify(ids))throw Error('Table message identities changed during cleanup');
  const state=[];
  for(const id of ids){
   const message=await get('/channels/'+row.thread_id+'/messages/'+id);
   if(String(message.id)!==id||String(message.channel_id)!==String(row.thread_id)||String(message.author?.id)!==String(options.applicationId))throw Error('Table message ownership did not match the index');
   const digest=await hash(tableContent(message));
   if(expected&&expected.find(m=>m.id===id)?.hash!==digest)throw Error('Table content changed during notice cleanup');
   state.push({id,hash:digest});
  }
  return state;
 };
 const record=async(entry)=>env.DB.prepare(`INSERT OR IGNORE INTO item_index_cleanup_journal(message_id,kind,parent_id,guild_id,thread_id,category_id,identity_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)`)
  .bind(String(entry.message_id),entry.kind,String(manifest.channelId),String(options.guildId),entry.thread_id||null,entry.category_id||null,JSON.stringify(entry.identity),stamp(),stamp()).run();
 const mark=async(entry,status,error=null)=>env.DB.prepare('UPDATE item_index_cleanup_journal SET status=?,last_error=?,updated_at=?,deleted_at=CASE WHEN ?=\'verified\' THEN ? ELSE deleted_at END WHERE message_id=?')
  .bind(status,error,stamp(),status,stamp(),entry.message_id).run();
 const auditHistory=(scan)=>{
  const botSystem=scan.messages.filter(message=>message.type===18&&owned(message,options));
  const matched=botSystem.filter(message=>noticeThread(message,threads,options));
  const categoryIds=new Set(categories.map(row=>String(row.message_id)));
  const panels=scan.messages.filter(message=>owned(message,options)&&message.type===0&&(String(message.id)===String(manifest.messageId)||categoryIds.has(String(message.id))));
  return {checkedAt:stamp(),complete:scan.complete,historyComplete:scan.complete,totalParentMessages:scan.messages.length,remainingType18:botSystem.length,
   remainingOwnedNoticeIds:matched.map(message=>String(message.id)),botSystemIds:botSystem.map(message=>String(message.id)),
   unmatchedBotNotices:botSystem.filter(message=>!noticeThread(message,threads,options)).map(message=>({id:String(message.id),referenceChannelId:message.message_reference?.channel_id||null,referenceGuildId:message.message_reference?.guild_id||null,referenceMessageId:message.message_reference?.message_id||null,threadId:message.thread?.id||null})),
   normalPanels:panels.map(message=>({id:String(message.id),ownerId:String(message.author.id),title:String(message.embeds?.[0]?.title||'')})),
   survivingPanelIds:panels.map(message=>String(message.id)),remainingCategoryIds:panels.filter(message=>categories.some(row=>categoryMatches(message,row,options))).map(message=>String(message.id)),protectedMessageId:String(manifest.messageId),pages:scan.pages};
 };
 try{
  // This readback is a prerequisite for retiring either old directory panels or
  // notices. A stale landing or a non-bot message fails closed.
  if(!compactPanelMatches(await get(parentPath+'/'+manifest.messageId),options))throw Error('Compact four-menu landing has not passed cleanup readback');
  const quarantine=await env.DB.prepare("SELECT message_id FROM item_index_cleanup_journal WHERE status='verification_failed' LIMIT 1").first();
  if(quarantine)throw Error('Cleanup is paused after failed preservation readback for '+quarantine.message_id);
  const scan=await history();
  audit=auditHistory(scan);
  for(const message of scan.messages){
   const thread=noticeThread(message,threads,options);
   if(thread)await record({message_id:message.id,kind:'notice',thread_id:String(thread.thread_id),identity:noticeIdentity(message)});
  }
  for(const category of categories)await record({message_id:category.message_id,kind:'category',category_id:category.category_id,identity:{title:CATEGORY_TITLES[category.category_id],author_id:String(options.applicationId),channel_id:String(manifest.channelId)}});
  const entries=(await env.DB.prepare("SELECT * FROM item_index_cleanup_journal WHERE status IN ('discovered','deleting') ORDER BY CASE kind WHEN 'notice' THEN 0 ELSE 1 END,created_at,message_id").all()).results||[];
  for(const entry of entries){
   if(deleted>=options.maxDeletes||Date.now()>=deadline)break;
   if(String(entry.parent_id)!==String(manifest.channelId)||String(entry.guild_id)!==String(options.guildId)||String(entry.message_id)===String(manifest.messageId))throw Error('Cleanup journal contains an unrelated or protected identity');
   const row=entry.kind==='notice'?threads.get(String(entry.thread_id)):null;
   if(entry.kind==='notice'&&!row)throw Error('Cleanup thread is no longer in the verified index directory');
   const needed=entry.kind==='notice'?5+2*messageIds(row).length:3;
   if(remaining()<needed+1)break; // retain one request for the parent audit
   const path=parentPath+'/'+entry.message_id;
   let deleting=false;
   try{
    const existing=await call(path);
    if(existing.status===404){
     if(entry.kind==='notice'){
      const baseline=parse(entry.table_state);
      await verifyTables(row,baseline||undefined);
      if(baseline){await env.DB.prepare('UPDATE item_index_cleanup_job SET canary_verified=1 WHERE id=1 AND lease_token=?').bind(token).run();job.canary_verified=1;}
     }
     await mark(entry,'verified');deleted++;continue;
    }
    if(existing.status!==200)throw Error('Cleanup candidate readback was incomplete');
    const message=existing.data;
    if(entry.kind==='category'){
     if(!categoryMatches(message,entry,options)){await mark(entry,'skipped','Recorded category message did not match its exact bot-owned title');continue;}
    }else if(!noticeThread(message,threads,options)||String(message.message_reference?.channel_id)!==String(entry.thread_id)||JSON.stringify(canonical(noticeIdentity(message)))!==JSON.stringify(canonical(parse(entry.identity_json)))){
     await mark(entry,'skipped','Recorded notice identity no longer matches this index');continue;
    }
    const baseline=entry.kind==='notice'?await verifyTables(row):null;
    await env.DB.prepare("UPDATE item_index_cleanup_journal SET status='deleting',table_state=?,last_error=NULL,updated_at=? WHERE message_id=?")
     .bind(baseline?JSON.stringify(baseline):null,stamp(),entry.message_id).run();
    deleting=true;
    const removed=await call(path,'DELETE');
    if(![204,404].includes(removed.status))throw Error('Cleanup deletion did not return confirmation');
    if((await call(path)).status!==404)throw Error('Deleted index notice still appears in parent readback');
    if(entry.kind==='notice')await verifyTables(row,baseline);
    await mark(entry,'verified');deleted++;
    if(entry.kind==='notice'&&!job.canary_verified){await env.DB.prepare('UPDATE item_index_cleanup_job SET canary_verified=1 WHERE id=1 AND lease_token=?').bind(token).run();job.canary_verified=1;}
   }catch(error){
    // A network/429 failure after DELETE remains resumable. An observed content
    // or identity mismatch halts the cleanup instead of allowing more deletes.
    const mismatch=/changed during|identity did not match|ownership did not match|still appears/.test(errorText(error));
    await mark(entry,(deleting||entry.status==='deleting')&&mismatch?'verification_failed':entry.status==='deleting'||deleting?'deleting':'discovered',budgetYield(error)?null:errorText(error));
    throw error;
   }
  }
  if(remaining()>0&&Date.now()<deadline)audit=auditHistory(await history());
  else audit={...auditHistory(scan),complete:false};
 }catch(error){failure=error;}
 let pending=0,complete=false;
 try{
  pending=Number((await env.DB.prepare("SELECT COUNT(*) AS count FROM item_index_cleanup_journal WHERE status IN ('discovered','deleting','verification_failed')").first())?.count||0);
  complete=!failure&&pending===0&&!!audit?.complete&&!audit.remainingOwnedNoticeIds?.length&&!audit.remainingCategoryIds?.length;
  if(audit)audit={...audit,complete:complete&&audit.complete,pending,canaryVerified:!!job.canary_verified};
  const yielded=budgetYield(failure);
  const delay=failure&&!yielded?(failure.retryMs||MINUTE):complete?5*MINUTE:0;
  await env.DB.prepare('UPDATE item_index_cleanup_job SET fingerprint=?,next_attempt=?,cooldown_until=?,audit_json=?,last_error=?,updated_at=? WHERE id=1 AND lease_token=?')
   .bind(fingerprint,delay?options.now()+delay:0,failure?.status===429?options.now()+delay:0,audit?JSON.stringify(audit):null,failure&&!yielded?errorText(failure):null,stamp(),token).run();
 }finally{await env.DB.prepare('UPDATE item_index_cleanup_job SET lease_token=NULL,lease_until=0 WHERE id=1 AND lease_token=?').bind(token).run();}
 return {deleted,pending,complete,audit,error:failure&&!budgetYield(failure)?errorText(failure):null,requests};
}
