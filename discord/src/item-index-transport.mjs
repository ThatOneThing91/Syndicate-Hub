// Discord payload checks and error reporting. Never persist tokens or raw API text.
const SAFE_PATH_KEY=/^(?:\d+|content|embeds|title|description|footer|text|fields|name|value|components|options|emoji|id|custom_id|label|url|style|type|min_values|max_values|placeholder|default|allowed_mentions|parse|users|roles)$/;
export class ItemIndexDeliveryError extends Error {
  constructor(status,code,paths=[]) {
    super(`Discord item-index reply HTTP ${status}${code ? ` (code ${code})` : ''}${paths.length ? ': '+paths.join(', ') : ''}`);
    this.name='ItemIndexDeliveryError';this.status=status;this.code=Number.isSafeInteger(code)?code:null;this.paths=paths;
  }
}
export function discordValidationPaths(errors,prefix='',out=[]) {
  if(!errors || typeof errors!=='object' || out.length>=12)return out;
  if(Array.isArray(errors._errors))out.push(prefix || 'payload');
  for(const [key,value] of Object.entries(errors))if(key!=='_errors'&&SAFE_PATH_KEY.test(key))discordValidationPaths(value,prefix?`${prefix}.${key}`:key,out);
  return [...new Set(out)].slice(0,12);
}
export function validateItemIndexPayload(payload) {
  const fail=path=>{const error=new Error('Invalid item-index payload at '+path);error.name='ItemIndexPayloadError';error.paths=[path];throw error;};
  if(!payload || typeof payload!=='object')fail('payload');
  if(payload.content!=null && (typeof payload.content!=='string'||payload.content.length>2000))fail('content');
  if(payload.embeds && (!Array.isArray(payload.embeds)||payload.embeds.length>10))fail('embeds');
  let characters=0;
  for(const [n,embed] of (payload.embeds||[]).entries()) {
    for(const [field,limit] of [['title',256],['description',4096]]) {
      if(embed[field]!=null && (typeof embed[field]!=='string'||embed[field].length>limit))fail(`embeds.${n}.${field}`);
      characters+=(embed[field]||'').length;
    }
    if((embed.footer?.text||'').length>2048)fail(`embeds.${n}.footer.text`);
    characters+=(embed.footer?.text||'').length+(embed.author?.name||'').length;
    if((embed.fields||[]).length>25)fail(`embeds.${n}.fields`);
    for(const [f,field] of (embed.fields||[]).entries()) {
      if(typeof field.name!=='string'||!field.name.length||field.name.length>256)fail(`embeds.${n}.fields.${f}.name`);
      if(typeof field.value!=='string'||!field.value.length||field.value.length>1024)fail(`embeds.${n}.fields.${f}.value`);
      characters+=field.name.length+field.value.length;
    }
  }
  if(characters>6000)fail('embeds');
  if(payload.components && (!Array.isArray(payload.components)||payload.components.length>5))fail('components');
  const ids=new Set();
  for(const [r,row] of (payload.components||[]).entries()) {
    if(row.type!==1||!Array.isArray(row.components)||!row.components.length||row.components.length>5)fail(`components.${r}`);
    for(const [c,component] of row.components.entries()) {
      const path=`components.${r}.components.${c}`;
      if(component.custom_id!=null) {
        if(typeof component.custom_id!=='string'||!component.custom_id.length||component.custom_id.length>100||ids.has(component.custom_id))fail(path+'.custom_id');
        ids.add(component.custom_id);
      }
      if(component.type===3) {
        if(row.components.length!==1||!Array.isArray(component.options)||!component.options.length||component.options.length>25)fail(path+'.options');
        const values=new Set();
        for(const [n,option] of component.options.entries()) {
          for(const field of ['label','value'])if(typeof option[field]!=='string'||!option[field].length||option[field].length>100)fail(`${path}.options.${n}.${field}`);
          if(values.has(option.value))fail(`${path}.options.${n}.value`);values.add(option.value);
          if(option.description!=null&&(typeof option.description!=='string'||option.description.length>100))fail(`${path}.options.${n}.description`);
        }
      } else if(component.type===2) {
        if((component.label||'').length>80)fail(path+'.label');
      } else fail(path+'.type');
    }
  }
  return payload;
}
export async function recordItemIndexInteraction(env,i,detail) {
  // Only action IDs, stages, numeric status/code, and schema paths are retained.
  const event={action:String(i.data?.custom_id||'').slice(0,100),stage:String(detail.stage||'').slice(0,40),
    status:Number.isSafeInteger(detail.status)?detail.status:null,code:Number.isSafeInteger(detail.code)?detail.code:null,
    paths:(detail.paths||[]).filter(p=>typeof p==='string'&&/^[a-zA-Z0-9_.]+$/.test(p)).slice(0,12),
    callbackType:Number.isSafeInteger(detail.callbackType)?detail.callbackType:null};
  console.info('item_index_interaction',JSON.stringify(event));
  if(!env?.DB)return;
  try {
    await env.DB.prepare('CREATE TABLE IF NOT EXISTS item_index_interactions(id INTEGER PRIMARY KEY AUTOINCREMENT,action TEXT NOT NULL,stage TEXT NOT NULL,http_status INTEGER,discord_code INTEGER,error_paths TEXT NOT NULL,callback_type INTEGER,created_at TEXT NOT NULL)').run();
    await env.DB.prepare('INSERT INTO item_index_interactions(action,stage,http_status,discord_code,error_paths,callback_type,created_at) VALUES(?,?,?,?,?,?,?)')
      .bind(event.action,event.stage,event.status,event.code,JSON.stringify(event.paths),event.callbackType,new Date().toISOString()).run();
    await env.DB.prepare('DELETE FROM item_index_interactions WHERE id NOT IN (SELECT id FROM item_index_interactions ORDER BY id DESC LIMIT 500)').run();
  }catch{console.error('item_index_interaction diagnostics unavailable');}
}
function withoutComponentEmojis(body) {
  const clone=JSON.parse(JSON.stringify(body));
  const walk=value=>{if(!value||typeof value!=='object')return;delete value.emoji;for(const next of Object.values(value))if(next&&typeof next==='object')Array.isArray(next)?next.forEach(walk):walk(next);};
  for(const row of clone.components||[])walk(row);
  return clone;
}
export async function patchItemIndexReply(i,body,{applicationId,fetchImpl=fetch,replyTimeoutMs=20000,maxReplyAttempts=4}={}) {
  if(!/^\d{15,22}$/.test(String(applicationId||''))||!i.token)throw Error('Missing interaction context');
  validateItemIndexPayload(body);
  const endpoint=`https://discord.com/api/v10/webhooks/${applicationId}/${encodeURIComponent(i.token)}/messages/@original`;
  const deadline=Date.now()+replyTimeoutMs;let payload=body,emojiFallback=false,lastError;
  for(let attempt=0;attempt<maxReplyAttempts;attempt++) {
    let delay=300*2**attempt;
    try {
      const response=await fetchImpl(endpoint,{method:'PATCH',headers:{'content-type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(Math.min(6000,Math.max(1,deadline-Date.now())))});
      if(response.ok)return {status:response.status,emojiFallback};
      const detail=await response.json().catch(()=>({}));
      const code=Number.isSafeInteger(detail.code)?detail.code:null,paths=discordValidationPaths(detail.errors);
      lastError=new ItemIndexDeliveryError(response.status,code,paths);
      if(response.status===400&&code===50035&&!emojiFallback&&paths.some(p=>p.endsWith('.emoji')||p.includes('.emoji.'))) {
        payload=withoutComponentEmojis(payload);emojiFallback=true;continue;
      }
      if(response.status===429)delay=Math.max(delay,Math.ceil(Number(detail.retry_after||1)*1000));
      else if(!(response.status===404&&[10008,10015].includes(code))&&response.status<500)throw lastError;
    }catch(error) {
      if(error instanceof ItemIndexDeliveryError)throw error;
      lastError=new ItemIndexDeliveryError(0,null,[]);
    }
    if(attempt===maxReplyAttempts-1||Date.now()+delay>=deadline)throw lastError;
    await new Promise(resolve=>setTimeout(resolve,delay));
  }
  throw lastError||new ItemIndexDeliveryError(0,null,[]);
}
