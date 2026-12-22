// Shadow Pepper's isolated, opt-in server migration. No public administration endpoint.
export const PEPPER_GUILD_ID = "1481877784413606041";
const BASE = `/guilds/${PEPPER_GUILD_ID}`;
const ID = /^\d{16,22}$/;
const now = () => Date.now();
const reply = content => new Response(JSON.stringify({type:4,data:{flags:64,content,allowed_mentions:{parse:[]}}}), {headers:{"content-type":"application/json"}});

export async function ensurePepperTables(env) {
  await env.DB.batch([
    env.DB.prepare("CREATE TABLE IF NOT EXISTS shadow_pepper_config(id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER NOT NULL DEFAULT 0,inventory_requested INTEGER NOT NULL DEFAULT 1,role_config TEXT NOT NULL DEFAULT '{}')"),
    env.DB.prepare("INSERT OR IGNORE INTO shadow_pepper_config(id,inventory_requested) VALUES(1,1)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS shadow_pepper_inventory(name TEXT PRIMARY KEY,data TEXT NOT NULL,updated_at TEXT NOT NULL)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS shadow_pepper_refs(key TEXT PRIMARY KEY,id TEXT NOT NULL,kind TEXT NOT NULL)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS shadow_pepper_jobs(id INTEGER PRIMARY KEY,spec TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,lease_until INTEGER NOT NULL DEFAULT 0,lease_token TEXT,result TEXT,last_error TEXT,updated_at TEXT)")
  ]);
}

export function resolvePepperRefs(value, refs) {
  if (typeof value === 'string') return value.replace(/\$ref:([a-zA-Z0-9_-]+)/g, (_, key) => {
    if (!refs[key] || !ID.test(refs[key])) throw Error(`Unresolved reference: ${key}`);
    return refs[key];
  });
  if (Array.isArray(value)) return value.map(x => resolvePepperRefs(x, refs));
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k,v]) => [k,resolvePepperRefs(v,refs)]));
  return value;
}

