import {INDEX_CATEGORIES,buildIndexCategory} from './item-index-ui.mjs';
const CATEGORY_IDS=['special','limited','admin'];
const responseOK=r=>r&&r.status>=200&&r.status<300;
const same=(a,b)=>Array.isArray(b)?Array.isArray(a)&&a.length===b.length&&b.every((v,i)=>same(a[i],v)):b&&typeof b==='object'?a&&Object.entries(b).every(([k,v])=>same(a[k],v)):a===b;
const title=id=>{const c=INDEX_CATEGORIES.find(c=>c.id===id);return c.emoji+' '+c.name+' • Item Index';};
const isOwned=(message,id,app)=>String(message?.author?.id)===String(app)&&message.embeds?.[0]?.title===title(id);
async function ensure(env){
 await env.DB.prepare('CREATE TABLE IF NOT EXISTS item_index_category_panels(category_id TEXT PRIMARY KEY,message_id TEXT,nonce TEXT NOT NULL,payload_hash TEXT,last_error TEXT,verified_at TEXT)').run();
 await env.DB.prepare('CREATE TABLE IF NOT EXISTS item_index_directory_lease(id INTEGER PRIMARY KEY CHECK(id=1),token TEXT,lease_until INTEGER NOT NULL DEFAULT 0,next_attempt INTEGER NOT NULL DEFAULT 0)').run();
 await env.DB.prepare('INSERT OR IGNORE INTO item_index_directory_lease(id) VALUES(1)').run();
 for(const id of CATEGORY_IDS)await env.DB.prepare('INSERT OR IGNORE INTO item_index_category_panels(category_id,nonce) VALUES(?,?)').bind(id,'idxcat-'+crypto.randomUUID().replaceAll('-','').slice(0,17)).run();
}
export async function enrichItemIndexCategoryLinks(env,manifest){
 if(!manifest)return manifest;
 let rows=[];try{rows=(await env.DB.prepare('SELECT category_id,message_id FROM item_index_category_panels WHERE message_id IS NOT NULL').all()).results||[];}catch(e){if(!String(e).includes('no such table'))throw e;}
 const prefix='https://discord.com/channels/1563067666170646558/'+manifest.channelId+'/';
 const categoryLinks=Object.fromEntries(rows.map(r=>[r.category_id,prefix+r.message_id]));
 if(manifest.messageId)categoryLinks.areas=prefix+manifest.messageId;
 return {...manifest,categoryLinks};
}
async function hash(payload){const b=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(payload)));return [...new Uint8Array(b)].map(x=>x.toString(16).padStart(2,'0')).join('');}
export async function maintainItemIndexCategoryPanels(env,{manifest,discordApi,applicationId,now=()=>Date.now()}){
 if(!manifest?.channelId||!manifest?.messageId)return {directoryChanged:false};
 await ensure(env);const token=crypto.randomUUID(),clock=now();
 const claim=await env.DB.prepare('UPDATE item_index_directory_lease SET token=?,lease_until=? WHERE id=1 AND lease_until<=? AND next_attempt<=?').bind(token,clock+120000,clock,clock).run();
 if(!Number(claim.meta?.changes||0))return {directoryChanged:false};
 let directoryChanged=false;
 const call=async(path,method='GET',body)=>{const r=await discordApi(env,path,method,body,AbortSignal.timeout(8000));if(responseOK(r))return r.data;const e=new Error('Category directory HTTP '+r.status);e.retryMs=r.status===429?Math.max(1000,Number(r.data?.retry_after||r.retryAfter||60)*1000):60000;throw e;};
 try{
  const rows=(await env.DB.prepare('SELECT * FROM item_index_category_panels').all()).results||[];
  const missing=rows.filter(r=>!r.message_id);
  let history=missing.length?await call('/channels/'+manifest.channelId+'/messages?limit=100'):[];
  for(const row of missing){
   const payload=buildIndexCategory(await enrichItemIndexCategoryLinks(env,manifest),row.category_id,{checkedAt:manifest.checkedAt,lastError:manifest.lastError});
   let message=history.find(m=>isOwned(m,row.category_id,applicationId));
   if(!message)message=await call('/channels/'+manifest.channelId+'/messages','POST',{...payload,nonce:row.nonce,enforce_nonce:true});
   if(!message?.id)throw Error('Category message receipt missing');
   await env.DB.prepare('UPDATE item_index_category_panels SET message_id=?,payload_hash=NULL WHERE category_id=?').bind(String(message.id),row.category_id).run();
   directoryChanged=true;
  }
  const complete=await enrichItemIndexCategoryLinks(env,manifest);
  const current=(await env.DB.prepare('SELECT * FROM item_index_category_panels').all()).results||[];
  for(const row of current){
   const payload=buildIndexCategory(complete,row.category_id,{checkedAt:manifest.checkedAt,lastError:manifest.lastError});
   const digest=await hash(payload);if(row.payload_hash===digest)continue;
   const path='/channels/'+manifest.channelId+'/messages/'+row.message_id;
   let existing;
   try{existing=await call(path);}catch(e){
    if(e.message==='Category directory HTTP 404'){await env.DB.prepare('UPDATE item_index_category_panels SET message_id=NULL,payload_hash=NULL WHERE category_id=?').bind(row.category_id).run();}
    throw e;
   }
   if(!isOwned(existing,row.category_id,applicationId))throw Error('Category panel owner changed');
   await call(path,'PATCH',payload);
   const verified=await call(path);
   if(!isOwned(verified,row.category_id,applicationId)||!same(verified.components,payload.components)||!same(verified.embeds,payload.embeds))throw Error('Category panel readback mismatch');
   await env.DB.prepare('UPDATE item_index_category_panels SET payload_hash=?,last_error=NULL,verified_at=? WHERE category_id=?').bind(digest,new Date(now()).toISOString(),row.category_id).run();
   directoryChanged=true;
  }
  await env.DB.prepare('UPDATE item_index_directory_lease SET next_attempt=0 WHERE id=1 AND token=?').bind(token).run();
  return {directoryChanged};
 }catch(e){
  await env.DB.prepare('UPDATE item_index_category_panels SET last_error=?').bind(String(e.message||e).slice(0,300)).run();
  await env.DB.prepare('UPDATE item_index_directory_lease SET next_attempt=? WHERE id=1 AND token=?').bind(now()+(e.retryMs||60000),token).run();
  return {directoryChanged,error:String(e.message||e)};
 }finally{await env.DB.prepare('UPDATE item_index_directory_lease SET lease_until=0,token=NULL WHERE id=1 AND token=?').bind(token).run();}
}
