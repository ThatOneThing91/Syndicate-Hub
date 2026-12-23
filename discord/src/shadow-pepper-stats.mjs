// Saved R6 profile shortcuts for Shadow Peppers. This is not Stat Tracker account linking.
const GUILD_ID = '1481877784413606041';
export const PEPPER_STATS_CHANNEL_ID = '1584840769192337450';
const PREFIX = 'pepper:stats:';
const ID = /^\d{16,22}$/;
const COLOR = 8410574;
const TRACKER_HOME = 'https://r6.tracker.network/';
const PLATFORMS = Object.freeze({ubi:'PC / Ubisoft',psn:'PlayStation',xbl:'Xbox'});
const ALLOWED_MENTIONS = {parse:[]};
const response = (type,data) => new Response(JSON.stringify({type,data}),{headers:{'content-type':'application/json'}});
const privateReply = data => response(4,{flags:64,allowed_mentions:ALLOWED_MENTIONS,...(typeof data==='string'?{content:data}:data)});
const button = (label,id,style=2) => ({type:2,style,label,custom_id:PREFIX+id});
const row = (...components) => ({type:1,components});
const link = (label,url) => ({type:2,style:5,label,url});

export async function ensurePepperStatsTables(env) {
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS shadow_pepper_stats_profiles(guild_id TEXT NOT NULL,user_id TEXT NOT NULL,platform TEXT NOT NULL CHECK(platform IN ('ubi','psn','xbl')),player_name TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(guild_id,user_id))").run();
}

export function buildPepperStatsPanel(refs={}) {
  // refs is accepted for the shared panel-builder contract; interaction access stays guild/channel scoped.
  void refs;
  return {
    allowed_mentions:ALLOWED_MENTIONS,
    embeds:[{
      title:'R6 STATS • YOUR PLAYER PROFILE',
      description:'**Set it up once. Find it again with one tap.**\nSave your platform and exact player name below. **My profile** brings back your details and opens your full Tracker page.\n\n**Stats inside Discord**\nUse `/r6` from **Stat Tracker** and fill in the player/platform options Discord shows. Tap **Stats help** for a quick guide.',
      color:COLOR,
      footer:{text:'Shadow Pepper • stats_guide'}
    }],
    components:[row(button('Set up my profile','setup',1),button('My profile','profile'),button('Stats help','help'))]
  };
}