// Return the channel ID that must be ownership-checked, or null for a guild route.
export function validatePepperRequest(method, path) {
  if (!['GET','POST','PATCH','PUT'].includes(method) || typeof path !== 'string') throw Error('Unsupported setup operation');
  if (/[#\\]|\.\.|%2f|%5c/i.test(path)) throw Error('Invalid setup path');
  const plain = path.split('?')[0];
  if (plain === BASE && ['GET','PATCH'].includes(method)) return null;
  if (plain === BASE+'/integrations' && method==='GET') return null;
  if (plain === BASE+'/channels' && ['GET','POST','PATCH'].includes(method)) return null;
  if (plain === BASE+'/roles' && ['GET','POST','PATCH'].includes(method)) return null;
  if (new RegExp('^'+BASE+'/roles/\\d{16,22}$').test(plain) && ['GET','PATCH'].includes(method)) return null;
  const m = plain.match(/^\/channels\/(\d{16,22})(?:\/(messages|pins)(?:\/(\d{16,22}))?)?$/);
  if (!m) throw Error('Out-of-scope setup path');
  if (!m[2] && ['GET','PATCH'].includes(method)) return m[1];
  if (m[2] === 'messages' && ((!m[3] && ['GET','POST'].includes(method)) || (m[3] && ['GET','PATCH'].includes(method)))) return m[1];
  if (m[2] === 'pins' && m[3] && method === 'PUT') return m[1];
  throw Error('Unsupported channel operation');
}

function payloadCheck(spec) {
  const b=spec.body;
  if (spec.method !== 'GET' && b && (b.token || b.access_token || b.webhook_url)) throw Error('Unexpected credential field');
  if (spec.path === BASE && spec.method === 'PATCH') {
    const keys = new Set(['name','description','system_channel_id','system_channel_flags','rules_channel_id','public_updates_channel_id','afk_channel_id','afk_timeout','default_message_notifications','explicit_content_filter','verification_level']);
    if (!b || Object.keys(b).some(k=>!keys.has(k))) throw Error('Unsupported guild setting');
  }
  if (spec.path.endsWith('/messages') && spec.method === 'POST' && !spec.ref) throw Error('Message creation requires a stable reference');
}

export function makePepperApi(env, discordApi, maxCalls=15) {
  let calls=0;
  const api=async(path,method='GET',body)=>{
    if (++calls > maxCalls) {const e=Error('Invocation API budget reached');e.budget=true;throw e;}
    const r=await discordApi(env,path,method,body);
    if (![200,201,204].includes(r.status)) {
      const e=Error(`Discord HTTP ${r.status}: ${String(r.data?.message||'request failed').slice(0,200)}`);
      e.status=r.status;e.retryAfter=Number(r.data?.retry_after||r.retryAfter||0)*1000;throw e;
    }
    return r.data;
  };
  api.remaining=()=>maxCalls-calls;
  return api;
}

async function saveRef(env,key,id,kind) {
  if (!key || !/^[a-zA-Z0-9_-]{1,80}$/.test(key) || !ID.test(String(id))) throw Error('Invalid stable reference');
  await env.DB.prepare("INSERT INTO shadow_pepper_refs(key,id,kind) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET id=excluded.id,kind=excluded.kind") .bind(key,String(id),kind).run();
}

async function inventory(env,api,applicationId) {
  const guild=await api(BASE+'?with_counts=true');
  if (String(guild.id)!==PEPPER_GUILD_ID) throw Error('Unexpected guild identity');
  const channels=await api(BASE+'/channels');
  const roles=await api(BASE+'/roles');
  const bot=await api(BASE+'/members/'+applicationId);
  // Intentionally store only bot membership, not a server member list.
  const data=JSON.stringify({guild,channels,roles,bot:{user_id:bot.user?.id,roles:bot.roles},captured_at:new Date().toISOString()});
  await env.DB.batch([
    env.DB.prepare("INSERT OR IGNORE INTO shadow_pepper_inventory(name,data,updated_at) VALUES('original',?,?)").bind(data,new Date().toISOString()),
    env.DB.prepare("INSERT INTO shadow_pepper_inventory(name,data,updated_at) VALUES('latest',?,?) ON CONFLICT(name) DO UPDATE SET data=excluded.data,updated_at=excluded.updated_at").bind(data,new Date().toISOString()),
    env.DB.prepare("UPDATE shadow_pepper_config SET inventory_requested=0 WHERE id=1")
  ]);
  return {inventory:true,guild_name:guild.name};
}

async function ownedChannel(api,id) {
  if (!ID.test(String(id))) throw Error('Invalid channel ID');
  const c=await api('/channels/'+id);
  if (String(c.guild_id)!==PEPPER_GUILD_ID) throw Error('Channel belongs to another guild');
  return c;
}

export async function executePepperJob(env,api,rawSpec,applicationId) {
  const rows=await env.DB.prepare('SELECT key,id,kind FROM shadow_pepper_refs').all();
  const refs=Object.fromEntries((rows.results||[]).map(x=>[x.key,x.id]));
  const spec=resolvePepperRefs(rawSpec,refs);
  const method=String(spec.method||'GET').toUpperCase(); spec.method=method;
  const channelId=validatePepperRequest(method,spec.path);
  payloadCheck(spec);
  const path=spec.path.split('?')[0];
  const channel=channelId ? await ownedChannel(api,channelId) : null;
  if (spec.body?.parent_id && spec.body.parent_id !== channel?.parent_id) {
    const parent=await ownedChannel(api,spec.body.parent_id);
    if (parent.type!==4) throw Error('Parent is not a category');
  }
  // Guild channel reordering may reference only this guild's live channels.
  if (method==='PATCH' && path===BASE+'/channels') {
    const owned=new Set((await api(BASE+'/channels')).map(c=>c.id));
    if (!Array.isArray(spec.body) || spec.body.some(c=>!owned.has(c.id)||(c.parent_id&&!owned.has(c.parent_id)))) throw Error('Invalid channel reorder');
  }
  if (method==='PATCH' && path===BASE+'/roles') {
    const owned=new Set((await api(BASE+'/roles')).map(c=>c.id));
    if (!Array.isArray(spec.body) || spec.body.some(c=>!owned.has(c.id))) throw Error('Invalid role reorder');
  }
  // Reuse stable creates after a crash between Discord's success and D1's update.
  if (method==='POST' && [BASE+'/channels',BASE+'/roles'].includes(path)) {
    const kind=path.endsWith('/roles')?'role':'channel';
    const list=await api(path);
    const existing=refs[spec.ref] ? list.find(x=>x.id===refs[spec.ref]) : null;
    const matches=existing?[existing]:list.filter(x=>x.name===spec.body?.name&&(kind==='role'||(x.type===spec.body?.type&&(x.parent_id||null)===(spec.body?.parent_id||null))));
    if (matches.length>1) throw Error('Ambiguous existing '+kind+' name');
    if (matches.length) {
      if (spec.ref) await saveRef(env,spec.ref,matches[0].id,kind);
      return {id:matches[0].id,name:matches[0].name,adopted:true};
    }
  }
  if (/\/messages\/\d+$/.test(path) && method==='PATCH') {
    const m=await api(path);
    if (m.author?.id!==String(applicationId)) throw Error('Cannot modify another author’s message');
  }
  if (/\/pins\/\d+$/.test(path) && method==='PUT') {
    const m=await api(path.replace('/pins/','/messages/'));
    if (m.author?.id!==String(applicationId)) throw Error('Cannot pin another author’s message');
  }
  if (method==='POST' && path.endsWith('/messages')) {
    const stableNonce='pepper-'+spec.ref;
    const history=await api(path+'?limit=100');
    const marker='Shadow Pepper • '+spec.ref;
    const candidates=history.filter(m=>m.author?.id===String(applicationId)&&(m.id===refs[spec.ref]||String(m.nonce)===stableNonce||m.embeds?.some(e=>e.footer?.text===marker)));
    if (candidates.length>1) throw Error('Ambiguous existing setup panel');
    if (candidates.length) {await saveRef(env,spec.ref,candidates[0].id,'message');return {id:candidates[0].id,adopted:true};}
    spec.body={...spec.body,allowed_mentions:{parse:[]},nonce:stableNonce,enforce_nonce:true};
    // Persistent marker survives Discord nonce deduplication's short window.
    if (spec.body.embeds?.length) spec.body.embeds=spec.body.embeds.map((e,n)=>n===0?{...e,footer:{text:marker}}:e);
    else throw Error('Setup messages require an embed for persistent deduplication');
  }
  if (method==='PATCH' && path.includes('/messages/')) spec.body={...spec.body,allowed_mentions:{parse:[]}};
  const result=await api(spec.path,method,spec.body);
  if (spec.ref && result?.id) await saveRef(env,spec.ref,result.id,path.includes('/messages')?'message':path.includes('/roles')?'role':'channel');
  if (method==='GET') return result;
  return {id:result?.id||null,name:result?.name||null,ok:true};
}

export async function runShadowPepper(env,{discordApi,applicationId,maxJobs=10}) {
  if (!env.DB || !env.DISCORD_BOT_TOKEN) return {disabled:true};
  await ensurePepperTables(env);
  const config=await env.DB.prepare('SELECT * FROM shadow_pepper_config WHERE id=1').first();
  const api=makePepperApi(env,discordApi,45);
  const first=await env.DB.prepare("SELECT name FROM shadow_pepper_inventory WHERE name='original'").first();
  if (config.inventory_requested) return inventory(env,api,applicationId);
  if (!config?.enabled || !first) return {disabled:true};
  let completed=0;
  for(let n=0;n<Math.min(20,Math.max(1,maxJobs));n++) {
    if(api.remaining()<5)break;
    const job=await env.DB.prepare("SELECT * FROM shadow_pepper_jobs WHERE status<>'done' ORDER BY id LIMIT 1").first();
    if(!job || job.status==='error' || job.lease_until>now())break;
    const token=crypto.randomUUID();
    const lease=await env.DB.prepare("UPDATE shadow_pepper_jobs SET status='running',lease_token=?,lease_until=?,attempts=attempts+1,updated_at=? WHERE id=? AND status IN ('pending','running') AND lease_until<=?") .bind(token,now()+120000,new Date().toISOString(),job.id,now()).run();
    if(!lease.meta?.changes)break;
    try {
      const result=await executePepperJob(env,api,JSON.parse(job.spec),String(applicationId));
      await env.DB.prepare("UPDATE shadow_pepper_jobs SET status='done',result=?,last_error=NULL,lease_until=0,lease_token=NULL,updated_at=? WHERE id=? AND lease_token=?") .bind(JSON.stringify(result),new Date().toISOString(),job.id,token).run();
      completed++;
    }catch(error) {
      const attempts=Number(job.attempts)+1;
      const retry=error.budget||error.status===429||error.status>=500;
      const status=retry && attempts<8?'pending':'error';
      const delay=error.budget?1000:Math.max(error.retryAfter||0,Math.min(300000,5000*2**attempts));
      await env.DB.prepare("UPDATE shadow_pepper_jobs SET status=?,last_error=?,lease_until=?,lease_token=NULL,updated_at=? WHERE id=? AND lease_token=?") .bind(status,String(error).slice(0,500),status==='pending'?now()+delay:0,new Date().toISOString(),job.id,token).run();
      return {completed,error:String(error),job_id:job.id,status};
    }
  }
  return {completed};
}

export async function handleShadowPepperInteraction(i,env,ctx,{discordApi,applicationId}) {
  if (String(i.guild_id)!==PEPPER_GUILD_ID) return null;
  const custom=String(i.data?.custom_id||'');
  if (i.type!==3 || !custom.startsWith('pepper:roles:')) return reply('Use the Shadow Pepper role panel or Stat Tracker’s /r6 command.');
  const groupKey=custom.slice('pepper:roles:'.length);
  const row=await env.DB.prepare('SELECT role_config FROM shadow_pepper_config WHERE id=1').first();
  const config=JSON.parse(row?.role_config||'{}');
  const group=config.groups?.[groupKey];
  const entries=Object.entries(group?.roles||{});
  const choices=i.data?.values||[];
  if (!group || String(i.channel_id)!==String(config.channel_id) || !ID.test(String(i.member?.user?.id||'')) || !entries.length || entries.length>8 || !Array.isArray(choices) || choices.some(x=>!Object.hasOwn(group.roles,x)) || (group.mode==='single'&&choices.length>1)) return reply('This role selection is no longer available. Reopen the current roles panel.');
  const task=async()=>{
    const api=makePepperApi(env,discordApi,20);
    const catalog=await api(BASE+'/roles');
    const ids=entries.map(([,id])=>String(id));
    if (new Set(ids).size!==ids.length || ids.some(id=>!ID.test(id)||id===PEPPER_GUILD_ID||!catalog.some(r=>r.id===id&&!r.managed&&String(r.permissions)==='0'))) throw Error('Role panel configuration needs a staff review.');
    const member=await api(BASE+'/members/'+i.member.user.id);
    const wanted=new Set(choices.map(x=>String(group.roles[x])));
    const held=new Set(member.roles||[]);
    let changed=0;
    for(const id of ids) {
      if(wanted.has(id)===held.has(id))continue;
      // This is the sole DELETE operation: only the invoking member's explicit, nonprivileged panel role.
      await api(BASE+'/members/'+i.member.user.id+'/roles/'+id,wanted.has(id)?'PUT':'DELETE');changed++;
    }
    return changed?'Your roles have been updated.':'Your roles already match that selection.';
  };
  ctx.waitUntil((async()=>{
    let content;
    try{content=await task();}catch(e){content='Could not update roles. '+String(e.message||e).slice(0,200);}
    await discordApi(env,'/webhooks/'+applicationId+'/'+i.token+'/messages/@original','PATCH',{content,allowed_mentions:{parse:[]}});
  })());
  return new Response(JSON.stringify({type:5,data:{flags:64}}),{headers:{'content-type':'application/json'}});
}
