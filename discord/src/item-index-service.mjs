// Storage Hunters wiki snapshots and the single Discord index landing panel.
// This module receives parsing/presentation functions explicitly so they can be
// exercised without Discord or Cloudflare, and never fetches a user-supplied URL.
export const ITEM_INDEX_CHANNEL_NAME = '📚・item-index';
export const ITEM_INDEX_TOPIC = 'Storage Hunters item indexes • Open an area for its full scrollable table of names, values and rarity • Wiki checks hourly.';
export const ITEM_INDEX_API = 'https://storagehunters.fandom.com/api.php?action=parse&page=Items&prop=text%7Csections%7Ctemplates%7Crevid&format=json';
const HOUR = 3_600_000;
const RETRY = 900_000;
const MAX_BODY = 6_000_000;
const PANEL_PREFIX = 'item_index:';
const norm = value => String(value || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');

export async function ensureItemIndexTables(env) {
  await env.DB.prepare(`CREATE TABLE IF NOT EXISTS item_index_state (
    id INTEGER PRIMARY KEY CHECK(id=1), snapshot_id TEXT, manifest_json TEXT,
    source_revision INTEGER, source_fetched_at TEXT, synced_at TEXT, checked_at TEXT,
    last_attempt INTEGER NOT NULL DEFAULT 0, next_sync INTEGER NOT NULL DEFAULT 0,
    last_error TEXT, lease_token TEXT, lease_until INTEGER NOT NULL DEFAULT 0,
    channel_id TEXT, category_id TEXT, message_id TEXT, panel_nonce TEXT,
    panel_signature TEXT, panel_verified_at TEXT, panel_next_check INTEGER NOT NULL DEFAULT 0,
    panel_error TEXT
  )`).run();
  await env.DB.prepare(`CREATE TABLE IF NOT EXISTS item_index_sections (
    snapshot_id TEXT NOT NULL, section_id TEXT NOT NULL, section_json TEXT NOT NULL,
    created_at INTEGER NOT NULL, PRIMARY KEY(snapshot_id,section_id)
  )`).run();
  await env.DB.prepare('INSERT OR IGNORE INTO item_index_state(id) VALUES(1)').run();
}

const stateRow = async env => {
  try { return await env.DB.prepare('SELECT * FROM item_index_state WHERE id=1').first(); }
  catch(error) { if (/no such table.*item_index_state/i.test(String(error))) return null; throw error; }
};
const manifestFrom = row => row?.manifest_json ? {
  ...JSON.parse(row.manifest_json), snapshot_id:row.snapshot_id,
  revision:row.source_revision, sourceRevision:row.source_revision,
  sourceFetchedAt:row.source_fetched_at, fetchedAt:row.source_fetched_at,
  checkedAt:row.checked_at, syncedAt:row.synced_at,
  lastError:row.last_error || null, channelId:row.channel_id, messageId:row.message_id,
} : null;

export async function readItemIndex(env) {
  return manifestFrom(await stateRow(env));
}

export async function readItemIndexArea(env, id, snapshotId = null) {
  const state = await stateRow(env);
  const snapshot = snapshotId || state?.snapshot_id;
  // A Discord embed can request its immutable chart after a newer snapshot
  // arrives. Serve that exact retained generation instead of mixing versions.
  if (!snapshot || typeof id !== 'string' || id.length > 200 || !/^[a-f0-9]{64}$/.test(snapshot)) return null;
  const row = await env.DB.prepare('SELECT section_json FROM item_index_sections WHERE snapshot_id=? AND section_id=?').bind(snapshot,id).first();
  if (!row) return null;
  return {...JSON.parse(row.section_json), snapshot_id:snapshot};
}

export async function getItemIndexStatus(env) {
  const row = await stateRow(env);
  if (!row) return {ready:false};
  const manifest = manifestFrom(row);
  return {
    ready:!!(manifest && row.message_id && row.panel_verified_at),
    snapshotId:row.snapshot_id, revision:row.source_revision,
    totalSections:manifest?.totalSections || 0, totalItems:manifest?.totalItems || 0,
    channelId:row.channel_id, channelName:ITEM_INDEX_CHANNEL_NAME,
    categoryId:row.category_id, messageId:row.message_id,
    sourceFetchedAt:row.source_fetched_at, checkedAt:row.checked_at, syncedAt:row.synced_at,
    panelVerifiedAt:row.panel_verified_at,
    nextSync:row.next_sync, nextPanelCheck:row.panel_next_check,
    lastError:row.last_error, panelError:row.panel_error,
    sections:manifest?.sections || [],
  };
}

async function hash(value) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value));
  return [...new Uint8Array(bytes)].map(x=>x.toString(16).padStart(2,'0')).join('');
}