function validateProfile(platform,playerName) {
  if (!Object.hasOwn(PLATFORMS,platform) || typeof playerName!=='string') throw Error('Choose a platform and enter your exact player name.');
  const name=playerName.trim();
  // Preserve case and internal spaces, including console names; reject links, mentions and control characters.
  if (!name || name.length>64 || !/^[\p{L}\p{M}\p{N} ._#'-]+$/u.test(name) || !/[\p{L}\p{N}]/u.test(name)) {
    throw Error('Enter your player name only (up to 64 characters), without a profile URL, @mention, or line break.');
  }
  return {platform,player_name:name};
}

// Verified primary examples (2026-12-22): /r6siege/profile/ubi/Static_R6,
// /r6siege/profile/psn/ejthqnZND, /r6siege/profile/xbl/Fake%20War%20Story.
// A shortcut does not verify that the entered account exists or belongs to the member.
function profileUrl(profile) {
  return `${TRACKER_HOME}r6siege/profile/${profile.platform}/${encodeURIComponent(profile.player_name)}`;
}

function setupModal(userId,saved=null) {
  return response(9,{
    custom_id:PREFIX+'save:'+userId,title:saved?'Edit your R6 profile':'Set up your R6 profile',
    components:[
      {type:18,label:'Platform',description:'Choose the platform whose stats you want to open.',component:{
        type:3,custom_id:'platform',placeholder:'Choose your platform',min_values:1,max_values:1,
        options:Object.entries(PLATFORMS).map(([value,label])=>({label,value,...(saved?.platform===value?{default:true}:{})}))
      }},
      {type:18,label:'Exact player name',description:'Ubisoft name for PC, PSN online ID, or Xbox gamertag.',component:{
        type:4,custom_id:'player_name',style:1,required:true,min_length:1,max_length:64,
        placeholder:'Your player name, exactly as it appears in game',...(saved?{value:saved.player_name}:{})
      }}
    ]
  });
}

function modalProfile(components) {
  if (!Array.isArray(components) || components.length!==2) throw Error('Reopen Set up my profile and complete both fields.');
  const fields=new Map();
  for (const wrapper of components) {
    // Support current Label submission payloads and existing Action Row payloads.
    const child=wrapper?.type===18?wrapper.component:wrapper?.type===1&&wrapper.components?.length===1?wrapper.components[0]:null;
    if (!child || fields.has(child.custom_id) || !['platform','player_name'].includes(child.custom_id)) throw Error('Reopen Set up my profile and complete both fields.');
    fields.set(child.custom_id,child);
  }
  const platform=fields.get('platform'),name=fields.get('player_name');
  if (platform?.type!==3 || !Array.isArray(platform.values) || platform.values.length!==1 || typeof platform.values[0]!=='string' || name?.type!==4 || typeof name.value!=='string') {
    throw Error('Choose one platform and enter your exact player name.');
  }
  return validateProfile(platform.values[0],name.value);
}

function profilePayload(profile,userId,saved=false) {
  return {
    content:'',allowed_mentions:ALLOWED_MENTIONS,
    embeds:[{
      title:saved?'R6 profile saved':'Your R6 profile',
      description:(saved?'Your profile shortcut is saved in Shadow Peppers.':'Here is the profile shortcut you saved in Shadow Peppers.')+'\nOpen your Tracker page below, or use `/r6` from **Stat Tracker** for stats in Discord.\n\nSaving a shortcut does not link or verify your game account. If the page is missing, check your player name/platform or use Tracker search.',
      fields:[{name:'Platform',value:PLATFORMS[profile.platform],inline:true},{name:'Player name',value:'`'+profile.player_name+'`',inline:true}],
      color:COLOR
    }],
    components:[
      row(link('Open my Tracker page',profileUrl(profile)),link('Tracker search',TRACKER_HOME)),
      row(button('Edit profile','edit:'+userId),button('Remove saved profile','remove:'+userId),button('Stats help','help'))
    ]
  };
}

function noProfilePayload() {
  return {
    content:'You haven’t saved an R6 profile yet. Tap **Set up my profile**, choose your platform, and enter your player name once.',
    embeds:[],allowed_mentions:ALLOWED_MENTIONS,
    components:[row(button('Set up my profile','setup',1),link('Tracker search',TRACKER_HOME))]
  };
}

function helpPayload() {
  return {
    embeds:[{
      title:'CHECK YOUR R6 STATS',
      description:'**In Discord**\n1. Type `/r6` in this channel.\n2. Pick the command from **Stat Tracker**.\n3. Complete the player/platform options and send it.\n\n**One tap to your full profile**\nSave your platform and exact player name with **Set up my profile**. After that, **My profile** opens your saved Tracker shortcut without asking for the details again.\n\nIf a lookup fails, check the spelling and platform. Console players who play PC lobbies may need their Ubisoft name for the PC profile.',
      color:COLOR
    }],
    components:[row(button('Set up my profile','setup',1),button('My profile','profile'),link('Tracker search',TRACKER_HOME))]
  };
}

function savedProfileFromMessage(message,applicationId) {
  // The signed interaction includes this app's own previous private message. Its link carries
  // the exact saved name, so editing can prefill immediately without delaying a modal for D1.
  if (String(message?.author?.id)!==String(applicationId)) return null;
  for (const component of (message.components||[]).flatMap(r=>r.components||[])) {
    if (component.type!==2 || component.style!==5 || typeof component.url!=='string') continue;
    try {
      const url=new URL(component.url);
      const match=url.pathname.match(/^\/r6siege\/profile\/(ubi|psn|xbl)\/([^/]+)$/);
      if (url.origin!==new URL(TRACKER_HOME).origin || url.search || url.hash || !match) continue;
      return validateProfile(match[1],decodeURIComponent(match[2]));
    } catch { /* A stale or malformed link falls back to a fresh setup form. */ }
  }
  return null;
}

function deferredProfile(i,env,ctx,{discordApi,applicationId},work) {
  if (!env.DB || typeof ctx?.waitUntil!=='function' || typeof discordApi!=='function' || !ID.test(String(applicationId)) || typeof i.token!=='string' || !i.token || i.token.length>1024) {
    return privateReply('Profile setup is temporarily unavailable. Please try again in a moment.');
  }
  ctx.waitUntil((async()=>{
    let payload;
    try {await ensurePepperStatsTables(env);payload=await work();}
    catch {payload={content:'Your saved profile could not be updated or loaded. Please try again.',embeds:[],components:[]};}
    // Do not expose tokens, profile details, or database errors in logs or replies.
    await discordApi(env,`/webhooks/${applicationId}/${encodeURIComponent(i.token)}/messages/@original`,'PATCH',{...payload,allowed_mentions:ALLOWED_MENTIONS});
  })());
  return response(5,{flags:64});
}

export async function handlePepperStatsInteraction(i,env,ctx,{discordApi,applicationId}) {
  const custom=String(i.data?.custom_id||'');
  if (String(i.guild_id)!==GUILD_ID || !custom.startsWith(PREFIX)) return null;
  const userId=String(i.member?.user?.id||'');
  if (String(i.channel_id)!==PEPPER_STATS_CHANNEL_ID || !ID.test(userId) || i.member?.user?.bot===true || (i.message?.author?.id && String(i.message.author.id)!==String(applicationId))) {
    return privateReply('Open the R6 stats panel in Shadow Peppers to manage your own profile.');
  }
  const action=custom.slice(PREFIX.length);
  const services={discordApi,applicationId};
  if (i.type===3 && i.data.component_type===2) {
    if (action==='setup') return setupModal(userId);
    if (action==='help') return privateReply(helpPayload());
    if (action==='profile') return deferredProfile(i,env,ctx,services,async()=>{
      const saved=await env.DB.prepare('SELECT platform,player_name FROM shadow_pepper_stats_profiles WHERE guild_id=? AND user_id=?').bind(GUILD_ID,userId).first();
      return saved?profilePayload(validateProfile(saved.platform,saved.player_name),userId):noProfilePayload();
    });
    const ownAction=action.match(/^(edit|remove|remove-confirm):(\d{16,22})$/);
    if (ownAction) {
      if (ownAction[2]!==userId) return privateReply('Use **My profile** to manage your own saved details.');
      if (ownAction[1]==='edit') return setupModal(userId,savedProfileFromMessage(i.message,applicationId));
      if (ownAction[1]==='remove') return privateReply({
        content:'Remove your saved R6 profile shortcut from Shadow Peppers? You can set it up again at any time.',
        components:[row(button('Remove my saved profile','remove-confirm:'+userId,4),button('Keep my profile','profile'))]
      });
      return deferredProfile(i,env,ctx,services,async()=>{
        await env.DB.prepare('DELETE FROM shadow_pepper_stats_profiles WHERE guild_id=? AND user_id=?').bind(GUILD_ID,userId).run();
        return {...noProfilePayload(),content:'Your saved R6 profile shortcut has been removed from Shadow Peppers.'};
      });
    }
  }
  if (i.type===5) {
    const save=action.match(/^save:(\d{16,22})$/);
    if (!save || save[1]!==userId) return privateReply('Open **Set up my profile** to save your own profile.');
    let profile;
    try {profile=modalProfile(i.data.components);} catch(error) {return privateReply(error.message);}
    return deferredProfile(i,env,ctx,services,async()=>{
      await env.DB.prepare('INSERT INTO shadow_pepper_stats_profiles(guild_id,user_id,platform,player_name,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(guild_id,user_id) DO UPDATE SET platform=excluded.platform,player_name=excluded.player_name,updated_at=excluded.updated_at')
        .bind(GUILD_ID,userId,profile.platform,profile.player_name,new Date().toISOString()).run();
      return profilePayload(profile,userId,true);
    });
  }
  return privateReply('This profile control is no longer available. Open the current R6 stats panel.');
}
