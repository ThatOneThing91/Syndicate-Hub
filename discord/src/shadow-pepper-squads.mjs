// Persistent, member-operated squad cards for Shadow Peppers.
// Discord verifies and dispatches interactions in index.js before this module runs.
const GUILD = '1481877784413606041';
const ID = /^\d{16,22}$/;
const PREFIX = 'pepper:squad:';
const TTL = 2 * 60 * 60 * 1000;
// A separate named object in the existing namespace wakes only for real squads.
export const PEPPER_SQUAD_ALARM_NAME = 'shadow-peppers-squad-alarm';
const MODES = {
  ranked: {label:'Ranked', title:'Ranked squad finder', size:5, voice:'voice_lobby', emoji:'🏆'},
  casual: {label:'Casual', title:'Good comms. Low pressure.', size:5, voice:'voice_casual', emoji:'🎮'},
  customs: {label:'Customs', title:'Customs & community matches', size:10, voice:'voice_customs', emoji:'⚔️'}
};
const PLATFORMS = {pc:'PC', playstation:'PlayStation', xbox:'Xbox', crossplay:'Crossplay'};
const REGIONS = {na:'North America', eu:'Europe', apac:'Asia-Pacific', sa:'South America', other:'Other / flexible'};
const RANKS = {any:'All ranks welcome', copper:'Copper', bronze:'Bronze', silver:'Silver', gold:'Gold', platinum:'Platinum', emerald:'Emerald', diamond:'Diamond', champion:'Champion'};
const noMentions = () => ({parse:[]});
class SquadError extends Error {}
const response = body => new Response(JSON.stringify(body), {headers:{'content-type':'application/json'}});
const privateReply = (content, components=[]) => response({type:4,data:{flags:64,content,components,allowed_mentions:noMentions()}});
const link = squad => `https://discord.com/channels/${GUILD}/${squad.channel_id}/${squad.message_id}`;
const button = (custom_id,label,style=2,disabled=false) => ({type:2,custom_id,label,style,disabled});
const row = components => ({type:1,components});

export async function ensurePepperSquadTables(env) {
  await env.DB.batch([
    env.DB.prepare(`CREATE TABLE IF NOT EXISTS shadow_pepper_squads(
      id TEXT PRIMARY KEY,owner_id TEXT NOT NULL,channel_id TEXT NOT NULL,message_id TEXT,
      mode TEXT NOT NULL CHECK(mode IN ('ranked','casual','customs')),platform TEXT NOT NULL,
      region TEXT NOT NULL,rank_hint TEXT NOT NULL,open_slots INTEGER NOT NULL CHECK(open_slots BETWEEN 1 AND 9),
      notes TEXT NOT NULL DEFAULT '',status TEXT NOT NULL CHECK(status IN ('creating','open','closed','expired')),
      created_at INTEGER NOT NULL,expires_at INTEGER NOT NULL,version INTEGER NOT NULL DEFAULT 0,
      post_token TEXT,post_until INTEGER NOT NULL DEFAULT 0,
      render_token TEXT,render_until INTEGER NOT NULL DEFAULT 0,rendered_version INTEGER NOT NULL DEFAULT -1,
      render_retry_at INTEGER NOT NULL DEFAULT 0)`),
    env.DB.prepare("CREATE UNIQUE INDEX IF NOT EXISTS shadow_pepper_squads_one_host ON shadow_pepper_squads(owner_id) WHERE status IN ('creating','open')"),
    env.DB.prepare(`CREATE TABLE IF NOT EXISTS shadow_pepper_squad_members(
      squad_id TEXT NOT NULL,user_id TEXT NOT NULL,joined_at INTEGER NOT NULL,
      PRIMARY KEY(squad_id,user_id))`),
    env.DB.prepare('CREATE INDEX IF NOT EXISTS shadow_pepper_squad_members_user ON shadow_pepper_squad_members(user_id)')
  ]);
}