async function boundedWikiJSON(fetcher) {
  const response = await fetcher(ITEM_INDEX_API, {
    headers:{Accept:'application/json','User-Agent':'SyndicateHub-ItemIndex/1.0 (Storage Hunters Discord reference)'},
    signal:AbortSignal.timeout(18_000), redirect:'manual',
  });
  if (!response.ok) throw new Error('Wiki update HTTP ' + response.status);
  const declared = Number(response.headers.get('content-length'));
  if (declared > MAX_BODY) throw new Error('Wiki response exceeds the size limit.');
  if (!response.body) throw new Error('Wiki returned an empty response.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let size=0, text='';
  try {
    while (true) {
      const {done,value} = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_BODY) { await reader.cancel(); throw new Error('Wiki response exceeds the size limit.'); }
      text += decoder.decode(value,{stream:true});
    }
    text += decoder.decode();
  } finally { reader.releaseLock(); }
  try { return JSON.parse(text); } catch { throw new Error('Wiki returned invalid JSON.'); }
}

function catalogSummary(catalog) {
  return {
    schemaVersion:catalog.schemaVersion || 1, sourceURL:catalog.sourceURL,
    totalItems:catalog.totalItems, totalSections:catalog.totalSections,
    sourceGridCount:catalog.sourceGridCount,
    sections:catalog.sections.map(({items,...section})=>({...section,count:items.length,total:items.length})),
    supplementalTables:catalog.supplementalTables || [],
  };
}

async function syncSnapshot(env, options, state, token) {
  const now = options.now();
  if (now < state.next_sync) return;
  await env.DB.prepare('UPDATE item_index_state SET last_attempt=? WHERE id=1 AND lease_token=?').bind(now,token).run();
  try {
    const checkedAt = new Date(options.now()).toISOString();
    const raw = await boundedWikiJSON(options.fetcher);
    const catalog = options.parseCatalog(raw,{fetchedAt:checkedAt});
    const previous = manifestFrom(state);
    const oldCatalog = previous ? {...previous,sections:previous.sections.map(s=>({...s,items:{length:s.count}}))} : null;
    const invalid = options.validateCatalog(catalog,oldCatalog);
    if (invalid) throw new Error(invalid);
    // The Items revision alone does not change when a transcluded data module
    // changes. Hash the rendered catalog content on every successful refresh.
    const snapshot = await hash(JSON.stringify({sections:catalog.sections,supplementalTables:catalog.supplementalTables || []}));
    const summary = JSON.stringify(catalogSummary(catalog));
    const changes = [];
    if (state.snapshot_id !== snapshot) {
      for (const section of catalog.sections) {
        const json = JSON.stringify({...section,sourceRevision:catalog.revision,sourceFetchedAt:catalog.fetchedAt});
        if (new TextEncoder().encode(json).length > 1_500_000) throw new Error('A wiki section exceeds the database size limit.');
        changes.push(env.DB.prepare('INSERT OR REPLACE INTO item_index_sections(snapshot_id,section_id,section_json,created_at) VALUES(?,?,?,?)').bind(snapshot,section.id,json,now));
      }
    }
    changes.push(env.DB.prepare(`UPDATE item_index_state SET snapshot_id=?,manifest_json=?,source_revision=?,
      source_fetched_at=?,checked_at=?,synced_at=CASE WHEN snapshot_id IS NOT ? THEN ? ELSE synced_at END,
      next_sync=?,last_error=NULL,panel_next_check=0 WHERE id=1 AND lease_token=?`)
      .bind(snapshot,summary,catalog.revision,catalog.fetchedAt,checkedAt,snapshot,checkedAt,now+HOUR,token));
    // D1 batch is transactional: readers see either the old complete snapshot
    // or all sections and the new manifest, never a partially written index.
    await env.DB.batch(changes);
    await env.DB.prepare('DELETE FROM item_index_sections WHERE snapshot_id<>(SELECT snapshot_id FROM item_index_state WHERE id=1) AND created_at<?').bind(now-7*24*HOUR).run();
  } catch(error) {
    await env.DB.prepare('UPDATE item_index_state SET next_sync=?,last_error=? WHERE id=1 AND lease_token=?')
      .bind(now+RETRY,String(error.message || error).slice(0,600),token).run();
  }
}

function panelOwned(message, applicationId) {
  if (String(message?.author?.id || '') !== String(applicationId)) return false;
  const walk = parts => (parts || []).some(p=>String(p.custom_id || '').startsWith(PANEL_PREFIX) || walk(p.components));
  return walk(message.components) || message.embeds?.[0]?.title==='📚 Storage Hunters • Item Index';
}

function containsExpected(actual,expected) {
  if (Array.isArray(expected)) return Array.isArray(actual) && actual.length===expected.length && expected.every((v,i)=>containsExpected(actual[i],v));
  if (expected && typeof expected==='object') return actual && typeof actual==='object' && Object.entries(expected).every(([k,v])=>k==='timestamp' ? Date.parse(actual[k])===Date.parse(v) : containsExpected(actual[k],v));
  return actual===expected;
}

function readonlyPermissions(base, guildId, applicationId) {
  // Preserve every view/access bit. Deny ordinary messages and thread posting
  // on this reference channel; the bot retains only the permissions it needs.
  const blocked = 2048n | 64n | (1n<<35n) | (1n<<36n) | (1n<<38n);
  const entries = (base || []).map(x=>({...x,allow:(BigInt(x.allow || '0') & ~blocked).toString(),deny:(BigInt(x.deny || '0') | blocked).toString()}));
  let everyone = entries.find(x=>String(x.id)===String(guildId) && x.type===0);
  if (!everyone) { everyone={id:String(guildId),type:0,allow:'0',deny:blocked.toString()}; entries.push(everyone); }
  const bot = entries.find(x=>String(x.id)===String(applicationId) && x.type===1);
  const allow = 1024n | 2048n | 16384n | 32768n | 65536n | (1n<<34n) | (1n<<35n) | (1n<<38n);
  if (bot) {bot.allow=(BigInt(bot.allow)|allow).toString();bot.deny=(BigInt(bot.deny)&~allow).toString();}
  else entries.push({id:String(applicationId),type:1,allow:allow.toString(),deny:'0'});
  return entries;
}

class DiscordFailure extends Error {
  constructor(action,result) {
    super(action + ' HTTP ' + result.status);
    this.retryAfter = result.status === 429 ? Math.max(1000,Number(result.data?.retry_after || result.retryAfter || 60)*1000) : 60_000;
  }
}