export function buildPepperSquadPanel(mode, refs={}) {
  const m=Object.hasOwn(MODES,mode)?MODES[mode]:null;
  if(!m) throw Error('Unknown squad mode');
  const voice=ID.test(String(refs[m.voice]||''))?`\n**Voice:** <#${refs[m.voice]}>` : '';
  if(mode==='ranked')return {allowed_mentions:noMentions(),embeds:[{
    title:'🏆 RANKED SQUAD FINDER',color:8410574,
    description:`Looking for teammates? Build your five-stack here.\n\n**Create squad** — Open a short form to choose platform, region, rank and the number of players you need.\n**Join squad** — Claim an open spot on a listing below.\n**My squad** — Find your active listing or squad.\n\n${voice?'**Meet in Lobby:** <#'+refs[m.voice]+'> when your squad is ready.':'**Meet in Lobby** when your squad is ready.'}\nHosts can close their listing when ready. Listings expire after two hours.`,
    footer:{text:'Shadow Pepper • Ranked'}
  }],components:[row([
    button(PREFIX+'create:'+mode,'Create squad',1),
    button(PREFIX+'mine:'+mode,'My squad',2)
  ])]};
  const hint=mode==='customs'?'Add a start time, timezone, and any lobby rules in the notes.':'Add your preferred rank, mic needs, or playlist in the form.';
  return {allowed_mentions:noMentions(),embeds:[{
    title:`${m.emoji} ${m.title}`,color:8410574,
    description:`**Create squad** opens a short form. Choose your platform, region, and open spots, then we post the card for you.\n\nTap **Join squad** on a card to claim a spot. The count updates as players join or leave. Hosts can close their post when it is time to play.\n\n${hint}${voice}`,
    footer:{text:'Shadow Peppers • One open post per host • Listings last 2 hours'}
  }],components:[row([
    button(PREFIX+'create:'+mode,'Create squad',1),
    button(PREFIX+'mine:'+mode,'My squad',2)
  ])]};
}

function select(label,custom_id,choices,defaultValue) {
  return {type:18,label,component:{type:3,custom_id,required:true,min_values:1,max_values:1,
    options:Object.entries(choices).map(([value,name])=>({label:name,value,...(value===defaultValue?{default:true}:{})}))}};
}

export function buildPepperSquadModal(mode) {
  const m=Object.hasOwn(MODES,mode)?MODES[mode]:null;
  if(!m) throw Error('Unknown squad mode');
  return {type:9,data:{custom_id:PREFIX+'form:'+mode,title:mode==='customs'?'Create a custom lobby':'Create a '+mode+' squad',components:[
    select('Platform','platform',PLATFORMS),
    select('Region','region',REGIONS),
    select('How many more players do you need?','slots',Object.fromEntries(Array.from({length:m.size-1},(_,n)=>[String(n+1),`${n+1} ${n===0?'player':'players'}`]))),
    select('Rank preference','rank',RANKS,'any'),
    {type:18,label:'Anything teammates should know?',description:mode==='customs'?'Start time, timezone, maps, or lobby rules.':'Mic, preferred rank, start time, or any other details.',component:{type:4,custom_id:'notes',style:2,required:false,max_length:400,placeholder:'Optional — keep it short and friendly.'}}
  ]}};
}

function fields(components) {
  const found={};
  const visit=x=>{
    if(!x||typeof x!=='object')return;
    if(x.custom_id) {
      if(Object.hasOwn(found,x.custom_id))throw new SquadError('A form field was duplicated. Reopen Create squad.');
      found[x.custom_id]=x;
    }
    if(x.component)visit(x.component);
    for(const c of x.components||[])visit(c);
  };
  for(const c of components||[])visit(c);
  return found;
}

function readForm(i,mode) {
  const f=fields(i.data?.components);
  const one=(key,choices)=>{
    const values=f[key]?.values;
    if(!Array.isArray(values)||values.length!==1||!Object.hasOwn(choices,values[0]))throw new SquadError('Please reopen Create squad and choose each field.');
    return values[0];
  };
  const platform=one('platform',PLATFORMS), region=one('region',REGIONS), rank_hint=one('rank',RANKS);
  const slots=f.slots?.values;
  if(!Array.isArray(slots)||slots.length!==1||!/^\d$/.test(slots[0]))throw new SquadError('Choose a valid number of open spots.');
  const open_slots=Number(slots[0]);
  if(open_slots<1||open_slots>=MODES[mode].size)throw new SquadError('Choose a valid number of open spots.');
  const notes=f.notes?.value??'';
  if(typeof notes!=='string'||notes.length>400)throw new SquadError('Keep the notes to 400 characters or fewer.');
  return {platform,region,rank_hint,open_slots,notes:notes.replace(/[\u0000-\u0008\u000b-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g,'').trim()};
}

function safeText(text) {
  return String(text).replace(/[\\`*_{}\[\]()<>|~]/g,'\\$&').replace(/@/g,'@\u200b');
}

async function getRefs(env) {
  const r=await env.DB.prepare("SELECT key,id FROM shadow_pepper_refs WHERE key IN ('ranked','casual','customs','voice_lobby','voice_casual','voice_customs')").all();
  return Object.fromEntries((r.results||[]).map(x=>[x.key,String(x.id)]));
}

function apiFor(env,discordApi,maxCalls=20) {
  let calls=0;
  return async(path,method='GET',body)=>{
    if(++calls>maxCalls)throw new SquadError('The squad card is still updating. Please try again in a moment.');
    const r=await discordApi(env,path,method,body);
    if(![200,201,204].includes(r.status)) {
      const e=new SquadError(r.status===429?'Discord is busy. Please try again in a moment.':'Could not update the squad card. Please try again.');
      e.status=r.status;e.retryAfter=Math.max(0,Number(r.data?.retry_after||r.retryAfter||0)*1000)||0;throw e;
    }
    return r.data;
  };
}

async function getSquad(env,id) {
  return env.DB.prepare('SELECT * FROM shadow_pepper_squads WHERE id=?').bind(id).first();
}

async function members(env,id) {
  return (await env.DB.prepare('SELECT user_id FROM shadow_pepper_squad_members WHERE squad_id=? ORDER BY joined_at,user_id').bind(id).all()).results||[];
}

export function buildPepperSquadCard(squad,roster,refs={}) {
  const m=MODES[squad.mode],open=squad.status==='open'&&Number(squad.expires_at)>Date.now();
  const left=Math.max(0,Number(squad.open_slots)-roster.length);
  const current=m.size-left,existing=m.size-Number(squad.open_slots)-1;
  const status=!open?(squad.status==='closed'?'Closed':'Expired'):left===0?'Full':`${left} ${left===1?'spot':'spots'} open`;
  const rosterText=[`**Host:** <@${squad.owner_id}>`,...(existing?[`**Already with host:** ${existing} ${existing===1?'teammate':'teammates'}`]:[]),...(roster.length?[`**Joined here:** ${roster.map(x=>`<@${x.user_id}>`).join(', ')}`]:[])].join('\n');
  const voice=ID.test(String(refs[m.voice]||''))?`<#${refs[m.voice]}>`:'Agree on a voice room with the host.';
  return {content:'',allowed_mentions:noMentions(),embeds:[{
    title:`${m.emoji} ${m.label} • ${status}`,color:open?8410574:6579300,
    description:rosterText,
    fields:[
      {name:'Platform',value:PLATFORMS[squad.platform],inline:true},
      {name:'Region',value:REGIONS[squad.region],inline:true},
      {name:'Squad',value:`${current}/${m.size} players`,inline:true},
      {name:'Rank preference',value:RANKS[squad.rank_hint],inline:true},
      {name: squad.mode==='ranked'?'Voice lobby':'Suggested voice',value:voice,inline:true},
      {name:'Available until',value:`<t:${Math.floor(Number(squad.expires_at)/1000)}:t> · <t:${Math.floor(Number(squad.expires_at)/1000)}:R>`,inline:false},
      ...(squad.notes?[{name:'Host notes',value:safeText(squad.notes),inline:false}]:[])
    ],footer:{text:`Shadow Peppers • Squad ${squad.id}`}
  }],components:[row([
    button(PREFIX+'join:'+squad.id,'Join squad',1,!open||left===0),
    button(PREFIX+'leave:'+squad.id,'Leave squad',2,!open),
    button(PREFIX+'close:'+squad.id,'Close squad',2,!open)
  ])]};
}

async function expire(env) {
  const r=await env.DB.prepare("UPDATE shadow_pepper_squads SET status='expired',version=version+1 WHERE status IN ('creating','open') AND expires_at<=?").bind(Date.now()).run();
  return Number(r.meta?.changes||0);
}

// Do not wake a Worker on a fixed timer. Arm the one-shot alarm only when
// a card is created/recovered or a Discord edit needs repair.
async function scheduleSquadAlarm(env,when) {
  if(!env.MEMBER_JOIN_GATEWAY||!Number.isFinite(when))return;
  try{
    const r=await env.MEMBER_JOIN_GATEWAY.getByName(PEPPER_SQUAD_ALARM_NAME).fetch('https://internal/pepper-squad-alarm',{method:'POST',body:String(when)});
    if(!r.ok)throw Error('Alarm HTTP '+r.status);
  }catch(e){console.warn('Shadow Peppers squad alarm could not be armed',String(e));}
}

// Both expiration and a dirty card's retry time are persisted in D1. Once
// no work is due, there is no next alarm. An expired/closed card that stays
// inaccessible for 15 minutes is left alone until a user interacts with it.
export async function nextPepperSquadAlarm(env) {
  const next=await env.DB.prepare(`SELECT MIN(due) AS due FROM (
    SELECT MIN(expires_at) AS due FROM shadow_pepper_squads WHERE status IN ('creating','open')
    UNION ALL
    SELECT MIN(MAX(render_retry_at,render_until)) AS due FROM shadow_pepper_squads
     WHERE message_id IS NOT NULL AND version>rendered_version AND expires_at>?
  )`).bind(Date.now()-15*60*1000).first();
  return next?.due==null?null:Math.max(Date.now()+5000,Number(next.due));
}

// Only one request writes a card at a time. A mutation during PATCH increments
// version, preventing release until that new roster has also been rendered.
async function refreshCard(env,api,id,refs) {
  const token=crypto.randomUUID();
  const acquired=await env.DB.prepare('UPDATE shadow_pepper_squads SET render_token=?,render_until=? WHERE id=? AND render_until<=?').bind(token,Date.now()+30000,id,Date.now()).run();
  if(!acquired.meta?.changes)return false;
  try {
    for(let n=0;n<4;n++) {
      const s=await getSquad(env,id);
      if(!s?.message_id||s.render_token!==token||s.render_until<=Date.now())return false;
      const messagePath=`/channels/${s.channel_id}/messages/${s.message_id}`;
      if(s.status==='closed'){
        // Closing always removes the bot's recorded post. A lost DELETE
        // receipt or moderator deletion is an idempotent success on retry.
        try{await api(messagePath,'DELETE');}catch(error){if(error.status!==404)throw error;}
      }else await api(messagePath,'PATCH',buildPepperSquadCard(s,await members(env,id),refs));
      const released=await env.DB.prepare('UPDATE shadow_pepper_squads SET rendered_version=?,render_token=NULL,render_until=0,render_retry_at=0 WHERE id=? AND render_token=? AND version=?').bind(s.version,id,token,s.version).run();
      if(released.meta?.changes)return true;
    }
    return false;
  } finally {
    await env.DB.prepare('UPDATE shadow_pepper_squads SET render_token=NULL,render_until=0 WHERE id=? AND render_token=?').bind(id,token).run();
  }
}

async function publishSquad(env,api,squad,refs,applicationId) {
  if(squad.message_id)return squad;
  const token=crypto.randomUUID();
  const held=await env.DB.prepare("UPDATE shadow_pepper_squads SET post_token=?,post_until=? WHERE id=? AND status='creating' AND message_id IS NULL AND post_until<=?").bind(token,Date.now()+60000,squad.id,Date.now()).run();
  if(!held.meta?.changes)return await getSquad(env,squad.id);
  try {
    // A persistent footer recovers a successful POST whose D1 write was interrupted.
    const history=await api(`/channels/${squad.channel_id}/messages?limit=100`);
    const matches=(history||[]).filter(m=>m.author?.id===String(applicationId)&&m.embeds?.some(e=>e.footer?.text===`Shadow Peppers • Squad ${squad.id}`));
    if(matches.length>1)throw new SquadError('This squad needs a staff check before it can be posted again.');
    const payload=buildPepperSquadCard({...squad,status:'open'},[],refs);
    const posted=matches[0]||await api(`/channels/${squad.channel_id}/messages`,'POST',{...payload,nonce:'sq-'+squad.id,enforce_nonce:true});
    if(!ID.test(String(posted?.id||'')))throw new SquadError('Discord did not confirm the squad post. Try My squad in a moment.');
    await env.DB.prepare("UPDATE shadow_pepper_squads SET message_id=?,status='open',version=version+1,rendered_version=version+1,post_token=NULL,post_until=0 WHERE id=? AND post_token=? AND status='creating'").bind(posted.id,squad.id,token).run();
    return await getSquad(env,squad.id);
  } finally {
    await env.DB.prepare('UPDATE shadow_pepper_squads SET post_token=NULL,post_until=0 WHERE id=? AND post_token=?').bind(squad.id,token).run();
  }
}

async function createSquad(i,env,api,mode,refs,applicationId) {
  const data=readForm(i,mode),owner=i.member.user.id,stamp=Date.now();
  const inserted=await env.DB.prepare(`INSERT OR IGNORE INTO shadow_pepper_squads
    (id,owner_id,channel_id,mode,platform,region,rank_hint,open_slots,notes,status,created_at,expires_at)
    VALUES(?,?,?,?,?,?,?,?,?,'creating',?,?)`).bind(i.id,owner,refs[mode],mode,data.platform,data.region,data.rank_hint,data.open_slots,data.notes,stamp,stamp+TTL).run();
  let s=inserted.meta?.changes?await getSquad(env,i.id):await env.DB.prepare("SELECT * FROM shadow_pepper_squads WHERE owner_id=? AND status IN ('creating','open')").bind(owner).first();
  if(!s)throw new SquadError('Please reopen Create squad and try again.');
  await scheduleSquadAlarm(env,Number(s.expires_at));
  if(!s.message_id)s=await publishSquad(env,api,s,refs,applicationId);
  if(!s.message_id)return {content:'Your squad is being posted. Tap **My squad** again in a moment.'};
  return {content:inserted.meta?.changes?`Your squad is ready: ${link(s)}\nPlayers can join the card. Close it when you are ready to play.`:`You already have an open squad: ${link(s)}\nClose that post before starting another.`};
}

async function mySquads(i,env,api,refs,applicationId) {
  const user=i.member.user.id;
  const r=await env.DB.prepare(`SELECT s.* FROM shadow_pepper_squads s WHERE s.status IN ('creating','open')
    AND (s.owner_id=? OR EXISTS(SELECT 1 FROM shadow_pepper_squad_members m WHERE m.squad_id=s.id AND m.user_id=?))
    ORDER BY CASE WHEN s.owner_id=? THEN 0 ELSE 1 END,s.created_at DESC LIMIT 5`).bind(user,user,user).all();
  const active=r.results||[];
  if(!active.length)return {content:'You are not in an open squad yet. Use **Create squad** or tap **Join squad** on a post.'};
  const lines=[],links=[];
  for(let s of active) {
    if(!s.message_id&&s.owner_id===user){await scheduleSquadAlarm(env,Number(s.expires_at));s=await publishSquad(env,api,s,refs,applicationId);}
    if(!s.message_id){lines.push('Your squad is being posted. Check again in a moment.');continue;}
    try{if(!await refreshCard(env,api,s.id,refs))await scheduleSquadAlarm(env,Date.now()+60000);}catch{await scheduleSquadAlarm(env,Date.now()+60000);}
    lines.push(`**${s.owner_id===user?'Hosting':'Joined'} · ${MODES[s.mode].label}** — ${link(s)}`);
    links.push({type:2,style:5,label:(s.owner_id===user?'Open my ':'Open ')+MODES[s.mode].label.toLowerCase()+' squad',url:link(s)});
  }
  return {content:lines.join('\n'),components:links.length?[row(links)]:[]};
}

async function actOnSquad(i,env,api,action,id,refs) {
  let s=await getSquad(env,id);
  if(!s||s.channel_id!==String(i.channel_id)||s.message_id!==String(i.message?.id||''))throw new SquadError('Open the original squad card to use this button.');
  if(s.status!=='open'||s.expires_at<=Date.now()) {
    try{await refreshCard(env,api,id,refs);}catch{await scheduleSquadAlarm(env,Date.now()+60000);}
    return {content:'This squad is closed or expired. Use **Create squad** to start a fresh post.'};
  }
  const user=i.member.user.id;
  let content;
  if(action==='join') {
    if(user===s.owner_id)return {content:'You are already hosting this squad.'};
    const inserted=await env.DB.prepare(`INSERT OR IGNORE INTO shadow_pepper_squad_members(squad_id,user_id,joined_at)
      SELECT id,?,? FROM shadow_pepper_squads s WHERE id=? AND status='open' AND expires_at>?
      AND owner_id<>? AND (SELECT COUNT(*) FROM shadow_pepper_squad_members m WHERE m.squad_id=s.id)<open_slots`).bind(user,Date.now(),id,Date.now(),user).run();
    if(!inserted.meta?.changes) {
      const present=await env.DB.prepare('SELECT user_id FROM shadow_pepper_squad_members WHERE squad_id=? AND user_id=?').bind(id,user).first();
      content=present?'You are already in this squad.':'That spot has just been filled, or the squad has closed.';
    } else {
      await env.DB.prepare('UPDATE shadow_pepper_squads SET version=version+1 WHERE id=?').bind(id).run();
      const lobby=s.mode==='ranked'&&ID.test(String(refs.voice_lobby||''))?` Meet in <#${refs.voice_lobby}> when you're ready.`:'';
      content=`You joined the squad. Coordinate with the host here: ${link(s)}${lobby}`;
    }
  } else if(action==='leave') {
    if(user===s.owner_id)return {content:'You are the host. Use **Close squad** when you are done recruiting.'};
    const removed=await env.DB.prepare('DELETE FROM shadow_pepper_squad_members WHERE squad_id=? AND user_id=?').bind(id,user).run();
    if(removed.meta?.changes)await env.DB.prepare('UPDATE shadow_pepper_squads SET version=version+1 WHERE id=?').bind(id).run();
    content=removed.meta?.changes?'You left the squad. Your spot is available again.':'You have not joined this squad.';
  } else if(action==='close') {
    let permissions=0n;
    try{permissions=BigInt(i.member.permissions||'0');}catch{}
    if(user!==s.owner_id&&(permissions&(8n|32n|8192n))===0n)return {content:'Only the host or server staff can close this squad.'};
    await env.DB.prepare("UPDATE shadow_pepper_squads SET status='closed',version=version+1 WHERE id=? AND status='open'").bind(id).run();
    content='Squad closed. You can create a new post whenever you need teammates.';
  }
  try{
    const refreshed=await refreshCard(env,api,id,refs);
    if(!refreshed)await scheduleSquadAlarm(env,Date.now()+60000);
    if(action==='close')content+=refreshed?' The listing was removed.':' Listing removal will retry shortly.';
  }catch{
    await scheduleSquadAlarm(env,Date.now()+60000);
    content+=action==='close'?' Listing removal will retry shortly.':' Your choice is saved; the card will refresh as soon as Discord allows.';
  }
  return {content};
}

export async function handlePepperSquadInteraction(i,env,ctx,{discordApi,applicationId}) {
  const custom=String(i.data?.custom_id||'');
  if(String(i.guild_id)!==GUILD||!custom.startsWith(PREFIX))return null;
  if(![3,5].includes(i.type)||!ID.test(String(i.member?.user?.id||''))||!ID.test(String(i.id||'')))return privateReply('This squad action is unavailable. Reopen the current panel.');
  if(i.message?.author?.id&&String(i.message.author.id)!==String(applicationId))return privateReply('Use the original Shadow Peppers squad panel.');
  const [action,target,...extra]=custom.slice(PREFIX.length).split(':');
  if(extra.length)return privateReply('This squad action is unavailable. Reopen the current panel.');
  if(action==='create'&&i.type===3&&Object.hasOwn(MODES,target))return response(buildPepperSquadModal(target));
  if(!((action==='form'&&i.type===5&&Object.hasOwn(MODES,target))||(action==='mine'&&i.type===3&&Object.hasOwn(MODES,target))||(['join','leave','close'].includes(action)&&i.type===3&&ID.test(target))))return privateReply('This squad action is unavailable. Reopen the current panel.');
  ctx.waitUntil((async()=>{
    let result;
    try {
      await ensurePepperSquadTables(env);
      const refs=await getRefs(env);
      if(!Object.keys(MODES).some(mode=>ID.test(refs[mode]||'')&&refs[mode]===String(i.channel_id)))throw new SquadError('Use the squad controls in the Find a Squad channels.');
      if(['form','mine'].includes(action)&&refs[target]!==String(i.channel_id))throw new SquadError('Open the squad panel for this channel.');
      await expire(env);
      const api=apiFor(env,discordApi);
      if(action==='form')result=await createSquad(i,env,api,target,refs,applicationId);
      else if(action==='mine')result=await mySquads(i,env,api,refs,applicationId);
      else result=await actOnSquad(i,env,api,action,target,refs);
    }catch(error){result={content:error instanceof SquadError?error.message:'Could not complete that squad action. Please try again, or use My squad to check a post already in progress.'};}
    const done=await discordApi(env,`/webhooks/${applicationId}/${i.token}/messages/@original`,'PATCH',{...result,allowed_mentions:noMentions()});
    if(![200,201,204].includes(done.status))console.warn('Shadow Peppers squad response could not be delivered',{status:done.status});
  })());
  return response({type:5,data:{flags:64}});
}

// Run only from a one-shot alarm armed by squad activity.
// It never creates or reposts messages, and makes no Discord calls when clean.
export async function maintainPepperSquads(env,{discordApi}) {
  if(!env.DB)return {disabled:true};
  const exists=await env.DB.prepare("SELECT 1 FROM pragma_table_info('shadow_pepper_squads') LIMIT 1").first();
  if(!exists)return {expired:0,refreshed:0,errors:0};
  const expired=await expire(env);
  const pending=(await env.DB.prepare(`SELECT id FROM shadow_pepper_squads
    WHERE message_id IS NOT NULL AND version>rendered_version AND render_retry_at<=? AND render_until<=? AND expires_at>?
    ORDER BY expires_at,id LIMIT 6`).bind(Date.now(),Date.now(),Date.now()-15*60*1000).all()).results||[];
  if(!pending.length)return {expired,refreshed:0,errors:0};
  const refs=await getRefs(env),api=apiFor(env,discordApi,40);
  let refreshed=0,errors=0,deleted=0;
  for(const {id}of pending) {
    try {if(await refreshCard(env,api,id,refs))refreshed++;}
    catch(error) {
      errors++;
      if(error.status===404) {
        // A moderator deleted the card. Free the host without resurrecting it.
        await env.DB.prepare("UPDATE shadow_pepper_squads SET status='closed',version=version+1,rendered_version=version+1,render_retry_at=0 WHERE id=?").bind(id).run();
        deleted++;
      } else {
        const delay=error.status===403?15*60*1000:error.status===429?Math.max(60000,error.retryAfter||0):5*60*1000;
        await env.DB.prepare('UPDATE shadow_pepper_squads SET render_retry_at=? WHERE id=?').bind(Date.now()+delay,id).run();
        if(error.status===429)break;
      }
    }
  }
  return {expired,refreshed,errors,deleted};
}