async function maintainPanel(env, options, state, token) {
  const now=options.now();
  if (now < state.panel_next_check) return;
  const manifest=manifestFrom(state);
  if (!manifest) return;
  const call=(path,method='GET',body)=>options.discordApi(env,path,method,body,AbortSignal.timeout(8000));
  const requireOK=(result,action,allowed=[200])=>{
    if (!allowed.includes(result.status)) throw new DiscordFailure(action,result);
    return result.data;
  };
  try {
    const channels=requireOK(await call('/guilds/'+options.guildId+'/channels'),'List item-index channels');
    if (!Array.isArray(channels)) throw new Error('Discord returned an invalid channel list.');
    const anchor=channels.find(c=>c.type===0 && norm(c.name)==='mutations');
    const category=anchor?.parent_id ? channels.find(c=>c.type===4 && String(c.id)===String(anchor.parent_id)) : null;
    let channel=channels.find(c=>c.type===0 && String(c.id)===String(state.channel_id || '')) || channels.find(c=>c.type===0 && norm(c.name)==='item-index');
    if (!channel) {
      const base=category?.permission_overwrites || anchor?.permission_overwrites || [];
      channel=requireOK(await call('/guilds/'+options.guildId+'/channels','POST',{
        name:ITEM_INDEX_CHANNEL_NAME,type:0,topic:ITEM_INDEX_TOPIC,
        ...(category?{parent_id:category.id}:{}),
        permission_overwrites:readonlyPermissions(base,options.guildId,options.applicationId),
        ...(anchor?{position:Number(anchor.position || 0)+1}:{}),
      }),'Create item-index channel',[200,201]);
      if (!channel?.id) throw new Error('Discord did not confirm the new item-index channel.');
    }
    if (channel.guild_id && String(channel.guild_id)!==String(options.guildId)) throw new Error('Item-index channel belongs to another server.');
    await env.DB.prepare('UPDATE item_index_state SET channel_id=?,category_id=? WHERE id=1 AND lease_token=?')
      .bind(String(channel.id),channel.parent_id || null,token).run();
    const desiredPermissions=readonlyPermissions(channel.permission_overwrites || [],options.guildId,options.applicationId);
    if (channel.name!==ITEM_INDEX_CHANNEL_NAME || channel.topic!==ITEM_INDEX_TOPIC || JSON.stringify(channel.permission_overwrites || [])!==JSON.stringify(desiredPermissions)) {
      channel=requireOK(await call('/channels/'+channel.id,'PATCH',{
        name:ITEM_INDEX_CHANNEL_NAME,topic:ITEM_INDEX_TOPIC,permission_overwrites:desiredPermissions,
      }),'Style item-index channel');
    }
    let message=null;
    if (state.message_id) {
      const result=await call('/channels/'+channel.id+'/messages/'+state.message_id);
      if (result.status!==404) {
        const existing=requireOK(result,'Read item-index panel');
        if (!panelOwned(existing,options.applicationId)) throw new Error('Stored item-index panel is not owned by this bot.');
        message=existing;
      }
    }
    if (!message) {
      const recent=requireOK(await call('/channels/'+channel.id+'/messages?limit=100'),'Find item-index panel');
      message=Array.isArray(recent)?recent.find(m=>panelOwned(m,options.applicationId)):null;
    }
    const payload={...options.buildLanding(manifest,{
      checkedAt:state.checked_at,lastError:state.last_error,chartBaseUrl:options.chartBaseUrl,
    }),allowed_mentions:{parse:[]}};
    const signature=await hash(JSON.stringify(payload));
    if (!message) {
      const nonce=state.panel_nonce || ('idx-'+crypto.randomUUID().replaceAll('-','').slice(0,20));
      await env.DB.prepare('UPDATE item_index_state SET panel_nonce=? WHERE id=1 AND lease_token=?').bind(nonce,token).run();
      message=requireOK(await call('/channels/'+channel.id+'/messages','POST',{
        ...payload,nonce,enforce_nonce:true,
      }),'Publish item-index panel',[200,201]);
    } else if (state.panel_signature!==signature) {
      message=requireOK(await call('/channels/'+channel.id+'/messages/'+message.id,'PATCH',payload),'Refresh item-index panel');
    }
    if (!message?.id) throw new Error('Discord did not confirm an item-index message.');
    // Persist the ID before verification. On a failed readback the next pass
    // updates/adopts the same message instead of creating another one.
    await env.DB.prepare('UPDATE item_index_state SET message_id=? WHERE id=1 AND lease_token=?').bind(String(message.id),token).run();
    const verified=requireOK(await call('/channels/'+channel.id+'/messages/'+message.id),'Verify item-index panel');
    if (!panelOwned(verified,options.applicationId) || !containsExpected(verified.components,payload.components) ||
      (payload.embeds && !containsExpected(verified.embeds,payload.embeds))) {
      throw new Error('Item-index panel readback did not match its controls.');
    }
    const verifiedChannel=requireOK(await call('/channels/'+channel.id),'Verify item-index channel');
    if (verifiedChannel.type!==0 || String(verifiedChannel.guild_id)!==String(options.guildId) || verifiedChannel.name!==ITEM_INDEX_CHANNEL_NAME ||
      desiredPermissions.some(expected=>!containsExpected(verifiedChannel.permission_overwrites?.find(actual=>String(actual.id)===String(expected.id)&&actual.type===expected.type),expected))) {
      throw new Error('Item-index channel readback did not match its name or permissions.');
    }
    const checked=new Date(options.now()).toISOString();
    await env.DB.prepare(`UPDATE item_index_state SET message_id=?,panel_signature=?,panel_verified_at=?,
      panel_next_check=?,panel_error=NULL WHERE id=1 AND lease_token=?`)
      .bind(String(message.id),signature,checked,now+HOUR,token).run();
  } catch(error) {
    await env.DB.prepare('UPDATE item_index_state SET panel_error=?,panel_next_check=? WHERE id=1 AND lease_token=?')
      .bind(String(error.message || error).slice(0,600),now+(error.retryAfter || 60_000),token).run();
  }
}

export async function maintainItemIndex(env, configuration) {
  if (!env.DB || !env.DISCORD_BOT_TOKEN) return;
  const options={now:()=>Date.now(),fetcher:fetch,...configuration};
  for (const key of ['parseCatalog','validateCatalog','buildLanding','discordApi']) {
    if (typeof options[key]!=='function') throw new TypeError('Item index requires '+key+'.');
  }
  if (!options.guildId || !options.applicationId) throw new TypeError('Item index requires guild and application IDs.');
  await ensureItemIndexTables(env);
  let state=await stateRow(env);
  const now=options.now();
  if (now<state.next_sync && (!state.snapshot_id || now<state.panel_next_check)) return getItemIndexStatus(env);
  const token=crypto.randomUUID();
  const claim=await env.DB.prepare('UPDATE item_index_state SET lease_token=?,lease_until=? WHERE id=1 AND lease_until<=?')
    .bind(token,now+180_000,now).run();
  if (!Number(claim.meta?.changes || 0)) return getItemIndexStatus(env);
  try {
    state=await stateRow(env);
    await syncSnapshot(env,options,state,token);
    state=await stateRow(env);
    await maintainPanel(env,options,state,token);
  } finally {
    await env.DB.prepare('UPDATE item_index_state SET lease_token=NULL,lease_until=0 WHERE id=1 AND lease_token=?').bind(token).run();
  }
  return getItemIndexStatus(env);
}
