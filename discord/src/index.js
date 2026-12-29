import { runShadowPepper, handleShadowPepperInteraction, maintainPepperSquads, nextPepperSquadAlarm, PEPPER_SQUAD_ALARM_NAME, PEPPER_GUILD_ID } from "./shadow-pepper.mjs";
import { maintainItemIndexFeature, handleItemIndexInteraction, handleItemIndexPublicRequest } from "./item-index.mjs";
// Keep the catalogue in its own scheduled invocation and external-request budget.
export const ITEM_INDEX_CRON = "0-59 * * * *";
async function memberJoinDiag(env,event,detail){
 // Keep a periodic heartbeat. Real joins, reconnects and failures are always recorded.
 if((event==="scheduled"||event==="gateway_start")&&new Date().getUTCMinutes()%15!==0)return;
 try{
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS member_join_diagnostics(id INTEGER PRIMARY KEY AUTOINCREMENT,event TEXT NOT NULL,detail TEXT,created_at TEXT NOT NULL)").run();
  await env.DB.prepare("INSERT INTO member_join_diagnostics(event,detail,created_at) VALUES(?,?,?)").bind(event,String(detail||"").slice(0,500),new Date().toISOString()).run();
 }catch(e){console.error("member join diagnostics write failed",String(e));}
}

import { DurableObject } from "cloudflare:workers";
async function refreshWelcomeMemberStats(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS welcome_member_stats(id INTEGER PRIMARY KEY CHECK(id=1),channel_id TEXT NOT NULL,message_id TEXT NOT NULL,last_total INTEGER,last_online INTEGER,updated_at TEXT NOT NULL)").run();
 let current=await env.DB.prepare("SELECT channel_id,message_id,last_total,last_online,updated_at FROM welcome_member_stats WHERE id=1").first();
 if(current&&String(current.channel_id)!==WELCOME_CHANNEL_ID)current=null;
 if(!current){
  // Adopt a bot welcome from #welcome, never a legacy post in #introductions.
  const channels=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
  const normalize=n=>String(n||"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
  const welcome=channels.status===200&&Array.isArray(channels.data)
   ?channels.data.find(c=>[0,5].includes(c.type)&&(String(c.id)===WELCOME_CHANNEL_ID||normalize(c.name)==="welcome")):null;
  if(!welcome)return;
  const history=await discordApi(env,"/channels/"+welcome.id+"/messages?limit=100");
  if(history.status!==200||!Array.isArray(history.data))return;
  const mostRecent=history.data.find(m=>m.author?.id===APPLICATION_ID&&
   Array.isArray(m.embeds)&&m.embeds.some(e=>e.title==="Welcome!"||String(e.title||"").startsWith("Welcome, "))&&
   m.components?.some(row=>row.components?.some(c=>c.custom_id?.startsWith("welcome_wave:"))));
  if(!mostRecent)return;
  await env.DB.prepare("INSERT INTO welcome_member_stats(id,channel_id,message_id,last_total,last_online,updated_at) VALUES(1,?,?,NULL,NULL,?) ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id,message_id=excluded.message_id,last_total=NULL,last_online=NULL,updated_at=excluded.updated_at WHERE welcome_member_stats.channel_id<>excluded.channel_id")
   .bind(String(welcome.id),String(mostRecent.id),"1970-01-01T00:00:00Z").run();
  current=await env.DB.prepare("SELECT channel_id,message_id,last_total,last_online,updated_at FROM welcome_member_stats WHERE id=1").first();
 }
 if(!current||String(current.channel_id)!==WELCOME_CHANNEL_ID||Date.now()-Date.parse(current.updated_at||"")<60000)return;
 const response=await discordApi(env,"/guilds/"+GUILD_ID+"?with_counts=true");
 if(response.status!==200)throw Error("Welcome count guild query HTTP "+response.status);
 const guild=response.data||{};
 const totalRaw=guild.approximate_member_count??guild.member_count;
 const onlineRaw=guild.approximate_presence_count;
 const total=totalRaw==null?null:Number(totalRaw),online=onlineRaw==null?null:Number(onlineRaw);
 const totalOk=total!==null&&Number.isFinite(total)&&total>=0;
 const onlineOk=online!==null&&Number.isFinite(online)&&online>=0;
 if(!totalOk&&!onlineOk)return;
 const stamp=new Date().toISOString();
 if((!totalOk||total===current.last_total)&&(!onlineOk||online===current.last_online)){
  await env.DB.prepare("UPDATE welcome_member_stats SET updated_at=? WHERE id=1 AND message_id=?").bind(stamp,current.message_id).run();return;
 }
 const result=await discordApi(env,"/channels/"+current.channel_id+"/messages/"+current.message_id);
 if(result.status===404){
  await env.DB.prepare("DELETE FROM welcome_member_stats WHERE id=1 AND message_id=?").bind(current.message_id).run();return;
 }
 if(result.status!==200||!result.data?.embeds?.[0])throw Error("Welcome message cannot be retrieved: "+result.status);
 if(result.data.author?.id!==APPLICATION_ID||!result.data.components?.some(row=>row.components?.some(c=>c.custom_id?.startsWith("welcome_wave:"))))return;
 const old=result.data.embeds[0];
 const fields=(Array.isArray(old.fields)?old.fields:[]).filter(f=>!(totalOk&&f.name==="👥 Server Members")&&!(onlineOk&&f.name==="🟢 Online Now"));
 if(totalOk)fields.push({name:"👥 Server Members",value:total.toLocaleString("en-US"),inline:true});
 if(onlineOk)fields.push({name:"🟢 Online Now",value:online.toLocaleString("en-US"),inline:true});
 const embed={title:old.title,description:old.description,color:old.color,fields,footer:{text:"Member count updates automatically."},
  ...(old.author?{author:{name:old.author.name,...(old.author.icon_url?{icon_url:old.author.icon_url}:{})}}:{}),
  ...(old.thumbnail?.url?{thumbnail:{url:old.thumbnail.url}}:{}),
  ...(old.timestamp?{timestamp:old.timestamp}:{})};
 const edit=await discordApi(env,"/channels/"+current.channel_id+"/messages/"+current.message_id,"PATCH",{embeds:[embed],allowed_mentions:{parse:[]}});
 if(edit.status!==200)throw Error("Welcome count refresh HTTP "+edit.status);
 await env.DB.prepare("UPDATE welcome_member_stats SET last_total=?,last_online=?,updated_at=? WHERE id=1 AND message_id=?")
  .bind(totalOk?total:current.last_total,onlineOk?online:current.last_online,stamp,current.message_id).run();
}
async function ensureJoinTrackingTable(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS member_join_welcomes(user_id TEXT PRIMARY KEY,role_assigned INTEGER NOT NULL DEFAULT 0,welcome_sent INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL,joined_at TEXT,welcome_message_id TEXT,welcome_channel_id TEXT,welcome_lease_until INTEGER NOT NULL DEFAULT 0)").run();
 const columns=await env.DB.prepare("PRAGMA table_info(member_join_welcomes)").all();
 for(const [name,definition] of [["joined_at","TEXT"],["welcome_message_id","TEXT"],["welcome_channel_id","TEXT"],["welcome_lease_until","INTEGER NOT NULL DEFAULT 0"]]){
  if(!(columns.results||[]).some(c=>c.name===name)){
   try{await env.DB.prepare("ALTER TABLE member_join_welcomes ADD COLUMN "+name+" "+definition).run();}
   catch(e){if(!String(e).toLowerCase().includes("duplicate column"))throw e;}
  }
 }
}
function joinChannel(channels,...names){
 const norm=n=>String(n||"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
 return (channels||[]).find(c=>[0,5].includes(c.type)&&names.includes(norm(c.name)))||null;
}
function canonicalJoinTimestamp(value){
 const ms=Date.parse(String(value||""));
 return Number.isFinite(ms)?new Date(ms).toISOString():String(value||"");
}
// Send one branded welcome. Discord's native join message is suppressed separately.
async function handleMemberJoin(env,state,member){
 const user=member?.user;
 if(!env.DB||!user?.id||member.guild_id!==GUILD_ID||user.bot)return;
 await ensureJoinTrackingTable(env);
 const joinedAt=canonicalJoinTimestamp(member.joined_at);
 const prior=await env.DB.prepare("SELECT role_assigned,welcome_sent,joined_at,welcome_message_id,welcome_lease_until FROM member_join_welcomes WHERE user_id=?").bind(user.id).first();
 const sameJoin=!!(joinedAt&&canonicalJoinTimestamp(prior?.joined_at)===joinedAt);
 if(sameJoin&&prior.role_assigned&&prior.welcome_sent&&prior.welcome_message_id)return;
 const rr=await discordApi(env,"/guilds/"+GUILD_ID+"/roles");
 const initiate=rr.status===200&&Array.isArray(rr.data)?rr.data.find(r=>String(r.name||"").trim().toLowerCase()==="initiate"):null;
 let roleDone=!!(sameJoin&&prior?.role_assigned);
 if(initiate&&Array.isArray(member.roles)&&member.roles.includes(initiate.id))roleDone=true;
 if(!roleDone&&initiate){
  const result=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+user.id+"/roles/"+initiate.id,"PUT");
  roleDone=result.status===204;
  if(!roleDone)await memberJoinDiag(env,"role_failure","Initiate role HTTP "+result.status+" for "+user.id+" "+JSON.stringify(result.data||{}).slice(0,170));
 }else if(!initiate)await memberJoinDiag(env,"role_failure","Initiate role missing or roles HTTP "+rr.status);
 if(sameJoin&&prior.welcome_sent&&prior.welcome_message_id){
  if(roleDone&&!prior.role_assigned)await env.DB.prepare("UPDATE member_join_welcomes SET role_assigned=1,updated_at=? WHERE user_id=? AND joined_at=?").bind(new Date().toISOString(),user.id,joinedAt).run();
  return;
 }
 const claimTime=Date.now(),leaseUntil=claimTime+90000;
 const claim=await env.DB.prepare("INSERT INTO member_join_welcomes(user_id,role_assigned,welcome_sent,updated_at,joined_at,welcome_message_id,welcome_channel_id,welcome_lease_until) VALUES(?,?,0,?,?,NULL,NULL,?) ON CONFLICT(user_id) DO UPDATE SET role_assigned=excluded.role_assigned,welcome_sent=0,updated_at=excluded.updated_at,joined_at=excluded.joined_at,welcome_message_id=NULL,welcome_channel_id=NULL,welcome_lease_until=excluded.welcome_lease_until WHERE member_join_welcomes.joined_at IS NOT excluded.joined_at OR ((member_join_welcomes.welcome_sent=0 OR member_join_welcomes.welcome_message_id IS NULL) AND member_join_welcomes.welcome_lease_until<=?)")
  .bind(user.id,roleDone?1:0,new Date().toISOString(),joinedAt,leaseUntil,claimTime).run();
 if(Number(claim.meta?.changes||0)===0)return;
 const channels=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
 const welcome=joinChannel(channels.status===200?channels.data:[],"welcome");
 if(!welcome){
  await env.DB.prepare("UPDATE member_join_welcomes SET role_assigned=?,welcome_sent=0,welcome_lease_until=0,updated_at=? WHERE user_id=? AND joined_at=?").bind(roleDone?1:0,new Date().toISOString(),user.id,joinedAt).run();
  await memberJoinDiag(env,"welcome_failure","Could not find welcome channel; channels HTTP "+channels.status+" user "+user.id);return;
 }
 const guild=await discordApi(env,"/guilds/"+GUILD_ID+"?with_counts=true");
 const totalRaw=Number(state?.memberCount||0)>0?Number(state.memberCount):(guild.status===200?Number(guild.data?.approximate_member_count??guild.data?.member_count):0);
 const onlineRaw=guild.status===200?Number(guild.data?.approximate_presence_count):NaN;
 const guildName=guild.status===200?(guild.data?.name||"Shadow Syndicates"):"Shadow Syndicates";
 const fields=[{name:"Getting started",value:"💬 Visit <#1563067669479948299> to chat.\n🎭 Pick your roles in <#1564527127276290098>.",inline:false}];
 if(Number.isFinite(totalRaw)&&totalRaw>0)fields.push({name:"👥 Server Members",value:totalRaw.toLocaleString("en-US"),inline:true});
 if(Number.isFinite(onlineRaw)&&onlineRaw>=0)fields.push({name:"🟢 Online Now",value:onlineRaw.toLocaleString("en-US"),inline:true});
 const avatar=user.avatar?"https://cdn.discordapp.com/avatars/"+user.id+"/"+user.avatar+(String(user.avatar).startsWith("a_")?".gif":".png")+"?size=256":null;
 const guildIcon=guild.status===200&&guild.data?.icon?"https://cdn.discordapp.com/icons/"+GUILD_ID+"/"+guild.data.icon+(String(guild.data.icon).startsWith("a_")?".gif":".png")+"?size=64":null;
 const memberNumber=Number.isFinite(totalRaw)&&totalRaw>0?totalRaw.toLocaleString("en-US"):"new";
 const memberDisplayName=String(member.nick||user.global_name||user.username||"new member").trim().slice(0,180);
 const payload={allowed_mentions:{parse:[],users:[String(user.id)]},content:"👋 Welcome to "+guildName+", <@"+user.id+">! We're glad you're here.",embeds:[{author:{name:guildName,...(guildIcon?{icon_url:guildIcon}:{})},title:"Welcome, "+memberDisplayName+"!",description:"You've joined "+guildName+"!\nYou're member **#"+memberNumber+"**. Make yourself at home.",color:0x7c3aed,...(avatar?{thumbnail:{url:avatar}}:{}),fields,footer:{text:"Member count updates automatically."},timestamp:new Date().toISOString()}],components:[{type:1,components:[{type:2,style:1,label:"🎟️ Send a welcome sticker",custom_id:"welcome_wave:"+user.id}]}]};
 const sent=await discordApi(env,"/channels/"+welcome.id+"/messages","POST",payload);
 if(sent.status!==200||!sent.data?.id){
  await env.DB.prepare("UPDATE member_join_welcomes SET role_assigned=?,welcome_sent=0,welcome_lease_until=0,updated_at=? WHERE user_id=? AND joined_at=?").bind(roleDone?1:0,new Date().toISOString(),user.id,joinedAt).run();
  await memberJoinDiag(env,"welcome_failure","Welcome message HTTP "+sent.status+" for "+user.id+" "+JSON.stringify(sent.data||{}).slice(0,180));return;
 }
 const now=new Date().toISOString();
 await env.DB.prepare("UPDATE member_join_welcomes SET role_assigned=?,welcome_sent=1,welcome_message_id=?,welcome_channel_id=?,welcome_lease_until=0,updated_at=? WHERE user_id=? AND joined_at=?")
  .bind(roleDone?1:0,String(sent.data.id),String(welcome.id),now,user.id,joinedAt).run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS welcome_member_stats(id INTEGER PRIMARY KEY CHECK(id=1),channel_id TEXT NOT NULL,message_id TEXT NOT NULL,last_total INTEGER,last_online INTEGER,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT INTO welcome_member_stats(id,channel_id,message_id,last_total,last_online,updated_at) VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id,message_id=excluded.message_id,last_total=excluded.last_total,last_online=excluded.last_online,updated_at=excluded.updated_at")
  .bind(String(welcome.id),String(sent.data.id),Number.isFinite(totalRaw)&&totalRaw>0?totalRaw:null,Number.isFinite(onlineRaw)&&onlineRaw>=0?onlineRaw:null,"1970-01-01T00:00:00Z").run();
 await memberJoinDiag(env,"join_result","user "+user.id+" role="+roleDone+" bot_welcome="+sent.data.id+" joined="+joinedAt);
}

// The Gateway can silently stall. Reconcile recently joined members from
// Discord REST to recover missed events and retry transient API failures.
async function reconcileRecentJoins(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await ensureJoinTrackingTable(env);
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS join_reconcile_state(id INTEGER PRIMARY KEY CHECK(id=1),last_run INTEGER NOT NULL)").run();
 const now=Date.now(),prior=await env.DB.prepare("SELECT last_run FROM join_reconcile_state WHERE id=1").first();
 if(prior&&now-Number(prior.last_run)<120000)return;
 await env.DB.prepare("INSERT INTO join_reconcile_state(id,last_run) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET last_run=excluded.last_run").bind(now).run();
 let after="",seen=0,restored=0;
 for(let page=0;page<5;page++){
  const response=await discordApi(env,"/guilds/"+GUILD_ID+"/members?limit=1000"+(after?"&after="+after:""));
  if(response.status!==200||!Array.isArray(response.data)){
   await memberJoinDiag(env,"reconcile_error","List guild members HTTP "+response.status);
   return;
  }
  const members=response.data;
  for(const member of members){
   if(member?.user?.bot||!member?.user?.id||!member?.joined_at)continue;
   seen++;
   const joined=Date.parse(member.joined_at);
   if(!Number.isFinite(joined)||joined<now-90*60000||joined>now+60000)continue;
   const prior=await env.DB.prepare("SELECT joined_at,role_assigned,welcome_sent,welcome_message_id FROM member_join_welcomes WHERE user_id=?").bind(member.user.id).first();
   if(canonicalJoinTimestamp(prior?.joined_at)===canonicalJoinTimestamp(member.joined_at)&&prior.role_assigned&&prior.welcome_sent&&prior.welcome_message_id)continue;
   if(restored>=12)break;
   try{await handleMemberJoin(env,{memberCount:0},{...member,guild_id:GUILD_ID});restored++;}
   catch(e){await memberJoinDiag(env,"reconcile_error",String(e).slice(0,360));}
  }
  if(restored>=12||members.length<1000)break;
  after=members[members.length-1]?.user?.id||"";
  if(!after)break;
 }
 if(restored)await memberJoinDiag(env,"reconcile_restored","Recovered "+restored+" recent join(s); scanned "+seen+" members");
}

// Keep the two navigation links visible in the channel topic, without
// posting a second welcome message on every member join.
async function ensureIntroductionLinksAndStickerReplies(env,channels,intro){
 const general=joinChannel(channels,"general","general-chat");
 const roles=joinChannel(channels,"reaction-roles","reaction-role","choose-your-roles","choose-roles","roles");
 if(general&&roles){
  const guide="💬 General: https://discord.com/channels/"+GUILD_ID+"/"+general.id+" | 🎭 Reaction Roles: https://discord.com/channels/"+GUILD_ID+"/"+roles.id;
  const existing=String(intro.topic||"");
  const marker="🧭 Start here: ";
  const idx=existing.indexOf(marker);
  const prefix=idx>=0?existing.slice(0,idx).trimEnd():existing.trim();
  const next=(prefix?prefix+"\n\n":"")+marker+guide;
  if(next.length<=1024&&next!==existing){
   const patch=await discordApi(env,"/channels/"+intro.id,"PATCH",{topic:next});
   if(patch.status!==200)await memberJoinDiag(env,"welcome_links_error","Intro topic HTTP "+patch.status);
   else await memberJoinDiag(env,"welcome_links_enabled","General and Reaction Roles linked in introductions topic");
  }
 }else{
  await memberJoinDiag(env,"welcome_links_error","Missing channel: general="+Boolean(general)+" reactionRoles="+Boolean(roles));
 }
 // Native reply stickers require that ordinary members can send messages.
 // Preserve all other existing permission bits and overwrites.
 const everyone=(intro.permission_overwrites||[]).find(o=>o.id===GUILD_ID&&o.type===0);
 const SEND_MESSAGES=2048n;
 const allow=BigInt(everyone?.allow||"0"),deny=BigInt(everyone?.deny||"0");
 if(!(allow&SEND_MESSAGES)||(deny&SEND_MESSAGES)){
  const resp=await discordApi(env,"/channels/"+intro.id+"/permissions/"+GUILD_ID,"PUT",{
   type:0,allow:String(allow|SEND_MESSAGES),deny:String(deny&~SEND_MESSAGES)
  });
  if(resp.status===204)await memberJoinDiag(env,"sticker_reply_permissions","Enabled Send Messages for members in introductions");
  else await memberJoinDiag(env,"sticker_reply_error","Permission update HTTP "+resp.status+" "+JSON.stringify(resp.data||{}).slice(0,150));
 }
}

// These Discord system messages supply the native wave/sticker reply control;
// custom bot embeds cannot produce Discord's built-in sticker greeting UI.
async function configureNativeJoinGreeting(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS join_system_settings(id INTEGER PRIMARY KEY CHECK(id=1),last_checked INTEGER NOT NULL,status TEXT)").run();
 const now=Date.now(),prior=await env.DB.prepare("SELECT last_checked FROM join_system_settings WHERE id=1").first();
 if(prior&&now-Number(prior.last_checked)<15*60000)return;
 await env.DB.prepare("INSERT INTO join_system_settings(id,last_checked,status) VALUES(1,?,'checking') ON CONFLICT(id) DO UPDATE SET last_checked=excluded.last_checked").bind(now).run();
 const [cr,gr]=await Promise.all([discordApi(env,"/guilds/"+GUILD_ID+"/channels"),discordApi(env,"/guilds/"+GUILD_ID)]);
 const channels=cr.status===200?cr.data:[];
 const welcome=joinChannel(channels,"welcome");
 const intro=joinChannel(channels,"introductions");
 if(!welcome||!intro||gr.status!==200){await memberJoinDiag(env,"system_welcome_error","Channels "+cr.status+" guild "+gr.status+" welcome="+Boolean(welcome)+" introductions="+Boolean(intro));return;}
 await ensureIntroductionLinksAndStickerReplies(env,channels,intro);
 const flags=Number(gr.data?.system_channel_flags||0),desired=flags|1;
 if(gr.data.system_channel_id===welcome.id&&flags===desired){
  await env.DB.prepare("UPDATE join_system_settings SET status='enabled' WHERE id=1").run();return;
 }
 const patch=await discordApi(env,"/guilds/"+GUILD_ID,"PATCH",{system_channel_id:welcome.id,system_channel_flags:desired});
 if(patch.status===200){
  await env.DB.prepare("UPDATE join_system_settings SET status='enabled' WHERE id=1").run();
  await memberJoinDiag(env,"system_welcome_enabled","Native join notice suppressed; personalized bot welcome enabled in welcome");
 }else{
  await env.DB.prepare("UPDATE join_system_settings SET status=? WHERE id=1").bind("HTTP "+patch.status).run();
  await memberJoinDiag(env,"system_welcome_error","Guild settings HTTP "+patch.status+" "+JSON.stringify(patch.data||{}).slice(0,220));
 }
}
const SHADOW_LEAVE_LOG_CHANNEL = "1564527161216335902";
function shadowRoleIcon(name, position=0) {
 const n=String(name||"").toLowerCase();
 const amount=n.match(/\$?\s*(\d+(?:\.\d+)?)\s*(million|billion|m|b)\b/i);
 if(amount){
  const value=Number(amount[1])*(/^b|billion$/i.test(amount[2])?1000:1);
  if(value>=10000)return "🌌";
  if(value>=5000)return "🐉";
  if(value>=2000)return "👑";
  if(value>=1500)return "🏆";
  if(value>=1000)return "🏦";
  if(value>=550)return "💎";
  if(value>=350)return "💰";
  if(value>=200)return "💵";
  return "🪙";
 }
 if(/sovereign|owner|administrator|\badmin\b/.test(n))return "👑";
 if(/\bpremium\b/.test(n))return "💎";
 if(/\bvip\b|beta tester/.test(n))return "🏅";
 if(/syndicate/.test(n))return "🐺";
 if(/\binitiate\b/.test(n))return "🌙";
 if(/booster|boost/.test(n))return "🚀";
 if(/moderator|\bmod\b|staff|security/.test(n))return "🛡️";
 if(/tester|testing/.test(n))return "🧪";
 if(/verified/.test(n))return "✅";
 if(/event|carnival/.test(n))return "🎭";
 if(/giveaway|winner/.test(n))return "🎁";
 if(/android/.test(n))return "🤖";
 if(/ios|iphone|ipad|apple/.test(n))return "📱";
 if(/windows|desktop|pc/.test(n))return "🖥️";
 if(/xbox|playstation|console/.test(n))return "🎮";
 const palette=["🔮","🗝️","⚔️","🧿","🪄","🦊","⚡","🌀","🪬","🪽","🎯","✨","🦇","🌑","🎟️","🪙"];
 let h=0;for(const c of n)h=(h*31+c.charCodeAt(0))>>>0;
 return palette[(h+Number(position||0))%palette.length];
}
async function applyShadowRoleIcons(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS shadow_role_icon_setup(id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL,updated_at TEXT NOT NULL,summary TEXT)").run();
 const prior=await env.DB.prepare("SELECT status,updated_at FROM shadow_role_icon_setup WHERE id=1").first();
 if(prior&&["done","partial"].includes(prior.status))return;
 if(prior?.status==="running"&&Date.now()-Date.parse(prior.updated_at||"")<120000)return;
 await env.DB.prepare("INSERT INTO shadow_role_icon_setup(id,status,updated_at,summary) VALUES(1,'running',?,NULL) ON CONFLICT(id) DO UPDATE SET status='running',updated_at=excluded.updated_at").bind(new Date().toISOString()).run();
 const response=await discordApi(env,"/guilds/"+GUILD_ID+"/roles");
 if(response.status!==200||!Array.isArray(response.data)){
  await env.DB.prepare("UPDATE shadow_role_icon_setup SET status='partial',updated_at=?,summary=? WHERE id=1").bind(new Date().toISOString(),"Could not list roles: HTTP "+response.status).run();return;
 }
 const roles=response.data.filter(r=>r&&r.id!==GUILD_ID&&!r.managed).sort((a,b)=>Number(a.position||0)-Number(b.position||0));
 const me=await discordApi(env,"/users/@me");
 const botMember=me.status===200&&me.data?.id?await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+me.data.id):{status:0,data:null};
 const botRoles=roles.filter(r=>(botMember.data?.roles||[]).includes(r.id)).map(r=>({name:r.name,id:r.id,position:r.position}));
 let added=0,existing=0,failed=0;const errors=[];
 for(const role of roles){
  if(role.icon||role.unicode_emoji){existing++;continue;}
  let result,attempt=0;
  do{
   result=await discordApi(env,"/guilds/"+GUILD_ID+"/roles/"+role.id,"PATCH",{unicode_emoji:shadowRoleIcon(role.name,role.position)});
   if(result.status!==429||attempt>=4)break;
   const wait=Math.min(5000,Math.max(500,Number(result.data?.retry_after||1)*1000));
   await new Promise(resolve=>setTimeout(resolve,wait));attempt++;
  }while(attempt<5);
  if(result.status===200){added++;}
  else{failed++;errors.push({name:role.name,id:role.id,position:role.position,status:result.status,response:result.data});}
  await new Promise(resolve=>setTimeout(resolve,550));
 }
 const summary=JSON.stringify({eligible:roles.length,added,alreadyIconed:existing,failed,botRolePositions:botRoles,errors:errors.slice(0,20)});
 await env.DB.prepare("UPDATE shadow_role_icon_setup SET status=?,updated_at=?,summary=? WHERE id=1").bind(failed?"partial":"done",new Date().toISOString(),summary).run();
 await memberJoinDiag(env,"role_icons_setup",summary);
}
async function queueShadowMemberLeave(env,user,eventSequence){
 if(!env.DB||!user?.id)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS member_leave_notifications(event_key TEXT PRIMARY KEY,user_id TEXT NOT NULL,display_name TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,message_id TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 const eventKey=String(eventSequence||Date.now())+":"+String(user.id);
 const display=String(user.global_name||user.username||"A member").replace(/[@*_~<>\\]/g,"").slice(0,80)||"A member";
 await env.DB.prepare("INSERT OR IGNORE INTO member_leave_notifications(event_key,user_id,display_name,status,attempts,created_at,updated_at) VALUES(?,?,?,'pending',0,?,?)").bind(eventKey,String(user.id),display,new Date().toISOString(),new Date().toISOString()).run();
}
async function classifyShadowDeparture(env,item){
 const created=Date.parse(item.created_at);
 const responses=await Promise.all([20,22].map(type=>discordApi(env,"/guilds/"+GUILD_ID+"/audit-logs?action_type="+type+"&limit=50")));
 const matches=[];
 for(const response of responses){
  if(response.status!==200||!Array.isArray(response.data?.audit_log_entries))continue;
  for(const entry of response.data.audit_log_entries){
   if(String(entry.target_id)!==String(item.user_id)||![20,22].includes(entry.action_type))continue;
   try{const at=Number(BigInt(entry.id)>>22n)+1420070400000;
    if(Math.abs(at-created)<=90000)matches.push({...entry,at});
   }catch{}
  }
 }
 matches.sort((a,b)=>Math.abs(a.at-created)-Math.abs(b.at-created)||b.action_type-a.action_type);
 for(const entry of matches){
  const claim=await env.DB.prepare("INSERT OR IGNORE INTO departure_audit_matches(audit_id,event_key) VALUES(?,?)").bind(String(entry.id),item.event_key).run();
  const assigned=await env.DB.prepare("SELECT event_key FROM departure_audit_matches WHERE audit_id=?").bind(String(entry.id)).first();
  if(assigned?.event_key===item.event_key)return {entry};
 }
 if(matches.length)return {duplicate:true};
 return {unverified:responses.some(r=>r.status!==200)};
}
async function flushShadowMemberLeaveNotifications(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS member_leave_notifications(event_key TEXT PRIMARY KEY,user_id TEXT NOT NULL,display_name TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,message_id TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS departure_audit_matches(audit_id TEXT PRIMARY KEY,event_key TEXT NOT NULL)").run();
 const pending=await env.DB.prepare("SELECT event_key,user_id,display_name,attempts,created_at FROM member_leave_notifications WHERE status='pending' AND attempts<5 AND created_at<=? ORDER BY created_at LIMIT 10").bind(new Date(Date.now()-25000).toISOString()).all();
 for(const item of pending.results||[]){
  const classification=await classifyShadowDeparture(env,item);
  if(classification.duplicate){
   await env.DB.prepare("UPDATE member_leave_notifications SET status='duplicate',updated_at=? WHERE event_key=?").bind(new Date().toISOString(),item.event_key).run();
   continue;
  }
  const entry=classification.entry;
  const banned=entry?.action_type===22,kicked=entry?.action_type===20;
  const embed={title:banned?"Member banned":kicked?"Member kicked":"Member left",description:"**"+item.display_name+"** "+(banned?"was banned from":kicked?"was kicked from":"left")+" Shadow Syndicate.",color:banned?0xED4245:kicked?0xF0A23B:0x71368A,footer:{text:classification.unverified?"Departure type not verified • Audit log unavailable":"Member departure notification"},timestamp:item.created_at};
  if(entry)embed.fields=[{name:"Reason",value:String(entry.reason||"No reason provided").slice(0,1024)},{name:"Moderator",value:entry.user_id?"<@"+entry.user_id+">":"Unknown"}];
  const digest=await sha("member-left:"+item.event_key);
  const nonce=BigInt("0x"+digest.slice(0,18)).toString();
  const sent=await discordApi(env,"/channels/"+SHADOW_LEAVE_LOG_CHANNEL+"/messages","POST",{
   allowed_mentions:{parse:[]},nonce,enforce_nonce:true,
   embeds:[embed]
  });
  if(sent.status===200&&sent.data?.id){
   await env.DB.prepare("UPDATE member_leave_notifications SET status='sent',message_id=?,attempts=attempts+1,updated_at=? WHERE event_key=?").bind(String(sent.data.id),new Date().toISOString(),item.event_key).run();
  }else{
   await env.DB.prepare("UPDATE member_leave_notifications SET attempts=attempts+1,updated_at=? WHERE event_key=?").bind(new Date().toISOString(),item.event_key).run();
   await memberJoinDiag(env,"member_leave_notice_error","Channel "+SHADOW_LEAVE_LOG_CHANNEL+" HTTP "+sent.status+" for "+item.user_id);
  }
  await new Promise(resolve=>setTimeout(resolve,550));
 }
}
async function ensureShadowLeaveTestMessage(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS member_leave_test_message(id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL DEFAULT 'pending',message_id TEXT,updated_at TEXT NOT NULL)").run();
 const prior=await env.DB.prepare("SELECT status,updated_at FROM member_leave_test_message WHERE id=1").first();
 if(prior?.status==="sent")return;
 if(prior?.status==="sending"&&Date.now()-Date.parse(prior.updated_at||"")<120000)return;
 await env.DB.prepare("INSERT INTO member_leave_test_message(id,status,updated_at) VALUES(1,'sending',?) ON CONFLICT(id) DO UPDATE SET status='sending',updated_at=excluded.updated_at").bind(new Date().toISOString()).run();
 const channel=await discordApi(env,"/channels/"+SHADOW_LEAVE_LOG_CHANNEL);
 if(channel.status!==200||channel.data?.guild_id!==GUILD_ID||![0,5].includes(channel.data?.type)){
  await env.DB.prepare("UPDATE member_leave_test_message SET status='pending',updated_at=? WHERE id=1").bind(new Date().toISOString()).run();
  await memberJoinDiag(env,"member_leave_test_error","Target channel unavailable or not a text channel; HTTP "+channel.status);return;
 }
 const digest=await sha("member-leave-setup-test:"+GUILD_ID+":"+SHADOW_LEAVE_LOG_CHANNEL);
 const nonce=BigInt("0x"+digest.slice(0,18)).toString();
 const result=await discordApi(env,"/channels/"+SHADOW_LEAVE_LOG_CHANNEL+"/messages","POST",{
  allowed_mentions:{parse:[]},nonce,enforce_nonce:true,
  embeds:[{title:"Member leave alerts are online",description:"This is a test message from the Syndicate Hub bot. Future posts here will let you know when someone leaves Shadow Syndicate.",color:0x71368A,footer:{text:"Setup test · no member leave occurred"}}]
 });
 if(result.status===200&&result.data?.id){
  await env.DB.prepare("UPDATE member_leave_test_message SET status='sent',message_id=?,updated_at=? WHERE id=1").bind(String(result.data.id),new Date().toISOString()).run();
  await memberJoinDiag(env,"member_leave_test_sent","Test message sent to "+SHADOW_LEAVE_LOG_CHANNEL);
 }else{
  await env.DB.prepare("UPDATE member_leave_test_message SET status='pending',updated_at=? WHERE id=1").bind(new Date().toISOString()).run();
  await memberJoinDiag(env,"member_leave_test_error","Test message HTTP "+result.status);
 }
}


async function ensureClubNightPollPreview(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 const channelId="1564527125896233073";
 const previousChannelId="1564527161216335902";
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_night_poll_preview(id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL DEFAULT 'pending',message_id TEXT,updated_at TEXT NOT NULL,error TEXT,countdown_message_id TEXT)").run();
 const prior=await env.DB.prepare("SELECT * FROM club_night_poll_preview WHERE id=1").first();
 const target=Date.UTC(2026,10,15,3,0,0),remaining=Math.max(0,target-Date.now());
 // Allow the final edit to succeed before retiring this one-off countdown.
 if(!remaining&&prior?.status==="sent"&&prior.countdown_message_id&&!prior.error&&Date.parse(prior.updated_at)>=target+60000)return;
 if(!await env.DB.prepare("SELECT 1 FROM pragma_table_info('club_night_poll_preview') WHERE name='countdown_message_id' LIMIT 1").first()){
  await env.DB.prepare("ALTER TABLE club_night_poll_preview ADD COLUMN countdown_message_id TEXT").run();
 }
 const days=Math.floor(remaining/86400000),hours=Math.floor((remaining%86400000)/3600000),minutes=Math.floor((remaining%3600000)/60000);
 const plural=(n,unit)=>n+" "+unit+(n===1?"":"s");
 const countdownContent=remaining===0?"✅ **The club status target time has arrived.**":"⏳ **Live countdown to Active status**\n"+plural(days,"day")+" · "+plural(hours,"hour")+" · "+plural(minutes,"minute")+" remaining";
 if(prior?.status==="sent"){
  if(prior.countdown_message_id){
   const updated=await discordApi(env,"/channels/"+channelId+"/messages/"+prior.countdown_message_id,"PATCH",{content:countdownContent,allowed_mentions:{parse:[]}});
   if(updated.status===200){await env.DB.prepare("UPDATE club_night_poll_preview SET updated_at=?,error=NULL WHERE id=1").bind(new Date().toISOString()).run();return;}
   if(updated.status!==404){await memberJoinDiag(env,"club_poll_countdown_error","Countdown update HTTP "+updated.status);return;}
  }
  const created=await discordApi(env,"/channels/"+channelId+"/messages","POST",{content:countdownContent,allowed_mentions:{parse:[]}});
  if(created.status===200&&created.data?.id)await env.DB.prepare("UPDATE club_night_poll_preview SET countdown_message_id=?,updated_at=?,error=NULL WHERE id=1").bind(String(created.data.id),new Date().toISOString()).run();
  else await memberJoinDiag(env,"club_poll_countdown_error","Countdown create HTTP "+created.status);
  return;
 }
 if(prior?.status==="sending"&&Date.now()-Date.parse(prior.updated_at||"")<120000)return;
 await env.DB.prepare("INSERT INTO club_night_poll_preview(id,status,updated_at,error) VALUES(1,'sending',?,NULL) ON CONFLICT(id) DO UPDATE SET status='sending',updated_at=excluded.updated_at,error=NULL").bind(new Date().toISOString()).run();
 for(const oldMessageId of [prior?.message_id,prior?.countdown_message_id].filter(Boolean))for(const oldChannelId of [channelId,previousChannelId]){
  const removed=await discordApi(env,"/channels/"+oldChannelId+"/messages/"+oldMessageId,"DELETE");
  if(removed.status!==204&&removed.status!==404){const error="Could not replace prior poll preview message: HTTP "+removed.status;await env.DB.prepare("UPDATE club_night_poll_preview SET status='pending',updated_at=?,error=? WHERE id=1").bind(new Date().toISOString(),error).run();await memberJoinDiag(env,"club_poll_preview_error",error);return;}
 }
 const channel=await discordApi(env,"/channels/"+channelId);
 if(channel.status!==200||channel.data?.guild_id!==GUILD_ID||![0,5].includes(channel.data?.type)){const error="Target announcements channel unavailable or not text: HTTP "+channel.status;await env.DB.prepare("UPDATE club_night_poll_preview SET status='pending',updated_at=?,error=? WHERE id=1").bind(new Date().toISOString(),error).run();await memberJoinDiag(env,"club_poll_preview_error",error);return;}
 const countdown=await discordApi(env,"/channels/"+channelId+"/messages","POST",{content:countdownContent,allowed_mentions:{parse:[]}});
 if(countdown.status!==200||!countdown.data?.id){const error="Live countdown post HTTP "+countdown.status;await env.DB.prepare("UPDATE club_night_poll_preview SET status='pending',updated_at=?,error=? WHERE id=1").bind(new Date().toISOString(),error).run();await memberJoinDiag(env,"club_poll_preview_error",error);return;}
 await env.DB.prepare("UPDATE club_night_poll_preview SET countdown_message_id=?,updated_at=? WHERE id=1").bind(String(countdown.data.id),new Date().toISOString()).run();
 const when="<t:1794711600:F>";
 const content="@everyone 🌧️☣️ **ACID RAIN EVENT** ☣️🌧️\nWe’re planning to set Shadow Syndicate’s club status to **Active** for the kickoff at "+when+". We’ll launch an **Acid Rain** event to get things rolling.\n\n*See the live countdown above.*";
 const digest=await sha("club-status-poll-announcement-v10:"+GUILD_ID+":"+channelId+":2026-11-14T22:00:00-05:00");
 const nonce=BigInt("0x"+digest.slice(0,18)).toString();
 const result=await discordApi(env,"/channels/"+channelId+"/messages","POST",{allowed_mentions:{parse:["everyone"]},nonce,enforce_nonce:true,content,poll:{question:{text:"Are you ready to set your club status to Active?"},answers:[{poll_media:{text:"Yes — I’ll set my status to Active",emoji:{name:"✅"}}},{poll_media:{text:"No — banished to Dark Realm, doomed to eternal torment!",emoji:{name:"❌"}}}],duration:24,allow_multiselect:false,layout_type:1}});
 if(result.status===200&&result.data?.id){await env.DB.prepare("UPDATE club_night_poll_preview SET status='sent',message_id=?,updated_at=?,error=NULL WHERE id=1").bind(String(result.data.id),new Date().toISOString()).run();await memberJoinDiag(env,"club_poll_preview_sent","Native poll posted to announcements with @everyone; message "+result.data.id);}
 else{const error="Poll preview post HTTP "+result.status+" "+JSON.stringify(result.data||{}).slice(0,300);await env.DB.prepare("UPDATE club_night_poll_preview SET status='pending',updated_at=?,error=? WHERE id=1").bind(new Date().toISOString(),error).run();await memberJoinDiag(env,"club_poll_preview_error",error);}
}

export class MemberJoinGateway extends DurableObject{
 constructor(ctx,env){super(ctx,env);this.socket=null;this.heartbeatTimer=null;this.heartbeatMs=45000;this.waitingForAck=false;this.seq=null;this.session=null;this.memberCount=0;this.connectedAt=0;this.lastAckAt=0;this.lastReadyAt=0;}
 async setPepperSquadAlarm(when){
  // Use a separate named object. Serialize the get/set so concurrent activity
  // cannot replace an earlier deadline with a later one.
  await this.ctx.blockConcurrencyWhile(async()=>{
   const at=Math.max(Date.now()+5000,when),current=await this.ctx.storage.getAlarm();
   if(current===null||at<current)await this.ctx.storage.setAlarm(at);
  });
 }
 async fetch(request){
  if(this.ctx.id.name===PEPPER_SQUAD_ALARM_NAME){
   if(request.method!=="POST"||new URL(request.url).pathname!=="/pepper-squad-alarm")return new Response("Not found",{status:404});
   const when=Number(await request.text());
   if(!Number.isFinite(when)||when<=0)return new Response("Invalid deadline",{status:400});
   await this.setPepperSquadAlarm(when);
   return new Response(null,{status:204});
  }
  try{await memberJoinDiag(this.env,"gateway_start","scheduled binding invoked");await this.connect();return new Response("Gateway listener starting",{status:202});}catch(e){console.error("Discord member gateway connect failed",String(e));return new Response("Gateway listener unavailable",{status:503});}
 }
 async alarm(){
  if(this.ctx.id.name===PEPPER_SQUAD_ALARM_NAME){
   await maintainPepperSquads(this.env,{discordApi});
   const next=await nextPepperSquadAlarm(this.env);
   if(next!==null)await this.setPepperSquadAlarm(next);
   return;
  }
  try{await this.connect();}catch(e){console.error("Discord member gateway reconnect failed",String(e));await this.ctx.storage.setAlarm(Date.now()+15000);}
 }
 async connect(){
  if(this.socket&&(this.socket.readyState===0||this.socket.readyState===1)){
   const now=Date.now(),age=now-this.connectedAt;
   const stale=this.socket.readyState===0?age>30000:
    (this.lastReadyAt===0&&age>90000)||(this.lastAckAt>0&&now-this.lastAckAt>Math.max(120000,this.heartbeatMs*3));
   if(!stale)return;
   await memberJoinDiag(this.env,"gateway_stale","Reconnecting stalled socket age="+age+" state="+this.socket.readyState);
   try{this.socket.close(4000,"Gateway watchdog recovery");}catch{}
   this.socket=null;this.waitingForAck=false;
   if(this.heartbeatTimer){clearTimeout(this.heartbeatTimer);this.heartbeatTimer=null;}
   this.session=null;await this.ctx.storage.delete("discord_session");
  }
  const saved=await this.ctx.storage.get("discord_session")||null;this.session=saved;this.seq=saved?.seq??null;this.memberCount=Number(await this.ctx.storage.get("member_count")||0);
  const root=saved?.resume_gateway_url||"wss://gateway.discord.gg/",url=root+(root.includes("?")?"&":"?")+"v=10&encoding=json";
  await memberJoinDiag(this.env,"gateway_connect","Opening "+root);
  const ws=new WebSocket(url);this.socket=ws;this.connectedAt=Date.now();this.lastReadyAt=0;this.lastAckAt=0;
  ws.addEventListener("open",()=>this.ctx.waitUntil(memberJoinDiag(this.env,"gateway_open","WebSocket opened")));
  ws.addEventListener("message",e=>this.ctx.waitUntil(this.onMessage(ws,e.data).catch(x=>console.error("Discord gateway message error",String(x)))));
  ws.addEventListener("close",e=>{this.ctx.waitUntil(memberJoinDiag(this.env,"gateway_close",String(e.code)+" "+String(e.reason||"")));if(this.socket===ws)this.socket=null;if(this.heartbeatTimer){clearTimeout(this.heartbeatTimer);this.heartbeatTimer=null;}this.waitingForAck=false;this.ctx.waitUntil(this.ctx.storage.setAlarm(Date.now()+15000).catch(()=>{}));console.error("Discord gateway closed",e.code,e.reason||"");});
  ws.addEventListener("error",()=>{try{ws.close();}catch{}});
 }
 send(ws,p){if(ws===this.socket&&ws.readyState===1)ws.send(JSON.stringify(p));}
 scheduleHeartbeat(ws,delay){if(this.heartbeatTimer)clearTimeout(this.heartbeatTimer);this.heartbeatTimer=setTimeout(()=>{if(ws!==this.socket||ws.readyState!==1)return;if(this.waitingForAck){try{ws.close(4000,"Heartbeat acknowledgement timeout");}catch{}return;}this.waitingForAck=true;this.send(ws,{op:1,d:this.seq});this.scheduleHeartbeat(ws,this.heartbeatMs);},delay);}
 async onMessage(ws,raw){
  if(ws!==this.socket)return;const p=JSON.parse(typeof raw==="string"?raw:new TextDecoder().decode(raw));
  if(p.s!==null&&p.s!==undefined){this.seq=p.s;if(this.session){this.session.seq=this.seq;await this.ctx.storage.put("discord_session",this.session);}}
  if(p.op===10){this.ctx.waitUntil(memberJoinDiag(this.env,"gateway_hello","Received HELLO; identifying with intents 3"));this.heartbeatMs=Number(p.d?.heartbeat_interval)||45000;this.scheduleHeartbeat(ws,Math.floor(Math.random()*this.heartbeatMs));if(this.session?.session_id&&this.seq!==null)this.send(ws,{op:6,d:{token:this.env.DISCORD_BOT_TOKEN,session_id:this.session.session_id,seq:this.seq}});else this.send(ws,{op:2,d:{token:this.env.DISCORD_BOT_TOKEN,intents:3,properties:{os:"cloudflare-workers",browser:"syndicate-hub",device:"syndicate-hub"}}});return;}
  if(p.op===11){this.waitingForAck=false;this.lastAckAt=Date.now();return;}if(p.op===1){this.waitingForAck=true;this.send(ws,{op:1,d:this.seq});return;}if(p.op===7){try{ws.close(4001,"Gateway requested reconnect");}catch{}return;}
  if(p.op===9){this.session=null;this.seq=null;await this.ctx.storage.delete("discord_session");setTimeout(()=>{if(ws===this.socket)try{ws.close(4002,"Invalid gateway session");}catch{}},1000);return;}
  if(p.op!==0)return;
  if(p.t==="RESUMED"){this.lastReadyAt=Date.now();this.ctx.waitUntil(memberJoinDiag(this.env,"gateway_resumed","Discord session resumed"));return;}
  if(p.t==="READY"){this.lastReadyAt=Date.now();this.ctx.waitUntil(memberJoinDiag(this.env,"gateway_ready","READY received; bot user "+String(p.d?.user?.id||"unknown")));this.session={session_id:p.d.session_id,resume_gateway_url:p.d.resume_gateway_url,seq:this.seq};await this.ctx.storage.put("discord_session",this.session);return;}
  if(p.t==="GUILD_CREATE"&&p.d?.id===GUILD_ID&&Number.isFinite(p.d.member_count)){this.memberCount=p.d.member_count;await this.ctx.storage.put("member_count",this.memberCount);return;}
  if(p.t==="GUILD_MEMBER_ADD"&&p.d?.guild_id===GUILD_ID){this.ctx.waitUntil(memberJoinDiag(this.env,"member_add","Received join for "+String(p.d?.user?.id||"unknown")));this.memberCount=Number(this.memberCount||0)+1;await this.ctx.storage.put("member_count",this.memberCount);p.d.memberCount=this.memberCount;this.ctx.waitUntil(handleMemberJoin(this.env,this,p.d).catch(e=>console.error("member join processing failed",String(e))));return;}
  if(p.t==="GUILD_MEMBER_REMOVE"&&p.d?.guild_id===GUILD_ID){
   this.memberCount=Math.max(0,Number(this.memberCount||0)-1);await this.ctx.storage.put("member_count",this.memberCount);
   if(p.d?.user?.id){
    this.ctx.waitUntil((async()=>{await ensureJoinTrackingTable(this.env);await this.env.DB.prepare("DELETE FROM member_join_welcomes WHERE user_id=?").bind(p.d.user.id).run();await memberJoinDiag(this.env,"member_remove","Cleared welcome state for "+p.d.user.id);})().catch(e=>console.error("member leave cleanup",String(e))));
    this.ctx.waitUntil(queueShadowMemberLeave(this.env,p.d.user,p.s).catch(e=>console.error("member leave queue",String(e))));
   }
   return;
  }
 }
}
// Automatically maintained Discord status boards. Feed metadata is informational.
const EXECUTOR_CHANNEL = "1563812726118023228";
const EXECUTOR_FEED = "https://weao.xyz/api/status/exploits";
function executorText(value, max = 180) {
 return String(value ?? "Unknown").replace(/[@*_`~<>\[\]\\]/g, "").slice(0, max);
}
function executorLink(value) {
 try { const u = new URL(value); return u.protocol === "https:" && !u.username && !u.password ? u.href.replace(/[()]/g, c => encodeURIComponent(c)) : null; } catch { return null; }
}
function executorNormalize(data) {
 if (!Array.isArray(data) || !data.length || data.length > 200) throw Error("Invalid executor feed");
 const rows = data.filter(x => x && typeof x.title === "string" && typeof x.platform === "string").map(x => ({
  title: executorText(x.title, 80), platform: executorText(x.platform === "Mac" ? "macOS" : x.platform, 40),
  version: executorText(x.version, 70), updatedDate: executorText(x.updatedDate, 90), rbxVersion: executorHash(x.rbxversion),
  updated: typeof x.updateStatus === "boolean" ? x.updateStatus : null,
  detected: typeof x.detected === "boolean" ? x.detected : null,
  unknown: x.unknown === true, possibleBanwave: x.possibleBanwave === true,
  reason: x.detectionReason ? executorText(x.detectionReason, 160) : null,
  website: executorLink(x.websitelink), discord: executorLink(x.discordlink),
  logo: executorLink(x.slug?.logo),
  kind: typeof x.extype === "string" ? (x.extype.endsWith("external") ? "External" : x.extype.endsWith("executor") ? "Internal" : null) : null,
  unc: typeof x.uncPercentage === "number" && x.uncPercentage >= 0 && x.uncPercentage <= 100 ? x.uncPercentage : null,
  sunc: typeof x.suncPercentage === "number" && x.suncPercentage >= 0 && x.suncPercentage <= 100 ? x.suncPercentage : null,
  price: x.free === true ? "Free" : executorText(x.cost || "Not listed", 70)
 }));
 if (!rows.length || rows.length !== data.length) throw Error("Incomplete executor feed");
 return rows.sort((a,b) => a.platform.localeCompare(b.platform) || a.title.localeCompare(b.title));
}
function executorReleaseTime(value) {
 const m = String(value || "").match(/^(\d{2})\/(\d{2})\/(\d{4}) at (\d{1,2}):(\d{2}) (AM|PM) UTC$/);
 if (!m) return null;
 const hour = Number(m[4]) % 12 + (m[6] === "PM" ? 12 : 0);
 const ms = Date.UTC(Number(m[3]), Number(m[1])-1, Number(m[2]), hour, Number(m[5]));
 return Number.isFinite(ms) ? Math.floor(ms/1000) : null;
}
// Each tracker family counts once. Roblox client metadata checks builds, not detection.
const EXECUTOR_SOURCES = [
 {id:"weao",label:"WEAO",url:EXECUTOR_FEED,kind:"weao",group:"weao"},
 {id:"windows",label:"Roblox Windows",url:"https://clientsettings.roblox.com/v2/client-version/WindowsPlayer/channel/LIVE",kind:"roblox",platform:"Windows"},
 {id:"mac",label:"Roblox macOS",url:"https://clientsettings.roblox.com/v2/client-version/MacPlayer/channel/LIVE",kind:"roblox",platform:"macOS"}
];
const executorIdentity = x => x.platform+":"+x.title.toLowerCase().replace(/[^a-z0-9]/g,"");
const executorVersionKey = v => String(v||"").trim().toLowerCase().replace(/^v(?=\d)/,"");
const executorHash = v => typeof v === "string" && /^version-[a-f0-9]{16}$/i.test(v) ? v.toLowerCase() : null;
async function executorReadJSON(url) {
 const r=await fetch(url,{headers:{Accept:"application/json","User-Agent":"WEAO-3PService"},signal:AbortSignal.timeout(10000)});
 if(!r.ok)throw Error("HTTP "+r.status);
 if(Number(r.headers.get("content-length")||0)>1000000)throw Error("Response too large");
 const reader=r.body.getReader();let size=0;const chunks=[];
 try {while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>1000000)throw Error("Response too large");chunks.push(value);}}
 finally{await reader.cancel().catch(()=>{});}
 const bytes=new Uint8Array(size);let offset=0;for(const c of chunks){bytes.set(c,offset);offset+=c.length;}
 return JSON.parse(new TextDecoder().decode(bytes));
}
async function executorCheckSource(env,source,checkedAt) {
 const prior=await env.DB.prepare("SELECT success_at,snapshot FROM executor_source_state WHERE source_id=?").bind(source.id).first();
 let data=null,error=null,successAt=prior?.success_at||null;
 try {
  const raw=await executorReadJSON(source.url);
  if(source.kind==="weao")data=executorNormalize(raw);
  else {const hash=executorHash(raw?.clientVersionUpload);if(!hash)throw Error("Invalid Roblox build response");data={hash,version:executorText(raw.version,70),platform:source.platform};}
  successAt=checkedAt;
 }catch(e){error=String(e).slice(0,200);if(prior?.snapshot){try{data=JSON.parse(prior.snapshot);}catch{data=null;}}console.error("executor source",source.id,error);}
 await env.DB.prepare("INSERT INTO executor_source_state(source_id,checked_at,success_at,snapshot,last_error) VALUES(?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET checked_at=excluded.checked_at,success_at=excluded.success_at,snapshot=excluded.snapshot,last_error=excluded.last_error").bind(source.id,checkedAt,successAt,data?JSON.stringify(data):null,error).run();
 return {...source,data,error,checkedAt,successAt,fresh:!error&&!!data};
}
function executorCombine(sources,fallback=[]) {
 const byId=new Map(sources.map(s=>[s.id,s]));
 const weao=byId.get("weao");
 const base=Array.isArray(weao?.data)?weao.data:fallback;
 const catalog=new Map(base.map(row=>[executorIdentity(row),{...row}]));
 const weaoLookup=new Map((weao?.data||[]).map(row=>[executorIdentity(row),row]));
 for(const [key,row] of catalog) {
  const report=weaoLookup.get(key);
  const reports=report?[{id:"weao",label:"WEAO",group:"weao",fresh:!!weao.fresh,successAt:weao.successAt,...report}]:[];
  const current=reports.filter(r=>r.fresh);
  const listedVersion=executorVersionKey(row.version);
  const sameRelease=current.filter(r=>listedVersion&&listedVersion!=="unknown"&&executorVersionKey(r.version)===listedVersion);
  const statuses=sameRelease.map(r=>r.updated).filter(v=>typeof v==="boolean");
  const detectionReport=reports[0]||null;
  const rb=byId.get(row.platform==="Windows"?"windows":row.platform==="macOS"?"mac":"");
  const buildConflict=!!rb?.fresh&&sameRelease.some(r=>r.updated===true&&r.rbxVersion&&r.rbxVersion!==rb.data.hash);
  row.evidence={reports,currentGroups:current.length?1:0,updateConflict:false,versionConflict:false,detectionConflict:false,buildConflict,
   sameReleaseGroups:sameRelease.length?1:0,compatibilitySources:sameRelease.length?["WEAO"]:[],
   otherReleaseReports:[],conflict:buildConflict,
   reportedUpdated:statuses.length?statuses.every(v=>v):null,
   detectionFresh:!!detectionReport?.fresh,detectionAt:detectionReport?.successAt||null,
   detectionSource:detectionReport?"weao":null,detectionVersion:detectionReport?.version||null,
   detectionReason:detectionReport?.reason||null,detectionBanwave:!!detectionReport?.possibleBanwave,
   savedDetection:detectionReport&&!detectionReport.unknown?detectionReport.detected:null,
   detection:!detectionReport?.fresh||detectionReport.unknown||typeof detectionReport.detected!=="boolean"?null:detectionReport.detected,
   roblox:rb?.fresh&&sameRelease.some(r=>r.rbxVersion)?{hash:rb.data.hash,version:rb.data.version,matches:sameRelease.filter(r=>r.rbxVersion).every(r=>r.rbxVersion===rb.data.hash)}:null};
  row.updated=row.evidence.conflict?null:row.evidence.reportedUpdated;
 }
 return [...catalog.values()].sort((a,b)=>a.platform.localeCompare(b.platform)||a.title.localeCompare(b.title));
}
function executorSourceLine(source) {
 const time=source.fresh?source.checkedAt:source.successAt;
 const stamp=time?" <t:"+Math.floor(Date.parse(time)/1000)+":R>":" · no saved data";
 return (source.fresh?"🟢 ":"🟠 ")+source.label+(source.fresh?" · checked":" · offline, last success")+stamp;
}

function executorBoards(rows,successAt,stale,checkedAt,sources=[]) {
 rows=rows.filter(row=>row.kind!=="External"&&!row.evidence?.reports?.some(report=>report.kind==="External"));
 const trackedCount=rows.length;
 // Filter both live and cached entries before grouping, counting, and pagination.
 const groups=new Map(),icons={Windows:"🖥️",Android:"📱",iOS:"🍎",macOS:"💻"};
 for(const row of rows){if(!groups.has(row.platform))groups.set(row.platform,[]);groups.get(row.platform).push(row);}
 if(!rows.length)groups.set("Executor status",[]);
 const boards=[];
 for(const [platform,entries] of groups){
  const sorted=[...entries].sort((a,b)=>Number(b.updated===true)-Number(a.updated===true)||a.title.localeCompare(b.title));
  const cards=sorted.map(x=>{
   const ev=x.evidence||{},unknown=ev.detection===null||ev.detection===undefined;
   const detection=ev.detectionConflict?"🟠 Detection reports conflict":unknown?"⚪ Current detection unknown":ev.detection?"🔴 Reported detected":"⚪ No detection currently reported";
   const update=ev.updateConflict?"🟠 STATUS REPORTS DISAGREE":ev.buildConflict?"🟠 REPORTED BUILD MISMATCH":x.updated===true?"🟢 REPORTED WORKING":x.updated===false?"🟠 NOT REPORTED WORKING":"⚪ COMPATIBILITY UNKNOWN";
   const release=executorReleaseTime(x.updatedDate);
   const scores=[Number.isFinite(x.unc)?"UNC **"+x.unc+"%**":null,Number.isFinite(x.sunc)?"sUNC **"+x.sunc+"%**":null].filter(Boolean).join("  ·  ");
   const links=[x.website?"[Official website]("+x.website+")":null,x.discord?"[Discord]("+x.discord+")":null].filter(Boolean).join("  •  ");
   const coverage=ev.sameReleaseGroups===1?"WEAO has a live report for this release":"No live WEAO report for this release";
   const checks=[ev.updateConflict?"same-release status conflict":null,ev.buildConflict?"working claim differs from Roblox LIVE build":null].filter(Boolean);
   const reports=ev.reports||[];
   const versionDetails=ev.otherReleaseReports?.length?ev.otherReleaseReports.map(r=>r.label+" lists "+r.version).join(" / "):null;
   const detectionAt=ev.detectionAt?" <t:"+Math.floor(Date.parse(ev.detectionAt)/1000)+":R>":"";
   const description=[
    (x.kind?x.kind+"  ·  ":"")+x.price,"",
    "**"+update+"**  ·  "+detection,
    "Version **"+x.version+"**  ·  "+(release?"Released <t:"+release+":R>":"Release: "+x.updatedDate),scores||null,
    "**Compatibility:** "+coverage+(checks.length?" · ⚠️ "+checks.join(", "):ev.sameReleaseGroups>=2?" · reports agree":""),
    ev.compatibilitySources?.length?"↳ Basis: "+ev.compatibilitySources.join(" + "):null,
    versionDetails?"**Other release:** "+versionDetails+" · separate evidence":null,
    ev.roblox?"**Roblox LIVE:** "+(ev.roblox.matches?"reported build matches":"different build reported"):(["Windows","macOS"].includes(platform)?"**Roblox LIVE:** build check unavailable":null),
    "**Detection report:** "+(ev.detectionSource?"[WEAO](https://weao.gg/)"+" · "+String(ev.detectionVersion||"Unknown"):"No source coverage"),
    ev.detectionAt?"↳ "+(ev.detectionFresh?"Feed retrieved":"Last retrieval")+detectionAt+(ev.detectionFresh?"":" · ⚠️ stale / offline"):null,
    "**Detection assessed:** time not published by source",
    !ev.detectionFresh&&typeof ev.savedDetection==="boolean"?"↳ Saved report: "+(ev.savedDetection?"reported detected":"no detection reported")+"; current status unknown":null,
    ev.detectionBanwave?"⚠️ "+(ev.detectionFresh?"Source reports possible ban wave":"Saved report mentioned possible ban wave"):null,ev.detectionReason?"Source note"+(ev.detectionFresh?"":" (saved)")+": "+ev.detectionReason:null,"",links||"Official links unavailable"
   ].filter(v=>v!==null).join("\n");
   return {title:x.title,...(x.website?{url:x.website}:{}),description,color:!ev.currentGroups?0x747F8D:ev.conflict||ev.detectionConflict?0xF0B232:ev.detection===true?0xED4245:x.updated===false?0xF0B232:0x9B72CF,...(x.logo?{thumbnail:{url:x.logo}}:{})};
  });
  const health=sources.map(executorSourceLine).join("\n");
  const headerText=(stale?"⚠️ **Primary tracker unavailable · saved data may be stale**\n":"")+"**"+entries.length+" executors listed**  ·  **"+trackedCount+" monitored**  ·  Every 5 min\n\n"+(entries.length?"":"**No executor data currently available from the trackers.**\n\n")+"External executors are hidden. WEAO is the only executor-status source; Roblox LIVE build checks are shown separately. Detection is source-reported and may be unknown.\n\n"+health+"\n*Detection reports come from WEAO. Missing or unknown reports remain unknown; Roblox LIVE checks cover client builds separately.*";
  const pages=[[]];let pageChars=0;
  const reserve=headerText.length+400;
  for(const card of cards){const chars=card.title.length+card.description.length;if(chars+reserve>5800)throw Error("Executor card exceeds Discord size budget");if(pages.at(-1).length>=7||pageChars+chars+reserve>5800){pages.push([]);pageChars=0;}pages.at(-1).push(card);pageChars+=chars;}
  for(let p=0;p<pages.length;p++){
   const header={author:{name:"SYNDICATE HUB  /  EXECUTOR WATCH"},title:(icons[platform]||"📊")+" "+platform+(pages.length>1?"  •  "+(p+1)+" of "+pages.length:""),description:headerText,color:stale?0xF0B232:0x9B72CF};
   const last=pages[p].at(-1)||header;last.footer={text:"WEAO • Roblox LIVE build checks | Working ≠ undetected • Detection assessment time unavailable"};last.timestamp=checkedAt;
   boards.push({key:platform+":"+p,payload:{allowed_mentions:{parse:[]},embeds:[header,...pages[p]],components:[{type:1,components:[
    {type:2,style:5,label:"WEAO",url:"https://weao.gg/"}
   ]}]}});
  }
 }
 return boards;
}

const EXECUTOR_PLATFORMS=[
 {key:"windows",platform:"Windows",emoji:"🖥️"},
 {key:"android",platform:"Android",emoji:"📱"},
 {key:"ios",platform:"iOS",emoji:"🍎"},
 {key:"mac",platform:"macOS",emoji:"💻"}
];
function executorVisibleRows(rows){
 return rows.filter(row=>row.kind!=="External"&&!row.evidence?.reports?.some(report=>report.kind==="External"));
}
function executorPlatformButtons(selected){
 return {type:1,components:EXECUTOR_PLATFORMS.map(p=>({type:2,style:p.key===selected?1:2,label:p.platform,emoji:{name:p.emoji},custom_id:"syndicate_executor_"+p.key+"_0"}))};
}
function executorMenuBoard(rows,checkedAt,stale){
 const visible=executorVisibleRows(rows);
 return {key:"menu",payload:{allowed_mentions:{parse:[]},embeds:[{
  author:{name:"SYNDICATE HUB  /  EXECUTOR WATCH"},title:"Executor Status",
  description:"Choose your platform below to view its executor information privately.\n\n"+EXECUTOR_PLATFORMS.map(p=>p.emoji+" **"+p.platform+"** · "+visible.filter(r=>r.platform===p.platform).length+" listed").join("\n")+"\n\nExternal executors are hidden. Status information refreshes every 5 minutes."+(stale?"\n⚠️ Primary tracker unavailable; saved data may be stale.":""),
  color:stale?0xF0B232:0x9B72CF,footer:{text:"Source reports do not guarantee safety."},timestamp:checkedAt
 }],components:[executorPlatformButtons(null)]}};
}
async function executorPlatformPayload(env,key,page=0){
 const platform=EXECUTOR_PLATFORMS.find(p=>p.key===key);
 if(!platform)return {content:"Choose a platform from the executor menu.",embeds:[],components:[]};
 const cached=await env.DB.prepare("SELECT success_at,snapshot,checked_at FROM executor_feed_state WHERE id=1").first();
 if(!cached?.snapshot)return {content:"Executor information is still loading. Try again shortly.",embeds:[],components:[executorPlatformButtons(key)]};
 const snapshot=JSON.parse(cached.snapshot);
 if(!Array.isArray(snapshot))throw Error("Invalid executor snapshot");
 const now=Date.now();
 const recent=Number.isFinite(Date.parse(cached.checked_at))&&now-Date.parse(cached.checked_at)<600000;
 const saved=await env.DB.prepare("SELECT source_id,checked_at,success_at,last_error FROM executor_source_state").all();
 const sources=EXECUTOR_SOURCES.map(source=>{
  const state=(saved.results||[]).find(s=>s.source_id===source.id);
  return {...source,checkedAt:state?.checked_at,successAt:state?.success_at,error:state?.last_error,fresh:recent&&!!state?.success_at&&!state.last_error&&state.success_at===state.checked_at};
 });
 const rows=executorVisibleRows(snapshot).filter(row=>row.platform===platform.platform);
 if(!rows.length)return {content:"No non-external executors are currently listed for "+platform.platform+".",embeds:[],components:[executorPlatformButtons(key)],allowed_mentions:{parse:[]}};
 const stale=!recent||!sources.some(s=>s.kind==="weao"&&s.fresh);
 const boards=executorBoards(rows,cached.success_at,stale,cached.checked_at,sources);
 const selected=Math.max(0,Math.min(boards.length-1,Number.isInteger(page)?page:0));
 const payload={...boards[selected].payload,content:"",components:[executorPlatformButtons(key)]};
 if(boards.length>1)payload.components.push({type:1,components:[
  {type:2,style:2,label:"Previous",custom_id:"syndicate_executor_nav_"+key+"_"+Math.max(0,selected-1),disabled:selected===0},
  {type:2,style:2,label:"Page "+(selected+1)+" / "+boards.length,custom_id:"syndicate_executor_page",disabled:true},
  {type:2,style:2,label:"Next",custom_id:"syndicate_executor_nav_"+key+"_"+(selected+1),disabled:selected===boards.length-1}
 ]});
 return payload;
}
async function cacheWindowsExecutorPages(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS executor_windows_pages(page INTEGER PRIMARY KEY,payload TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 const first=await executorPlatformPayload(env,"windows",0);
 const pageLabel=first.components?.[1]?.components?.find(b=>/^Page [0-9]+ \/ [0-9]+$/.test(b.label||""))?.label;
 const count=pageLabel?Number(pageLabel.split(" / ")[1]):1;
 if(!Number.isInteger(count)||count<1||count>100)throw Error("Invalid Windows executor page count");
 const payloads=[first];
 for(let page=1;page<count;page++)payloads.push(await executorPlatformPayload(env,"windows",page));
 for(const payload of payloads){
  const ids=(payload.components||[]).flatMap(row=>row.components||[]).map(button=>button.custom_id).filter(Boolean);
  if(new Set(ids).size!==ids.length)throw Error("Duplicate Windows result button IDs");
 }
 const updatedAt=new Date().toISOString();
 const statements=payloads.map((payload,page)=>env.DB.prepare("INSERT INTO executor_windows_pages(page,payload,updated_at) VALUES(?,?,?) ON CONFLICT(page) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at").bind(page,JSON.stringify(payload),updatedAt));
 statements.push(env.DB.prepare("DELETE FROM executor_windows_pages WHERE page>=?").bind(count));
 await env.DB.batch(statements);
}
async function interactionBounded(promise,ms=650){
 let timer;
 const timeout=new Promise(resolve=>{timer=setTimeout(()=>resolve(null),ms)});
 const value=await Promise.race([Promise.resolve(promise),timeout]);
 clearTimeout(timer);
 return value;
}
async function deferredComponentWork(i,env,ctx,work,updateOriginal=false){
 const acknowledgement=updateOriginal?{type:6}:{type:5,data:{flags:64}};
 ctx.waitUntil((async()=>{
  let result;
  try{result=await work()}catch(e){console.error("deferred component work",String(e));result=reply("Something went wrong. Please try again.")}
  let payload;
  try{payload=result instanceof Response?await result.json():result}catch(e){console.error("deferred component response parse",String(e));payload=null}
  const data=payload?.data||{content:"Could not load the requested information."};
  const followup=updateOriginal&&payload?.type!==7;
  const url=followup
   ?"https://discord.com/api/v10/webhooks/"+APPLICATION_ID+"/"+i.token+"?wait=true"
   :"https://discord.com/api/v10/webhooks/"+APPLICATION_ID+"/"+i.token+"/messages/@original";
  const body={
   ...(typeof data.content==="string"?{content:data.content}:{}),
   ...(Array.isArray(data.embeds)?{embeds:data.embeds}:{}),
   components:Array.isArray(data.components)?data.components:[],
   allowed_mentions:data.allowed_mentions||{parse:[]}
  };
  if(followup)body.flags=64;
  for(let attempt=0;attempt<3;attempt++){
   try{
    const r=await fetch(url,{method:followup?"POST":"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:AbortSignal.timeout(6000)});
    if(r.ok)return;
    const detail=(await r.text()).slice(0,250);
    if((r.status===429||r.status>=500)&&attempt<2){
     let waitMs=250*(2**attempt);
     if(r.status===429){try{waitMs=Math.min(3000,Math.max(250,Math.ceil(Number(JSON.parse(detail).retry_after||0)*1000)||waitMs))}catch{}}
     await new Promise(resolve=>setTimeout(resolve,waitMs));
     continue;
    }
    console.error("deferred component response",r.status,detail);return;
   }catch(e){
    if(attempt<2){await new Promise(resolve=>setTimeout(resolve,250*(2**attempt)));continue}
    console.error("deferred component response network",String(e));
   }
  }
 })());
 return discordResponse(acknowledgement);
}
async function executorWindowsInteraction(i,env,page){
 let body;
 try{
  const saved=await env.DB.prepare("SELECT payload FROM executor_windows_pages ORDER BY ABS(page-?) LIMIT 1").bind(page).first();
  body=saved?.payload?JSON.parse(saved.payload):await executorPlatformPayload(env,"windows",page);
 }catch(e){
  console.error("Windows executor result",String(e));
  body={content:"Windows information could not be loaded. Tap Windows to try again.",embeds:[],components:[executorPlatformButtons("windows")]};
 }
 body.allowed_mentions={parse:[]};
 return discordResponse({type:i.message?.flags&64?7:4,data:{...body,...(i.message?.flags&64?{}:{flags:64})}});
}

function executorPlatformInteraction(i,env,ctx){
 const match=/^syndicate_executor_(?:nav_)?(windows|android|ios|mac)_([0-9]{1,3})$/.exec(i.data?.custom_id||"");
 if(!match)return reply("Choose a platform from the executor menu.");
 const page=Number(match[2]);
 const updateOriginal=Boolean(i.message?.flags&64);
 if(match[1]==="windows")return deferredComponentWork(i,env,ctx,()=>executorWindowsInteraction(i,env,page),updateOriginal);
 return deferredComponentWork(i,env,ctx,async()=>{
  let body;
  try{body=await executorPlatformPayload(env,match[1],page);}
  catch(e){console.error("executor platform view",String(e));body={content:"Executor information could not be loaded. Try again shortly.",embeds:[],components:[executorPlatformButtons(match[1])]};}
  body.allowed_mentions={parse:[]};
  return {type:updateOriginal?7:4,data:{...body,...(updateOriginal?{}:{flags:64})}};
 },updateOriginal);
}
async function executorDiscord(env, path, method, body) {
 for(let attempt=0;attempt<3;attempt++){
  const r=await fetch("https://discord.com/api/v10"+path,{method,headers:{Authorization:"Bot "+env.DISCORD_BOT_TOKEN,"Content-Type":"application/json"},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(10000)});
  const data=await r.json().catch(()=>({}));
  if(r.status===429&&attempt<2&&Number(data.retry_after)>0&&Number(data.retry_after)<=15){await new Promise(resolve=>setTimeout(resolve,Math.ceil(Number(data.retry_after)*1000)+100));continue;}
  if(!r.ok&&r.status!==404)throw Error("Executor panel Discord HTTP "+r.status+": "+JSON.stringify(data).slice(0,1000));
  return {status:r.status,data};
 }
 throw Error("Discord retry limit");
}
async function refreshExecutorStatus(env) {
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS executor_feed_state(id INTEGER PRIMARY KEY CHECK(id=1),next_run INTEGER NOT NULL DEFAULT 0,success_at TEXT,snapshot TEXT,last_error TEXT,checked_at TEXT)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS executor_status_messages(panel_key TEXT PRIMARY KEY,message_id TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO executor_feed_state(id) VALUES(1)").run();
 const now = Date.now();
 const claim = await env.DB.prepare("UPDATE executor_feed_state SET next_run=? WHERE id=1 AND next_run<=?").bind(now+300000,now).run();
 if (!(claim.meta?.changes > 0)) return;
 const cached = await env.DB.prepare("SELECT * FROM executor_feed_state WHERE id=1").first();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS executor_source_state(source_id TEXT PRIMARY KEY,checked_at TEXT NOT NULL,success_at TEXT,snapshot TEXT,last_error TEXT)").run();
 const checkedAt = new Date().toISOString();
 const results = await Promise.allSettled(EXECUTOR_SOURCES.map(s=>executorCheckSource(env,s,checkedAt)));
 const sources = results.map((r,i)=>r.status==="fulfilled"?r.value:{...EXECUTOR_SOURCES[i],fresh:false,error:"Source check failed",data:null,checkedAt,successAt:null});
 let fallback=[];try{fallback=JSON.parse(cached.snapshot||"[]");}catch{}
 const rows=executorCombine(sources,fallback);
 const primaryLive=sources.some(s=>s.kind==="weao"&&s.fresh);
 const successAt=primaryLive?checkedAt:cached.success_at;
 const error=sources.filter(s=>s.error).map(s=>s.id+": "+s.error).join("; ")||null;
 await env.DB.prepare("UPDATE executor_feed_state SET success_at=?,snapshot=?,last_error=?,checked_at=? WHERE id=1").bind(successAt,JSON.stringify(rows),error,checkedAt).run();
 await cacheWindowsExecutorPages(env);
 const boards=[executorMenuBoard(rows,checkedAt,!primaryLive)];
 for (const board of boards) {
  const key = EXECUTOR_CHANNEL + ":" + board.key;
  const prior = await env.DB.prepare("SELECT message_id FROM executor_status_messages WHERE panel_key=?").bind(key).first();
  let result;
  if (prior) {
   // Pace old-message edits and honor Discord retry_after before continuing.
   await new Promise(resolve=>setTimeout(resolve,2200));
   result = await executorDiscord(env,"/channels/"+EXECUTOR_CHANNEL+"/messages/"+prior.message_id,"PATCH",board.payload);
  }
  if (!prior || result.status === 404) {
   const digest = await sha(key);
   const nonce = BigInt("0x" + digest.slice(0,18)).toString();
   result = await executorDiscord(env,"/channels/"+EXECUTOR_CHANNEL+"/messages","POST",{...board.payload,nonce,enforce_nonce:true});
   if (result.status === 404 || !result.data.id) throw Error("Executor channel unavailable");
  }
  await env.DB.prepare("INSERT INTO executor_status_messages(panel_key,message_id,updated_at) VALUES(?,?,?) ON CONFLICT(panel_key) DO UPDATE SET message_id=excluded.message_id,updated_at=excluded.updated_at").bind(key,result.data.id || prior.message_id,checkedAt).run();
 }
 // Remove only obsolete messages created and recorded by this feature.
 const old = await env.DB.prepare("SELECT panel_key,message_id FROM executor_status_messages WHERE panel_key LIKE ?").bind(EXECUTOR_CHANNEL+":%").all();
 const active = new Set(boards.map(b=>EXECUTOR_CHANNEL+":"+b.key));
 for(const row of old.results || []) if(!active.has(row.panel_key)) {
  await executorDiscord(env,"/channels/"+EXECUTOR_CHANNEL+"/messages/"+row.message_id,"DELETE");
  await env.DB.prepare("DELETE FROM executor_status_messages WHERE panel_key=?").bind(row.panel_key).run();
 }
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS executor_display_state(id INTEGER PRIMARY KEY CHECK(id=1),revision TEXT NOT NULL,board_count INTEGER NOT NULL,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT INTO executor_display_state(id,revision,board_count,updated_at) VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,board_count=excluded.board_count,updated_at=excluded.updated_at").bind("platform-menu-windows-buttons-v3",boards.length,new Date().toISOString()).run();
}

import { WorkerEntrypoint } from "cloudflare:workers";
// Syndicate Hub Discord interactions Worker. Deploy separately with D1 binding DB,
// KEY_ISSUER service binding, DISCORD_BOT_TOKEN secret and the public key below.
// Do not place tokens in this source or a public repository.
const PUBLIC_KEY = "1eb2b56f7eaa6faf6180f687e9bca30369c0073718fd93247e743c36b5f1707b";
const GUILD_ID = "1563067666170646558";
const STAFF_TICKET_PANEL_CHANNEL_ID = "1576809253623046400";
const STAFF_TICKET_PANEL_NAME = "🎟️・staff-tickets";
const STAFF_TICKET_PANEL_REVISION = "staff-private-tickets-v2-admin-close";
const RETIRED_PREMIUM_ROLE_ID = "1564481287710974062";
const APPLICATION_ID = "1563150574805983252";
const PURGE_COMMAND = Object.freeze({
 name:"purge",
 description:"Delete recent messages in this channel",
 type:1,
 dm_permission:false,
 default_member_permissions:"8192",
 options:[
  {type:4,name:"amount",description:"Total messages to delete across the selected users (or anyone if none selected)",required:true,min_value:1,max_value:100},
  {type:6,name:"user",description:"Only delete messages from selected users",required:false},
  ...Array.from({length:9},(_,index)=>({type:6,name:"user"+(index+2),description:"Also include messages from this user",required:false}))
 ]
});
const ROLE_COMMAND = Object.freeze({
 name:"role",
 description:"Add or remove a role for a server member",
 type:1,
 dm_permission:false,
 default_member_permissions:"268435456",
 options:[
  {type:3,name:"action",description:"Choose whether to add or remove the role",required:true,choices:[
   {name:"Add",value:"add"},
   {name:"Remove",value:"remove"}
  ]},
  {type:6,name:"member",description:"Choose the server member",required:true},
  {type:3,name:"role",description:"Search the available roles",required:true,autocomplete:true}
 ]
});
const ROBLOX_ACHIEVEMENT_ROLES = Object.freeze([
 {key:"badge_347118512651055",kind:"badge",source_id:"347118512651055",name:"Yard Rookie",emoji:"🎉",color:0x76539A},
 {key:"badge_4493384153488115",kind:"badge",source_id:"4493384153488115",name:"Bid Starter",emoji:"🔨",color:0x76539A},
 {key:"badge_2156807070186054",kind:"badge",source_id:"2156807070186054",name:"Seasoned Bidder",emoji:"⚖️",color:0x76539A},
 {key:"badge_968672732412664",kind:"badge",source_id:"968672732412664",name:"Auction Legend",emoji:"🏆",color:0x9169B5},
 {key:"badge_4420209178775261",kind:"badge",source_id:"4420209178775261",name:"First Fortune",emoji:"🪙",color:0xA27A3F},
 {key:"badge_293915234199352",kind:"badge",source_id:"293915234199352",name:"Golden Locker",emoji:"🔐",color:0xA27A3F},
 {key:"badge_2832471902565333",kind:"badge",source_id:"2832471902565333",name:"Midnight Appraiser",emoji:"🌙",color:0x76539A},
 {key:"badge_2044362288175197",kind:"badge",source_id:"2044362288175197",name:"Vault Architect",emoji:"🏦",color:0x9169B5},
 {key:"badge_2117324818051101",kind:"badge",source_id:"2117324818051101",name:"Mutation Scholar",emoji:"🧪",color:0x76539A},
 {key:"badge_2958892288718923",kind:"badge",source_id:"2958892288718923",name:"Gavel Keeper",emoji:"🏆",color:0x9169B5},
 {key:"badge_2243860338697823",kind:"badge",source_id:"2243860338697823",name:"Safecracker",emoji:"🔓",color:0x76539A},
 {key:"badge_2061046447793073",kind:"badge",source_id:"2061046447793073",name:"Star Grader",emoji:"🌟",color:0x9169B5},
 {key:"badge_2174958257257604",kind:"badge",source_id:"2174958257257604",name:"Pristine Find",emoji:"💎",color:0x76539A},
 {key:"badge_2384449047183669",kind:"badge",source_id:"2384449047183669",name:"Time Touched",emoji:"⏳",color:0x76539A},
 {key:"badge_826078039185539",kind:"badge",source_id:"826078039185539",name:"Wrecking Crew",emoji:"🚘",color:0x76539A},
 {key:"badge_3478268039149215",kind:"badge",source_id:"3478268039149215",name:"First Shift",emoji:"🌱",color:0x547B72},
 {key:"badge_2636869078828444",kind:"badge",source_id:"2636869078828444",name:"Yard Regular",emoji:"🪙",color:0x547B72},
 {key:"badge_4232052017572890",kind:"badge",source_id:"4232052017572890",name:"Yard Veteran",emoji:"🛠️",color:0x547B72},
 {key:"badge_2369744542087671",kind:"badge",source_id:"2369744542087671",name:"Yard Fixture",emoji:"🌃",color:0x547B72},
 {key:"badge_1711363422123520",kind:"badge",source_id:"1711363422123520",name:"Shadow Treasury",emoji:"💰",color:0xA27A3F},
 {key:"badge_709835839666354",kind:"badge",source_id:"709835839666354",name:"Nothing But Net",emoji:"🏀",color:0x547B72},
 {key:"badge_3295715232604647",kind:"badge",source_id:"3295715232604647",name:"Double Trouble",emoji:"🧬",color:0x76539A},
 {key:"badge_2820769736120374",kind:"badge",source_id:"2820769736120374",name:"Triple Threat",emoji:"🧬",color:0x76539A},
 {key:"badge_2726635232418986",kind:"badge",source_id:"2726635232418986",name:"Mutation Overload",emoji:"☣️",color:0x9169B5},
 {key:"badge_2119370661379569",kind:"badge",source_id:"2119370661379569",name:"Junkyard Archivist",emoji:"📚",color:0x547B72},
 {key:"badge_599586120872973",kind:"badge",source_id:"599586120872973",name:"Back Alley Archivist",emoji:"🗝️",color:0x547B72},
 {key:"badge_4322087043340422",kind:"badge",source_id:"4322087043340422",name:"Farmyard Forager",emoji:"🌿",color:0x547B72},
 {key:"badge_1542612394801402",kind:"badge",source_id:"1542612394801402",name:"Shipyard Salvager",emoji:"⚓",color:0x547B72},
 {key:"badge_1523977774949788",kind:"badge",source_id:"1523977774949788",name:"Lucky Beachcomber",emoji:"🏖️",color:0x547B72},
 {key:"badge_1951652142311679",kind:"badge",source_id:"1951652142311679",name:"Power Plant Specialist",emoji:"⚡",color:0x547B72},
 {key:"badge_4343718850734940",kind:"badge",source_id:"4343718850734940",name:"Business Bay Broker",emoji:"🏙️",color:0x547B72},
 {key:"badge_1748654945450203",kind:"badge",source_id:"1748654945450203",name:"Mine Cartographer",emoji:"⛏️",color:0x547B72},
 {key:"badge_3443940266061497",kind:"badge",source_id:"3443940266061497",name:"Cargo Captain",emoji:"🚢",color:0x547B72},
 {key:"badge_2779271482766260",kind:"badge",source_id:"2779271482766260",name:"Rail Runner",emoji:"🚂",color:0x547B72},
 {key:"badge_253397934063860",kind:"badge",source_id:"253397934063860",name:"Fish Finder",emoji:"🎣",color:0x547B72},
 {key:"badge_3416683540311532",kind:"badge",source_id:"3416683540311532",name:"Lost & Found Keeper",emoji:"🧳",color:0x547B72},
 {key:"badge_2991713882977619",kind:"badge",source_id:"2991713882977619",name:"Lost Ledger Keeper",emoji:"📜",color:0x547B72},
 {key:"pass_1883008475",kind:"gamepass",source_id:"1883008475",name:"Custom Ride",emoji:"🛻",color:0xA27A3F},
 {key:"pass_1875507163",kind:"gamepass",source_id:"1875507163",name:"Quick Seller",emoji:"💸",color:0xA27A3F},
 {key:"pass_1907078250",kind:"gamepass",source_id:"1907078250",name:"Plot Architect",emoji:"🏗️",color:0x76539A},
 {key:"pass_1874691200",kind:"gamepass",source_id:"1874691200",name:"Lucky Grader",emoji:"🍀",color:0x547B72},
 {key:"pass_1919438589",kind:"gamepass",source_id:"1919438589",name:"Gavel Collector",emoji:"🏆",color:0xA27A3F},
 {key:"pass_1874365193",kind:"gamepass",source_id:"1874365193",name:"Heavy Hauler",emoji:"🚚",color:0x76539A},
 {key:"pass_1874793187",kind:"gamepass",source_id:"1874793187",name:"Bottomless Pack",emoji:"🎒",color:0x76539A},
 {key:"pass_1875633189",kind:"gamepass",source_id:"1875633189",name:"Celebrity",emoji:"🌟",color:0xA27A3F},
 {key:"pass_1874943185",kind:"gamepass",source_id:"1874943185",name:"The Grand Exchange",emoji:"🛒",color:0xA27A3F},
 {key:"pass_1876311152",kind:"gamepass",source_id:"1876311152",name:"Deal Chaser",emoji:"⏱️",color:0x547B72}
]);


const INDEX_BADGE_IDS = new Set(["2119370661379569","599586120872973","4322087043340422","1542612394801402","1523977774949788","1951652142311679","4343718850734940","1748654945450203","3443940266061497","2779271482766260","253397934063860","3416683540311532","2991713882977619"]);
const INDEX_MASTERY_ROLE = Object.freeze({key:"mastery_index",kind:"mastery",source_id:"all_index_badges",name:"Grand Archivist",emoji:"📚",color:0xB58AF0});
const ROBLOX_MANAGED_ROLES = Object.freeze([...ROBLOX_ACHIEVEMENT_ROLES,INDEX_MASTERY_ROLE]);

const LINK_ROBLOX_COMMAND = Object.freeze({
 name:"link-roblox",
 description:"Check public Roblox inventory for badge/gamepass roles; ownership is not verified",
 type:1,
 dm_permission:false,
 options:[{type:3,name:"username_or_id",description:"Username or ID for public inventory; blank starts Roblox sign-in for private inventory",required:false}]
});
const UNLINK_ROBLOX_COMMAND = Object.freeze({
 name:"unlink-roblox",description:"Unlink a server member’s Roblox account",type:1,dm_permission:false,
 default_member_permissions:"8",
 options:[{type:6,name:"member",description:"Server member whose Roblox account you want to unlink",required:true}]
});
const ADMIN_LINK_ROBLOX_COMMAND = Object.freeze({
 name:"link-member-roblox",description:"Link a member’s public Roblox profile and sync their roles",type:1,dm_permission:false,
 default_member_permissions:"8",
 options:[
  {type:6,name:"member",description:"Server member whose Roblox account you want to link",required:true},
  {type:3,name:"username_or_id",description:"Their Roblox username or numeric user ID",required:true,min_length:1,max_length:50}
 ]
});
const BIRTHDAY_COMMAND = Object.freeze({
 name:"birthday",
 description:"View a server member's saved birthday",
 type:1,
 dm_permission:false,
 options:[{type:6,name:"user",description:"Choose a server member",required:true}]
});

const enc = new TextEncoder();
const hexBytes = s => new Uint8Array(s.match(/../g).map(x=>parseInt(x,16)));
const sha = async s => [...new Uint8Array(await crypto.subtle.digest("SHA-256",enc.encode(s)))].map(x=>x.toString(16).padStart(2,"0")).join("");
const reply = (message,ephemeral=true) => new Response(JSON.stringify({type:4,data:{content:message,flags:ephemeral?64:0,allowed_mentions:{parse:[]}}}),{headers:{"content-type":"application/json"}});

function birthdayDateLabel(month,day){
 return new Intl.DateTimeFormat("en-US",{month:"long",day:"numeric",timeZone:"UTC"}).format(new Date(Date.UTC(2000,Number(month)-1,Number(day))));
}
async function ensureBirthdayTable(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_birthdays(user_id TEXT PRIMARY KEY,birth_month INTEGER NOT NULL,birth_day INTEGER NOT NULL,updated_at TEXT NOT NULL)").run();
}
function birthdaySetModal(saved){
 const value=saved?String(saved.birth_month).padStart(2,"0")+"/"+String(saved.birth_day).padStart(2,"0"):"";
 return new Response(JSON.stringify({type:9,data:{custom_id:"syndicate_birthday_modal",title:"Set Your Birthday",components:[{type:1,components:[{type:4,custom_id:"birthday_mmdd",label:"Birthday (month/day)",style:1,min_length:3,max_length:5,required:true,placeholder:"MM/DD",...(value?{value}:{})}]}]}}),{headers:{"content-type":"application/json"}});
}
function birthdayEphemeral(content,components=[]){
 return new Response(JSON.stringify({type:4,data:{content,flags:64,components,allowed_mentions:{parse:[]}}}),{headers:{"content-type":"application/json"}});
}
async function birthdayRegisterButton(i,env){
 const userId=String(i.member?.user?.id||i.user?.id||"");
 if(!userId)return reply("I couldn't identify your Discord account.");
 let saved=null;
 try{saved=await interactionBounded((async()=>{await ensureBirthdayTable(env);return env.DB.prepare("SELECT birth_month,birth_day FROM community_birthdays WHERE user_id=?").bind(userId).first()})())}
 catch(e){console.error("birthday register lookup",String(e))}
 if(!saved)return birthdaySetModal(null);
 return birthdayEphemeral("Your saved birthday is **"+birthdayDateLabel(saved.birth_month,saved.birth_day)+"**.",[{type:1,components:[{type:2,style:1,label:"Change Birthday",custom_id:"syndicate_birthday_change"}]}]);
}
async function birthdayLookupCommand(i,env){
 const targetId=String(i.data?.options?.find(option=>option.name==="user")?.value||"");
 if(!/^\d{17,20}$/.test(targetId))return birthdayEphemeral("Choose a server member to look up.");
 await ensureBirthdayTable(env);
 const saved=await env.DB.prepare("SELECT birth_month,birth_day FROM community_birthdays WHERE user_id=?").bind(targetId).first();
 const target=i.data?.resolved?.users?.[targetId]||i.data?.resolved?.members?.[targetId]?.user;
 const name=target?.global_name||target?.username||("<@"+targetId+">");
 if(!saved)return birthdayEphemeral(name+" hasn't registered a birthday yet.");
 return birthdayEphemeral(name+"'s saved birthday is **"+birthdayDateLabel(saved.birth_month,saved.birth_day)+"**.");
}
async function welcomeWaveInteraction(i,env){
 const match=/^welcome_wave:(\d{17,20})$/.exec(String(i.data?.custom_id||""));
 if(!match)return reply("That welcome button is no longer valid.");
 const joinedUserId=match[1],welcomerId=String(i.member?.user?.id||i.user?.id||"");
 if(!welcomerId)return reply("I couldn't identify your Discord account.");
 const channelId=String(i.channel_id||"");
 let introductionsChannelId="",welcomeChannelId=WELCOME_CHANNEL_ID;
 if(env.DB){
  try{
   const [savedWelcome,savedIntro]=await Promise.all([
    env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='welcome_channel_id'").first(),
    env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='channel_id'").first()
   ]);
   welcomeChannelId=String(savedWelcome?.value||welcomeChannelId);
   introductionsChannelId=String(savedIntro?.value||"");
  }catch(e){console.error("welcome channel lookup",String(e))}
 }
 if(channelId!==welcomeChannelId&&channelId!==introductionsChannelId)
  return reply("This sticker button belongs in #welcome.");
 return postCelebrationReply(i,env,{scope:"welcome",targetId:joinedUserId,actorId:welcomerId});
}
async function birthdayRemoveButton(i,env){
 const userId=String(i.member?.user?.id||i.user?.id||"");
 if(!userId)return reply("I couldn't identify your Discord account.");
 await ensureBirthdayTable(env);
 const saved=await env.DB.prepare("SELECT birth_month,birth_day FROM community_birthdays WHERE user_id=?").bind(userId).first();
 if(!saved)return reply("You don't have a saved birthday to remove.");
 await env.DB.prepare("DELETE FROM community_birthdays WHERE user_id=?").bind(userId).run();
 return reply("Your birthday ("+birthdayDateLabel(saved.birth_month,saved.birth_day)+") has been removed.");
}
async function birthdayChangeButton(i,env){
 const userId=String(i.member?.user?.id||i.user?.id||"");
 if(!userId)return reply("I couldn't identify your Discord account.");
 let saved=null;
 try{saved=await interactionBounded((async()=>{await ensureBirthdayTable(env);return env.DB.prepare("SELECT birth_month,birth_day FROM community_birthdays WHERE user_id=?").bind(userId).first()})())}
 catch(e){console.error("birthday change lookup",String(e))}
 return birthdaySetModal(saved||null);
}
async function birthdayModalSubmit(i,env){
 const userId=String(i.member?.user?.id||i.user?.id||"");
 if(!userId)return reply("I couldn't identify your Discord account.");
 const value=i.data.components?.flatMap(row=>row.components||[]).find(component=>component.custom_id==="birthday_mmdd")?.value||"";
 const match=/^\s*(\d{1,2})\s*[\/.-]\s*(\d{1,2})\s*$/.exec(String(value));
 if(!match)return reply("Enter your birthday as **MM/DD** (for example, 04/23).");
 const month=Number(match[1]),day=Number(match[2]);
 if(month<1||month>12||day<1||day>new Date(Date.UTC(2000,month,0)).getUTCDate())return reply("That date doesn't look valid. Enter a real month and day as **MM/DD**.");
 await ensureBirthdayTable(env);
 await env.DB.prepare("INSERT INTO community_birthdays(user_id,birth_month,birth_day,updated_at) VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET birth_month=excluded.birth_month,birth_day=excluded.birth_day,updated_at=excluded.updated_at").bind(userId,month,day,new Date().toISOString()).run();
 return reply("Your birthday is saved as **"+birthdayDateLabel(month,day)+"**.");
}


const CELEBRATION_TIME_ZONE="America/New_York";
const CELEBRATION_WELCOME_PROMPTS=["🎉 {actor} is rolling out the confetti for {target}—welcome to the crew! 🥳","👋 {actor} brought the big wave: {target}, we're glad you're here! 🌟","🎊 The welcome committee has arrived! {actor} cheers for {target}! 🙌","✨ New friend alert! {actor} is saving a spot in the crew for {target}! 💜","🥳 {actor} says the party is better now that {target} is here! 🎈","🚀 {actor} is launching a big welcome for {target}! Make yourself at home! 🌙","🎈 Confetti in the chat! {actor} gives {target} the warmest welcome! 🎉","🪩 The dance floor is open: {actor} welcomes {target} to the crew! 💃","🌟 A fresh face and a fresh reason to celebrate—welcome, {target}! —{actor} 🎊","💜 {actor} is sending {target} a whole storm of good vibes. Welcome aboard! ✨","🎤 Mic check! {actor} has one message for {target}: welcome to the family! 🎶","🧁 A sweet welcome for {target}, served with extra sprinkles by {actor}! 🍬","🐺 The pack grows stronger! {actor} welcomes {target} to Shadow Syndicate! 🌙","🎆 Lights up, music on—{actor} is celebrating {target}'s arrival! 🎵","🛸 {actor} has beamed {target} straight into the coolest corner of the server! 👾","🌈 Good people, good times, and now {target}! {actor} says welcome! 💫","🏆 First-class welcome incoming: {actor} is cheering for {target}! 🎉","🎇 The welcome fireworks are all for {target}, courtesy of {actor}! ✨","🧭 {actor} points {target} toward good chats and great company. Welcome! 🗺️","☀️ The server just got brighter—{actor} welcomes {target} with a sunny wave! 🌻","🎮 Player joined! {actor} says {target} has unlocked the welcome party! 🕹️","💌 A little note from {actor}: {target}, we're happy you found us! 💜","🎺 Cue the fanfare! {actor} gives {target} a triumphant welcome! 🥁","🦋 A new connection takes flight—welcome to the crew, {target}! —{actor} 🌷","🧨 Big entrance energy! {actor} is making some noise for {target}! 🎊","🍰 Welcome cake is on the table! {actor} saved the first slice for {target}! 🎂","🌌 From the stars to our server, {actor} welcomes {target} to the Syndicate! ✨","🤝 {actor} is offering {target} a handshake, a high five, and a warm welcome! 🙌","🎨 A new color joins the canvas—{actor} welcomes {target} to the community! 🖌️","🔔 Ding ding! {actor} announces that {target} has officially joined the fun! 🎉","🧸 Cozy seat, friendly faces, warm welcome: {actor} is glad you're here, {target}! 🫶","🎹 The welcome soundtrack starts now—{actor} is cheering for {target}! 🎶","🏮 Lanterns glowing and chat sparkling—{actor} welcomes {target}! ✨","🍿 The show is better with {target} in the audience. Welcome, from {actor}! 🎟️","🛡️ {actor} welcomes {target} to the crew. Your next adventure starts here! ⚔️","🎐 A little breeze, a big hello—{actor} is waving to {target}! 🌬️","🪄 A new friend appears! {actor} welcomes {target} with a little server magic! ✨","📣 Everybody say hello! {actor} is celebrating our newest member, {target}! 🎉","🌺 Fresh blooms and friendly hellos—{actor} welcomes {target} to the garden! 🌼","🧭 Adventure buddies acquired: {actor} welcomes {target} to the journey! 🥾"];
const CELEBRATION_BIRTHDAY_PROMPTS=["🎂 {actor} is sending {target} a whole parade of birthday wishes! 🥳","🎉 Make room for the cake! {actor} is celebrating {target} today! 🎈","🌟 Today gets an extra sparkle because it's {target}'s birthday! —{actor} ✨","🥳 {actor} hopes {target}'s birthday is packed with laughs, treats, and good surprises! 🎁","🎁 A birthday bundle of good vibes is headed to {target}, from {actor}! 💜","🍰 The sweetest day deserves the sweetest wishes—happy birthday, {target}! —{actor} 🧁","🎈 {actor} is floating birthday balloons all the way to {target}! 🎉","🌙 One more trip around the sun, one brighter day for {target}! Happy birthday! —{actor} ☀️","🎊 Birthday alert! {actor} is cheering extra loudly for {target}! 📣","🎤 Today's headliner is {target}! {actor} wishes you a show-stopping birthday! 🎶","🪩 The birthday dance floor belongs to {target}! Celebrate big! —{actor} 💃","🚀 {actor} wishes {target} a birthday that launches straight into an amazing year! 🌠","🧁 Sprinkle count: infinite. Birthday wishes: all for {target}! —{actor} 🍬","🐺 The whole pack sends birthday love to {target}! With cheers from {actor}! 🌙","🎆 Birthday fireworks for {target}! {actor} hopes every wish comes true! ✨","💜 {actor} is wrapping {target}'s day in friendship, laughter, and birthday magic! 🎁","🎮 Achievement unlocked: another awesome year for {target}! Happy birthday! —{actor} 🏆","🌈 Here's to bright plans, kind people, and a brilliant birthday for {target}! —{actor} 💫","🎺 Cue the birthday fanfare for {target}! {actor} is celebrating you today! 🥁","☀️ Sending {target} sunshine, smiles, and a very happy birthday! —{actor} 🌻","🧨 Birthday energy: maximum! {actor} hopes {target} has the best day ever! 🎊","🍕 Cake first, wishes second, more cake after that—happy birthday, {target}! —{actor} 🍰","🛸 Birthday wishes beamed to {target} from across the galaxy! —{actor} 👾","🦋 May {target}'s next chapter be colorful, calm, and full of good surprises! Happy birthday! —{actor} 🌷","🏆 Today's award for being legendary goes to {target}! Happy birthday, from {actor}! 🥇","📸 Freeze the moment: it's {target}'s day to shine! Birthday love from {actor}! ✨","🎹 A new birthday song just dropped, starring {target}! —{actor} 🎶","🍓 Sending {target} a basket of sweet birthday wishes! —{actor} 🍒","🪄 One birthday wish, a little magic, and a year of possibilities for {target}! —{actor} ✨","🏮 May {target}'s birthday glow long after the candles go out! —{actor} 🌟","🤝 Another year of you is worth celebrating. Happy birthday, {target}! —{actor} 💜","🧸 Sending cozy hugs and giant birthday cheer to {target}! —{actor} 🫶","🎨 This day is your masterpiece, {target}! Happy birthday, with love from {actor}! 🖌️","🔔 Ding ding! It's {target}'s birthday—time for cake and celebration! —{actor} 🎂","🧭 Here's to {target}'s next great adventure around the sun! Happy birthday! —{actor} 🗺️","🌺 Hope {target}'s birthday blooms into a wonderful year! —{actor} 🌼","🎟️ Front row seats to the birthday celebration: reserved for {target}! —{actor} 🍿","⚔️ New year, new quests, same legendary {target}. Happy birthday! —{actor} 🛡️","🎐 May the breeze carry birthday wishes and good luck to {target}! —{actor} 🌬️","🎈 {actor} is raising a toast (and a balloon) to {target}! Happy birthday! 🥤"];
let celebrationStickerCache=null,celebrationStickerCacheAt=0;
async function ensureCelebrationTables(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS celebration_rotation(scope TEXT PRIMARY KEY,items_json TEXT NOT NULL,cursor INTEGER NOT NULL,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS celebration_reply_claims(source_message_id TEXT NOT NULL,actor_id TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(source_message_id,actor_id))").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_birthday_sends(year INTEGER NOT NULL,user_id TEXT NOT NULL,channel_id TEXT NOT NULL,message_id TEXT NOT NULL,sent_at TEXT NOT NULL,PRIMARY KEY(year,user_id))").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS birthday_scheduler_lock(id INTEGER PRIMARY KEY CHECK(id=1),lease_until INTEGER NOT NULL)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_birthday_embed_upgrades(message_id TEXT PRIMARY KEY,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_birthday_reply_scans(announcement_id TEXT PRIMARY KEY,scanned_at TEXT NOT NULL)").run();
}
function shuffleCelebration(items){
 const copy=[...items];
 for(let i=copy.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[copy[i],copy[j]]=[copy[j],copy[i]]}
 return copy;
}
async function nextCelebrationItem(env,scope,items){
 const now=new Date().toISOString(), deck=JSON.stringify(shuffleCelebration(items));
 await env.DB.prepare("INSERT OR IGNORE INTO celebration_rotation(scope,items_json,cursor,updated_at) VALUES(?,?, -1, ?)").bind(scope,deck,now).run();
 const existing=await env.DB.prepare("SELECT items_json FROM celebration_rotation WHERE scope=?").bind(scope).first();
 let prior;try{prior=JSON.parse(existing?.items_json||"[]")}catch{prior=[]}
 if(!Array.isArray(prior)||prior.length!==items.length||prior.some(x=>!items.includes(x))){
  await env.DB.prepare("UPDATE celebration_rotation SET items_json=?,cursor=-1 WHERE scope=? AND items_json=?").bind(deck,scope,existing?.items_json||"").run();
 }
 const row=await env.DB.prepare("UPDATE celebration_rotation SET cursor=(cursor+1)%?,updated_at=? WHERE scope=? RETURNING items_json,cursor").bind(items.length,now,scope).first();
 if(!row)return items[Math.floor(Math.random()*items.length)];
 let active;
 try{active=JSON.parse(row.items_json)}catch{active=items}
 if(!Array.isArray(active)||active.length!==items.length||active.some(item=>!items.includes(item)))active=shuffleCelebration(items);
 return active[row.cursor]||items[Math.floor(Math.random()*items.length)];
}

const OLD_WELCOME_STICKERS=new Set(["Syndicate Hello","Syndicate Cheers","Syndicate Heart","Syndicate Star","Syndicate Hype","Syndicate Wink","Syndicate Happy","Syndicate Cool","Syndicate Love","Syndicate Yay","Syndicate Sparkle","Syndicate Smile"]);
const WELCOME_STICKER_DESIGNS=[
 ["Welcome Wave Cat","👋"],["Welcome Ghost","👻"],["Welcome Heart","💜"],["Welcome Shooting Star","🌟"],
 ["Welcome Confetti","🎉"],["Welcome Balloon","🎈"],["Welcome Rocket","🚀"],["Welcome Bear","🐻"],
 ["Welcome Flower","🌸"],["Welcome Moon","🌙"],["Welcome Gift","🎁"],["Welcome Frog","🐸"]
];
const ANIMATED_WELCOME_NAMES=new Set(WELCOME_STICKER_DESIGNS.map(d=>d[0]));
// Native looping APNG, 320x320 indexed color, 8 frames at 150ms.
async function welcomeStickerApng(design){
 const N=320,L=160,F=8,v=WELCOME_STICKER_DESIGNS.indexOf(design);
 const palette=[[0,0,0],[44,28,66],[255,255,255],[183,146,246],[250,174,191],[255,218,111],[111,220,180],[110,190,244],[250,147,101],[207,154,103],[242,215,176],[241,101,145],[114,88,175],[232,239,255],[72,167,109],[255,239,191]];
 const u32=n=>new Uint8Array([(n>>>24)&255,(n>>>16)&255,(n>>>8)&255,n&255]);
 const crcTable=Array.from({length:256},(_,i)=>{let x=i;for(let j=0;j<8;j++)x=(x>>>1)^((x&1)?0xedb88320:0);return x>>>0});
 const chunk=(type,bytes)=>{const t=new TextEncoder().encode(type),data=new Uint8Array(t.length+bytes.length);data.set(t);data.set(bytes,4);let crc=0xffffffff;for(const b of data)crc=(crc>>>8)^crcTable[(crc^b)&255];return [u32(bytes.length),data,u32((crc^0xffffffff)>>>0)];};
 const hdr=new Uint8Array(13);hdr.set(u32(N),0);hdr.set(u32(N),4);hdr.set([8,3,0,0,0],8);
 const anim=new Uint8Array(8);anim.set(u32(F),0);
 const parts=[new Uint8Array([137,80,78,71,13,10,26,10]),...chunk("IHDR",hdr),...chunk("PLTE",new Uint8Array(palette.flat())),...chunk("tRNS",new Uint8Array([0,...Array(palette.length-1).fill(255)])),...chunk("acTL",anim)];
 let seq=0;
 for(let frame=0;frame<F;frame++){
  const p=new Uint8Array(L*L),t=frame*2*Math.PI/F,bob=Math.round(5*Math.sin(t));
  const put=(x,y,c)=>{if(x>=0&&x<L&&y>=0&&y<L)p[y*L+x]=c};
  function ellipse(cx,cy,rx,ry,c){for(let y=Math.max(0,Math.ceil(cy-ry));y<=Math.min(L-1,Math.floor(cy+ry));y++){const half=rx*Math.sqrt(Math.max(0,1-((y-cy)/ry)**2));for(let x=Math.max(0,Math.ceil(cx-half));x<=Math.min(L-1,Math.floor(cx+half));x++)put(x,y,c);}}
  function poly(points,c){const ys=points.map(q=>q[1]);for(let y=Math.max(0,Math.ceil(Math.min(...ys)));y<=Math.min(L-1,Math.floor(Math.max(...ys)));y++){const crosses=[];for(let j=0;j<points.length;j++){const a=points[j],b=points[(j+1)%points.length];if((a[1]<=y&&b[1]>y)||(b[1]<=y&&a[1]>y))crosses.push(a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1]));}crosses.sort((a,b)=>a-b);for(let j=0;j+1<crosses.length;j+=2)for(let x=Math.ceil(crosses[j]);x<=Math.floor(crosses[j+1]);x++)put(x,y,c);}}
  function line(x1,y1,x2,y2,r,c){const steps=Math.max(1,Math.ceil(Math.hypot(x2-x1,y2-y1)));for(let i=0;i<=steps;i++)ellipse(x1+(x2-x1)*i/steps,y1+(y2-y1)*i/steps,r,r,c);}
  function star(cx,cy,r,c,rot=0){poly(Array.from({length:10},(_,i)=>{const a=i*Math.PI/5-Math.PI/2+rot,rr=i%2?r*.44:r;return [cx+Math.cos(a)*rr,cy+Math.sin(a)*rr]}),c);}
  function heart(cx,cy,r,c){ellipse(cx-r*.43,cy-r*.25,r*.60,r*.58,c);ellipse(cx+r*.43,cy-r*.25,r*.60,r*.58,c);poly([[cx-r,cy-r*.15],[cx+r,cy-r*.15],[cx,cy+r]],c);}
  function face(cx,cy,wide=18){for(const x of [cx-wide,cx+wide])ellipse(x,cy,4,frame===5?1.5:6,1);ellipse(cx,cy+14,11,6,1);ellipse(cx,cy+17,5,2.5,11);for(const x of [cx-wide-9,cx+wide+9])ellipse(x,cy+10,6,3,4);}
  function outlined(cx,cy,rx,ry,c){ellipse(cx,cy,rx+5,ry+5,2);ellipse(cx,cy,rx+2,ry+2,1);ellipse(cx,cy,rx,ry,c);}
  const y=82+bob;
  if(v===0){
   poly([[30,y-14],[35,y-56],[65,y-37],[96,y-38],[123,y-57],[128,y-10]],2);
   poly([[35,y-15],[39,y-49],[66,y-32],[96,y-32],[119,y-50],[123,y-10]],1);
   poly([[41,y-18],[44,y-40],[65,y-27],[98,y-27],[115,y-41],[118,y-18]],10);
   outlined(79,y,48,39,10);face(79,y-5);
   for(let k=0;k<3;k++){line(38,y+5+k*6,23,y+2+k*6,1,1);line(120,y+5+k*6,135,y+2+k*6,1,1);}
   const wx=125+Math.round(9*Math.sin(t)),wy=y+19+Math.round(13*Math.cos(t));line(105,y+24,wx,wy,10,1);ellipse(wx,wy,15,17,2);ellipse(wx,wy,11,13,10);for(let k=0;k<3;k++)ellipse(wx-7+k*7,wy-5,3,4,4);
  }else if(v===1){
   outlined(80,y-8,41,43,13);poly([[39,y],[39,y+42],[53,y+31],[67,y+43],[81,y+31],[95,y+43],[108,y+30],[121,y+42],[121,y]],2);
   poly([[43,y-2],[43,y+34],[54,y+25],[68,y+36],[81,y+25],[95,y+36],[108,y+24],[117,y+34],[117,y-2]],13);face(80,y-10,16);heart(126,y-35,11,4);
  }else if(v===2){
   const r=39+4*Math.sin(t);heart(80,y,r+6,2);heart(80,y,r+2,1);heart(80,y,r,3);heart(65,y-13,9,4);star(125,y-37,13,5,t);
  }else if(v===3){
   const xx=80+Math.round(12*Math.sin(t));line(xx-36,y+20,xx-64,y+35,5,3);line(xx-38,y+7,xx-60,y+12,3,7);star(xx,y,45,2,t*.12);star(xx,y,40,1,t*.12);star(xx,y,37,5,t*.12);face(xx,y-5,12);
  }else if(v===4){
   poly([[34,128],[59,64],[99,103]],2);poly([[39,122],[61,70],[93,102]],1);poly([[44,115],[63,76],[87,101]],8);line(53,98,75,105,4,5);line(60,81,86,98,3,3);
   for(let k=0;k<11;k++){const q=(frame+k*2)%8,xx=80+Math.cos(k*2.1)*(16+q*6),yy=72-q*6+Math.sin(k*2.1)*18;star(xx,yy,4+(k%3),3+k%6,t);}
  }else if(v===5){
   const xx=80+Math.round(9*Math.sin(t));outlined(xx,61+bob,30,40,11);ellipse(xx-10,45+bob,8,13,4);poly([[xx-5,101+bob],[xx+6,101+bob],[xx,110+bob]],1);line(xx,110+bob,xx+5,124,1.5,1);line(xx+5,124,75,143,1.5,1);heart(125,48+bob,12,3);
  }else if(v===6){
   const yy=y-8;poly([[80,yy-51],[110,yy-5],[106,yy+32],[54,yy+32],[50,yy-5]],2);poly([[80,yy-45],[105,yy-4],[102,yy+26],[58,yy+26],[55,yy-4]],13);poly([[80,yy-45],[98,yy-16],[62,yy-16]],3);poly([[55,yy+6],[38,yy+32],[58,yy+27]],11);poly([[105,yy+6],[122,yy+32],[102,yy+27]],11);outlined(80,yy-3,13,13,7);poly([[65,yy+29],[95,yy+29],[80,yy+53+5*Math.sin(t*2)]],8);poly([[74,yy+29],[86,yy+29],[80,yy+43]],5);
  }else if(v===7){
   outlined(43,y-30,20,20,9);outlined(117,y-30,20,20,9);ellipse(43,y-30,11,11,4);ellipse(117,y-30,11,11,4);outlined(80,y,49,42,9);ellipse(80,y+12,23,16,10);face(80,y-7,17);heart(80,y+42,14,11);
  }else if(v===8){
   for(let k=0;k<6;k++){const a=k*Math.PI/3+t*.18;outlined(80+Math.cos(a)*31,y+Math.sin(a)*31,19,19,k%2?4:11);}
   outlined(80,y,23,23,5);face(80,y-4,9);star(132,32,8,3,t);
  }else if(v===9){
   outlined(79,y,44,47,5);ellipse(102,y-13,37,38,0);star(120,y-27,16,3,t*.2);star(126,y+10,7+2*Math.sin(t),7);ellipse(62,y+10,3,5,1);ellipse(58,y+21,8,4,4);
  }else if(v===10){
   const lift=Math.round(7*(1+Math.sin(t)));poly([[35,y-15],[125,y-15],[125,y+47],[35,y+47]],2);poly([[40,y-10],[120,y-10],[120,y+42],[40,y+42]],3);poly([[73,y-10],[87,y-10],[87,y+42],[73,y+42]],5);
   poly([[29,y-24-lift],[131,y-24-lift],[131,y-7-lift],[29,y-7-lift]],2);poly([[34,y-20-lift],[126,y-20-lift],[126,y-11-lift],[34,y-11-lift]],12);
   ellipse(68,y-28-lift,15,9,5);ellipse(92,y-28-lift,15,9,5);star(80,y-49-lift,13,5,t);face(80,y+10,17);
  }else{
   outlined(50,y-25,20,20,6);outlined(110,y-25,20,20,6);outlined(80,y+5,48,36,6);ellipse(50,y-25,10,11,2);ellipse(110,y-25,10,11,2);ellipse(50,y-25,4,frame===5?2:7,1);ellipse(110,y-25,4,frame===5?2:7,1);ellipse(80,y+13,20,8,1);ellipse(80,y+17,10,4,4);ellipse(45,y+9,8,4,4);ellipse(115,y+9,8,4,4);heart(80,y-43,13,11);
  }
  for(let k=0;k<4;k++){const a=k*Math.PI/2+t*.15,xx=80+Math.cos(a)*68,yy=78+Math.sin(a)*67;star(xx,yy,3+2*(1+Math.sin(t+k)),k%2?5:3);}
  const raw=new Uint8Array(N*(N+1));
  for(let yy=0;yy<N;yy++)for(let xx=0;xx<N;xx++)raw[yy*(N+1)+1+xx]=p[(yy>>1)*L+(xx>>1)];
  const zip=new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
  const fc=new Uint8Array(26);fc.set(u32(seq++),0);fc.set(u32(N),4);fc.set(u32(N),8);fc[21]=150;fc[23]=232;fc[22]=3;
  // Delay denominator 1000; dispose/source blend reset each full frame.
  parts.push(...chunk("fcTL",fc));
  if(frame===0)parts.push(...chunk("IDAT",zip));else{const fd=new Uint8Array(zip.length+4);fd.set(u32(seq++));fd.set(zip,4);parts.push(...chunk("fdAT",fd));}
 }
 parts.push(...chunk("IEND",new Uint8Array()));
 const blob=new Blob(parts,{type:"image/png"});if(blob.size>512*1024)throw Error("Animated sticker too large");return blob;
}
async function ensureWelcomeStickerPool(env){
 if(!env.DISCORD_BOT_TOKEN||!env.DB)return;
 const now=Date.now();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS animated_welcome_sticker_setup(id INTEGER PRIMARY KEY CHECK(id=1),lease_until INTEGER NOT NULL,status TEXT)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO animated_welcome_sticker_setup(id,lease_until,status) VALUES(1,0,'pending')").run();
 const lock=await env.DB.prepare("UPDATE animated_welcome_sticker_setup SET lease_until=? WHERE id=1 AND lease_until<=? RETURNING id").bind(now+120000,now).first();
 if(!lock)return;
 let status="pending",next=now+60000;
 try{
  const list=await discordApi(env,"/guilds/"+GUILD_ID+"/stickers");
  if(list.status!==200||!Array.isArray(list.data)){status="list HTTP "+list.status;next=now+600000;return;}
  let all=list.data;
  const old=all.filter(x=>OLD_WELCOME_STICKERS.has(x.name)&&x.description==="Shadow Syndicate welcome collection"&&Number(x.format_type)===1);
  const guild=await discordApi(env,"/guilds/"+GUILD_ID);
  const limit=({0:5,1:15,2:30,3:60})[Number(guild.data?.premium_tier)]||5;
  const missing=WELCOME_STICKER_DESIGNS.filter(d=>!all.some(x=>x.name===d[0]&&[2,3,4].includes(Number(x.format_type))));
  let added=0,removed=0;
  // Install a replacement before deleting old assets whenever space permits.
  for(const d of missing.slice(0,2)){
   if(all.length>=limit){
    const victim=old.shift();if(!victim){status="Sticker capacity reached; animated "+all.filter(x=>ANIMATED_WELCOME_NAMES.has(x.name)&&[2,3,4].includes(Number(x.format_type))).length;next=now+3600000;return;}
    const del=await discordApi(env,"/guilds/"+GUILD_ID+"/stickers/"+victim.id,"DELETE");
    if(![200,204,404].includes(del.status)){status="delete HTTP "+del.status;return;}
    all=all.filter(x=>x.id!==victim.id);removed++;
   }
   const form=new FormData();form.set("name",d[0]);form.set("description","Shadow Syndicate animated welcome collection");form.set("tags",d[1]);form.set("file",await welcomeStickerApng(d),"welcome.png");
   const response=await fetch("https://discord.com/api/v10/guilds/"+GUILD_ID+"/stickers",{method:"POST",headers:{Authorization:"Bot "+env.DISCORD_BOT_TOKEN},body:form,signal:AbortSignal.timeout(10000)});
   const data=await response.json().catch(()=>({}));
   if(!response.ok||Number(data.format_type)!==2){status="create HTTP "+response.status+" / format "+String(data.format_type||"")+" "+String(data.message||"").slice(0,120);next=now+(response.status===429?Math.max(60000,1000*Number(data.retry_after||60)):600000);return;}
   all.push(data);added++;celebrationStickerCache=null;
   const victim=old.shift();if(victim){const del=await discordApi(env,"/guilds/"+GUILD_ID+"/stickers/"+victim.id,"DELETE");if([200,204,404].includes(del.status)){all=all.filter(x=>x.id!==victim.id);removed++;}else{status="delete HTTP "+del.status;return;}}
  }
  if(!missing.length){for(const victim of old){const del=await discordApi(env,"/guilds/"+GUILD_ID+"/stickers/"+victim.id,"DELETE");if(![200,204,404].includes(del.status)){status="delete HTTP "+del.status;return;}removed++;}status="ready: "+WELCOME_STICKER_DESIGNS.length+" animated stickers; old static removed";next=now+86400000;}
  else status="added "+added+" animated; removed "+removed+" static; animated total "+all.filter(x=>ANIMATED_WELCOME_NAMES.has(x.name)&&Number(x.format_type)===2).length;
 }catch(e){status=String(e).slice(0,200);next=now+600000;}
 finally{await env.DB.prepare("UPDATE animated_welcome_sticker_setup SET lease_until=?,status=? WHERE id=1").bind(next,status).run();}
}

async function currentCelebrationStickers(env){
 if(celebrationStickerCache&&Date.now()-celebrationStickerCacheAt<60000)return celebrationStickerCache;
 const result=await discordApi(env,"/guilds/"+GUILD_ID+"/stickers");
 if(result.status!==200||!Array.isArray(result.data)){celebrationStickerCache=[];celebrationStickerCacheAt=Date.now();return []}
 const all=result.data.filter(item=>item?.id&&item.available!==false&&!OLD_WELCOME_STICKERS.has(item.name));
 const festive=all.filter(item=>/^Syndicate |celebr|birthday|welcome|party|confetti|congrats|congrat|cake|yay|hype|dance|wave|hello|cheer|sparkle/i.test(String(item.name||"")+" "+String(item.tags||"")));
 celebrationStickerCache=festive.length?festive:all;
 celebrationStickerCacheAt=Date.now();
 return celebrationStickerCache;
}
async function nextCelebrationSticker(env,scope){
 const available=await currentCelebrationStickers(env);
 const stickers=scope==="welcome"?available.filter(x=>[2,3,4].includes(Number(x.format_type))):available;
 if(!stickers.length){console.warn("no available guild stickers for celebration",scope);return null;}
 const ids=stickers.map(item=>String(item.id));
 return nextCelebrationItem(env,"sticker:"+scope,ids);
}
function makeCelebrationEmbed(scope,description,fromLabel){
 const birthday=scope==="birthday";
 if(birthday)return {color:0x8955DD,title:"🎂 It’s your day!",description,footer:{text:"With love from Shadow Syndicate"}};
 return {
  color:birthday?0xF6BD60:0x8B5CF6,
  author:{name:birthday?"A Birthday Wish from "+fromLabel:"A Welcome from "+fromLabel},
  title:birthday?"🎂 Happy Birthday! 🎂":"🎉 Welcome to the Crew! 🎉",
  description,
  fields:birthday?[
   {name:"🎁 Make a wish",value:"May your next trip around the sun bring great memories and good surprises.",inline:false}
  ]:[],
  footer:{text:birthday?"Wishing you an amazing year ahead • Shadow Syndicate":"Glad you're here • Shadow Syndicate"},
  timestamp:new Date().toISOString()
 };
}
async function sendCelebrationMessage(env,channelId,payload,stickerId){
 const body={...payload};
 if(stickerId)body.sticker_ids=[String(stickerId)];
 const result=await discordApi(env,"/channels/"+channelId+"/messages","POST",body);
 if(stickerId&&result.status>=400){
  console.error("celebration sticker rejected",JSON.stringify({status:result.status,error:result.data,stickerId,channelId}));
  delete body.sticker_ids;
  const fallback=await discordApi(env,"/channels/"+channelId+"/messages","POST",body);
  return {...fallback,stickerRejected:true,stickerError:result.data};
 }
 return {...result,stickerRejected:false};
}
async function postCelebrationReply(i,env,{scope,targetId,actorId}){
 if(!env.DB)return reply("Celebrations are temporarily unavailable.");
 await ensureCelebrationTables(env);
 const sourceId=String(i.message?.id||"");
 if(!/^\d{17,20}$/.test(sourceId))return reply("That celebration button is no longer valid.");
 const claim=await env.DB.prepare("INSERT OR IGNORE INTO celebration_reply_claims(source_message_id,actor_id,created_at) VALUES(?,?,?)").bind(sourceId,actorId,new Date().toISOString()).run();
 if(!(claim?.meta?.changes>0))return reply(scope==="birthday"?"Your birthday wish has already been sent.":"You already sent a sticker for this welcome.");
 try{
  if(scope==="welcome"){
   await env.DB.prepare("CREATE TABLE IF NOT EXISTS welcome_message_sequence(id INTEGER PRIMARY KEY CHECK(id=1),cursor INTEGER NOT NULL)").run();
   await env.DB.prepare("INSERT OR IGNORE INTO welcome_message_sequence(id,cursor) VALUES(1,-1)").run();
   const row=await env.DB.prepare("UPDATE welcome_message_sequence SET cursor=cursor+1 WHERE id=1 RETURNING cursor").first();
   const endings=["Make yourself at home!","We're excited to have you with us.","Hope you find some great friends here.","Glad you're part of the crew!","Here's to good chats and great memories.","There's always room for another friend here.","Enjoy exploring the server!","Hope your time here is full of good vibes.","We're looking forward to getting to know you.","May your next auction be a lucky one!","Come say hi whenever you're ready.","The community is better with you in it.","Hope you feel right at home.","Can't wait to see you around!","Welcome aboard, and enjoy the adventure.","Here's to your next great find!"];
   const cursor=Number(row.cursor),template=CELEBRATION_WELCOME_PROMPTS[cursor%CELEBRATION_WELCOME_PROMPTS.length],ending=endings[Math.floor(cursor/CELEBRATION_WELCOME_PROMPTS.length)%endings.length];
   const content=template.replaceAll("{actor}","<@"+actorId+">").replaceAll("{target}","<@"+targetId+">")+" "+ending;
   const stickers=(await currentCelebrationStickers(env)).filter(x=>[2,3,4].includes(Number(x.format_type)));
   const tried=new Set();
   const base={content,message_reference:{message_id:sourceId,channel_id:String(i.channel_id)},allowed_mentions:{parse:[],replied_user:false}};
   for(let attempt=0;attempt<Math.min(3,stickers.length);attempt++){
    const sticker=await nextCelebrationSticker(env,"welcome");
    if(!sticker||tried.has(sticker))continue;
    tried.add(sticker);
    const posted=await discordApi(env,"/channels/"+i.channel_id+"/messages","POST",{...base,sticker_ids:[String(sticker)]});
    if([200,201].includes(posted.status)&&posted.data?.id)return reply("Your welcome was sent!");
    console.warn("welcome sticker rejected",posted.status,posted.data?.code);
    if(posted.status===429||posted.status>=500)break;
   }
   const posted=await discordApi(env,"/channels/"+i.channel_id+"/messages","POST",base);
   if(![200,201].includes(posted.status)||!posted.data?.id)throw Error("Welcome reply failed HTTP "+posted.status);
   return reply("Your welcome greeting was sent!");
  }
  const template=await nextCelebrationItem(env,"prompts:birthday",CELEBRATION_BIRTHDAY_PROMPTS);
  const note=String(i.data.components?.flatMap(row=>row.components||[]).find(c=>c.custom_id==="birthday_note")?.value||"").trim().slice(0,1000);
  const actorLabel=String(i.member?.user?.global_name||i.member?.user?.username||"A friend");
  const description=note||template.replaceAll("{actor}","<@"+actorId+">").replaceAll("{target}","<@"+targetId+">");
  const payload={content:"💌 <@"+actorId+"> sent a birthday wish to <@"+targetId+">",embeds:[{color:0xB58AF0,author:{name:"A wish from "+actorLabel},description}],message_reference:{message_id:sourceId,channel_id:String(i.channel_id),fail_if_not_exists:false},allowed_mentions:{parse:[],replied_user:false},nonce:String(i.id),enforce_nonce:true};
  const posted=await discordApi(env,"/channels/"+i.channel_id+"/messages","POST",payload);
  if(![200,201].includes(posted.status)||!posted.data?.id)throw Error("Birthday wish HTTP "+posted.status);
  return reply("Your birthday wish was sent!");

 }catch(e){
  await env.DB.prepare("DELETE FROM celebration_reply_claims WHERE source_message_id=? AND actor_id=?").bind(sourceId,actorId).run().catch(()=>{});
  console.error("celebration reply",String(e));
  return reply("I couldn't post the celebration. Please try again.");
 }
}
async function birthdayCelebrationInteraction(i,env){
 const match=/^birthday_celebrate:(\d{17,20}):(\d{4})$/.exec(String(i.data?.custom_id||""));
 if(!match)return reply("That birthday button is no longer valid.");
 if(!env.DB)return reply("Celebrations are temporarily unavailable.");
 await ensureCelebrationTables(env);
 const userId=match[1],year=Number(match[2]);
 const sent=await env.DB.prepare("SELECT channel_id,message_id FROM community_birthday_sends WHERE year=? AND user_id=?").bind(year,userId).first();
 if(!sent||String(sent.channel_id)!==String(i.channel_id)||String(sent.message_id)!==String(i.message?.id))return reply("That birthday celebration button has expired.");
 const actorId=String(i.member?.user?.id||i.user?.id||"");
 if(!actorId)return reply("I couldn't identify your Discord account.");
 return postCelebrationReply(i,env,{scope:"birthday",targetId:userId,actorId});
}
function birthdayLocalNow(date=new Date()){
 const parts=Object.fromEntries(new Intl.DateTimeFormat("en-US",{timeZone:CELEBRATION_TIME_ZONE,year:"numeric",month:"numeric",day:"numeric",hour:"numeric",hourCycle:"h23"}).formatToParts(date).map(part=>[part.type,part.value]));
 return {year:Number(parts.year),month:Number(parts.month),day:Number(parts.day),hour:Number(parts.hour)};
}
async function birthdayAnnouncementChannel(env){
 const channels=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
 if(channels.status===200&&Array.isArray(channels.data)){
  const found=joinChannel(channels.data,"birthdays","birthday","birthday-announcements","birthday-celebrations","birthday-wishes","celebrations","general");
  if(found)return String(found.id);
 }
 return "1564527128253436005";
}
async function acquireBirthdaySchedulerLock(env,nowMs){
 const until=nowMs+10*60*1000;
 const row=await env.DB.prepare("INSERT INTO birthday_scheduler_lock(id,lease_until) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET lease_until=excluded.lease_until WHERE birthday_scheduler_lock.lease_until<? RETURNING id").bind(until,nowMs).first();
 return row?until:null;
}
async function upgradeBirthdayAnnouncementEmbeds(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await ensureBirthdayTable(env);
 await ensureCelebrationTables(env);
 const local=birthdayLocalNow();
 const pending=await env.DB.prepare("SELECT s.user_id,s.channel_id,s.message_id FROM community_birthday_sends s WHERE s.year=? AND date(s.sent_at)=date('now')").bind(local.year).all();
 for(const row of pending?.results||[]){
  const userId=String(row.user_id||""),channelId=String(row.channel_id||""),messageId=String(row.message_id||"");
  if(!/^\d{17,20}$/.test(userId)||!/^\d{17,20}$/.test(channelId)||!/^\d{17,20}$/.test(messageId))continue;
  try{
   const path="/channels/"+channelId+"/messages/"+messageId;
   const current=await discordApi(env,path);
   if(current.status!==200||!current.data?.id)continue;
   const message=current.data;
   if(!Array.isArray(message.embeds)||message.embeds.length===0){
    const template=await nextCelebrationItem(env,"prompts:birthday",CELEBRATION_BIRTHDAY_PROMPTS);
    const description="Today is all about <@"+userId+">. Wishing you a brilliant birthday and a year full of good company, great finds, and moments worth celebrating.\n\nLeave them a personal wish below. 💜";
    const patched=await discordApi(env,path,"PATCH",{
     content:"🎂 Happy birthday, <@"+userId+">! 🎉",
     embeds:[makeCelebrationEmbed("birthday",description,"The Syndicate crew")],
     components:Array.isArray(message.components)?message.components:[],
     allowed_mentions:{parse:[],users:[userId]}
    });
    if(patched.status!==200||!patched.data?.id)continue;
   }
   await env.DB.prepare("INSERT OR IGNORE INTO community_birthday_embed_upgrades(message_id,updated_at) VALUES(?,?)").bind(messageId,new Date().toISOString()).run();
   const scanned=await env.DB.prepare("SELECT announcement_id FROM community_birthday_reply_scans WHERE announcement_id=?").bind(messageId).first();
   if(scanned)continue;
   const recent=await discordApi(env,"/channels/"+channelId+"/messages?limit=100");
   if(recent.status!==200||!Array.isArray(recent.data))continue;
   for(const replyMessage of recent.data){
    if(replyMessage.author?.bot!==true||String(replyMessage.id)===messageId||BigInt(String(replyMessage.id||"0"))<=BigInt(messageId))continue;
    const oldContent=String(replyMessage.content||"");
    if(!(oldContent.includes("<@"+userId+">")||oldContent.includes("<@!"+userId+">"))||!/birthday|cake|wish|sun|balloon|celebrat|candles/i.test(oldContent))continue;
    if(Array.isArray(replyMessage.embeds)&&replyMessage.embeds.length)continue;
    const description=oldContent.replaceAll("<@!"+userId+">","you").replaceAll("<@"+userId+">","you").replace(/—\s*The Syndicate crew/gi,"").trim();
    const patchedReply=await discordApi(env,"/channels/"+channelId+"/messages/"+replyMessage.id,"PATCH",{
     content:"🎂 Happy birthday, <@"+userId+">! 🎉",
     embeds:[makeCelebrationEmbed("birthday",description||"The Syndicate crew wishes you a very happy birthday!","The Syndicate crew")],
     components:Array.isArray(replyMessage.components)?replyMessage.components:[],
     allowed_mentions:{parse:[],users:[userId]}
    });
    if(patchedReply.status!==200||!patchedReply.data?.id)throw Error("Could not upgrade birthday reply message.");
    await env.DB.prepare("INSERT OR IGNORE INTO community_birthday_embed_upgrades(message_id,updated_at) VALUES(?,?)").bind(String(replyMessage.id),new Date().toISOString()).run();
   }
   await env.DB.prepare("INSERT OR IGNORE INTO community_birthday_reply_scans(announcement_id,scanned_at) VALUES(?,?)").bind(messageId,new Date().toISOString()).run();
   console.log("Birthday embeds checked",userId,channelId,messageId);
  }catch(e){console.error("birthday embed upgrade",userId,String(e))}
 }
}
async function sendBirthdayAnnouncements(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await ensureBirthdayTable(env);
 await ensureCelebrationTables(env);
 const local=birthdayLocalNow();

 // A quiet day (or all of today's wishes already sent) does not need a
 // write lease. The original due check still runs again under the lease
 // before any Discord message is sent, including changed birthday dates.
 const pending=await env.DB.prepare(`SELECT b.user_id,s.sent_at FROM community_birthdays b
  LEFT JOIN community_birthday_sends s ON s.year=? AND s.user_id=b.user_id
  WHERE b.birth_month=? AND b.birth_day=?`).bind(local.year,local.month,local.day).all();
 if(!(pending.results||[]).some(row=>{
  if(!/^\d{17,20}$/.test(String(row.user_id||"")))return false;
  if(!row.sent_at)return true;
  const day=birthdayLocalNow(new Date(row.sent_at));
  return day.month!==local.month||day.day!==local.day;
 }))return;
 const lease=await acquireBirthdaySchedulerLock(env,Date.now());
 if(!lease)return;
 try{
  const birthdays=await env.DB.prepare("SELECT user_id FROM community_birthdays WHERE birth_month=? AND birth_day=?").bind(local.month,local.day).all();
  const rows=birthdays?.results||[];
  if(!rows.length)return;
  const channelId=await birthdayAnnouncementChannel(env);
  for(const row of rows){
   const userId=String(row.user_id||"");
   if(!/^\d{17,20}$/.test(userId))continue;
   const already=await env.DB.prepare("SELECT message_id FROM community_birthday_sends WHERE year=? AND user_id=?").bind(local.year,userId).first();
   if(already){
    const record=await env.DB.prepare("SELECT sent_at FROM community_birthday_sends WHERE year=? AND user_id=?").bind(local.year,userId).first();
    const sentDay=birthdayLocalNow(new Date(record.sent_at));
    if(sentDay.month===local.month&&sentDay.day===local.day)continue;
   }
   try{
    const template=await nextCelebrationItem(env,"prompts:birthday",CELEBRATION_BIRTHDAY_PROMPTS);
    const description="Today is all about <@"+userId+">. Wishing you a brilliant birthday and a year full of good company, great finds, and moments worth celebrating.\n\nLeave them a personal wish below. 💜";
    const content="🎂 Happy birthday, <@"+userId+">! 🎉";
    const sticker=await nextCelebrationSticker(env,"birthday");
    const body={content,embeds:[makeCelebrationEmbed("birthday",description,"The Syndicate crew")],allowed_mentions:{parse:[],users:[userId]},components:[{type:1,components:[{type:2,style:2,label:"Send a birthday wish",custom_id:"birthday_celebrate:"+userId+":"+local.year}]}],nonce:String(local.year%100)+String(local.month).padStart(2,"0")+String(local.day).padStart(2,"0")+userId,enforce_nonce:true};
    const posted=await sendCelebrationMessage(env,channelId,body,sticker);
    if(posted.status!==200||!posted.data?.id)throw Error("Discord rejected birthday post ("+posted.status+").");
    await env.DB.prepare("INSERT INTO community_birthday_sends(year,user_id,channel_id,message_id,sent_at) VALUES(?,?,?,?,?) ON CONFLICT(year,user_id) DO UPDATE SET channel_id=excluded.channel_id,message_id=excluded.message_id,sent_at=excluded.sent_at").bind(local.year,userId,channelId,String(posted.data.id),new Date().toISOString()).run();
    console.log("Birthday announcement posted",userId,local.year,channelId);
   }catch(e){console.error("birthday announcement",userId,String(e));await env.DB.prepare("UPDATE community_birthday_setup SET last_error=?,updated_at=? WHERE id=1").bind(String(e),new Date().toISOString()).run();}
  }
 }finally{
  await env.DB.prepare("UPDATE birthday_scheduler_lock SET lease_until=0 WHERE id=1 AND lease_until=?").bind(lease).run().catch(()=>{});
 }
}



const CLUB_EVENTS_CHANNEL="1564527132720234556";
const LEGACY_ACID_EVENT="acid_rain_20261110_2330";
async function ensureClubEventTables(env){
 if(!env.DB)throw Error("Event database is unavailable");
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_events(event_id TEXT PRIMARY KEY,host_id TEXT,channel_id TEXT NOT NULL,message_id TEXT,start_unix INTEGER,location TEXT,profile_url TEXT,status TEXT NOT NULL,created_at TEXT NOT NULL,ended_at TEXT)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_event_participants(event_id TEXT NOT NULL,discord_user_id TEXT NOT NULL,username TEXT NOT NULL,joined_at TEXT NOT NULL,PRIMARY KEY(event_id,discord_user_id))").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_event_panels(channel_id TEXT PRIMARY KEY,message_id TEXT NOT NULL,created_at TEXT NOT NULL)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_event_host_profiles(discord_user_id TEXT PRIMARY KEY,roblox_username TEXT NOT NULL,roblox_user_id TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_event_setup(key TEXT PRIMARY KEY,value TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO club_event_setup(key,value) VALUES('count_started_at',?)").bind(new Date().toISOString()).run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_event_cleanup(event_id TEXT PRIMARY KEY,channel_id TEXT NOT NULL,message_id TEXT NOT NULL,queued_at TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,last_error TEXT)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO club_events(event_id,host_id,channel_id,message_id,start_unix,location,profile_url,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)").bind(LEGACY_ACID_EVENT,null,CLUB_EVENTS_CHANNEL,"1569912342442024971",1794371400,"festivesillygirls server",null,"active","2026-11-11T03:11:10.164Z").run();
}
function clubEventBunkerChoice(){
 return discordResponse({type:4,data:{flags:64,content:"Will you open the bunker?",components:[{type:1,components:[
  {type:2,style:1,label:"Yes",custom_id:"club_event_bunker:yes"},
  {type:2,style:2,label:"No",custom_id:"club_event_bunker:no"}
 ]}],allowed_mentions:{parse:[]}}});
}
async function clubEventModal(i,env,eventType="acid"){
 const kind=eventType==="bunker"||eventType==="dual"?eventType:"acid";
 const userId=i.member?.user?.id||i.user?.id;
 let savedUsername="";
 if(userId&&env.DB){try{const saved=await interactionBounded(env.DB.prepare("SELECT roblox_username FROM club_event_host_profiles WHERE discord_user_id=?").bind(userId).first());if(/^[A-Za-z0-9_]{3,20}$/.test(String(saved?.roblox_username||"")))savedUsername=String(saved.roblox_username)}catch(error){console.error("Saved event username lookup",String(error))}}
 const field=(id,label,placeholder,max=120,defaultValue)=>({type:1,components:[{type:4,custom_id:id,label,style:1,required:true,placeholder,min_length:1,max_length:max,...(defaultValue!==undefined?{value:defaultValue}:{})}]});
 return discordResponse({type:9,data:{custom_id:"club_event_create_modal:"+kind,title:"Create Event",components:[
  field("event_username","Roblox username (not display name)","RobloxUsername",20,savedUsername||undefined),
  field("event_hours","Hours until start","0",4,"0"),
  field("event_minutes","Additional minutes until start","0",2,"0")
 ]}});
}
function clubEventInput(i,id){const field=(i.data?.components||[]).flatMap(row=>row.components||[]).find(x=>x.custom_id===id);return String(field?.value||"").trim();}
function clubEventActions(eventId,ended=false){return [{type:1,components:[
 {type:2,style:3,custom_id:"club_event_join:"+eventId,label:"Join event",emoji:{name:"✅"},disabled:ended},
 {type:2,style:2,custom_id:"club_event_view:"+eventId,label:"See Participants",emoji:{name:"👥"}},
 {type:2,style:4,custom_id:"club_event_end:"+eventId,label:"End Event",disabled:ended}
]}];}
async function createClubEvent(i,env){
 await ensureClubEventTables(env);
 if(i.channel_id!==CLUB_EVENTS_CHANNEL)return reply("Create events from the Club Events channel.");
 const host=i.member?.user||i.user;if(!host?.id)return reply("Could not identify the event host.");
 const customId=String(i.data?.custom_id||""),kind=customId.endsWith(":bunker")?"bunker":customId.endsWith(":dual")?"dual":"acid";
 const username=clubEventInput(i,"event_username").replace(/^@/,"");
 const hoursText=clubEventInput(i,"event_hours"),minutesText=clubEventInput(i,"event_minutes");
 if(!/^[A-Za-z0-9_]{3,20}$/.test(username))return reply("Enter your Roblox **username** (3–20 letters, numbers, or underscores), not your display name or profile URL.");
 if(!/^\d{1,4}$/.test(hoursText)||!/^\d{1,2}$/.test(minutesText))return reply("Enter whole numbers for hours and minutes.");
 const hours=Number(hoursText),minutes=Number(minutesText);
 if(hours>1440||minutes>59)return reply("Use 0–1440 hours and 0–59 additional minutes.");
 const totalMinutes=hours*60+minutes;
 if(totalMinutes<1||totalMinutes>60*24*60)return reply("Set the start at least one minute from now and no more than 60 days away.");
 const start=Math.floor(Date.now()/1000)+totalMinutes*60;
 const existing=await env.DB.prepare("SELECT event_id FROM club_events WHERE host_id=? AND status IN ('active','creating') LIMIT 1").bind(host.id).first();
 if(existing)return reply("You already have an open event. End that event before creating another.");
 let robloxUser;
 try{
  const lookup=await fetch("https://users.roblox.com/v1/usernames/users",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({usernames:[username],excludeBannedUsers:false}),signal:AbortSignal.timeout(8000)});
  if(!lookup.ok)return reply("Roblox username verification is temporarily unavailable. Please try again in a moment.");
  const payload=await lookup.json();
  robloxUser=Array.isArray(payload?.data)?payload.data.find(x=>String(x.requestedUsername||x.name||"").toLowerCase()===username.toLowerCase()&&/^\d{1,20}$/.test(String(x.id||""))&&/^[A-Za-z0-9_]{3,20}$/.test(String(x.name||""))):null;
 }catch(error){console.error("Club event Roblox username resolution",String(error));return reply("Couldn't verify that Roblox username right now. Please try again.");}
 if(!robloxUser)return reply("That Roblox **username** wasn't found. Check the account username (not its display name) and try again.");
 const robloxId=String(robloxUser.id),robloxName=String(robloxUser.name),robloxProfile="https://www.roblox.com/users/"+robloxId+"/profile";
 const eventId=kind+"_"+Math.floor(Date.now()/1000).toString(36)+"_"+crypto.randomUUID().replace(/-/g,"").slice(0,12),now=new Date().toISOString();
 const eventName=kind==="bunker"?"MILITARY BUNKER":kind==="dual"?"ACID RAIN + MILITARY BUNKER":"ACID RAIN";
 const eventTitle=kind==="bunker"?"🪖 CLUB EVENT: MILITARY BUNKER":kind==="dual"?"⚔️ CLUB EVENT: ACID RAIN + MILITARY BUNKER":"☣️ CLUB EVENT: ACID RAIN";
 const eventDescription=kind==="bunker"?"The Military Bunker is opening! Hosted by <@"+host.id+">.\n\n**Sign up below** and add the host's Roblox account before the event begins.":kind==="dual"?"Acid Rain and the Military Bunker are opening together! Hosted by <@"+host.id+">.\n\n**Sign up below** and add the host's Roblox account before the event begins.":"Acid Rain is back! Hosted by <@"+host.id+">.\n\n**Sign up below** and add the host's Roblox account before the event begins.";
 await env.DB.prepare("INSERT INTO club_events(event_id,host_id,channel_id,start_unix,location,profile_url,status,created_at) VALUES(?,?,?,?,?,?,?,?)").bind(eventId,host.id,CLUB_EVENTS_CHANNEL,start,kind==="bunker"?"Military Bunker":kind==="dual"?"Acid Rain + Military Bunker":"Acid Rain",robloxProfile,"creating",now).run();
 const payload={content:"@everyone",allowed_mentions:{parse:["everyone"]},embeds:[{title:eventTitle,description:eventDescription,color:kind==="bunker"?0x596B88:0x9B72CF,fields:[
  {name:"Starts",value:"<t:"+start+":F> · <t:"+start+":R>",inline:false},
  {name:"Event",value:eventName,inline:true},{name:"Host",value:"<@"+host.id+">",inline:true},
  {name:"Add the host on Roblox",value:"[Add @"+robloxName+" on Roblox]("+robloxProfile+")",inline:false},
  {name:"Participants",value:"0 people signed up",inline:true}
 ],footer:{text:"Shadow Syndicate • Club Events"}}],components:clubEventActions(eventId)};
 const posted=await discordApi(env,"/channels/"+CLUB_EVENTS_CHANNEL+"/messages","POST",payload);
 if(![200,201].includes(posted.status)||!posted.data?.id){await env.DB.prepare("UPDATE club_events SET status='failed' WHERE event_id=?").bind(eventId).run();return reply("Could not post your event. Please try again.");}
 await env.DB.prepare("UPDATE club_events SET status='active',message_id=? WHERE event_id=?").bind(String(posted.data.id),eventId).run();
 try{await env.DB.prepare("INSERT INTO club_event_host_profiles(discord_user_id,roblox_username,roblox_user_id,updated_at) VALUES(?,?,?,?) ON CONFLICT(discord_user_id) DO UPDATE SET roblox_username=excluded.roblox_username,roblox_user_id=excluded.roblox_user_id,updated_at=excluded.updated_at").bind(host.id,robloxName,robloxId,new Date().toISOString()).run()}catch(error){console.error("Save event host Roblox username",String(error))}
 try{await ensureClubEventPanel(env)}catch(error){console.error("Event count refresh",String(error))}
 const eventLabel=kind==="bunker"?"Military Bunker":kind==="dual"?"Acid Rain with bunker":"Acid Rain";
 return reply("✅ Your "+eventLabel+" event is live! [View the announcement](https://discord.com/channels/"+GUILD_ID+"/"+CLUB_EVENTS_CHANNEL+"/"+posted.data.id+"). The signup and End Event buttons are ready.");
}

async function endClubEvent(i,env,eventId){
 await ensureClubEventTables(env);
 const event=await env.DB.prepare("SELECT * FROM club_events WHERE event_id=?").bind(eventId).first();
 if(!event)return reply("This event is not registered.");
 if(event.channel_id!==i.channel_id||event.message_id!==i.message?.id)return reply("Use the End Event button on the original event announcement.");
 const userId=i.member?.user?.id||i.user?.id;
 if(userId!==event.host_id&&!hasManageMessages(i))return reply("Only the event creator or server staff can end this event.");
 if(event.status==="ended")return reply("This event has already ended.");
 if(event.status!=="active")return reply("This event cannot be ended right now.");
 const endedAt=new Date().toISOString();
 await env.DB.prepare("UPDATE club_events SET status='ended',ended_at=? WHERE event_id=? AND status='active'").bind(endedAt,eventId).run();
 await env.DB.prepare("INSERT OR REPLACE INTO club_event_cleanup(event_id,channel_id,message_id,queued_at,attempts,last_error) VALUES(?,?,?,?,0,NULL)")
  .bind(eventId,event.channel_id,event.message_id,endedAt).run();
 let removed;
 try{removed=await discordApi(env,"/channels/"+event.channel_id+"/messages/"+event.message_id,"DELETE");}
 catch(error){removed={status:0,data:String(error)};}
 if(removed?.status===204||removed?.status===404){
  await env.DB.prepare("DELETE FROM club_event_cleanup WHERE event_id=?").bind(eventId).run();
  return reply("🔒 Event ended and its announcement was deleted.");
 }
 const error=removed?.status?"Discord delete HTTP "+removed.status:String(removed?.data||"Delete failed").slice(0,500);
 await env.DB.prepare("UPDATE club_event_cleanup SET attempts=attempts+1,last_error=? WHERE event_id=?").bind(error,eventId).run();
 return reply("🔒 Event ended. Discord couldn't remove the announcement yet; the bot will keep retrying until it's deleted.");
}
async function cleanupEndedClubEvents(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await ensureClubEventTables(env);
 const pending=await env.DB.prepare("SELECT event_id,channel_id,message_id FROM club_event_cleanup ORDER BY queued_at LIMIT 20").all();
 for(const event of pending?.results||[]){
  try{
   const result=await discordApi(env,"/channels/"+event.channel_id+"/messages/"+event.message_id,"DELETE");
   if(result.status===204||result.status===404){
    await env.DB.prepare("DELETE FROM club_event_cleanup WHERE event_id=?").bind(event.event_id).run();
   }else{
    await env.DB.prepare("UPDATE club_event_cleanup SET attempts=attempts+1,last_error=? WHERE event_id=?").bind("Discord delete HTTP "+result.status,event.event_id).run();
   }
  }catch(error){
   await env.DB.prepare("UPDATE club_event_cleanup SET attempts=attempts+1,last_error=? WHERE event_id=?").bind(String(error).slice(0,500),event.event_id).run();
  }
 }
}
async function ensureClubEventPanel(env){
 await ensureClubEventTables(env);
 const channel=CLUB_EVENTS_CHANNEL;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_event_totals(event_id TEXT PRIMARY KEY,message_id TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO club_event_setup(key,value) VALUES('count_started_at',?)").bind(new Date().toISOString()).run();
 await env.DB.prepare("INSERT OR IGNORE INTO club_event_totals(event_id,message_id) SELECT event_id,message_id FROM club_events WHERE message_id IS NOT NULL AND status IN ('active','ended') AND created_at>=(SELECT value FROM club_event_setup WHERE key='count_started_at')").run();
 const total=await env.DB.prepare("SELECT COUNT(*) AS count FROM club_event_totals").first();
 const panelPayload={embeds:[{
  author:{name:"SHADOW SYNDICATE • CLUB EVENTS"},title:"☣️ Host an Acid Rain",
  description:"Set up your next club event with **Create Event**.",color:0x9B72CF,
  fields:[
   {name:"🎮 Host",value:"Enter your Roblox username.",inline:true},
   {name:"⏳ Start Time",value:"Set the hours and minutes until it begins.",inline:true},
   {name:"🪖 Military Bunker",value:"Choose whether you’ll open the bunker too.",inline:false}
  ],footer:{text:"Events held • "+Number(total?.count||0)}
 }],
  components:[{type:1,components:[{type:2,style:1,custom_id:"club_event_create",label:"Create Event",emoji:{name:"☣️"}}]}],allowed_mentions:{parse:[]}};
 const known=await env.DB.prepare("SELECT message_id FROM club_event_panels WHERE channel_id=?").bind(channel).first();
 let messageId=known?.message_id?String(known.message_id):"";
 if(messageId){
  const current=await discordApi(env,"/channels/"+channel+"/messages/"+messageId);
  if(current.status===200){const patched=await discordApi(env,"/channels/"+channel+"/messages/"+messageId,"PATCH",panelPayload);if(patched.status!==200||patched.data?.embeds?.[0]?.description!==panelPayload.embeds[0].description||patched.data?.components?.[0]?.components?.length!==1)throw Error("Club Event creator panel update HTTP "+patched.status);}
  else if(current.status===404)messageId="";
  else throw Error("Club Event creator panel lookup HTTP "+current.status);
 }
 if(!messageId){const sent=await discordApi(env,"/channels/"+channel+"/messages","POST",panelPayload);if(![200,201].includes(sent.status)||!sent.data?.id)throw Error("Club Event creator panel send HTTP "+sent.status);messageId=String(sent.data.id);}
 if(known?.message_id!==messageId)await env.DB.prepare("INSERT INTO club_event_panels(channel_id,message_id,created_at) VALUES(?,?,?) ON CONFLICT(channel_id) DO UPDATE SET message_id=excluded.message_id,created_at=excluded.created_at").bind(channel,messageId,new Date().toISOString()).run();
 const done=await env.DB.prepare("SELECT value FROM club_event_setup WHERE key='legacy_end_button'").first();
 if(!done){
  const event=await env.DB.prepare("SELECT * FROM club_events WHERE event_id=?").bind(LEGACY_ACID_EVENT).first();
  if(event?.message_id){
   const existing=await discordApi(env,"/channels/"+channel+"/messages/"+event.message_id);
   if(existing.status===200){
    const rows=Array.isArray(existing.data?.components)?existing.data.components.map(x=>({...x,components:[...(x.components||[])]})):[];
    const hasEnd=rows.some(x=>x.components?.some(c=>c.custom_id==="club_event_end:"+LEGACY_ACID_EVENT));
    if(!hasEnd){const row=rows.find(x=>x.type===1&&x.components?.some(c=>c.custom_id==="club_event_join:"+LEGACY_ACID_EVENT));if(row){if(row.components.length<5)row.components.push({type:2,style:4,label:"End Event",custom_id:"club_event_end:"+LEGACY_ACID_EVENT,disabled:event.status!=="active"});else rows.push({type:1,components:[{type:2,style:4,label:"End Event",custom_id:"club_event_end:"+LEGACY_ACID_EVENT,disabled:event.status!=="active"}]});const patch=await discordApi(env,"/channels/"+channel+"/messages/"+event.message_id,"PATCH",{components:rows});if(patch.status!==200)throw Error("Legacy End Event button could not be added: "+patch.status);}}
   }
  }
  await env.DB.prepare("INSERT OR REPLACE INTO club_event_setup(key,value) VALUES('legacy_end_button','installed')").run();
 }
}

async function joinClubEvent(i,env,eventId){
 await ensureClubEventTables(env);
 const event=await env.DB.prepare("SELECT status,channel_id,message_id FROM club_events WHERE event_id=?").bind(eventId).first();
 if(!event||event.channel_id!==i.channel_id||event.message_id!==i.message?.id)return reply("This event is unavailable.");
 if(event.status!=='active')return reply("This event has ended. Sign-ups are closed.");
 const user=i.member?.user||i.user;
 if(!user?.id)return reply("Discord member information is unavailable.");
 if(!env.DB)return reply("The event sign-up list is unavailable right now.");
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_event_participants(event_id TEXT NOT NULL,discord_user_id TEXT NOT NULL,username TEXT NOT NULL,joined_at TEXT NOT NULL,PRIMARY KEY(event_id,discord_user_id))").run();
 const result=await env.DB.prepare("INSERT OR IGNORE INTO club_event_participants(event_id,discord_user_id,username,joined_at) VALUES(?,?,?,?)").bind(eventId,user.id,String(user.global_name||user.username||"Discord member").slice(0,100),new Date().toISOString()).run();
 const row=await env.DB.prepare("SELECT COUNT(*) AS participant_count FROM club_event_participants WHERE event_id=?").bind(eventId).first();
 const count=Number(row?.participant_count||0);
 const current=i.message?.embeds?.[0];
 if(current&&i.message?.id&&i.channel_id){
  const fields=(Array.isArray(current.fields)?current.fields:[]).map(f=>({name:String(f.name||""),value:String(f.value||""),...(f.inline?{inline:true}:{})}));
  const label=count+" "+(count===1?"person":"people")+" signed up";
  const participantField=fields.find(f=>f.name.toLowerCase()==="participants");
  if(participantField)participantField.value=label;else fields.push({name:"Participants",value:label,inline:true});
  const updated={...(current.title?{title:current.title}:{}),...(current.description?{description:current.description}:{}),...(Number.isFinite(current.color)?{color:current.color}:{}),fields};
  if(current.footer?.text)updated.footer={text:current.footer.text,...(current.footer.icon_url?{icon_url:current.footer.icon_url}:{})};
  try{const edited=await discordApi(env,"/channels/"+i.channel_id+"/messages/"+i.message.id,"PATCH",{embeds:[updated]});if(edited.status<200||edited.status>=300)console.error("event participant count update",edited.status)}catch(e){console.error("event participant count update",String(e))}
 }
 const added=Number(result?.meta?.changes||0)>0;
 return reply((added?"You’re signed up for this event. ":"You’re already on the participant list. ")+"Current participants: "+count+".");
}
async function viewClubEventParticipants(i,env,eventId,requestedPage){
 await ensureClubEventTables(env);
 if(!env.DB)return reply("The event participant list is unavailable right now.");
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS club_event_participants(event_id TEXT NOT NULL,discord_user_id TEXT NOT NULL,username TEXT NOT NULL,joined_at TEXT NOT NULL,PRIMARY KEY(event_id,discord_user_id))").run();
 const totalRow=await env.DB.prepare("SELECT COUNT(*) AS n FROM club_event_participants WHERE event_id=?").bind(eventId).first();
 const total=Number(totalRow?.n||0),pageSize=20;
 const page=Math.max(0,Math.min(Math.max(0,Math.ceil(total/pageSize)-1),Number(requestedPage)||0));
 const result=await env.DB.prepare("SELECT discord_user_id,username FROM club_event_participants WHERE event_id=? ORDER BY joined_at ASC LIMIT ? OFFSET ?").bind(eventId,pageSize,page*pageSize).all();
 const people=Array.isArray(result?.results)?result.results:[];
 const entries=people.map((person,j)=>String(page*pageSize+j+1)+". <@"+String(person.discord_user_id)+">");
 const event=await env.DB.prepare("SELECT status FROM club_events WHERE event_id=?").bind(eventId).first();
 const eventLabel=eventId.startsWith("dual_")?"Acid Rain + Military Bunker":eventId.startsWith("bunker_")?"Military Bunker":"Acid Rain";
 const title=eventLabel+" • Participants"+(event?.status==="ended"?" (Ended)":"");
 const description=(total?String(total)+" "+(total===1?"person has":"people have")+" signed up.\n\n"+entries.join("\n"):"No participants have signed up yet.")+(event?.status==="ended"?"\n\n**This event has ended.**":"\n\nUse **Join event** on the announcement to sign up.");
 const buttons=[];
 if(page>0)buttons.push({type:2,style:2,label:"Previous",custom_id:"club_event_view:"+eventId+":"+(page-1)});
 if((page+1)*pageSize<total)buttons.push({type:2,style:2,label:"Next",custom_id:"club_event_view:"+eventId+":"+(page+1)});
 return discordResponse({type:4,data:{
  flags:64,
  embeds:[{title,description,color:0x9B72CF,footer:{text:"Page "+(page+1)+" of "+Math.max(1,Math.ceil(total/pageSize))+" • Visible only to you"}}],
  ...(buttons.length?{components:[{type:1,components:buttons}]}:{}),
  allowed_mentions:{parse:[]}
 }});
}

async function validSignature(req,raw) {
 const signature=req.headers.get("X-Signature-Ed25519");
 const timestamp=req.headers.get("X-Signature-Timestamp");
 if(!signature||!timestamp||!/^[a-f0-9]{128}$/i.test(signature)||Math.abs(Date.now()/1000-Number(timestamp))>300)return false;
 try {
  const key=await crypto.subtle.importKey("raw",hexBytes(PUBLIC_KEY),{name:"Ed25519"},false,["verify"]);
  return await crypto.subtle.verify("Ed25519",key,hexBytes(signature),enc.encode(timestamp+raw));
 } catch {return false}
}
const isUserId = x => typeof x==="string" && /^[1-9][0-9]{0,19}$/.test(x);
const OWNER_DISCORD_ID = "251135432459419648";
// Always recognize the server owner even if Discord omits permission bits on an interaction.
const isAdmin = i => String(i.member?.user?.id||i.user?.id||"")===OWNER_DISCORD_ID || (BigInt(i.member?.permissions||"0") & 8n)!==0n;
// Evaluate access on every verified interaction, including submitted modals.
const scriptAccessRequired = () => reply("🔒 You need the VIP role to use the Syndicate Hub panel.");
async function audit(env,kind,uid) {
 try {await env.DB.prepare("INSERT INTO auth_events(roblox_user_id,event_type,created_at) VALUES(?,?,?)").bind(uid||null,kind,new Date().toISOString()).run()}catch(e){console.error("audit",e)}
}
async function discordLog(env,channel,content) {
 const id=env[channel];if(!id||!env.DISCORD_BOT_TOKEN)return;
 try {await fetch("https://discord.com/api/v10/channels/"+id+"/messages",{method:"POST",headers:{"Authorization":"Bot "+env.DISCORD_BOT_TOKEN,"Content-Type":"application/json"},body:JSON.stringify({content,allowed_mentions:{parse:[]}})})}catch(e){console.error("log",e)}
}
async function resolveRobloxAccount(input){
 const value=String(input||"").trim().replace(/^@/,"");
 if(isUserId(value))return {id:value,name:null};
 if(!/^[A-Za-z0-9_]{3,20}$/.test(value))return null;
 const primary=async()=>{
  const r=await fetch("https://users.roblox.com/v1/usernames/users",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({usernames:[value],excludeBannedUsers:false}),signal:AbortSignal.timeout(4500)});
  if(!r.ok)throw Error("username HTTP "+r.status);
  const d=await r.json();
  return (d.data||[]).find(x=>x.name?.toLowerCase()===value.toLowerCase()&&isUserId(String(x.id)));
 };
 const search=async()=>{
  const r=await fetch("https://users.roblox.com/v1/users/search?keyword="+encodeURIComponent(value)+"&limit=10",{signal:AbortSignal.timeout(4500)});
  if(!r.ok)throw Error("search HTTP "+r.status);
  const d=await r.json();
  return (d.data||[]).find(x=>x.name?.toLowerCase()===value.toLowerCase()&&isUserId(String(x.id)));
 };
 let succeeded=false;const errors=[];
 for(const lookup of [primary,search]){
  try{
   const match=await lookup();
   succeeded=true;
   if(match)return {id:String(match.id),name:match.name};
  }catch(error){errors.push(error);}
 }
 if(succeeded)return null;
 console.error("Roblox lookups unavailable",errors.map(error=>String(error)));
 throw Error("Roblox lookups unavailable");
}


const b64=x=>btoa(String.fromCharCode(...x)),unb64=x=>Uint8Array.from(atob(x),c=>c.charCodeAt(0));
async function cipherKey(env){return crypto.subtle.importKey("raw",await crypto.subtle.digest("SHA-256",enc.encode("syndicate-vault:"+env.KEY_PEPPER)),{name:"AES-GCM"},false,["encrypt","decrypt"])}
async function encryptKey(env,key){const iv=crypto.getRandomValues(new Uint8Array(12));return {iv:b64(iv),cipher:b64(new Uint8Array(await crypto.subtle.encrypt({name:"AES-GCM",iv},await cipherKey(env),enc.encode(key))))}}
function keyRemaining(expires){if(!expires)return "♾️ Lifetime access";const ms=Date.parse(expires)-Date.now();if(!Number.isFinite(ms))return "Expiration unavailable";if(ms<=0)return "Expired";const h=Math.floor(ms/3600000),m=Math.floor(ms%3600000/60000),sec=Math.floor(ms%60000/1000);return (h? h+"h ":"")+m+"m "+sec+"s remaining";}
async function viewKey(i,env){
 const did=i.member?.user?.id;if(!did)return reply("Discord member information unavailable.");
 const row=await env.DB.prepare("SELECT m.key_hash,m.key_prefix,m.user_id,m.expires_at,v.cipher,v.iv FROM discord_key_issuance d JOIN member_keys m ON d.key_hash=m.key_hash LEFT JOIN discord_key_vault v ON v.key_hash=m.key_hash WHERE d.discord_user_id=? AND d.guild_id=? AND m.revoked=0 AND (m.expires_at IS NULL OR m.expires_at>?) ORDER BY d.issued_at DESC LIMIT 1").bind(did,GUILD_ID,new Date().toISOString()).first();
 if(!row)return modal(i);
 
 if(!row.cipher)return reply("🔑 You have an active key for Roblox ID `"+row.user_id+"` (prefix `"+row.key_prefix+"`).\n**Time remaining:** "+keyRemaining(row.expires_at)+"\nThis key predates secure retrieval; your existing key remains unchanged. Please use your original copy or contact an administrator.");
 if(!env.KEY_ISSUER?.hashKey)return reply("The key verification service is unavailable right now. Your active key is unchanged.");
 try{const plain=new TextDecoder().decode(await crypto.subtle.decrypt({name:"AES-GCM",iv:unb64(row.iv)},await cipherKey(env),unb64(row.cipher)));if(await env.KEY_ISSUER.hashKey(plain)!==row.key_hash)throw Error("hash mismatch");return reply("🔑 **Your Existing Syndicate Hub Key**\nRoblox ID: `"+row.user_id+"`\n**Time remaining:** "+keyRemaining(row.expires_at)+(row.expires_at?"\n**Expires:** <t:"+Math.floor(Date.parse(row.expires_at)/1000)+":F>":"")+"\n**Copy:**\n```text\n"+plain+"\n```\n**Mobile — long press:** `"+plain+"`\nKeep it private.");}catch(e){console.error("key vault",e);return reply("Your key is active, but retrieval failed. It has not been changed.");}
}

async function getkey(i,env,overrideId,ctx) {
 if(!hasVipAccess(i))return scriptAccessRequired();
 const discordId=i.member?.user?.id;
 const input=String(overrideId||i.data?.options?.find(o=>o.name==="roblox_id")?.value||"");
 if(!discordId)return reply("Discord member information was unavailable.");
 let account;
 try{account=await resolveRobloxAccount(input)}catch(e){console.error("Roblox lookup",e);return reply("❌ Roblox username lookup is currently unavailable. Enter your **numeric Roblox User ID** instead (for example, `172474842`). Numeric IDs do not require a Roblox API lookup.")}
 if(!account)return reply("❌ Roblox account not found. Enter the exact **username** (not display name) or your numeric Roblox User ID.");
 const robloxId=account.id;
 const active=await env.DB.prepare("SELECT key_hash,key_prefix FROM member_keys WHERE user_id=? AND revoked=0 AND (expires_at IS NULL OR expires_at>?) LIMIT 1").bind(robloxId,new Date().toISOString()).first();
 if(active){
  const owner=await env.DB.prepare("SELECT 1 AS owned FROM discord_key_issuance WHERE key_hash=? AND discord_user_id=? AND guild_id=? LIMIT 1").bind(active.key_hash,discordId,GUILD_ID).first();
  if(owner)return viewKey(i,env);
  return reply("❌ An active key already exists for Roblox ID `"+robloxId+"`. Contact an administrator to revoke it before requesting another.");
 }
 const existing=await env.DB.prepare("SELECT 1 FROM discord_key_issuance d JOIN member_keys m ON d.key_hash=m.key_hash WHERE d.discord_user_id=? AND m.revoked=0 AND (m.expires_at IS NULL OR m.expires_at>?) LIMIT 1").bind(discordId,new Date().toISOString()).first();
 if(existing)return reply("❌ Your Discord account already has an active Syndicate Hub key.");
 const bytes=crypto.getRandomValues(new Uint8Array(16));
 const hex=[...bytes].map(x=>x.toString(16).padStart(2,"0").toUpperCase()).join("");
 const key="SYND-"+hex.match(/.{8}/g).join("-");
 let digest;
 try{digest=await env.KEY_ISSUER.hashKey(key)}catch(e){console.error("key issuer hash",String(e));return reply("The key service is unavailable, so no key was created. Please try again shortly.")}
 const now=new Date().toISOString();
 const secured=await encryptKey(env,key);
 try {
  await env.DB.batch([
   env.DB.prepare("INSERT INTO member_keys(key_hash,key_prefix,user_id,expires_at,revoked,created_at) VALUES(?,?,?,NULL,0,?)").bind(digest,key.slice(0,13),robloxId,now),
   env.DB.prepare("INSERT INTO discord_key_issuance(discord_user_id,guild_id,roblox_user_id,key_hash,issued_at,expires_at) VALUES(?,?,?,?,?,?)").bind(discordId,GUILD_ID,robloxId,digest,now,"LIFETIME"),
   env.DB.prepare("INSERT INTO discord_key_vault(key_hash,cipher,iv,created_at) VALUES(?,?,?,?)").bind(digest,secured.cipher,secured.iv,now)
  ]);
 }catch(e){console.error("issue",e);return reply("❌ Could not generate a key. An active key may already exist. Try again or contact an administrator.")}
 ctx.waitUntil(Promise.allSettled([ensureMemberIdRole(env,discordId,robloxId),audit(env,"key_issued",robloxId),discordLog(env,"KEY_LOG_CHANNEL_ID","🔑 Lifetime key issued • Discord <@"+discordId+"> • Roblox `"+robloxId+"` • Prefix `"+key.slice(0,13)+"`")]));
 return reply("🔑 **Syndicate Hub Lifetime Key**\nRoblox ID: `"+robloxId+"`"+(account.name?"\nUsername: `"+account.name+"`":"")+"\n**Your key (use the copy icon):**\n```text\n"+key+"\n```\n**📱 Mobile — press and hold to copy:**\n`"+key+"`\n**Keep this key private.** It remains valid until revoked.");
}

async function robloxDisplay(uid){
 try{
  const r=await fetch("https://users.roblox.com/v1/users/"+encodeURIComponent(uid));
  if(r.ok){const x=await r.json();return x.name||"Unknown user"}
 }catch(e){console.error("Roblox name lookup",e)}
 return "Username unavailable";
}
async function userLabels(rows,field){
 return Promise.all(rows.map(async x=>({...x,username:await robloxDisplay(String(x[field]))})));
}
async function onlineUsers(env){
 const cutoff=new Date(Date.now()-150000).toISOString();
 const r=await env.DB.prepare("SELECT user_id,MAX(last_seen) AS last_seen,COUNT(*) AS sessions FROM hub_sessions WHERE last_seen>=? GROUP BY user_id ORDER BY last_seen DESC LIMIT 30").bind(cutoff).all();
 const rows=await userLabels(r.results||[],"user_id");
 return reply(rows.length?"🟢 **Active Syndicate Hub users ("+rows.length+")**\n"+rows.map(x=>"• **"+x.username+"** • Roblox ID `"+x.user_id+"` • last seen <t:"+Math.floor(Date.parse(x.last_seen)/1000)+":R>").join("\n"):"No users currently active (last heartbeat within 150 seconds).");
}
async function recentExecutions(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS hub_execution_versions(event_id INTEGER PRIMARY KEY,version TEXT NOT NULL)").run();
 const r=await env.DB.prepare("SELECT e.roblox_user_id,e.created_at,v.version FROM auth_events e LEFT JOIN hub_execution_versions v ON v.event_id=e.id WHERE e.event_type='hub_launch' ORDER BY e.created_at DESC LIMIT 15").all();
 const rows=await userLabels(r.results||[],"roblox_user_id");
 return reply(rows.length?"📋 **Recent Syndicate Hub executions**\n"+rows.map(x=>"• **"+x.username+"** • Roblox ID `"+x.roblox_user_id+"` • Version `"+(x.version||"Unknown")+"` • <t:"+Math.floor(Date.parse(x.created_at)/1000)+":R>").join("\n"):"No script executions recorded yet.");
}
const EXECUTION_LOGS_PAUSED=false; // Discord execution notifications enabled
async function sendExecutionLogs(env){
 const channel="1563495489662488587";
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS hub_execution_versions(event_id INTEGER PRIMARY KEY,version TEXT NOT NULL)").run();
 if(EXECUTION_LOGS_PAUSED){
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS discord_activity_cursor(id INTEGER PRIMARY KEY CHECK(id=1), last_row INTEGER NOT NULL)").run();
  const max=await env.DB.prepare("SELECT COALESCE(MAX(id),0) AS n FROM auth_events").first();
  await env.DB.prepare("INSERT OR REPLACE INTO discord_activity_cursor(id,last_row) VALUES(1,?)").bind(max?.n||0).run();
  return;
 }
 if(!env.DISCORD_BOT_TOKEN)throw Error("Discord bot token unavailable");
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS discord_activity_cursor(id INTEGER PRIMARY KEY CHECK(id=1), last_row INTEGER NOT NULL)").run();
 const cursor=await env.DB.prepare("SELECT last_row FROM discord_activity_cursor WHERE id=1").first();
 if(!cursor){const max=await env.DB.prepare("SELECT COALESCE(MAX(id),0) AS n FROM auth_events").first();await env.DB.prepare("INSERT INTO discord_activity_cursor(id,last_row) VALUES(1,?)").bind(max.n).run();return;}
 const events=await env.DB.prepare("SELECT e.id,e.roblox_user_id,e.event_type,e.created_at,v.version FROM auth_events e LEFT JOIN hub_execution_versions v ON v.event_id=e.id WHERE e.event_type IN ('hub_launch','hub_notification_test') AND e.id>? ORDER BY e.id ASC LIMIT 40").bind(cursor.last_row).all();
 for(const e of events.results||[]){
  let payload;
  if(e.event_type==="hub_notification_test"){
   payload={embeds:[{title:"✅ Execution Notifications Enabled",description:"Successful Syndicate Hub launches will appear here as detailed embeds.",color:2278750,footer:{text:"Syndicate Hub • Execution Logs"},timestamp:e.created_at}]};
  }else{
   const uid=String(e.roblox_user_id||"");
   const member=await env.DB.prepare("SELECT discord_user_id FROM discord_key_issuance WHERE roblox_user_id=? AND guild_id=? ORDER BY issued_at DESC LIMIT 1").bind(uid,GUILD_ID).first().catch(()=>null);
   const key=await env.DB.prepare("SELECT expires_at FROM member_keys WHERE user_id=? AND revoked=0 AND (expires_at IS NULL OR expires_at>?) ORDER BY created_at DESC LIMIT 1").bind(uid,new Date().toISOString()).first().catch(()=>null);
   const username=await robloxDisplay(uid);
   let avatarUrl=null;
   try{
    const avatarResponse=await fetch("https://thumbnails.roblox.com/v1/users/avatar-headshot?userIds="+encodeURIComponent(uid)+"&size=150x150&format=Png&isCircular=false",{signal:AbortSignal.timeout(3500)});
    if(avatarResponse.ok){
     const avatarData=await avatarResponse.json();
     const url=avatarData?.data?.[0]?.imageUrl;
     if(typeof url==="string"&&url.startsWith("https://"))avatarUrl=url;
    }
   }catch(error){console.error("Roblox avatar lookup unavailable",String(error))}

   const fields=[
    {name:"Discord User",value:member?.discord_user_id?"<@"+member.discord_user_id+">":"Not linked",inline:true},
    {name:"Roblox Username",value:String(username).slice(0,100),inline:true},
    {name:"Roblox User ID",value:"["+uid+"](https://www.roblox.com/users/"+uid+"/profile)",inline:true},
    {name:"Key Status",value:key?(key.expires_at?"Active / Verified • Free (24 Hours)":"Active / Verified • Lifetime"):"Verified at launch",inline:true},
    {name:"Game",value:"Storage Hunters",inline:true},
    {name:"Hub Version",value:String(e.version||"Unknown").slice(0,32),inline:true},
    {name:"Execution Status",value:"Successful",inline:true}
   ];
   payload={embeds:[{title:"✅ Script Executed",description:"A member successfully launched **Syndicate Hub** in Roblox.",color:10233776,fields,thumbnail:avatarUrl?{url:avatarUrl}:undefined,footer:{text:"Syndicate Hub • Execution Logs"},timestamp:e.created_at}]};
  }
  payload.allowed_mentions={parse:[]};
  const r=await fetch("https://discord.com/api/v10/channels/"+channel+"/messages",{method:"POST",headers:{"Authorization":"Bot "+env.DISCORD_BOT_TOKEN,"Content-Type":"application/json"},body:JSON.stringify({...payload,nonce:String(e.id),enforce_nonce:true}),signal:AbortSignal.timeout(10000)});
  const result=await r.json().catch(()=>({}));
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS discord_execution_delivery(id INTEGER PRIMARY KEY CHECK(id=1),event_id INTEGER,status INTEGER,message_id TEXT,error TEXT,checked_at TEXT)").run();
  await env.DB.prepare("INSERT OR REPLACE INTO discord_execution_delivery(id,event_id,status,message_id,error,checked_at) VALUES(1,?,?,?,?,?)").bind(e.id,r.status,r.ok?result.id||null:null,r.ok?null:String(result.message||"Unknown Discord error").slice(0,500),new Date().toISOString()).run();
  if(!r.ok){console.error("execution notification rejected",{status:r.status,eventId:e.id});throw Error("Discord execution notification HTTP "+r.status);}
  await env.DB.prepare("UPDATE discord_activity_cursor SET last_row=? WHERE id=1").bind(e.id).run();
 }
}
async function listKeys(env,page=0) {
 try {
  const pageSize=6,now=new Date().toISOString();
  const count=await env.DB.prepare("SELECT COUNT(*) AS total FROM member_keys WHERE revoked=0 AND (expires_at IS NULL OR expires_at>?)").bind(now).first();
  const total=Number(count?.total||0);
  if(!total)return reply("No active keys.");
  const pages=Math.max(1,Math.ceil(total/pageSize));
  page=Math.max(0,Math.min(pages-1,Math.floor(Number(page)||0)));
  const r=await env.DB.prepare("SELECT m.key_hash,m.user_id,m.key_prefix,m.created_at,m.expires_at,v.cipher,v.iv FROM member_keys m LEFT JOIN discord_key_vault v ON v.key_hash=m.key_hash WHERE m.revoked=0 AND (m.expires_at IS NULL OR m.expires_at>?) ORDER BY m.created_at DESC LIMIT ? OFFSET ?").bind(now,pageSize,page*pageSize).all();
  const rows=await userLabels(r.results||[],"user_id");
  const lines=[];
  for(const x of rows){
   let secret="Key unavailable — retrieve it from the member's Get Key button.";
   if(x.cipher&&x.iv&&env.KEY_ISSUER?.hashKey){
    try{
     const plain=new TextDecoder().decode(await crypto.subtle.decrypt({name:"AES-GCM",iv:unb64(x.iv)},await cipherKey(env),unb64(x.cipher)));
     if(await env.KEY_ISSUER.hashKey(plain)===x.key_hash)secret="Key: `"+plain+"`";
     else throw Error("key hash mismatch");
    }catch(e){console.error("admin key decrypt",String(e));}
   }
   lines.push("• **"+x.username+"** • Roblox ID `"+x.user_id+"`\n  "+secret+" • "+(x.expires_at?keyRemaining(x.expires_at)+" • Expires <t:"+Math.floor(Date.parse(x.expires_at)/1000)+":R>":"Lifetime access"));
  }
  const components=pages>1?[{type:1,components:[
   ...(page>0?[{type:2,style:2,label:"Previous",custom_id:"mg_keys_page_"+(page-1)}]:[]),
   ...(page<pages-1?[{type:2,style:2,label:"Next",custom_id:"mg_keys_page_"+(page+1)}]:[])
  ]}]:[];
  return new Response(JSON.stringify({type:4,data:{content:"🔑 **Active Syndicate Hub keys** • Page "+(page+1)+"/"+pages+"\n"+lines.join("\n")+"\n\nOnly administrators can see this private list. Members can retrieve their own key with **Get Key**.",flags:64,components,allowed_mentions:{parse:[]}}}),{headers:{"content-type":"application/json"}});
 }catch(e){
  console.error("active key list",String(e));
  return reply("I couldn't load the active-key list. No keys were changed; try again shortly.");
 }
}
async function revoke(i,env) {
 const uid=String(i.data?.options?.find(o=>o.name==="roblox_id")?.value||"");
 if(!isUserId(uid))return reply("Enter a valid Roblox User ID.");
 const r=await env.DB.prepare("UPDATE member_keys SET revoked=1 WHERE user_id=? AND revoked=0").bind(uid).run();
 if(!(r.meta?.changes>0))return reply("No active key found for that Roblox ID.");
 await audit(env,"key_revoked",uid);
 await discordLog(env,"SECURITY_LOG_CHANNEL_ID","🚫 Key revoked • Roblox `"+uid+"` • by Discord <@"+i.member.user.id+">");
 return reply("✅ Revoked active key for Roblox ID `"+uid+"`.");
}
async function revokeOwnKey(i,env,ctx){
 const discordId=i.member?.user?.id;
 if(!discordId)return reply("Discord member information was unavailable.");
 const owned=await env.DB.prepare("SELECT m.key_hash,m.user_id FROM discord_key_issuance d JOIN member_keys m ON d.key_hash=m.key_hash WHERE d.discord_user_id=? AND d.guild_id=? AND m.revoked=0 AND (m.expires_at IS NULL OR m.expires_at>?) ORDER BY d.issued_at DESC LIMIT 1").bind(discordId,GUILD_ID,new Date().toISOString()).first();
 if(!owned)return reply("You don't have an active Syndicate Hub key issued to this Discord account.");
 const result=await env.DB.prepare("UPDATE member_keys SET revoked=1 WHERE key_hash=? AND revoked=0 AND EXISTS (SELECT 1 FROM discord_key_issuance WHERE key_hash=? AND discord_user_id=? AND guild_id=?)").bind(owned.key_hash,owned.key_hash,discordId,GUILD_ID).run();
 if(!(result.meta?.changes>0))return reply("Your key is already revoked or unavailable.");
 ctx.waitUntil(Promise.allSettled([audit(env,"key_self_revoked",owned.user_id),discordLog(env,"SECURITY_LOG_CHANNEL_ID","🚫 Member self-revoked key • Roblox `"+owned.user_id+"` • Discord <@"+discordId+">")]));
 return reply("✅ Your Syndicate Hub key has been revoked. Your running hub will shut down after its next verification check. You can generate a new key using the panel.");
}
function confirmOwnRevoke(){
 return new Response(JSON.stringify({type:4,data:{flags:64,content:"⚠️ **Revoke your Syndicate Hub key?** This will disable your current key and stop the hub at its next verification check. This only affects the key issued to your Discord account.",components:[{type:1,components:[{type:2,style:4,label:"Yes, Revoke My Key",custom_id:"syndicate_confirm_self_revoke"},{type:2,style:2,label:"Cancel",custom_id:"syndicate_cancel_self_revoke"}]}],allowed_mentions:{parse:[]}}}),{headers:{"content-type":"application/json"}});
}
function modal(i){if(!hasVipAccess(i))return scriptAccessRequired();return new Response(JSON.stringify({type:9,data:{custom_id:"syndicate_key_modal",title:"Generate Syndicate Hub Key",components:[{type:1,components:[{type:4,custom_id:"roblox_id",label:"Roblox Username or User ID",style:1,min_length:1,max_length:20,required:true,placeholder:"Username (not display name) or numeric ID"}]}]}}),{headers:{"content-type":"application/json"}})}
const STAFF_TICKET_ALLOW = 1024n | 2048n | 32768n | 65536n;
const STAFF_TICKET_MODERATOR_MASK = 8n | 16n | 2n | 4n | 32n | 8192n | 268435456n | (1n << 40n);

async function ensureStaffTicketTables(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS staff_ticket_panel_state(id INTEGER PRIMARY KEY CHECK(id=1),channel_id TEXT,message_id TEXT,staff_role_ids_json TEXT NOT NULL DEFAULT '[]',staff_user_ids_json TEXT NOT NULL DEFAULT '[]',revision TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'pending',last_error TEXT,updated_at TEXT NOT NULL DEFAULT '',lease_until INTEGER NOT NULL DEFAULT 0)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO staff_ticket_panel_state(id,status) VALUES(1,'pending')").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS staff_support_tickets(channel_id TEXT PRIMARY KEY,target_user_id TEXT NOT NULL,opened_by_id TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,closed_at TEXT)").run();
 await env.DB.prepare("CREATE UNIQUE INDEX IF NOT EXISTS staff_support_tickets_one_open_per_member ON staff_support_tickets(target_user_id) WHERE status='open'").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS staff_ticket_locks(target_user_id TEXT PRIMARY KEY,lease_until INTEGER NOT NULL)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS staff_ticket_deletions(channel_id TEXT PRIMARY KEY,requested_by TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,retry_at INTEGER NOT NULL DEFAULT 0,lease_until INTEGER NOT NULL DEFAULT 0,last_error TEXT)").run();
}

function parseStaffTicketIds(raw){
 try{
  const values=JSON.parse(String(raw||"[]"));
  return Array.isArray(values)?[...new Set(values.map(String).filter(value=>/^[1-9][0-9]{0,19}$/.test(value)))]:[];
 }catch{return []}
}

function staffTicketPanelPayload(){
 return {
  embeds:[{title:"🎟️ Private Staff Tickets",description:"Staff can open a private channel with a server member. Only that member and the staff team can see the conversation.\n\nOnly a server administrator can use **Close Ticket**. One click permanently deletes the ticket channel and its messages.",color:0x7c3aed,footer:{text:"Shadow Syndicate • Staff & Systems"}}],
  components:[{type:1,components:[{type:2,style:1,label:"Open a Private Ticket",custom_id:"staff_ticket_panel_open"}]}],
  allowed_mentions:{parse:[]}
 };
}

function collectStaffTicketAccess(channel,parent,roles){
 const roleIds=new Set(),userIds=new Set();
 const categoryOverwrites=Array.isArray(parent?.permission_overwrites)?parent.permission_overwrites:[];
 const channelOverwrites=Array.isArray(channel?.permission_overwrites)?channel.permission_overwrites:[];
 const overwriteMap=new Map();
 for(const overwrite of categoryOverwrites)overwriteMap.set(String(overwrite.type)+":"+String(overwrite.id),overwrite);
 if(channel?.permissions_synced===true){
  for(const overwrite of categoryOverwrites)overwriteMap.set(String(overwrite.type)+":"+String(overwrite.id),overwrite);
 }else if(channelOverwrites.length){
  for(const overwrite of channelOverwrites)overwriteMap.set(String(overwrite.type)+":"+String(overwrite.id),overwrite);
 }
 const everyone=overwriteMap.get("0:"+GUILD_ID);
 const categoryPrivate=!!everyone&&(BigInt(everyone.deny||"0")&1024n)!==0n;
 for(const overwrite of overwriteMap.values()){
  const allow=BigInt(overwrite.allow||"0"),deny=BigInt(overwrite.deny||"0");
  if((allow&1024n)===0n||(deny&1024n)!==0n||!categoryPrivate)continue;
  const id=String(overwrite.id||"");
  if(overwrite.type===0&&id!==GUILD_ID&&/^[1-9][0-9]{0,19}$/.test(id))roleIds.add(id);
  if(overwrite.type===1&&/^[1-9][0-9]{0,19}$/.test(id))userIds.add(id);
 }
 const moderatorMask=STAFF_TICKET_MODERATOR_MASK;
 for(const role of Array.isArray(roles)?roles:[]){
  const id=String(role?.id||"");
  if(!/^[1-9][0-9]{0,19}$/.test(id)||id===GUILD_ID)continue;
  if((BigInt(role.permissions||"0")&moderatorMask)!==0n)roleIds.add(id);
 }
 return {roleIds:[...roleIds],userIds:[...userIds]};
}

async function ensureStaffTicketPanel(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 const now=Date.now();
 const prior=await env.DB.prepare("SELECT channel_id,message_id,staff_role_ids_json,staff_user_ids_json,revision,status,updated_at,lease_until FROM staff_ticket_panel_state WHERE id=1").first();
 const age=Date.parse(prior?.updated_at||"");
 if(prior?.status==="ready"&&prior.revision===STAFF_TICKET_PANEL_REVISION&&prior.channel_id===STAFF_TICKET_PANEL_CHANNEL_ID&&Number.isFinite(age)&&now-age<5*60*1000)return;
 const claim=await env.DB.prepare("UPDATE staff_ticket_panel_state SET lease_until=? WHERE id=1 AND lease_until<=?").bind(now+45000,now).run();
 if(!claim.meta?.changes)return;
 try{
  const channelResult=await discordApi(env,"/channels/"+STAFF_TICKET_PANEL_CHANNEL_ID);
  const channel=channelResult.data;
  if(channelResult.status!==200||channel?.guild_id!==GUILD_ID||channel?.type!==0)throw Error("Staff ticket panel channel is unavailable or is not a text channel: "+channelResult.status);
  if(!channel.parent_id)throw Error("The staff ticket panel must stay inside the Staff & Systems category.");
  const parentResult=await discordApi(env,"/channels/"+channel.parent_id);
  const parent=parentResult.data;
  if(parentResult.status!==200||parent?.guild_id!==GUILD_ID||parent?.type!==4)throw Error("The staff ticket parent category is unavailable: "+parentResult.status);
  const categoryName=String(parent.name||"").toLowerCase().replace(/[^a-z0-9]+/g," ");
  if(!categoryName.includes("staff")||!categoryName.includes("system"))throw Error("The staff ticket panel is not under the Staff & Systems category.");
  const roleResult=await discordApi(env,"/guilds/"+GUILD_ID+"/roles");
  if(roleResult.status!==200||!Array.isArray(roleResult.data))throw Error("Could not read server staff roles: "+roleResult.status);
  const access=collectStaffTicketAccess(channel,parent,roleResult.data);
  if(channel.name!==STAFF_TICKET_PANEL_NAME){
   const renamed=await discordApi(env,"/channels/"+STAFF_TICKET_PANEL_CHANNEL_ID,"PATCH",{name:STAFF_TICKET_PANEL_NAME});
   if(renamed.status!==200)throw Error("Could not rename the staff ticket panel channel: "+renamed.status);
  }
  const payload=staffTicketPanelPayload();
  let messageId=prior?.channel_id===STAFF_TICKET_PANEL_CHANNEL_ID?String(prior.message_id||""):"";
  let message;
  if(messageId){
   const current=await discordApi(env,"/channels/"+STAFF_TICKET_PANEL_CHANNEL_ID+"/messages/"+messageId);
   if(current.status!==200&&!(current.status===404&&current.data?.code===10008))throw Error("Could not check the staff ticket panel message: "+current.status);
   if(current.data?.author?.id===APPLICATION_ID)message=current.data;else messageId="";
  }
  if(!messageId){
   const recent=await discordApi(env,"/channels/"+STAFF_TICKET_PANEL_CHANNEL_ID+"/messages?limit=100");
   if(recent.status!==200||!Array.isArray(recent.data))throw Error("Could not inspect the staff ticket panel channel: "+recent.status);
   const existing=recent.data.find(message=>message.author?.id===APPLICATION_ID&&Array.isArray(message.components)&&message.components.some(row=>(row.components||[]).some(component=>component.custom_id==="staff_ticket_panel_open")));
   if(existing){message=existing;messageId=String(existing.id);}
  }
  const matches=msg=>msg?.author?.id===APPLICATION_ID&&msg.channel_id===STAFF_TICKET_PANEL_CHANNEL_ID&&msg.embeds?.[0]?.description===payload.embeds[0].description&&msg.components?.[0]?.components?.[0]?.custom_id==="staff_ticket_panel_open";
  if(!matches(message)){
   const result=await discordApi(env,"/channels/"+STAFF_TICKET_PANEL_CHANNEL_ID+"/messages"+(messageId?"/"+messageId:""),messageId?"PATCH":"POST",payload);
   if(![200,201].includes(result.status)||!matches(result.data)||!result.data.id||(messageId&&result.data.id!==messageId))throw Error("Discord did not confirm the staff ticket panel update: "+result.status);
   messageId=result.data.id;
  }
  await env.DB.prepare("UPDATE staff_ticket_panel_state SET channel_id=?,message_id=?,staff_role_ids_json=?,staff_user_ids_json=?,revision=?,status='ready',last_error=NULL,updated_at=?,lease_until=0 WHERE id=1")
   .bind(STAFF_TICKET_PANEL_CHANNEL_ID,messageId,JSON.stringify(access.roleIds),JSON.stringify(access.userIds),STAFF_TICKET_PANEL_REVISION,new Date().toISOString()).run();
 }catch(e){
  await env.DB.prepare("UPDATE staff_ticket_panel_state SET status='error',last_error=?,updated_at=?,lease_until=0 WHERE id=1").bind(String(e).slice(0,1000),new Date().toISOString()).run();
  throw e;
 }finally{
  await env.DB.prepare("UPDATE staff_ticket_panel_state SET lease_until=0 WHERE id=1").run().catch(()=>{});
 }
}

async function isStaffTicketMember(i,env){
 if(i.guild_id!==GUILD_ID)return false;
 if(isAdmin(i)||hasManageMessages(i)||(BigInt(i.member?.permissions||"0")&16n)!==0n)return true;
 const memberId=String(i.member?.user?.id||i.user?.id||"");
 if(!memberId||!env.DB)return false;
 const state=await env.DB.prepare("SELECT staff_role_ids_json,staff_user_ids_json FROM staff_ticket_panel_state WHERE id=1").first().catch(()=>null);
 const roles=new Set(parseStaffTicketIds(state?.staff_role_ids_json));
 const users=new Set(parseStaffTicketIds(state?.staff_user_ids_json));
 return (i.member?.roles||[]).some(roleId=>roles.has(String(roleId)))||users.has(memberId);
}

async function staffTicketPermissionOverwrites(env,openerId,targetId,botId){
 const state=await env.DB.prepare("SELECT staff_role_ids_json,staff_user_ids_json FROM staff_ticket_panel_state WHERE id=1").first().catch(()=>null);
 const roleIds=parseStaffTicketIds(state?.staff_role_ids_json).filter(id=>id!==GUILD_ID).slice(0,90);
 const userIds=parseStaffTicketIds(state?.staff_user_ids_json).filter(id=>![openerId,targetId,botId].includes(id)).slice(0,6);
 const allow=String(STAFF_TICKET_ALLOW);
 const overwrites=new Map();
 overwrites.set(GUILD_ID,{id:GUILD_ID,type:0,allow:"0",deny:"1024"});
 for(const id of roleIds)overwrites.set("role:"+id,{id,type:0,allow,deny:"0"});
 for(const id of userIds)overwrites.set("user:"+id,{id,type:1,allow,deny:"0"});
 for(const id of [openerId,targetId,botId].filter(Boolean))overwrites.set("user:"+id,{id,type:1,allow,deny:"0"});
 return [...overwrites.values()];
}

function staffTicketOpeningPayload(targetId,openerId){
 return {
  content:"<@"+targetId+"> <@"+openerId+">",
  embeds:[{title:"Private Staff Ticket",description:"A staff member opened this private conversation with you. Only you and the staff team can see this channel.\n\nOnly a server administrator can use **Close Ticket**. One click permanently deletes this channel and its messages.",color:0x7c3aed,fields:[{name:"Member",value:"<@"+targetId+">",inline:true},{name:"Opened by",value:"<@"+openerId+">",inline:true}]}],
  components:[{type:1,components:[{type:2,style:4,label:"Close Ticket",custom_id:"staff_ticket_close"}]}],
  allowed_mentions:{users:[targetId,openerId]}
 };
}

async function createStaffSupportTicket(i,env,targetId,targetUser){
 const openerId=String(i.member?.user?.id||"");
 if(!openerId||!isUserId(targetId)||targetId===openerId)return reply("Choose another server member to open a ticket with.");
 if(targetUser?.bot)return reply("Choose a server member, not a bot.");
 await ensureStaffTicketTables(env);
 const now=Date.now();
 const locked=await env.DB.prepare("INSERT INTO staff_ticket_locks(target_user_id,lease_until) VALUES(?,?) ON CONFLICT(target_user_id) DO UPDATE SET lease_until=excluded.lease_until WHERE staff_ticket_locks.lease_until<=?")
  .bind(targetId,now+60000,now).run();
 if(!locked.meta?.changes)return reply("A ticket for this member is already being set up. Try again in a moment.");
 try{
  const existing=await env.DB.prepare("SELECT t.channel_id,d.channel_id AS closing FROM staff_support_tickets t LEFT JOIN staff_ticket_deletions d ON d.channel_id=t.channel_id WHERE t.target_user_id=? AND t.status='open'").bind(targetId).first();
  if(existing){
   if(existing.closing)return reply("The previous staff ticket is being deleted. A new ticket can be opened once that channel closes.");
   const current=await discordApi(env,"/channels/"+existing.channel_id);
   if(current.status===200)return reply("This member already has an open staff ticket: <#"+existing.channel_id+">");
   if(current.status!==404||current.data?.code!==10003)throw Error("Could not check the existing staff ticket: "+current.status);
   await env.DB.prepare("UPDATE staff_support_tickets SET status='closed',closed_at=? WHERE channel_id=?").bind(new Date().toISOString(),existing.channel_id).run();
  }
  const panel=await discordApi(env,"/channels/"+STAFF_TICKET_PANEL_CHANNEL_ID);
  if(panel.status!==200||panel.data?.guild_id!==GUILD_ID||panel.data?.type!==0||!panel.data?.parent_id)throw Error("The staff ticket panel channel is not ready.");
  const me=await discordApi(env,"/users/@me");
  if(me.status!==200||!me.data?.id)throw Error("Could not verify the bot account.");
  const overwrites=await staffTicketPermissionOverwrites(env,openerId,targetId,String(me.data.id));
  const slug=String(targetUser?.username||targetId).toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"").slice(0,55)||targetId.slice(-8);
  const channelBody={
   name:"staff-"+slug,
   type:0,
   topic:"Private staff ticket for Discord member "+targetId+" opened by "+openerId,
   parent_id:panel.data.parent_id,
   permission_overwrites:overwrites
  };
  const created=await discordApi(env,"/guilds/"+GUILD_ID+"/channels","POST",channelBody);
  if(![200,201].includes(created.status)||!created.data?.id)throw Error("Could not create the private staff ticket: "+created.status);
  const channelId=String(created.data.id);
  try{
   const sent=await discordApi(env,"/channels/"+channelId+"/messages","POST",staffTicketOpeningPayload(targetId,openerId));
   if(![200,201].includes(sent.status))throw Error("The ticket channel was created, but its opening message failed: "+sent.status);
   await env.DB.prepare("INSERT INTO staff_support_tickets(channel_id,target_user_id,opened_by_id,status,created_at,closed_at) VALUES(?,?,?,'open',?,NULL)")
    .bind(channelId,targetId,openerId,new Date().toISOString()).run();
  }catch(e){
   await discordApi(env,"/channels/"+channelId,"DELETE");
   throw e;
  }
  return reply("Private staff ticket created: <#"+channelId+">");
 }finally{
  await env.DB.prepare("DELETE FROM staff_ticket_locks WHERE target_user_id=?").bind(targetId).run();
 }
}

function requestStaffTicketClose(i,env,ctx){
 const actor=String(i.member?.user?.id||"");
 if(i.guild_id!==GUILD_ID||!isUserId(actor)||(BigInt(i.member?.permissions||"0")&8n)===0n)return reply("Only a server administrator can delete a staff ticket.");
 const channelId=String(i.channel_id||"");
 if(!isUserId(channelId)||channelId===STAFF_TICKET_PANEL_CHANNEL_ID)return reply("Use **Close Ticket** inside the staff ticket you want to delete.");
 const notify=content=>editInteractionReply(i,{content,allowed_mentions:{parse:[]}});
 ctx.waitUntil((async()=>{
  await ensureStaffTicketTables(env);
  const queued=await env.DB.prepare("INSERT INTO staff_ticket_deletions(channel_id,requested_by) SELECT channel_id,? FROM staff_support_tickets WHERE channel_id=? AND status IN ('open','closed') ON CONFLICT(channel_id) DO UPDATE SET channel_id=excluded.channel_id RETURNING channel_id")
   .bind(actor,channelId).first();
  if(!queued)return notify("This channel is not a recorded staff ticket.");
  // Acknowledge before Discord removes the channel that holds the interaction.
  await notify("Closing this staff ticket. Its channel and messages will be permanently deleted.");
  const notice=await deleteRequestedStaffTicket(env,channelId);
  if(notice)await notify(notice);
 })().catch(async e=>{
  console.error("staff ticket close",channelId,String(e));
  await notify("I couldn’t confirm the deletion. If the ticket stays open, you can use **Close Ticket** again.");
 }));
 return discordResponse({type:5,data:{flags:64}});
}

async function deleteRequestedStaffTicket(env,channelId){
 const now=Date.now();
 const claim=await env.DB.prepare("UPDATE staff_ticket_deletions SET attempts=attempts+1,lease_until=? WHERE channel_id=? AND retry_at<=? AND lease_until<=? RETURNING attempts")
  .bind(now+90000,channelId,now,now).first();
 if(!claim)return;
 const finishJob=env.DB.prepare("DELETE FROM staff_ticket_deletions WHERE channel_id=? AND attempts=?").bind(channelId,claim.attempts);
 let delay=Math.min(3600000,30000*2**Math.min(claim.attempts-1,7));
 let notice="Discord couldn’t confirm the deletion yet. I’ll retry automatically.";
 function throwDiscordError(result){
  if(result.status===429)delay=Math.max(delay,Math.ceil((Number(result.data?.retry_after??result.retryAfter)||0)*1000));
  if([401,403].includes(result.status)){
   delay=Math.max(delay,300000);
   notice="Discord denied access to this ticket. Check that Syndicate Hub can view and manage this channel. I’ll retry automatically.";
  }
  throw Error("Discord HTTP "+result.status+" (code "+String(result.data?.code??"unknown")+")");
 }
 const isUnknownChannel=result=>result.status===404&&result.data?.code===10003;
 try{
  // Discord channel IDs are immutable. A ticket can be renamed or moved after it is opened.
  const ticket=await env.DB.prepare("SELECT 1 FROM staff_support_tickets WHERE channel_id=? AND status IN ('open','closed')").bind(channelId).first();
  if(!ticket||channelId===STAFF_TICKET_PANEL_CHANNEL_ID){await finishJob.run();return "This channel is not a recorded staff ticket.";}
  const path="/channels/"+channelId;
  const channel=await discordApi(env,path,"GET",undefined,AbortSignal.timeout(7000));
  if(!isUnknownChannel(channel)){
   if(channel.status!==200||typeof channel.data?.id!=="string")throwDiscordError(channel);
   if(channel.data?.id!==channelId||channel.data?.guild_id!==GUILD_ID||channel.data?.type!==0){
    await finishJob.run();
    return "This channel could not be verified as a staff ticket in this server.";
   }
   const removed=await discordApi(env,path,"DELETE",undefined,AbortSignal.timeout(7000));
   if(!(removed.status===200&&removed.data?.id===channelId)&&removed.status!==204&&!isUnknownChannel(removed))throwDiscordError(removed);
  }
  await env.DB.batch([
   env.DB.prepare("DELETE FROM staff_support_tickets WHERE channel_id=? AND EXISTS (SELECT 1 FROM staff_ticket_deletions WHERE channel_id=? AND attempts=?)").bind(channelId,channelId,claim.attempts),
   finishJob
  ]);
 }catch(e){
  await env.DB.prepare("UPDATE staff_ticket_deletions SET lease_until=0,retry_at=?,last_error=? WHERE channel_id=? AND attempts=?")
   .bind(Date.now()+delay,String(e).slice(0,300),channelId,claim.attempts).run();
  return notice;
 }
}

async function retryStaffTicketDeletions(env){
 const now=Date.now();
 const due=await env.DB.prepare("SELECT channel_id FROM staff_ticket_deletions WHERE retry_at<=? AND lease_until<=? ORDER BY retry_at,channel_id LIMIT 4").bind(now,now).all();
 await Promise.all(due.results.map(row=>deleteRequestedStaffTicket(env,row.channel_id)));
}

function keyAccessPanelPayload(botUser){
 const avatar=botUser?.id===APPLICATION_ID&&botUser.avatar;
 const thumbnail=avatar?{url:"https://cdn.discordapp.com/avatars/"+APPLICATION_ID+"/"+avatar+(avatar.startsWith("a_")?".gif":".png")+"?size=128"}:undefined;
 return {
  "content": "",
  "embeds": [
    {
      author:{name:"SYNDICATE HUB"},
      title:"Storage Hunters: Open World",
      description:"See what changed in <#"+SCRIPT_RELEASE_CHANNEL+">.",
      color:0x9B72CF,
      thumbnail
    }
  ],
  "components": [
    {
      "type": 1,
      "components": [
        {
          "type": 2,
          "style": 1,
          "label": "Get Key",
          "custom_id": "syndicate_generate_key"
        },
        {
          "type": 2,
          "style": 2,
          "label": "Get Script",
          "custom_id": "syndicate_get_script"
        },
        {
          "type": 2,
          "style": 2,
          "label": "Revoke Key",
          "custom_id": "syndicate_revoke_own_key"
        },
      ]
    }
  ],
  "allowed_mentions": {
    "parse": []
  }
};
}
// Upgrade the existing bot-owned lifetime panel once, without posting duplicates.
async function syncExistingKeyAccessPanel(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS key_access_panel_layout(id INTEGER PRIMARY KEY CHECK(id=1),revision TEXT NOT NULL,status TEXT NOT NULL,channel_id TEXT,message_id TEXT,checked_at TEXT NOT NULL)").run();
 const revision="script-panel-game-title-v3", channelId="1563145457910153319";
 const current=await env.DB.prepare("SELECT revision,status,channel_id,message_id FROM key_access_panel_layout WHERE id=1").first();
 if(current?.revision===revision&&current.status==="updated")return;
 const path="/channels/"+channelId;
 const channel=(await platformDiscord(env,path)).data;
 if(channel.guild_id!==GUILD_ID||channel.type!==0)throw Error("Script channel identity mismatch.");
 if(channel.name!=="📜・script"){
  const renamed=(await platformDiscord(env,path,"PATCH",{name:"📜・script"})).data;
  if(renamed.id!==channelId||renamed.name!=="📜・script")throw Error("Script channel rename not confirmed.");
 }
 let panel;
 if(current?.channel_id===channelId&&current.message_id){
  const saved=await discordApi(env,path+"/messages/"+current.message_id);
  if(saved.status===200)panel=saved.data;
  else if(saved.status!==404||saved.data?.code!==10008)throw Error("Script panel lookup HTTP "+saved.status);
 }
 if(!panel){
  const history=(await platformDiscord(env,path+"/messages?limit=100")).data;
  panel=history.find(m=>m.author?.id===APPLICATION_ID&&m.components?.some(row=>row.components?.some(c=>c.custom_id==="syndicate_generate_key")));
 }
 if(!panel||panel.author?.id!==APPLICATION_ID||!panel.components?.some(row=>row.components?.some(c=>c.custom_id==="syndicate_generate_key")))throw Error("Bot-owned script panel could not be verified.");
 const payload=keyAccessPanelPayload(panel.author), messagePath=path+"/messages/"+panel.id;
 await platformDiscord(env,messagePath,"PATCH",payload);
 const verified=(await platformDiscord(env,messagePath)).data;
 const expected=payload.embeds[0], actual=verified.embeds?.[0];
 const buttonLayout=rows=>rows?.map(row=>row.components.map(button=>[button.custom_id,button.label,button.type,button.style,Boolean(button.disabled)]));
 if(verified.author?.id!==APPLICATION_ID||verified.id!==panel.id||verified.content||verified.embeds?.length!==1
  ||actual?.title!==expected.title||actual?.description!==expected.description||actual?.color!==expected.color
  ||actual?.author?.name!==expected.author.name||actual?.thumbnail?.url!==expected.thumbnail?.url
  ||JSON.stringify(buttonLayout(verified.components))!==JSON.stringify(buttonLayout(payload.components)))throw Error("Script panel edit not confirmed.");
 await env.DB.prepare("INSERT INTO key_access_panel_layout(id,revision,status,channel_id,message_id,checked_at) VALUES(1,?,'updated',?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,status=excluded.status,channel_id=excluded.channel_id,message_id=excluded.message_id,checked_at=excluded.checked_at").bind(revision,channelId,panel.id,new Date().toISOString()).run();
}
async function postPanel(i,env){
 const channel=i.channel_id;
 if(!channel)return reply("No channel found.");
 const payload=keyAccessPanelPayload();
 const r=await fetch("https://discord.com/api/v10/channels/"+channel+"/messages",{method:"POST",headers:{"Authorization":"Bot "+env.DISCORD_BOT_TOKEN,"Content-Type":"application/json"},body:JSON.stringify(payload)});
 if(!r.ok){console.error("panel",r.status,(await r.text()).slice(0,500));return reply("Could not post panel. Check bot permissions: View Channel, Send Messages, Embed Links.")}
 return reply("✅ Key-generation panel posted in this channel.");
}
const MANAGEMENT="1563207233112907878";
const managementButtons=[{type:1,components:[{type:2,style:1,label:"Active Users",custom_id:"mg_online"},{type:2,style:1,label:"Execution Logs",custom_id:"mg_logs"},{type:2,style:2,label:"Active Keys",custom_id:"mg_keys"}]},{type:1,components:[{type:2,style:4,label:"Revoke Key",custom_id:"mg_revoke"},{type:2,style:2,label:"Refresh",custom_id:"mg_refresh"}]}];
async function managementEmbed(env){
 const since=new Date(Date.now()-150000).toISOString(),now=new Date().toISOString();
 const a=await env.DB.prepare("SELECT COUNT(DISTINCT user_id) AS n FROM hub_sessions WHERE last_seen>=?").bind(since).first();
 const b=await env.DB.prepare("SELECT COUNT(*) AS n FROM auth_events WHERE event_type='hub_launch'").first();
 const c=await env.DB.prepare("SELECT COUNT(*) AS n FROM member_keys WHERE revoked=0 AND (expires_at IS NULL OR expires_at>?)").bind(now).first();
 return {title:"🛡️ SYNDICATE HUB • MANAGEMENT",description:"🟢 **Active users:** "+(a?.n||0)+"\n🚀 **Executions:** "+(b?.n||0)+"\n🔑 **Active keys:** "+(c?.n||0)+"\n\nAdministrator controls below.",color:8073395,footer:{text:"Online means a heartbeat within 150 seconds"},timestamp:now};
}
async function managementPost(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS management_panel(id INTEGER PRIMARY KEY CHECK(id=1),message_id TEXT NOT NULL)").run();
 const row=await env.DB.prepare("SELECT message_id FROM management_panel WHERE id=1").first();
 if(row)return;
 const r=await fetch("https://discord.com/api/v10/channels/"+MANAGEMENT+"/messages",{method:"POST",headers:{"Authorization":"Bot "+env.DISCORD_BOT_TOKEN,"Content-Type":"application/json"},body:JSON.stringify({embeds:[await managementEmbed(env)],components:managementButtons})});
 if(!r.ok)throw Error("Management panel post failed: "+r.status+" "+(await r.text()).slice(0,200));
 const message=await r.json();
 await env.DB.prepare("INSERT OR IGNORE INTO management_panel(id,message_id) VALUES(1,?)").bind(message.id).run();
}
async function managementRefresh(env){
 const row=await env.DB.prepare("SELECT message_id FROM management_panel WHERE id=1").first();
 if(!row)return managementPost(env);
 const r=await fetch("https://discord.com/api/v10/channels/"+MANAGEMENT+"/messages/"+row.message_id,{method:"PATCH",headers:{"Authorization":"Bot "+env.DISCORD_BOT_TOKEN,"Content-Type":"application/json"},body:JSON.stringify({embeds:[await managementEmbed(env)],components:managementButtons})});
 if(r.status===404){await env.DB.prepare("DELETE FROM management_panel WHERE id=1").run();return managementPost(env)}
 if(!r.ok)throw Error("Management refresh "+r.status);
}
async function revokeChoices(env,page=0){
 const now=new Date().toISOString(),offset=page*25;
 const r=await env.DB.prepare("SELECT DISTINCT user_id FROM member_keys WHERE revoked=0 AND (expires_at IS NULL OR expires_at>?) ORDER BY user_id LIMIT 26 OFFSET ?").bind(now,offset).all();
 const all=r.results||[],more=all.length>25,rows=await userLabels(all.slice(0,25),"user_id");
 if(!rows.length)return reply("No active keys to revoke.");
 const options=rows.map(x=>({label:String(x.username).slice(0,80),description:"Roblox ID: "+x.user_id,value:x.user_id}));
 const components=[{type:1,components:[{type:3,custom_id:"mg_select",placeholder:"Select members to revoke (up to 25)",min_values:1,max_values:options.length,options}]}];
 if(page>0||more)components.push({type:1,components:[...(page>0?[{type:2,style:2,label:"Previous",custom_id:"mg_page_"+(page-1)}]:[]),...(more?[{type:2,style:2,label:"Next",custom_id:"mg_page_"+(page+1)}]:[])]});
 return {type:4,data:{flags:64,content:"**Select one or more active members** to revoke. You will be asked to confirm before any keys are changed.",components}};
}
async function revokeSelection(i,env){
 const ids=[...new Set(i.data?.values||[])].filter(isUserId);
 if(!ids.length||ids.length>25)return reply("Invalid selection.");
 const now=new Date().toISOString();
 const placeholders=ids.map(()=>"?").join(",");
 const r=await env.DB.prepare("SELECT DISTINCT user_id FROM member_keys WHERE user_id IN ("+placeholders+") AND revoked=0 AND (expires_at IS NULL OR expires_at>?)").bind(...ids,now).all();
 const valid=(r.results||[]).map(x=>x.user_id);
 if(!valid.length)return reply("These members no longer have active keys.");
 const labels=await userLabels(valid.map(user_id=>({user_id})),"user_id");
 const details=labels.map(x=>"• **"+x.username+"** (`"+x.user_id+"`)").join("\n");
 const components=[{type:1,components:[{type:2,style:4,label:"Confirm Revoke ("+valid.length+")",custom_id:"mg_batch_confirm"},{type:2,style:2,label:"Cancel",custom_id:"mg_cancel"}]}];
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS admin_revoke_pending(discord_id TEXT PRIMARY KEY,selection TEXT NOT NULL,created_at TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT INTO admin_revoke_pending(discord_id,selection,created_at) VALUES(?,?,?) ON CONFLICT(discord_id) DO UPDATE SET selection=excluded.selection,created_at=excluded.created_at").bind(i.member.user.id,JSON.stringify(valid),now).run();
 return {type:4,data:{flags:64,content:"⚠️ **Confirm key revocation for "+valid.length+" member(s):**\n"+details+"\n\nThis will immediately revoke their active keys.",components}};
}
async function confirmBatchRevoke(i,env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS admin_revoke_pending(discord_id TEXT PRIMARY KEY,selection TEXT NOT NULL,created_at TEXT NOT NULL)").run();
 const did=i.member.user.id;
 const pending=await env.DB.prepare("SELECT selection,created_at FROM admin_revoke_pending WHERE discord_id=?").bind(did).first();
 if(!pending||Date.now()-Date.parse(pending.created_at)>600000)return reply("Selection expired. Please choose members again.");
 let ids;try{ids=JSON.parse(pending.selection)}catch{return reply("Invalid selection.")}
 if(!Array.isArray(ids)||!ids.length||ids.length>25||!ids.every(isUserId))return reply("Invalid selection.");
 await env.DB.prepare("DELETE FROM admin_revoke_pending WHERE discord_id=?").bind(did).run();
 const now=new Date().toISOString(),params=ids.map(()=>"?").join(",");
 const result=await env.DB.prepare("UPDATE member_keys SET revoked=1 WHERE user_id IN ("+params+") AND revoked=0 AND (expires_at IS NULL OR expires_at>?)").bind(...ids,now).run();
 for(const id of ids)await audit(env,"key_revoked",id);
 try{await managementRefresh(env)}catch(e){console.error("post-revoke dashboard refresh",e)}
 return reply("✅ Revoked "+(result.meta?.changes||0)+" active key(s) for "+ids.length+" selected member(s).");
}

function discordResponse(value){
 if(value instanceof Response)return value;
 return new Response(JSON.stringify(value),{headers:{"content-type":"application/json"}});
}
async function editInteractionReply(i,body){
 const url="https://discord.com/api/v10/webhooks/"+APPLICATION_ID+"/"+i.token+"/messages/@original";
 const deadline=Date.now()+22000;
 for(let attempt=0;attempt<4;attempt++){
  let delay=300*2**attempt;
  try{
   const r=await fetch(url,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:AbortSignal.timeout(Math.min(6000,Math.max(1,deadline-Date.now())))});
   if(r.ok)return;
   const detail=await r.json().catch(()=>({}));
   const registering=r.status===404&&[10008,10015].includes(detail.code);
   if(r.status===429)delay=Math.max(delay,Math.ceil(Number(detail.retry_after||0)*1000));
   else if(!registering&&r.status<500){console.error("interaction reply HTTP",r.status,detail.code);return;}
  }catch(e){if(attempt===3){console.error("interaction reply network",e.name);return;}}
  if(attempt===3||Date.now()+delay>=deadline){console.error("interaction reply retry budget exhausted");return;}
  await new Promise(resolve=>setTimeout(resolve,delay));
 }
}
async function delayedReply(i,env,ctx,work,ephemeral=true){
 ctx.waitUntil((async()=>{
  let response;
  try{response=await work()}catch(e){console.error("delayed interaction",e);response=reply("Something went wrong. Please try again.")}
  let payload;
  try{payload=response instanceof Response?await response.json():response}catch(e){console.error("delayed parse",e);payload=null}
  const data=payload?.data||{content:"Could not load the requested information."};
  const body={
   ...(typeof data.content==="string"?{content:data.content}:{}),
   ...(Array.isArray(data.embeds)?{embeds:data.embeds}:{}),
   components:data.components||[],
   allowed_mentions:data.allowed_mentions||{parse:[]}
  };
  await editInteractionReply(i,body);
 })());
 return discordResponse({type:5,data:ephemeral?{flags:64}:{}});
}
async function deferredManagement(i,env,ctx){
 if(!isAdmin(i)||i.channel_id!==MANAGEMENT)return reply("Administrator-only panel.");
 return delayedReply(i,env,ctx,()=>managementAction(i,env));
}
async function managementAction(i,env){
 if(!isAdmin(i)||i.channel_id!==MANAGEMENT)return reply("This panel is for server administrators only.");
 const id=i.data.custom_id;
 if(id==="mg_online")return onlineUsers(env);
 if(id==="mg_logs")return recentExecutions(env);
 if(id==="mg_keys")return listKeys(env,0);
 if(id.startsWith("mg_keys_page_"))return listKeys(env,Number(id.slice(13))||0);
 if(id==="mg_refresh"){await managementRefresh(env);return reply("Dashboard refreshed.");}
 if(id==="mg_revoke")return revokeChoices(env);
 if(id.startsWith("mg_page_"))return revokeChoices(env,Math.max(0,Math.min(100,Number(id.slice(8))||0)));
 if(id==="mg_select")return revokeSelection(i,env);
 if(id==="mg_batch_confirm")return confirmBatchRevoke(i,env);
 if(id==="mg_cancel"){await env.DB.prepare("DELETE FROM admin_revoke_pending WHERE discord_id=?").bind(i.member.user.id).run();return reply("Cancelled. No keys were changed.");}
 if(id.startsWith("mg_confirm_")){
  const uid=id.slice(11);
  if(!isUserId(uid))return reply("Invalid Roblox ID.");
  const r=await env.DB.prepare("UPDATE member_keys SET revoked=1 WHERE user_id=? AND revoked=0").bind(uid).run();
  if(r.meta?.changes)await audit(env,"key_revoked",uid);
  return reply(r.meta?.changes?"Key revoked for Roblox ID "+uid+".":"No active key found.");
 }
 return reply("Unknown management action.");
}
async function managementModal(i){
 if(!isAdmin(i)||i.channel_id!==MANAGEMENT)return reply("Administrator only.");
 const uid=i.data.components?.flatMap(x=>x.components||[]).find(x=>x.custom_id==="uid")?.value;
 if(!isUserId(uid))return reply("Invalid Roblox ID.");
 return {type:4,data:{flags:64,content:"Revoke all active keys for Roblox ID **"+uid+"**?",components:[{type:1,components:[{type:2,style:4,label:"Confirm Revoke",custom_id:"mg_confirm_"+uid},{type:2,style:2,label:"Cancel",custom_id:"mg_cancel"}]}]}};
}

async function discordApi(env,path,method="GET",body,signal){
 const r=await fetch("https://discord.com/api/v10"+path,{method,signal,headers:{"Authorization":"Bot "+env.DISCORD_BOT_TOKEN,...(body?{"Content-Type":"application/json"}:{})},...(body?{body:JSON.stringify(body)}:{})});
 return {status:r.status,data:r.status===204?null:await r.json().catch(()=>null),retryAfter:r.status===429?r.headers.get("Retry-After"):null};
}
async function discordRoleMembershipApi(env,path,method){
 let result;
 for(let attempt=0;attempt<5;attempt++){
  result=await discordApi(env,path,method);
  if(result.status!==429){
   await new Promise(resolve=>setTimeout(resolve,150));
   return result;
  }
  const delay=Math.max(500,Math.min(10000,Number(result.data?.retry_after||1)*1000));
  await new Promise(resolve=>setTimeout(resolve,delay));
 }
 return result;
}

async function ensureMemberIdRole(env,discordId,robloxId){
 if(!/^\d{1,20}$/.test(String(robloxId))||!/^\d{15,22}$/.test(String(discordId)))return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_member_roles(discord_user_id TEXT PRIMARY KEY,roblox_user_id TEXT NOT NULL,role_id TEXT NOT NULL,created_at TEXT NOT NULL)").run();
 const old=await env.DB.prepare("SELECT role_id,roblox_user_id FROM roblox_member_roles WHERE discord_user_id=?").bind(discordId).first();
 if(old&&old.roblox_user_id!==robloxId)throw Error("Discord member already linked to another Roblox ID role");
 const member=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+discordId);
 if(member.status!==200)throw Error("Cannot verify guild membership: "+member.status);
 let roleId=old?.role_id;
 if(roleId&&old.roblox_user_id===String(robloxId)&&(member.data?.roles||[]).includes(String(roleId)))return;
 if(!roleId){
  const roles=await discordApi(env,"/guilds/"+GUILD_ID+"/roles");
  if(roles.status!==200)throw Error("Cannot list guild roles: "+roles.status);
  const matches=(roles.data||[]).filter(x=>x.name===String(robloxId)&&!x.managed);
  if(matches.length>1)throw Error("Multiple matching roles; cannot choose safely");
  if(matches.length===1)roleId=matches[0].id;
  else {
   const created=await discordApi(env,"/guilds/"+GUILD_ID+"/roles","POST",{name:String(robloxId),permissions:"0",mentionable:false,hoist:false});
   if(created.status!==200)throw Error("Cannot create Roblox ID role: "+created.status);
   roleId=created.data.id;
  }
 }
 const added=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+discordId+"/roles/"+roleId,"PUT");
 if(added.status!==204)throw Error("Cannot assign Roblox ID role: "+added.status);
 await env.DB.prepare(`INSERT INTO roblox_member_roles(discord_user_id,roblox_user_id,role_id,created_at) VALUES(?,?,?,?)
  ON CONFLICT(discord_user_id) DO UPDATE SET roblox_user_id=excluded.roblox_user_id,role_id=excluded.role_id
  WHERE roblox_member_roles.roblox_user_id IS NOT excluded.roblox_user_id OR roblox_member_roles.role_id IS NOT excluded.role_id`).bind(discordId,String(robloxId),roleId,new Date().toISOString()).run();
}

async function usernameRoleRequest(env,path,method="GET",body){
 let result;
 try{result=await discordApi(env,path,method,body,AbortSignal.timeout(8000));}
 catch{throw Object.assign(Error("Discord username role request lost its connection."),{retryAfter:60000});}
 if(result.status>=200&&result.status<300)return result.data;
 if(result.status===404&&[10007,10011].includes(result.data?.code))return null;
 const error=Error("Roblox username role HTTP "+result.status);
 if(result.status===429||result.status>=500)error.retryAfter=result.status===429?Math.max(60000,Math.ceil(Number(result.data?.retry_after??result.retryAfter??1)*1000)):60000;
 throw error;
}
async function deleteRobloxUsernameRole(env,did){
 const row=await env.DB.prepare("SELECT role_id,pending_name FROM roblox_username_roles WHERE discord_user_id=?").bind(did).first();
 if(!row)return;
 const path="/guilds/"+GUILD_ID+"/roles";
 let roleId=row.role_id;
 if(!roleId){
  const roles=await usernameRoleRequest(env,path);
  const pending=roles.filter(r=>r.name===row.pending_name&&!r.managed&&r.permissions==="0");
  if(pending.length>1)throw Error("Multiple pending username roles require review");
  roleId=pending[0]?.id;
 }
 if(roleId)await usernameRoleRequest(env,path+"/"+roleId,"DELETE");
 await env.DB.prepare("DELETE FROM roblox_username_roles WHERE discord_user_id=?").bind(did).run();
}
async function ensureRobloxUsernameRole(env,link,member){
 const did=String(link.discord_user_id),name=String(link.roblox_username),rid=String(link.roblox_user_id);
 if(!/^[A-Za-z0-9_]{3,20}$/.test(name))throw Error("Roblox username is invalid");
 try{
 await env.DB.prepare("INSERT OR IGNORE INTO roblox_username_roles(discord_user_id,pending_name,checked_at) VALUES(?,?,0)").bind(did,"roblox-link-"+crypto.randomUUID()).run();
 const row=await env.DB.prepare("SELECT * FROM roblox_username_roles WHERE discord_user_id=?").bind(did).first();
 const path="/guilds/"+GUILD_ID+"/roles";
 const roles=await usernameRoleRequest(env,path);
 let role=roles.find(r=>r.id===row.role_id);
 if(!role){
  // A unique persisted temporary name recovers a role whose creation response was lost.
  const pending=roles.filter(r=>r.name===row.pending_name&&!r.managed&&r.permissions==="0");
  if(pending.length>1)throw Error("Multiple pending username roles require review");
  role=pending[0]||await usernameRoleRequest(env,path,"POST",{name:row.pending_name,permissions:"0",mentionable:false,hoist:false,color:0x8955DD});
  if(!isUserId(role?.id))throw Error("Discord did not confirm username role creation");
  await env.DB.prepare("UPDATE roblox_username_roles SET role_id=? WHERE discord_user_id=?").bind(role.id,did).run();
 }
 if(role.managed||role.permissions!=="0")throw Error("Username role permissions were changed. Review this role before syncing");
 if(role.name!==name)await usernameRoleRequest(env,path+"/"+role.id,"PATCH",{name});
 if(!(member.roles||[]).includes(role.id))await usernameRoleRequest(env,"/guilds/"+GUILD_ID+"/members/"+did+"/roles/"+role.id,"PUT");
 await env.DB.prepare("UPDATE roblox_username_roles SET roblox_user_id=?,username=?,checked_at=?,retry_at=0,last_error=NULL WHERE discord_user_id=?").bind(rid,name,Date.now(),did).run();
 return role.id;
 }catch(e){
  await env.DB.prepare("UPDATE roblox_username_roles SET retry_at=?,last_error=? WHERE discord_user_id=?").bind(Date.now()+(e.retryAfter||60000),String(e).slice(0,300),did).run();
  throw e;
 }
}
async function maintainRobloxUsernameRoles(env){
 await ensureRobloxLinkTables(env);
 const now=Date.now();
 const rows=await env.DB.prepare(`SELECT a.discord_user_id,r.discord_user_id IS NULL AS missing_role,
  r.role_id,r.roblox_user_id,r.username,r.checked_at,r.last_error FROM (
  SELECT discord_user_id FROM roblox_public_links UNION SELECT discord_user_id FROM roblox_discord_links UNION SELECT discord_user_id FROM roblox_username_roles
 ) a LEFT JOIN roblox_username_roles r ON r.discord_user_id=a.discord_user_id
 WHERE COALESCE(r.retry_at,0)<=? AND COALESCE(r.checked_at,0)<=? ORDER BY COALESCE(r.checked_at,0) LIMIT 5`).bind(now,now-60000).all();
 for(const row of rows.results){
  const did=row.discord_user_id;
  // Verify unchanged roles without a write lease. Only repair/delete work
  // takes the original lock and repeats the lookup inside it. Updating the
  // check timestamp is conditional on the exact verified state and no
  // active member lock, so a concurrent link/unlink cannot be overwritten.
  try{
   const link=await env.DB.prepare("SELECT discord_user_id,roblox_user_id,roblox_username FROM roblox_discord_links WHERE discord_user_id=? UNION ALL SELECT discord_user_id,roblox_user_id,roblox_username FROM roblox_public_links WHERE discord_user_id=? LIMIT 1").bind(did,did).first();
   const member=link?await usernameRoleRequest(env,"/guilds/"+GUILD_ID+"/members/"+did):null;
   if(row.missing_role&&!member)continue;
   if(member&&row.role_id&&!row.last_error&&String(link.roblox_user_id)===String(row.roblox_user_id)&&String(link.roblox_username)===String(row.username)&&(member.roles||[]).includes(row.role_id)){
    const roles=await usernameRoleRequest(env,"/guilds/"+GUILD_ID+"/roles");
    const role=roles?.find(r=>r.id===row.role_id);
    if(role&&!role.managed&&role.permissions==="0"&&role.name===row.username){
     const checked=Date.now();
     await env.DB.prepare(`UPDATE roblox_username_roles SET checked_at=? WHERE discord_user_id=? AND role_id=? AND roblox_user_id=? AND username=?
      AND checked_at=? AND retry_at<=? AND last_error IS NULL AND NOT EXISTS(SELECT 1 FROM roblox_member_locks WHERE discord_user_id=? AND expires_at>?)`)
      .bind(checked,did,row.role_id,row.roblox_user_id,row.username,row.checked_at,checked,did,checked).run();
     continue;
    }
   }
  }catch(e){
   if(!row.missing_role){
    const checked=Date.now();
    await env.DB.prepare(`UPDATE roblox_username_roles SET retry_at=?,last_error=? WHERE discord_user_id=? AND checked_at=? AND retry_at<=?
     AND NOT EXISTS(SELECT 1 FROM roblox_member_locks WHERE discord_user_id=? AND expires_at>?)`)
     .bind(checked+(e.retryAfter||60000),String(e).slice(0,300),did,row.checked_at,checked,did,checked).run();
   }
   console.error("Roblox username role precheck",did,String(e));continue;
  }
  await withRobloxMemberLock(env,did,true,async()=>{
   try{
    const link=await env.DB.prepare("SELECT discord_user_id,roblox_user_id,roblox_username FROM roblox_discord_links WHERE discord_user_id=? UNION ALL SELECT discord_user_id,roblox_user_id,roblox_username FROM roblox_public_links WHERE discord_user_id=? LIMIT 1").bind(did,did).first();
    const member=link?await usernameRoleRequest(env,"/guilds/"+GUILD_ID+"/members/"+did):null;
    if(!link||!member){await deleteRobloxUsernameRole(env,did);return;}
    await ensureRobloxUsernameRole(env,link,member);
   }catch(e){
    await env.DB.prepare("UPDATE roblox_username_roles SET retry_at=?,last_error=? WHERE discord_user_id=?").bind(Date.now()+(e.retryAfter||60000),String(e).slice(0,300),did).run();
    console.error("Roblox username role",did,String(e));
   }
  });
 }
}

async function ensureRobloxLinkTables(env){
 await env.DB.batch([
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_username_roles(discord_user_id TEXT PRIMARY KEY,role_id TEXT,pending_name TEXT NOT NULL,roblox_user_id TEXT,username TEXT,checked_at INTEGER NOT NULL DEFAULT 0,retry_at INTEGER NOT NULL DEFAULT 0,last_error TEXT)"),
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_link_states(state TEXT PRIMARY KEY,discord_user_id TEXT NOT NULL,code_verifier TEXT NOT NULL,expires_at TEXT NOT NULL,created_at TEXT NOT NULL)"),
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_discord_links(discord_user_id TEXT PRIMARY KEY,roblox_user_id TEXT NOT NULL UNIQUE,roblox_username TEXT NOT NULL,refresh_cipher TEXT NOT NULL,refresh_iv TEXT NOT NULL,original_nickname TEXT,next_sync_at TEXT NOT NULL,sync_started_at TEXT,sync_error TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)"),
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_public_links(discord_user_id TEXT PRIMARY KEY,roblox_user_id TEXT NOT NULL,roblox_username TEXT NOT NULL,original_nickname TEXT,next_sync_at TEXT NOT NULL,sync_started_at TEXT,sync_error TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)"),
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_index_role_preferences(discord_user_id TEXT NOT NULL,roblox_user_id TEXT NOT NULL,compact INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL,PRIMARY KEY(discord_user_id,roblox_user_id))"),
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_member_locks(discord_user_id TEXT PRIMARY KEY,owner TEXT NOT NULL,expires_at INTEGER NOT NULL)"),
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_unlinks(discord_user_id TEXT PRIMARY KEY,job_id TEXT NOT NULL,phase TEXT NOT NULL,linked_names TEXT,original_nickname TEXT,retry_at INTEGER NOT NULL DEFAULT 0,last_error TEXT)"),
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_unlink_receipts(interaction_id TEXT PRIMARY KEY,created_at INTEGER NOT NULL)"),
  env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_unlink_revocations(job_id TEXT PRIMARY KEY,cipher TEXT NOT NULL,iv TEXT NOT NULL,retry_at INTEGER NOT NULL DEFAULT 0)")
 ]);
}

function randomBase64Url(length){
 const bytes=crypto.getRandomValues(new Uint8Array(length));
 let binary="";for(const b of bytes)binary+=String.fromCharCode(b);
 return btoa(binary).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/g,"");
}
function decodeBase64Url(value){
 const normalized=String(value||"").replace(/-/g,"+").replace(/_/g,"/");
 const padded=normalized+"=".repeat((4-normalized.length%4)%4);
 const binary=atob(padded);
 return Uint8Array.from(binary,c=>c.charCodeAt(0));
}
function bytesToBase64Url(bytes){
 let binary="";for(const b of bytes)binary+=String.fromCharCode(b);
 return btoa(binary).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/g,"");
}
async function robloxTokenCryptoKey(env){
 if(!env.KEY_PEPPER)throw Error("Token encryption key is unavailable");
 const material=await crypto.subtle.importKey("raw",enc.encode(env.KEY_PEPPER),"HKDF",false,["deriveKey"]);
 return crypto.subtle.deriveKey({name:"HKDF",hash:"SHA-256",salt:enc.encode("syndicate-roblox-link-v1"),info:enc.encode("refresh-token")},material,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
}
async function encryptRobloxRefreshToken(env,token){
 const iv=crypto.getRandomValues(new Uint8Array(12));
 const key=await robloxTokenCryptoKey(env);
 const cipher=await crypto.subtle.encrypt({name:"AES-GCM",iv},key,enc.encode(String(token)));
 return {cipher:bytesToBase64Url(new Uint8Array(cipher)),iv:bytesToBase64Url(iv)};
}
async function decryptRobloxRefreshToken(env,cipher,iv){
 const key=await robloxTokenCryptoKey(env);
 const plain=await crypto.subtle.decrypt({name:"AES-GCM",iv:decodeBase64Url(iv)},key,decodeBase64Url(cipher));
 return new TextDecoder().decode(plain);
}
function robloxOAuthConfig(env){
 return {clientId:String(env.ROBLOX_CLIENT_ID||""),clientSecret:String(env.ROBLOX_CLIENT_SECRET||""),redirectUri:"https://syndicate-roblox-auth.pages.dev/roblox/oauth/callback"};
}
function linkRobloxResponse(content,url){
 const data={content,flags:64,allowed_mentions:{parse:[]},components:url?[{type:1,components:[{type:2,style:5,label:"Connect Roblox",url}]}]:[]};
 return new Response(JSON.stringify({type:4,data}),{headers:{"content-type":"application/json"}});
}
async function beginRobloxLink(i,env){
 const did=String(i.member?.user?.id||i.user?.id||"");
 if(!did)return reply("I couldn't identify your Discord account.");
 await ensureRobloxLinkTables(env);
 const existing=await env.DB.prepare("SELECT roblox_username FROM roblox_discord_links WHERE discord_user_id=?").bind(did).first();
 if(existing)return reply("Your Discord account is already linked to Roblox username "+String(existing.roblox_username).replace(/[*_~|]/g,"")+". Choose **Unlink My Roblox** in <#1564527127276290098> before linking another account.");
 const publicExisting=await env.DB.prepare("SELECT roblox_username FROM roblox_public_links WHERE discord_user_id=?").bind(did).first();
 if(publicExisting)return reply("Your Discord account is already linked to Roblox username "+String(publicExisting.roblox_username).replace(/[*_~|]/g,"")+". Choose **Unlink My Roblox** in <#1564527127276290098> before linking another account.");
 const config=robloxOAuthConfig(env);
 if(!config.clientId||!config.clientSecret)return reply("Roblox account linking is not configured yet. The server owner needs to register the Roblox OAuth app and add its client ID and secret to the Syndicate Discord Worker.");
 const state=randomBase64Url(32),verifier=randomBase64Url(48);
 const digest=await crypto.subtle.digest("SHA-256",enc.encode(verifier));
 const challenge=bytesToBase64Url(new Uint8Array(digest));
 const now=new Date(),expires=new Date(now.getTime()+10*60*1000).toISOString();
 await env.DB.prepare("DELETE FROM roblox_link_states WHERE expires_at<=?").bind(now.toISOString()).run();
 await env.DB.prepare("INSERT INTO roblox_link_states(state,discord_user_id,code_verifier,expires_at,created_at) VALUES(?,?,?,?,?)").bind(state,did,verifier,expires,now.toISOString()).run();
 const authorize=new URL("https://apis.roblox.com/oauth/v1/authorize");
 authorize.searchParams.set("client_id",config.clientId);
 authorize.searchParams.set("redirect_uri",config.redirectUri);
 authorize.searchParams.set("scope","openid profile user.inventory-item:read");
 authorize.searchParams.set("response_type","code");
 authorize.searchParams.set("state",state);
 authorize.searchParams.set("code_challenge",challenge);
 authorize.searchParams.set("code_challenge_method","S256");
 authorize.searchParams.set("prompt","consent");
 return linkRobloxResponse("Connect your Roblox account to verify badges and gamepasses. Roblox will show the permissions before you approve. The bot will create and assign a role named after your Roblox username. Unlinking or leaving the server deletes that role.",authorize.toString());
}
async function robloxOAuthToken(env,fields){
 const config=robloxOAuthConfig(env);
 const body=new URLSearchParams({...fields,client_id:config.clientId,client_secret:config.clientSecret});
 const response=await fetch("https://apis.roblox.com/oauth/v1/token",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:body.toString(),signal:AbortSignal.timeout(15000)});
 const data=await response.json().catch(()=>null);
 if(!response.ok||!data?.access_token)throw Error("Roblox authorization failed (HTTP "+response.status+").");
 return data;
}
function robloxHtmlPage(title,message,status=200){
 const safe=s=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
 const html="<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>"+safe(title)+"</title><style>body{margin:0;background:#18121f;color:#f7f2ff;font:16px system-ui;display:grid;min-height:100vh;place-items:center}.card{max-width:560px;margin:24px;padding:28px;border:1px solid #60447a;border-radius:18px;background:#241b2c;box-shadow:0 12px 40px #0007}h1{color:#c7a7ee;margin-top:0}p{line-height:1.6}</style></head><body><main class=\"card\"><h1>"+safe(title)+"</h1><p>"+safe(message)+"</p><p>You can close this tab and return to Discord.</p></main></body></html>";
 return new Response(html,{status,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"}});
}
async function robloxInventoryOwnership(accessToken,robloxUserId,useApiKey=false){
 const badgeIds=ROBLOX_ACHIEVEMENT_ROLES.filter(x=>x.kind==="badge").map(x=>x.source_id);
 const passIds=ROBLOX_ACHIEVEMENT_ROLES.filter(x=>x.kind==="gamepass").map(x=>x.source_id);
 const targetIds=new Set([...badgeIds,...passIds]);
 const url=new URL("https://apis.roblox.com/cloud/v2/users/"+encodeURIComponent(robloxUserId)+"/inventory-items");
 url.searchParams.set("filter","badgeIds="+badgeIds.join(",")+";gamePassIds="+passIds.join(","));
 url.searchParams.set("maxPageSize","100");
 const owned=new Set();let pageToken="";
 for(let page=0;page<5;page++){
  if(pageToken)url.searchParams.set("pageToken",pageToken);
  const headers=useApiKey?{"x-api-key":String(accessToken)}:{Authorization:"Bearer "+String(accessToken)};
  let response;
  try{response=await fetch(url.toString(),{headers,signal:AbortSignal.timeout(15000)});}
  catch{throw Object.assign(Error("Roblox inventory request lost its connection."),{retryAfter:60000});}
  const data=await response.json().catch(()=>null);
  if(response.status===429||response.status>=500)throw Object.assign(Error("Roblox inventory HTTP "+response.status),{retryAfter:Math.max(60000,Number(response.headers.get("Retry-After")||0)*1000)});
  if(!response.ok||!Array.isArray(data?.inventoryItems)){
   if(useApiKey&&(response.status===401||response.status===403))throw Error("Roblox did not allow access to this account's inventory (HTTP "+response.status+"). It may be private. Leave the username blank and use the Roblox approval flow, or make the inventory visible to everyone.");
   throw Error("Roblox inventory read failed (HTTP "+response.status+"). Confirm the inventory permission was approved.");
  }
  for(const item of data.inventoryItems){
   const candidates=[
    item?.assetDetails?.assetId,item?.badgeDetails?.badgeId,item?.badgeDetails?.id,
    item?.gamePassDetails?.gamePassId,item?.gamePassDetails?.id,item?.passDetails?.gamePassId,
    item?.passDetails?.id,item?.assetId,item?.badgeId,item?.gamePassId
   ];
   for(const candidate of candidates){const id=String(candidate??"");if(targetIds.has(id))owned.add(id);}
  }
  pageToken=String(data.nextPageToken||"");
  if(!pageToken)break;
  if(!data.inventoryItems.length)throw Error("Roblox returned an incomplete inventory page.");
 }
 if(pageToken)throw Error("Roblox inventory pagination did not finish; keeping existing roles.");
 return owned;
}
async function discordRobloxMemberRequest(env,discordId,method="GET",body){
 const path="/guilds/"+GUILD_ID+"/members/"+discordId;
 for(let attempt=0;;attempt++){
  let result;
  try{result=await discordApi(env,path,method,body,AbortSignal.timeout(7000));}
  catch{throw Object.assign(Error("Discord member request timed out or lost its connection."),{retryAfter:60000});}
  if(result.status>=500)throw Object.assign(Error("Discord member request HTTP "+result.status),{retryAfter:60000});
  if(result.status!==429)return result;
  const seconds=Number(result.data?.retry_after??result.retryAfter??1);
  const delay=Math.max(300,Math.ceil((Number.isFinite(seconds)?seconds:1)*1000));
  if(attempt||delay>2000)throw Object.assign(Error("Discord rate-limited the member request."),{retryAfter:delay});
  await new Promise(resolve=>setTimeout(resolve,delay));
 }
}
async function syncRobloxMember(env,link,accessToken,useApiKey=false,memberSnapshot=null,indexChoice=null){
 const discordId=String(link.discord_user_id),robloxId=String(link.roblox_user_id),username=String(link.roblox_username);
 const [member,owned,catalog]=await Promise.all([
  memberSnapshot?Promise.resolve(memberSnapshot):discordRobloxMemberRequest(env,discordId),
  robloxInventoryOwnership(accessToken,robloxId,useApiKey),
  env.DB.prepare("SELECT role_key,kind,source_id,role_id FROM roblox_achievement_role_catalog").all()
 ]);
 if(member.status!==200)throw Error("Discord member lookup failed (HTTP "+member.status+").");
 const byKey=new Map((catalog.results||[]).map(x=>[x.role_key,x]));
 const desiredRoles=new Set((member.data.roles||[]).map(String));
 let added=0,removed=0;
 const mastery=byKey.get(INDEX_MASTERY_ROLE.key);
 const allIndexes=[...INDEX_BADGE_IDS].every(id=>owned.has(id));
 if(indexChoice!==null){
  if(indexChoice===true&&!allIndexes)return {indexEligible:false,indexCount:[...INDEX_BADGE_IDS].filter(id=>owned.has(id)).length};
  if(indexChoice===true&&!mastery?.role_id)throw Error("Grand Archivist is not available yet.");
  await env.DB.prepare("INSERT INTO roblox_index_role_preferences(discord_user_id,roblox_user_id,compact,updated_at) VALUES(?,?,?,?) ON CONFLICT(discord_user_id,roblox_user_id) DO UPDATE SET compact=excluded.compact,updated_at=excluded.updated_at").bind(discordId,robloxId,indexChoice?1:0,new Date().toISOString()).run();
 }
 const preference=await env.DB.prepare("SELECT compact FROM roblox_index_role_preferences WHERE discord_user_id=? AND roblox_user_id=?").bind(discordId,robloxId).first();
 const consolidate=!!mastery?.role_id&&allIndexes&&Number(preference?.compact)===1;
 for(const def of ROBLOX_MANAGED_ROLES){
  const row=byKey.get(def.key);
  if(!row?.role_id)continue;
  const roleId=String(row.role_id),has=def.kind==="mastery"?consolidate:owned.has(def.source_id)&&!(consolidate&&INDEX_BADGE_IDS.has(def.source_id)),assigned=desiredRoles.has(roleId);
  if(has&&!assigned){desiredRoles.add(roleId);added++;}
  else if(!has&&assigned){desiredRoles.delete(roleId);removed++;}
 }
 // Assign only managed memberships so concurrent staff role edits are preserved.
 for(const roleId of desiredRoles)if(!(member.data.roles||[]).includes(roleId))await usernameRoleRequest(env,"/guilds/"+GUILD_ID+"/members/"+discordId+"/roles/"+roleId,"PUT");
 for(const roleId of member.data.roles||[])if(!desiredRoles.has(roleId))await usernameRoleRequest(env,"/guilds/"+GUILD_ID+"/members/"+discordId+"/roles/"+roleId,"DELETE");
 const usernameRoleId=await ensureRobloxUsernameRole(env,link,member.data);
 return {owned:owned.size,added,removed,usernameRoleId,indexEligible:allIndexes,indexCount:[...INDEX_BADGE_IDS].filter(id=>owned.has(id)).length,consolidated:consolidate};
}

async function resolveRobloxProfileByInput(input){
 const profile=await resolveRobloxAccount(input);
 if(!profile)throw Error("That Roblox username or user ID could not be found.");
 if(profile.name)return {id:String(profile.id),username:String(profile.name)};
 const response=await fetch("https://users.roblox.com/v1/users/"+encodeURIComponent(profile.id),{signal:AbortSignal.timeout(15000)});
 const data=await response.json().catch(()=>null);
 if(response.status===404)throw Error("That Roblox user ID could not be found.");
 if(!response.ok)throw Error("Roblox profile service HTTP "+response.status+".");
 if(String(data?.id)!==String(profile.id)||!data?.name)throw Error("Roblox returned an incomplete profile.");
 return {id:String(data.id),username:String(data.name)};
}
function robloxPublicLinkModal(){
 const payload={type:9,data:{custom_id:"roblox_public_link_modal",title:"Link Roblox Account",components:[{type:1,components:[{type:4,custom_id:"roblox_username_or_id",label:"Roblox username or user ID",style:1,required:true,min_length:1,max_length:50,placeholder:"Username or numeric ID"}]}]}};
 return new Response(JSON.stringify(payload),{headers:{"content-type":"application/json"}});
}
async function nicknameBeforeRobloxLink(env,did,current){
 const old=await env.DB.prepare("SELECT linked_names,original_nickname FROM roblox_unlinks WHERE discord_user_id=? AND phase!='detach'").bind(did).first();
 if(current&&old&&JSON.parse(old.linked_names||"[]").includes(current.toLowerCase()))return old.original_nickname;
 return current??null;
}
async function beginRobloxPublicLink(i,env,accountInput,targetId=null){
 if(targetId&&(i.guild_id!==GUILD_ID||(BigInt(i.member?.permissions||"0")&8n)===0n))return reply("Only server administrators can link Roblox for a member.");
 const did=String(targetId||i.member?.user?.id||i.user?.id||"");
 const conflict=targetId?"This member already has a different Roblox account linked. Use /unlink-roblox member first.":"A different Roblox account is already linked. Choose **Unlink My Roblox** in <#1564527127276290098> before linking another one.";
 if(!did)return reply("I couldn't identify your Discord account.");
 if(!env.DB)return reply("The Roblox account-link service is not configured.");
 if(!env.ROBLOX_OPEN_CLOUD_API_KEY)return reply("Username linking needs one server-side setup: add the Roblox Open Cloud API key as the ROBLOX_OPEN_CLOUD_API_KEY secret on the Syndicate Discord Worker. Members won't need to sign in. Until then, leave the username blank to use the existing Roblox approval flow.");
 await ensureRobloxLinkTables(env);
 let setup=null;
 try{setup=await env.DB.prepare("SELECT status,completed,total FROM roblox_achievement_role_setup WHERE id=1").first()}catch{}
 if(setup?.status!=="ready"){
  await ensureRobloxAchievementRoles(env);
  setup=await env.DB.prepare("SELECT status,completed,total FROM roblox_achievement_role_setup WHERE id=1").first();
 }
 if(setup?.status!=="ready")return reply("The badge and gamepass roles are still being prepared ("+Number(setup?.completed||0)+"/"+Number(setup?.total||ROBLOX_ACHIEVEMENT_ROLES.length)+"). Try /link-roblox again shortly.");
 let account;
 try{account=await resolveRobloxProfileByInput(accountInput)}catch(e){return reply("I could not resolve that Roblox username or ID. "+String(e).slice(0,300))}
 // Discord includes the selected guild member in its signed interaction.
 const providedMember=targetId?i.data?.resolved?.members?.[did]:i.member;
 const providedUser=targetId?i.data?.resolved?.users?.[did]:i.member?.user;
 const snapshot=Array.isArray(providedMember?.roles)&&providedUser?.id===did?{status:200,data:{...providedMember,user:providedUser}}:null;
 let [existingOAuth,otherOAuth,link,member]=await Promise.all([
  env.DB.prepare("SELECT roblox_user_id,roblox_username FROM roblox_discord_links WHERE discord_user_id=?").bind(did).first(),
  env.DB.prepare("SELECT discord_user_id FROM roblox_discord_links WHERE roblox_user_id=?").bind(account.id).first(),
  env.DB.prepare("SELECT roblox_user_id,roblox_username,original_nickname FROM roblox_public_links WHERE discord_user_id=?").bind(did).first(),
  snapshot?Promise.resolve(snapshot):discordRobloxMemberRequest(env,did).catch(error=>({error}))
 ]);
 if(existingOAuth){
  if(String(existingOAuth.roblox_user_id)===account.id)return reply("This Roblox account is already linked and its badge/gamepass roles refresh automatically.");
  return reply(conflict);
 }
 if(otherOAuth)return reply("That Roblox account is already linked through Roblox approval. Contact an administrator if this is your account.");
 if(link&&String(link.roblox_user_id)!==account.id)return reply(conflict);
 if(member.error)return reply("Discord is temporarily unavailable. Please try linking again in a few minutes.");
 if(member.status!==200||member.data?.user?.bot)return reply("I couldn't find that person's Discord membership in Shadow Syndicate.");
 const stamp=new Date().toISOString(),newLink=!link;
 if(newLink){
  link={discord_user_id:did,roblox_user_id:account.id,roblox_username:account.username,original_nickname:await nicknameBeforeRobloxLink(env,did,member.data.nick)};
  await env.DB.prepare("INSERT INTO roblox_public_links(discord_user_id,roblox_user_id,roblox_username,original_nickname,next_sync_at,sync_started_at,sync_error,created_at,updated_at) VALUES(?,?,?,?,?,NULL,NULL,?,?)")
   .bind(did,account.id,account.username,link.original_nickname,new Date(Date.now()+15*60*1000).toISOString(),stamp,stamp).run();
 }
 const active={discord_user_id:did,roblox_user_id:account.id,roblox_username:account.username};
 try{
  const result=await syncRobloxMember(env,active,env.ROBLOX_OPEN_CLOUD_API_KEY,true,member);
  const next=new Date(Date.now()+10*60*1000).toISOString();
  await env.DB.prepare("UPDATE roblox_public_links SET roblox_username=?,next_sync_at=?,sync_started_at=NULL,sync_error=?,updated_at=? WHERE discord_user_id=?").bind(account.username,next,null,new Date().toISOString(),did).run();
  const subject=targetId?"<@"+did+">":"Your account";
  return reply(subject+" is linked to **"+account.username+"** (Roblox ID "+account.id+"). Assigned the **"+account.username+"** username role, added "+result.added+" achievement role(s), and removed "+result.removed+" role(s). Roles refresh about every 10 minutes. The username role is deleted when the member unlinks or leaves.");
 }catch(e){
  if(e.retryAfter){
   await env.DB.prepare("UPDATE roblox_public_links SET next_sync_at=?,sync_error=?,sync_started_at=NULL,updated_at=? WHERE discord_user_id=? AND roblox_user_id=?")
    .bind(new Date(Date.now()+e.retryAfter).toISOString(),String(e).slice(0,500),new Date().toISOString(),did,account.id).run();
   return reply("Saved the Roblox link to **"+account.username+"** for <@"+did+">. The service asked us to wait, so role assignment will retry automatically. You can use **Unlink My Roblox** to cancel your own link, or an administrator can use /unlink-roblox member.");
  }
  if(newLink)await env.DB.prepare("DELETE FROM roblox_public_links WHERE discord_user_id=? AND roblox_user_id=?").bind(did,account.id).run();
  return reply("I couldn't check that Roblox account. "+String(e).slice(0,500)+(targetId?" If its inventory is private, the member can use /link-roblox with the username blank to approve access.":" If its inventory is private, leave the username blank and use Roblox approval."));
 }
}
async function robloxOAuthCallback(request,env){
 if(!env.DB)return robloxHtmlPage("Setup unavailable","The account-link service is not configured.",503);
 await ensureRobloxLinkTables(env);
 const url=new URL(request.url);
 const oauthError=url.searchParams.get("error");
 if(oauthError)return robloxHtmlPage("Link cancelled","Roblox authorization was not completed. You can run /link-roblox in Discord to try again.");
 const state=String(url.searchParams.get("state")||""),code=String(url.searchParams.get("code")||"");
 if(!/^[A-Za-z0-9_-]{32,100}$/.test(state)||!code)return robloxHtmlPage("Invalid link","The link expired or could not be verified. Start again with /link-roblox.",400);
 const pending=await env.DB.prepare("SELECT discord_user_id,code_verifier,expires_at FROM roblox_link_states WHERE state=?").bind(state).first();
 if(!pending||Date.parse(pending.expires_at)<=Date.now())return robloxHtmlPage("Link expired","Start again with /link-roblox in Discord.",400);
 const result=await withRobloxMemberLock(env,pending.discord_user_id,false,()=>finishRobloxOAuth(env,pending,state,code));
 return result??robloxHtmlPage("Account change in progress","A Roblox account change is finishing in Discord. Start a new link when it is complete.",409);
}
async function finishRobloxOAuth(env,pending,state,code){
 const deleted=await env.DB.prepare("DELETE FROM roblox_link_states WHERE state=? AND expires_at>?").bind(state,new Date().toISOString()).run();
 if(!deleted.meta?.changes)return robloxHtmlPage("Link already used","Start a new link from Discord.",400);
 const config=robloxOAuthConfig(env);
 if(!config.clientId||!config.clientSecret)return robloxHtmlPage("Setup unavailable","The Roblox OAuth app is not configured yet.",503);
 try{
  const tokens=await robloxOAuthToken(env,{grant_type:"authorization_code",code,code_verifier:pending.code_verifier,redirect_uri:config.redirectUri});
  const profileResponse=await fetch("https://apis.roblox.com/oauth/v1/userinfo",{headers:{Authorization:"Bearer "+tokens.access_token},signal:AbortSignal.timeout(15000)});
  const profile=await profileResponse.json().catch(()=>null);
  if(!profileResponse.ok||!/^\d{1,20}$/.test(String(profile?.sub||"")))throw Error("Roblox could not confirm the account identity.");
  const robloxId=String(profile.sub),username=String(profile.preferred_username||"").trim();
  if(!username||username.length>32)throw Error("Roblox did not provide a valid username.");
  const existingRoblox=await env.DB.prepare("SELECT discord_user_id FROM roblox_discord_links WHERE roblox_user_id=?").bind(robloxId).first();
  if(existingRoblox&&String(existingRoblox.discord_user_id)!==String(pending.discord_user_id))return robloxHtmlPage("Account already linked","This Roblox account is already linked to another Discord account. Contact a server administrator if you believe this is an error.",409);
  const publicLink=await env.DB.prepare("SELECT 1 FROM roblox_public_links WHERE discord_user_id=?").bind(pending.discord_user_id).first();
  if(publicLink)return robloxHtmlPage("Discord already linked","In Discord, open Reaction Roles and choose Unlink My Roblox before linking another account.",409);
  const existingDiscord=await env.DB.prepare("SELECT roblox_user_id FROM roblox_discord_links WHERE discord_user_id=?").bind(pending.discord_user_id).first();
  if(existingDiscord&&String(existingDiscord.roblox_user_id)!==robloxId)return robloxHtmlPage("Discord already linked","In Discord, open Reaction Roles and choose Unlink My Roblox before linking another account.",409);
  const guildMember=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+pending.discord_user_id);
  if(guildMember.status!==200)return robloxHtmlPage("Discord member not found","Return to the Shadow Syndicate server and start the link again.",404);
  const prior=await env.DB.prepare("SELECT original_nickname FROM roblox_discord_links WHERE discord_user_id=?").bind(pending.discord_user_id).first();
  const originalNickname=prior?prior.original_nickname:await nicknameBeforeRobloxLink(env,pending.discord_user_id,guildMember.data.nick);
  if(!tokens.refresh_token)throw Error("Roblox did not issue a refresh token.");
  const secured=await encryptRobloxRefreshToken(env,tokens.refresh_token);
  const now=new Date(),stamp=now.toISOString(),next=new Date(now.getTime()+60000).toISOString();
  await env.DB.prepare("INSERT INTO roblox_discord_links(discord_user_id,roblox_user_id,roblox_username,refresh_cipher,refresh_iv,original_nickname,next_sync_at,sync_started_at,sync_error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,NULL,NULL,?,?) ON CONFLICT(discord_user_id) DO UPDATE SET roblox_user_id=excluded.roblox_user_id,roblox_username=excluded.roblox_username,refresh_cipher=excluded.refresh_cipher,refresh_iv=excluded.refresh_iv,next_sync_at=excluded.next_sync_at,sync_started_at=NULL,sync_error=NULL,updated_at=excluded.updated_at").bind(String(pending.discord_user_id),robloxId,username,secured.cipher,secured.iv,originalNickname,next,stamp,stamp).run();
  let result;
  try{
   const roleSetup=await env.DB.prepare("SELECT status FROM roblox_achievement_role_setup WHERE id=1").first();
   if(roleSetup?.status!=="ready"){
    await ensureRobloxUsernameRole(env,{discord_user_id:String(pending.discord_user_id),roblox_user_id:robloxId,roblox_username:username},guildMember.data);
    return robloxHtmlPage("Roblox linked","Your Roblox username role is assigned. Badge and gamepass roles will sync once setup finishes.");
   }
   result=await syncRobloxMember(env,{discord_user_id:String(pending.discord_user_id),roblox_user_id:robloxId,roblox_username:username},tokens.access_token);
   await env.DB.prepare("UPDATE roblox_discord_links SET next_sync_at=?,sync_error=?,updated_at=? WHERE discord_user_id=?").bind(new Date(Date.now()+15*60*1000).toISOString(),null,new Date().toISOString(),String(pending.discord_user_id)).run();
   return robloxHtmlPage("Roblox linked","Your Roblox username role is assigned. The bot found "+result.owned+" matching badge or gamepass items. Roles refresh automatically. Unlinking or leaving the server deletes your username role.");
  }catch(e){
   await env.DB.prepare("UPDATE roblox_discord_links SET next_sync_at=?,sync_error=?,updated_at=? WHERE discord_user_id=?").bind(new Date(Date.now()+(e.retryAfter??5*60*1000)).toISOString(),String(e).slice(0,500),new Date().toISOString(),String(pending.discord_user_id)).run();
   return robloxHtmlPage("Roblox linked; inventory sync needs attention","Your Roblox username was verified. The automatic role check could not finish yet. Confirm that you approved Roblox inventory access, then try again or contact the server owner. The bot will retry automatically.");
  }
 }catch(e){
  console.error("Roblox OAuth callback",String(e));
  return robloxHtmlPage("Could not finish linking","The Roblox connection did not finish. Return to Discord and start a fresh /link-roblox request.",502);
 }
}
async function indexRoleChoice(i,env,compact){
 const did=String(i.member?.user?.id||i.user?.id||"");
 if(!did||String(i.guild_id)!==String(GUILD_ID)||!env.DB)return reply("This button is only available in Shadow Syndicate.");
 await ensureRobloxLinkTables(env);
 const [publicLink,oauthLink]=await Promise.all([
  env.DB.prepare("SELECT discord_user_id,roblox_user_id,roblox_username FROM roblox_public_links WHERE discord_user_id=?").bind(did).first(),
  env.DB.prepare("SELECT discord_user_id,roblox_user_id,roblox_username FROM roblox_discord_links WHERE discord_user_id=?").bind(did).first()
 ]);
 if(!publicLink&&!oauthLink)return reply("Link your Roblox profile in <#1564527127276290098> first.");
 const link=oauthLink||publicLink;
 if(oauthLink){
  // The existing scheduled OAuth worker owns refresh-token rotation.
  // Save the requested display mode; actual eligibility is checked by sync.
  await env.DB.prepare("INSERT INTO roblox_index_role_preferences(discord_user_id,roblox_user_id,compact,updated_at) VALUES(?,?,?,?) ON CONFLICT(discord_user_id,roblox_user_id) DO UPDATE SET compact=excluded.compact,updated_at=excluded.updated_at").bind(did,String(link.roblox_user_id),compact?1:0,new Date().toISOString()).run();
  await env.DB.prepare("UPDATE roblox_discord_links SET next_sync_at=? WHERE discord_user_id=?").bind(new Date().toISOString(),did).run();
  return reply(compact?"Preference saved. Your next verified inventory sync will equip Grand Archivist only if you own all 13 index badges.":"Preference saved. Your next inventory sync will restore your individual index roles.");
 }
 if(!env.ROBLOX_OPEN_CLOUD_API_KEY)return reply("Roblox inventory lookup is temporarily unavailable.");
 const now=Date.now(),stamp=new Date(now).toISOString();
 const claim=await env.DB.prepare("UPDATE roblox_public_links SET sync_started_at=?,updated_at=? WHERE discord_user_id=? AND (sync_started_at IS NULL OR sync_started_at<=?)").bind(stamp,stamp,did,new Date(now-10*60*1000).toISOString()).run();
 if(!claim.meta?.changes)return reply("Your roles are currently syncing. Try again shortly.");
 try{
  const result=await syncRobloxMember(env,link,env.ROBLOX_OPEN_CLOUD_API_KEY,true,null,compact);
  if(compact&&!result.indexEligible)return reply("You have completed "+result.indexCount+"/13 index badges. Complete the rest to equip Grand Archivist.");
  return reply(compact?"📚 Grand Archivist equipped. Your individual index roles have been replaced.":"Your earned individual index roles are restored.");
 }finally{
  await env.DB.prepare("UPDATE roblox_public_links SET sync_started_at=NULL,next_sync_at=? WHERE discord_user_id=? AND sync_started_at=?").bind(new Date(Date.now()+10*60*1000).toISOString(),did,stamp).run();
 }
}
async function withRobloxMemberLock(env,did,cleanup,work){
 const key=(cleanup?"unlink:":"link:")+crypto.randomUUID(),now=Date.now();
 const lease=await env.DB.prepare(`INSERT INTO roblox_member_locks(discord_user_id,owner,expires_at)
  SELECT ?,?,? WHERE ?=1 OR NOT EXISTS(SELECT 1 FROM roblox_unlinks WHERE discord_user_id=? AND phase='detach')
  ON CONFLICT(discord_user_id) DO UPDATE SET owner=excluded.owner,expires_at=excluded.expires_at
  WHERE roblox_member_locks.expires_at<=?`).bind(did,key,now+600000,cleanup?1:0,did,now).run();
 if(!lease.meta.changes)return null;
 try{return await work();}
 finally{await env.DB.prepare("DELETE FROM roblox_member_locks WHERE discord_user_id=? AND owner=?").bind(did,key).run();}
}
async function linkedMemberAction(i,env,work){
 const did=i.member?.user?.id;
 if(!did||!env.DB)return reply("The account service is temporarily unavailable.");
 await ensureRobloxLinkTables(env);
 const result=await withRobloxMemberLock(env,did,false,work);
 return result??reply("Your previous Roblox account change is still finishing. Please wait a moment before linking or changing roles.");
}
async function detachRobloxLink(env,did){
 const job=await env.DB.prepare("SELECT job_id,phase,linked_names FROM roblox_unlinks WHERE discord_user_id=?").bind(did).first();
 if(!job)return "finished";
 if(job.phase!=="detach")return "detached";
 const links=await env.DB.prepare(`SELECT roblox_username,original_nickname,created_at FROM roblox_discord_links WHERE discord_user_id=?
  UNION ALL SELECT roblox_username,original_nickname,created_at FROM roblox_public_links WHERE discord_user_id=? ORDER BY created_at`).bind(did,did).all();
 const profiles=links.results||[];
 const writes=[
  env.DB.prepare("INSERT OR IGNORE INTO roblox_unlink_revocations(job_id,cipher,iv) SELECT ?,refresh_cipher,refresh_iv FROM roblox_discord_links WHERE discord_user_id=?").bind(job.job_id,did),
  env.DB.prepare("DELETE FROM roblox_discord_links WHERE discord_user_id=?").bind(did),
  env.DB.prepare("DELETE FROM roblox_public_links WHERE discord_user_id=?").bind(did),
  env.DB.prepare("DELETE FROM roblox_link_states WHERE discord_user_id=?").bind(did),
  env.DB.prepare("DELETE FROM roblox_index_role_preferences WHERE discord_user_id=?").bind(did)
 ];
 if(profiles.length){
  const names=JSON.stringify(profiles.map(p=>p.roblox_username.toLowerCase()));
  writes.push(env.DB.prepare("UPDATE roblox_unlinks SET phase='cleanup',linked_names=?,original_nickname=?,retry_at=0,last_error=NULL WHERE discord_user_id=? AND job_id=?")
   .bind(names,profiles[0].original_nickname,did,job.job_id));
 }else if(job.linked_names){
  writes.push(env.DB.prepare("UPDATE roblox_unlinks SET phase='cleanup' WHERE discord_user_id=? AND job_id=?").bind(did,job.job_id));
 }else{
  writes.push(env.DB.prepare("DELETE FROM roblox_unlinks WHERE discord_user_id=? AND job_id=?").bind(did,job.job_id));
 }
 await env.DB.batch(writes);
 return profiles.length||job.linked_names?"detached":"cancelled";
}
async function requestRobloxUnlink(i,env,ctx,did){
 await ensureRobloxLinkTables(env);
 const id=i.id,now=Date.now();
 // Save the request before external work. An overlapping sync finishes under the same member lock.
 const [insert,receipt]=await env.DB.batch([
  env.DB.prepare(`INSERT INTO roblox_unlinks(discord_user_id,job_id,phase) SELECT ?,?,'detach'
   WHERE NOT EXISTS(SELECT 1 FROM roblox_unlink_receipts WHERE interaction_id=?) AND
    (EXISTS(SELECT 1 FROM roblox_discord_links WHERE discord_user_id=?) OR EXISTS(SELECT 1 FROM roblox_public_links WHERE discord_user_id=?)
     OR EXISTS(SELECT 1 FROM roblox_link_states WHERE discord_user_id=?) OR EXISTS(SELECT 1 FROM roblox_index_role_preferences WHERE discord_user_id=?)
     OR EXISTS(SELECT 1 FROM roblox_member_locks WHERE discord_user_id=? AND owner LIKE 'link:%' AND expires_at>?))
   ON CONFLICT(discord_user_id) DO UPDATE SET job_id=excluded.job_id,phase='detach',retry_at=0,last_error=NULL
   WHERE roblox_unlinks.phase!='detach'`).bind(did,id,id,did,did,did,did,did,now),
  env.DB.prepare("INSERT OR IGNORE INTO roblox_unlink_receipts(interaction_id,created_at) VALUES(?,?)").bind(id,now)
 ]);
 if(!receipt.meta.changes)return reply("This unlink request has already been received.");
 const subject=did===i.member.user.id?"Your Roblox account":"The Roblox account for <@"+did+">";
 const queued=insert.meta.changes||await env.DB.prepare("SELECT 1 FROM roblox_unlinks WHERE discord_user_id=?").bind(did).first();
 if(!queued)return reply(subject+" is already unlinked.");
 let result;
 try{result=await withRobloxMemberLock(env,did,true,()=>detachRobloxLink(env,did));}
 catch(e){console.error("Queued Roblox unlink",String(e));result=null;}
 if(result===null)return reply(subject+" is queued for unlinking. The bot will finish automatically.");
 if(result==="cancelled")return reply(subject+" is unlinked. Any pending Roblox sign-in was cancelled.");
 if(result==="finished")return reply(subject+" is unlinked.");
 ctx.waitUntil(resumeRobloxUnlink(env,did).catch(e=>console.error("Roblox unlink cleanup",String(e))));
 return reply(subject+" is unlinked. Role cleanup continues automatically.");
}

async function cleanUnlinkedDiscordMember(env,job){
 const did=job.discord_user_id;
 const linked=await env.DB.prepare("SELECT 1 FROM roblox_public_links WHERE discord_user_id=? UNION ALL SELECT 1 FROM roblox_discord_links WHERE discord_user_id=? LIMIT 1").bind(did,did).first();
 if(linked)return; // A new link owns its roles.
 await deleteRobloxUsernameRole(env,did);
 const path="/guilds/"+GUILD_ID+"/members/"+did;
 const request=async(route,method="GET",body)=>{
  const response=await discordApi(env,route,method,body,AbortSignal.timeout(8000));
  if(response.status>=200&&response.status<300)return response.data;
  if(response.status===404&&[10007,10011,10013].includes(response.data?.code))return null;
  const error=new Error("Discord "+method+" HTTP "+response.status);
  error.blocked=response.status===403;
  if(response.status===429)error.retryAfter=Math.ceil(Number(response.data?.retry_after||1)*1000);
  throw error;
 };
 const member=await request(path);
 if(!member)return;
 const catalog=await env.DB.prepare("SELECT role_id FROM roblox_achievement_role_catalog WHERE kind IN ('badge','gamepass','mastery')").all();
 const managed=new Set(catalog.results.map(r=>r.role_id));
 const roles=(member.roles||[]).filter(id=>managed.has(id));
 // Delete memberships individually so concurrent staff or platform role changes survive.
 for(const id of roles.slice(0,8))await request(path+"/roles/"+id,"DELETE");
 if(roles.length>8)return "more";

}
async function resumeRobloxUnlink(env,did){
 return withRobloxMemberLock(env,did,true,async()=>{
  let job=await env.DB.prepare("SELECT * FROM roblox_unlinks WHERE discord_user_id=? AND retry_at<=?").bind(did,Date.now()).first();
  if(!job)return;
  try{
   if(job.phase==="detach"){
    await detachRobloxLink(env,did);
    job=await env.DB.prepare("SELECT * FROM roblox_unlinks WHERE discord_user_id=?").bind(did).first();
    if(!job)return;
   }
   const status=await cleanUnlinkedDiscordMember(env,job);
   if(status==="more")return;
   await env.DB.prepare("DELETE FROM roblox_unlinks WHERE discord_user_id=? AND job_id=?").bind(did,job.job_id).run();
  }catch(error){
   const delay=Math.max(error.blocked?3600000:60000,Number(error.retryAfter)||0);
   await env.DB.prepare("UPDATE roblox_unlinks SET phase=?,retry_at=?,last_error=? WHERE discord_user_id=? AND job_id=?")
    .bind(error.blocked?"blocked":job.phase,Date.now()+delay,String(error).slice(0,240),did,job.job_id).run();
  }
 });
}
async function maintainRobloxUnlinks(env){
 await ensureRobloxLinkTables(env);
 const jobs=await env.DB.prepare("SELECT discord_user_id FROM roblox_unlinks WHERE retry_at<=? ORDER BY retry_at,rowid LIMIT 5").bind(Date.now()).all();
 for(const job of jobs.results)await resumeRobloxUnlink(env,job.discord_user_id);
 const tokens=await env.DB.prepare("SELECT job_id,cipher,iv FROM roblox_unlink_revocations WHERE retry_at<=? ORDER BY retry_at LIMIT 3").bind(Date.now()).all();
 for(const job of tokens.results){
  const claim=await env.DB.prepare("UPDATE roblox_unlink_revocations SET retry_at=? WHERE job_id=? AND retry_at<=?").bind(Date.now()+600000,job.job_id,Date.now()).run();
  if(!claim.meta.changes)continue;
  try{
   const refresh=await decryptRobloxRefreshToken(env,job.cipher,job.iv);
   const config=robloxOAuthConfig(env);
   const body=new URLSearchParams({token:refresh,client_id:config.clientId,client_secret:config.clientSecret});
   const r=await fetch("https://apis.roblox.com/oauth/v1/token/revoke",{method:"POST",body,signal:AbortSignal.timeout(8000)});
   if(!r.ok){
    const err=await r.json().catch(()=>({}));
    if(r.status!==400||err.error!=="invalid_token")throw Error("Roblox revocation HTTP "+r.status);
   }
   await env.DB.prepare("DELETE FROM roblox_unlink_revocations WHERE job_id=?").bind(job.job_id).run();
  }catch(e){console.error("Roblox authorization revocation",String(e));}
 }
 await env.DB.prepare("DELETE FROM roblox_unlink_receipts WHERE created_at<?").bind(Date.now()-86400000).run();
}

async function verifyUnlinkCommand(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_unlink_command_state(id INTEGER PRIMARY KEY CHECK(id=1),checked_at INTEGER NOT NULL,command_id TEXT,lease_until INTEGER NOT NULL DEFAULT 0)").run();
 const now=Date.now();
 const claim=await env.DB.prepare("INSERT INTO roblox_unlink_command_state(id,checked_at,lease_until) VALUES(1,0,?) ON CONFLICT(id) DO UPDATE SET lease_until=excluded.lease_until WHERE checked_at<=? AND lease_until<=?").bind(now+120000,now-3600000,now).run();
 if(!claim.meta.changes)return;
 const path="/applications/"+APPLICATION_ID+"/guilds/"+GUILD_ID+"/commands";
 const listed=await discordApi(env,path);
 if(listed.status!==200||!Array.isArray(listed.data))throw Error("Guild commands HTTP "+listed.status);
 const matches=c=>c?.name===UNLINK_ROBLOX_COMMAND.name&&c.default_member_permissions==="8"&&c.description===UNLINK_ROBLOX_COMMAND.description&&
  c.options?.length===1&&c.options[0].name==="member"&&c.options[0].type===6&&c.options[0].required===true;
 let c=listed.data.find(c=>c.name===UNLINK_ROBLOX_COMMAND.name&&c.type===1);
 if(!matches(c)){
  const r=await discordApi(env,c?path+"/"+c.id:path,c?"PATCH":"POST",c?{description:UNLINK_ROBLOX_COMMAND.description,default_member_permissions:"8",options:UNLINK_ROBLOX_COMMAND.options}:UNLINK_ROBLOX_COMMAND);
  if(![200,201].includes(r.status)||!matches(r.data))throw Error("Unlink command update HTTP "+r.status);
  c=r.data;
 }
 await env.DB.prepare("UPDATE roblox_unlink_command_state SET command_id=?,checked_at=?,lease_until=0 WHERE id=1").bind(c.id,Date.now()).run();
}

async function verifyAdminLinkCommand(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_admin_link_command_state(id INTEGER PRIMARY KEY CHECK(id=1),checked_at INTEGER NOT NULL DEFAULT 0,command_id TEXT,lease_until INTEGER NOT NULL DEFAULT 0)").run();
 const now=Date.now();
 const claim=await env.DB.prepare("INSERT INTO roblox_admin_link_command_state(id,lease_until) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET lease_until=excluded.lease_until WHERE checked_at<=? AND lease_until<=?").bind(now+120000,now-3600000,now).run();
 if(!claim.meta.changes)return;
 const path="/applications/"+APPLICATION_ID+"/guilds/"+GUILD_ID+"/commands";
 const listed=await discordApi(env,path);
 if(listed.status!==200||!Array.isArray(listed.data))throw Error("Guild command lookup HTTP "+listed.status);
 const definition=ADMIN_LINK_ROBLOX_COMMAND;
 const matches=c=>c?.name===definition.name&&c.type===1&&c.default_member_permissions==="8"&&c.description===definition.description&&c.options?.length===2&&definition.options.every((o,n)=>Object.entries(o).every(([k,v])=>c.options[n]?.[k]===v));
 let command=listed.data.find(c=>c.name===definition.name&&c.type===1);
 if(!matches(command)){
  const result=await discordApi(env,path+(command?"/"+command.id:""),command?"PATCH":"POST",definition);
  if(![200,201].includes(result.status)||!matches(result.data))throw Error("Admin Roblox link command registration HTTP "+result.status);
  command=result.data;
 }
 await env.DB.prepare("UPDATE roblox_admin_link_command_state SET command_id=?,checked_at=?,lease_until=0 WHERE id=1").bind(command.id,Date.now()).run();
}

async function adminLinkRoblox(i,env){
 if(i.guild_id!==GUILD_ID||(BigInt(i.member?.permissions||"0")&8n)===0n)return reply("Only server administrators can link Roblox for a member.");
 const target=interactionOption(i,"member"),input=interactionOption(i,"username_or_id");
 const did=String(target?.value||""),user=i.data.resolved?.users?.[did];
 if(target?.type!==6||!isUserId(did)||user?.id!==did||user.bot||!i.data.resolved?.members?.[did])return reply("Choose a server member to link.");
 if(input?.type!==3||typeof input.value!=="string"||!input.value.trim()||input.value.length>50)return reply("Enter the member’s Roblox username or numeric user ID.");
 await ensureRobloxLinkTables(env);
 const result=await withRobloxMemberLock(env,did,false,()=>beginRobloxPublicLink(i,env,input.value.trim(),did));
 return result??reply("This member’s previous account change is still finishing. Try again shortly.");
}

async function syncLinkedRobloxAccounts(env){
 if(!env.DB||!env.ROBLOX_CLIENT_ID||!env.ROBLOX_CLIENT_SECRET)return;
 await ensureRobloxLinkTables(env);
 const roleState=await env.DB.prepare("SELECT status FROM roblox_achievement_role_setup WHERE id=1").first();
 if(roleState?.status!=="ready")return;
 const now=Date.now(),stamp=new Date(now).toISOString();
 const rows=await env.DB.prepare("SELECT discord_user_id FROM roblox_discord_links WHERE next_sync_at<=? AND (sync_started_at IS NULL OR sync_started_at<=?) ORDER BY next_sync_at LIMIT 5").bind(stamp,new Date(now-10*60*1000).toISOString()).all();
 for(const {discord_user_id:did} of rows.results||[]){
  await withRobloxMemberLock(env,did,false,async()=>{
   const row=await env.DB.prepare("UPDATE roblox_discord_links SET sync_started_at=?,updated_at=? WHERE discord_user_id=? AND next_sync_at<=? AND (sync_started_at IS NULL OR sync_started_at<=?) RETURNING discord_user_id,roblox_user_id,roblox_username,refresh_cipher,refresh_iv")
    .bind(stamp,stamp,did,stamp,new Date(now-10*60*1000).toISOString()).first();
   if(!row)return;
   try{
    const refresh=await decryptRobloxRefreshToken(env,row.refresh_cipher,row.refresh_iv);
    const tokens=await robloxOAuthToken(env,{grant_type:"refresh_token",refresh_token:refresh});
    if(!tokens.refresh_token)throw Error("Roblox did not rotate the refresh token.");
    const secured=await encryptRobloxRefreshToken(env,tokens.refresh_token);
    await env.DB.prepare("UPDATE roblox_discord_links SET refresh_cipher=?,refresh_iv=?,updated_at=? WHERE discord_user_id=?").bind(secured.cipher,secured.iv,new Date().toISOString(),row.discord_user_id).run();
    const syncResult=await syncRobloxMember(env,row,tokens.access_token);
    const next=new Date(Date.now()+15*60*1000).toISOString();
    await env.DB.prepare("UPDATE roblox_discord_links SET next_sync_at=?,sync_started_at=NULL,sync_error=?,updated_at=? WHERE discord_user_id=?").bind(next,null,new Date().toISOString(),row.discord_user_id).run();
   }catch(e){
    const next=new Date(Date.now()+(e.retryAfter??30*60*1000)).toISOString();
    await env.DB.prepare("UPDATE roblox_discord_links SET next_sync_at=?,sync_started_at=NULL,sync_error=?,updated_at=? WHERE discord_user_id=?").bind(next,String(e).slice(0,500),new Date().toISOString(),row.discord_user_id).run();
    console.error("Roblox automatic sync",row.discord_user_id,String(e));
   }
  });
 }
}
async function readLinkedRobloxNames(env,ids){
 const now=Date.now();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_username_service(id INTEGER PRIMARY KEY CHECK(id=1),retry_at INTEGER NOT NULL,last_success TEXT,last_error TEXT)").run();
 const claim=await env.DB.prepare("INSERT INTO roblox_username_service(id,retry_at) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET retry_at=excluded.retry_at WHERE retry_at<=?").bind(now+15000,now).run();
 if(!claim.meta.changes)return {names:null,error:"Roblox username refresh is waiting to retry."};
 let wait=60000;
 try{
  const idsToRead=[...new Set(ids)].filter(isUserId);
  // Preserve exact decimal IDs in the JSON request, including IDs beyond the JS safe-integer range.
  const body='{"userIds":['+idsToRead.join(",")+'],"excludeBannedUsers":false}';
  const response=await fetch("https://users.roblox.com/v1/users",{method:"POST",headers:{"Content-Type":"application/json"},body,signal:AbortSignal.timeout(6500)});
  if(!response.ok){
   if(response.status===429){
    const hint=response.headers.get("Retry-After");
    const milliseconds=Number.isFinite(Number(hint))?Number(hint)*1000:Date.parse(hint)-now;
    if(Number.isFinite(milliseconds))wait=Math.max(wait,milliseconds);
   }
   throw Error("Roblox username service HTTP "+response.status);
  }
  const data=await response.json();
  if(!Array.isArray(data?.data))throw Error("Roblox returned an unreadable username response");
  const names=new Map();
  for(const user of data.data){
   if(typeof user.id==="number"&&!Number.isSafeInteger(user.id))continue;
   const id=String(user.id);
   if(idsToRead.includes(id)&&typeof user.name==="string"&&user.name.length>0&&user.name.length<=32)names.set(id,user.name);
  }
  await env.DB.prepare("UPDATE roblox_username_service SET retry_at=0,last_error=NULL,last_success=? WHERE id=1").bind(new Date().toISOString()).run();
  return {names,error:null};
 }catch(e){
  const error=String(e).slice(0,220);
  await env.DB.prepare("UPDATE roblox_username_service SET retry_at=?,last_error=? WHERE id=1").bind(now+wait,error).run();
  return {names:null,error};
 }
}
async function syncPublicRobloxAccounts(env){
 if(!env.DB||!env.ROBLOX_OPEN_CLOUD_API_KEY)return;
 await ensureRobloxLinkTables(env);
 const setup=await env.DB.prepare("SELECT status FROM roblox_achievement_role_setup WHERE id=1").first();
 if(setup?.status!=="ready")return;
 const now=Date.now(),stamp=new Date(now).toISOString();
 const rows=await env.DB.prepare("SELECT discord_user_id,roblox_user_id FROM roblox_public_links WHERE next_sync_at<=? AND (sync_started_at IS NULL OR sync_started_at<=?) ORDER BY next_sync_at LIMIT 5")
  .bind(stamp,new Date(now-10*60*1000).toISOString()).all();
 if(!rows.results.length)return;
 const profiles=await readLinkedRobloxNames(env,rows.results.map(r=>r.roblox_user_id));
 for(const {discord_user_id:did,roblox_user_id:rid} of rows.results){
  await withRobloxMemberLock(env,did,false,async()=>{
   const row=await env.DB.prepare("UPDATE roblox_public_links SET sync_started_at=?,updated_at=? WHERE discord_user_id=? AND roblox_user_id=? AND next_sync_at<=? AND (sync_started_at IS NULL OR sync_started_at<=?) RETURNING discord_user_id,roblox_user_id,roblox_username")
    .bind(stamp,stamp,did,rid,stamp,new Date(now-10*60*1000).toISOString()).first();
   if(!row)return;
   try{
    const name=profiles.names?.get(rid);
    if(profiles.names&&!name)throw Error("Roblox did not return this linked profile.");
    // Keep the last known username when Roblox temporarily cannot refresh it.
    const link={...row,roblox_username:name??row.roblox_username};
    const result=await syncRobloxMember(env,link,env.ROBLOX_OPEN_CLOUD_API_KEY,true);
    const next=new Date(Date.now()+10*60*1000).toISOString();
    await env.DB.prepare("UPDATE roblox_public_links SET roblox_username=?,next_sync_at=?,sync_started_at=NULL,sync_error=?,updated_at=? WHERE discord_user_id=?")
     .bind(link.roblox_username,next,profiles.error?"Roles checked. Username refresh pending: "+profiles.error:null,new Date().toISOString(),row.discord_user_id).run();
   }catch(e){
    const next=new Date(Date.now()+(e.retryAfter??30*60*1000)).toISOString();
    await env.DB.prepare("UPDATE roblox_public_links SET next_sync_at=?,sync_started_at=NULL,sync_error=?,updated_at=? WHERE discord_user_id=?")
     .bind(next,String(e).slice(0,500),new Date().toISOString(),row.discord_user_id).run();
    console.error("Roblox public inventory sync",row.discord_user_id,String(e));
   }
  });
 }
}
async function ensureRobloxAchievementRoles(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_achievement_role_catalog(role_key TEXT PRIMARY KEY,kind TEXT NOT NULL,source_id TEXT NOT NULL,role_name TEXT NOT NULL,role_id TEXT,emoji TEXT NOT NULL,color INTEGER NOT NULL,updated_at TEXT NOT NULL,UNIQUE(kind,source_id))").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_achievement_role_setup(id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL DEFAULT 'pending',completed INTEGER NOT NULL DEFAULT 0,total INTEGER NOT NULL DEFAULT 0,lease_until INTEGER NOT NULL DEFAULT 0,last_error TEXT,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO roblox_achievement_role_setup(id,status,updated_at) VALUES(1,'pending',?)").bind(new Date().toISOString()).run();
 const now=Date.now();
 const claim=await env.DB.prepare("UPDATE roblox_achievement_role_setup SET status='running',lease_until=?,updated_at=? WHERE id=1 AND (status!='ready' OR total!=?) AND lease_until<=?").bind(now+55000,new Date(now).toISOString(),ROBLOX_MANAGED_ROLES.length,now).run();
 if(!claim.meta?.changes)return;
 try{
  const stamp=new Date().toISOString();
  await env.DB.batch(ROBLOX_MANAGED_ROLES.map(d=>env.DB.prepare("INSERT INTO roblox_achievement_role_catalog(role_key,kind,source_id,role_name,emoji,color,updated_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(role_key) DO UPDATE SET kind=excluded.kind,source_id=excluded.source_id,role_name=excluded.role_name,emoji=excluded.emoji,color=excluded.color,updated_at=excluded.updated_at").bind(d.key,d.kind,d.source_id,d.name,d.emoji,d.color,stamp)));
  const existing=await discordApi(env,"/guilds/"+GUILD_ID+"/roles");
  if(existing.status!==200||!Array.isArray(existing.data))throw Error("Could not list server roles (HTTP "+existing.status+").");
  const allRoles=existing.data;
  const mapped=await env.DB.prepare("SELECT role_key,role_id FROM roblox_achievement_role_catalog").all();
  const ids=new Map((mapped.results||[]).map(r=>[r.role_key,r.role_id]));
  const pending=ROBLOX_MANAGED_ROLES.filter(d=>!ids.get(d.key)||!allRoles.some(r=>String(r.id)===String(ids.get(d.key))));
  let made=0;
  for(const d of pending){
   const matches=allRoles.filter(r=>r.name===d.name&&!r.managed);
   if(matches.length>1)throw Error("More than one role named "+d.name+"; leaving it unchanged.");
   let role=matches[0]||null;
   if(!role){
    let created=await discordApi(env,"/guilds/"+GUILD_ID+"/roles","POST",{name:d.name,permissions:"0",color:d.color,hoist:false,mentionable:false});
    for(let retry=0;created.status===429&&retry<3;retry++){
     await new Promise(resolve=>setTimeout(resolve,Math.max(500,Number(created.data?.retry_after||1)*1000)));
     created=await discordApi(env,"/guilds/"+GUILD_ID+"/roles","POST",{name:d.name,permissions:"0",color:d.color,hoist:false,mentionable:false});
    }
    if(created.status!==200||!created.data?.id)throw Error("Could not create "+d.name+" (HTTP "+created.status+"): "+String(created.data?.message||""));
    role=created.data;
    allRoles.push(role);
    made++;
    await new Promise(resolve=>setTimeout(resolve,450));
   }
   await env.DB.prepare("UPDATE roblox_achievement_role_catalog SET role_id=?,updated_at=? WHERE role_key=?").bind(String(role.id),new Date().toISOString(),d.key).run();
   if(made>=32)break;
  }
  const refreshed=await env.DB.prepare("SELECT COUNT(*) AS total,SUM(CASE WHEN role_id IS NOT NULL THEN 1 ELSE 0 END) AS completed FROM roblox_achievement_role_catalog").first();
  const complete=Number(refreshed?.completed||0),total=ROBLOX_MANAGED_ROLES.length;
  const status=complete===total?"ready":"running";
  await env.DB.prepare("UPDATE roblox_achievement_role_setup SET status=?,completed=?,total=?,lease_until=0,last_error=NULL,updated_at=? WHERE id=1").bind(status,complete,total,new Date().toISOString()).run();
  if(status==="ready")await cleanupLegacyNetWorthRoles(env,allRoles);
 }catch(e){
  await env.DB.prepare("UPDATE roblox_achievement_role_setup SET status='error',lease_until=?,last_error=?,updated_at=? WHERE id=1").bind(Date.now()+60000,String(e).slice(0,900),new Date().toISOString()).run();
  console.error("Roblox achievement roles",String(e));
 }
}
async function cleanupLegacyNetWorthRoles(env,roles){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_legacy_networth_cleanup(id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL DEFAULT 'pending',removed INTEGER NOT NULL DEFAULT 0,last_error TEXT,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO roblox_legacy_networth_cleanup(id,status,updated_at) VALUES(1,'pending',?)").bind(new Date().toISOString()).run();
 const state=await env.DB.prepare("SELECT status FROM roblox_legacy_networth_cleanup WHERE id=1").first();
 if(state?.status==="done")return;
 const targets=new Set();
 for(let m=100;m<=500;m+=25)targets.add(m);
 for(let m=550;m<=1000;m+=50)targets.add(m);
 for(const m of [1500,2000,5000,10000])targets.add(m);
 const normalize=s=>String(s||"").toLowerCase().replace(/,/g,"").replace(/million/g,"m").replace(/billion/g,"b").replace(/[^a-z0-9$]+/g," ").trim();
 const legacyNames=new Set(["millionaire","elite collector","treasure baron","storage mogul","wealthy elite","fortune hunter","diamond tycoon","vault master","syndicate tycoon","fortune legend","storage emperor","ultra wealthy","billionaire elite","billionaire","starter stash","growing stash","high roller","storage tycoon"]);
 const targetRole=role=>{
  const name=normalize(role.name);
  if(legacyNames.has(name))return true;
  if(!/(net\s*worth|networth|total\s*worth)/.test(name))return false;
  const values=[];
  for(const match of name.matchAll(/\$?\s*(\d+(?:\.\d+)?)\s*(m|b)\b/g)){
   const n=Number(match[1])*(match[2]==="b"?1000:1);
   if(Number.isFinite(n))values.push(n);
  }
  for(const match of name.matchAll(/\$?\s*(\d{1,3}(?:\d{3}){2,4})\b/g)){
   const n=Number(match[1]);
   if(Number.isFinite(n))values.push(n/1000000);
  }
  return values.some(v=>targets.has(v));
 };
 let removed=0;const failures=[];
 for(const role of roles){
  if(!role||role.managed||role.id===GUILD_ID||!targetRole(role))continue;
  const result=await discordApi(env,"/guilds/"+GUILD_ID+"/roles/"+role.id,"DELETE");
  if(result.status===204||result.status===404)removed++;
  else {
   failures.push(String(role.name)+" ["+String(role.id)+"] HTTP "+result.status+" at role position "+String(role.position??"unknown"));
   console.error("Legacy net-worth role cleanup",role.name,result.status);
  }
  await new Promise(resolve=>setTimeout(resolve,350));
 }
 const cleanupStatus=failures.length?"error":"done";
 await env.DB.prepare("UPDATE roblox_legacy_networth_cleanup SET status=?,removed=removed+?,last_error=?,updated_at=? WHERE id=1").bind(cleanupStatus,removed,failures.length?failures.join("; ").slice(0,900):null,new Date().toISOString()).run();
}

async function revokeDepartedMember(env,discordId){
 const rows=await env.DB.prepare("SELECT DISTINCT d.roblox_user_id FROM discord_key_issuance d JOIN member_keys m ON m.key_hash=d.key_hash WHERE d.discord_user_id=? AND d.guild_id=? AND m.revoked=0").bind(discordId,GUILD_ID).all();
 const result=await env.DB.prepare("UPDATE member_keys SET revoked=1 WHERE revoked=0 AND key_hash IN (SELECT key_hash FROM discord_key_issuance WHERE discord_user_id=? AND guild_id=?)").bind(discordId,GUILD_ID).run();
 for(const row of rows.results||[])await audit(env,"key_revoked_member_left",row.roblox_user_id);
 if(result.meta?.changes)await discordLog(env,"SECURITY_LOG_CHANNEL_ID","🚪 Member left Syndicate Hub Discord • <@"+discordId+"> • "+result.meta.changes+" key(s) automatically revoked.");
 return result.meta?.changes||0;
}
async function checkDepartedIssuances(env){
 const r=await env.DB.prepare("SELECT DISTINCT d.discord_user_id FROM discord_key_issuance d JOIN member_keys m ON m.key_hash=d.key_hash WHERE d.guild_id=? AND m.revoked=0 LIMIT 100").bind(GUILD_ID).all();
 for(const row of r.results||[]){
  try{
   const member=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+row.discord_user_id);
   if(member.status===404)await revokeDepartedMember(env,row.discord_user_id);
   else if(member.status!==200)console.error("membership lookup failed",member.status);
  }catch(e){console.error("membership check",e)}
 }
}

async function syncMemberRoles(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_member_roles(discord_user_id TEXT PRIMARY KEY,roblox_user_id TEXT NOT NULL,role_id TEXT NOT NULL,created_at TEXT NOT NULL)").run();
 const rows=await env.DB.prepare("SELECT discord_user_id,roblox_user_id,role_id FROM roblox_member_roles ORDER BY discord_user_id LIMIT 100").all();
 for(const x of rows.results||[]){
  try{
   const member=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+x.discord_user_id);
   if(member.status===404){
    const other=await env.DB.prepare("SELECT 1 FROM roblox_member_roles WHERE role_id=? AND discord_user_id<>? LIMIT 1").bind(x.role_id,x.discord_user_id).first();
    if(!other){
     const removed=await discordApi(env,"/guilds/"+GUILD_ID+"/roles/"+x.role_id,"DELETE");
     if(removed.status!==204&&removed.status!==404){console.error("role delete",removed.status);continue}
    }
    await env.DB.prepare("DELETE FROM roblox_member_roles WHERE discord_user_id=?").bind(x.discord_user_id).run();
   }
  }catch(e){console.error("member role sync",e)}
 }
}
async function backfillMemberRoles(env){
 const r=await env.DB.prepare("SELECT d.discord_user_id,d.roblox_user_id FROM discord_key_issuance d WHERE d.guild_id=? GROUP BY d.discord_user_id HAVING COUNT(DISTINCT d.roblox_user_id)=1 LIMIT 100").bind(GUILD_ID).all();
 for(const x of r.results||[]){
  try{await ensureMemberIdRole(env,x.discord_user_id,x.roblox_user_id)}catch(e){console.error("role backfill",x.discord_user_id,String(e))}
 }
}



const FREE_PANEL_CHANNEL="1564527144330334258";
const PLATFORM_CHANNEL = "1564527127276290098";
const PLATFORM_PANEL_REVISION = "platform-console-compact-v2";
const PLATFORM_CHOICES = Object.freeze([
 {key:"ios",name:"iOS",emoji:"🍎",color:0xB48AE0},
 {key:"android",name:"Android",emoji:"🤖",color:0x57C785},
 {key:"pc",name:"PC",emoji:"🖥️",color:0x6EA8FE},
 {key:"console",name:"Console",emoji:"🎮",color:0xA78BFA}
]);
function platformPayload() {
 return {allowed_mentions:{parse:[]},embeds:[{
  author:{name:"SYNDICATE HUB  /  COMMUNITY"},
  title:"💜 Choose Your Platform",
  description:PLATFORM_CHOICES.map(p=>p.emoji+" **"+p.name+"**").join("  ·  "),
  color:0x9966CC,
  footer:{text:"Shadow Syndicate • Community"}
 }],components:[{type:1,components:PLATFORM_CHOICES.map(p=>({
  type:2,style:2,label:p.name,emoji:{name:p.emoji},custom_id:"syndicate_platform_"+p.key
 }))}]};
}
async function platformDiscord(env,path,method="GET",body) {
 const r=await fetch("https://discord.com/api/v10"+path,{
  method,headers:{Authorization:"Bot "+env.DISCORD_BOT_TOKEN,...(body?{"Content-Type":"application/json"}:{})},
  ...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(10000)
 });
 const data=r.status===204?null:await r.json().catch(()=>null);
 if(!r.ok)throw Error("Platform roles Discord HTTP "+r.status+": "+String(data?.message||"Request failed"));
 return {status:r.status,data};
}
async function ensurePlatformPanel(env) {
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS platform_role_panel(channel_id TEXT PRIMARY KEY,message_id TEXT,role_map TEXT NOT NULL DEFAULT '{}',status TEXT NOT NULL DEFAULT 'pending',lease_until INTEGER NOT NULL DEFAULT 0,last_error TEXT,updated_at TEXT NOT NULL,revision TEXT NOT NULL DEFAULT '')").run();
 const columns=await env.DB.prepare("PRAGMA table_info(platform_role_panel)").all();
 if(!(columns.results||[]).some(c=>c.name==="revision")){
  try{await env.DB.prepare("ALTER TABLE platform_role_panel ADD COLUMN revision TEXT NOT NULL DEFAULT ''").run();}
  catch(e){if(!String(e).toLowerCase().includes("duplicate column"))throw e;}
 }
 await env.DB.prepare("INSERT OR IGNORE INTO platform_role_panel(channel_id,updated_at) VALUES(?,?)").bind(PLATFORM_CHANNEL,new Date().toISOString()).run();
 const claim=await env.DB.prepare("UPDATE platform_role_panel SET lease_until=? WHERE channel_id=? AND (status!='ready' OR revision!=?) AND lease_until<=?").bind(Date.now()+180000,PLATFORM_CHANNEL,PLATFORM_PANEL_REVISION,Date.now()).run();
 if(!claim.meta?.changes)return;
 try {
  const channel=(await platformDiscord(env,"/channels/"+PLATFORM_CHANNEL)).data;
  if(channel.guild_id!==GUILD_ID||![0,5].includes(channel.type))throw Error("Platform channel is not a text channel in this server.");
  const roles=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/roles")).data;
  const me=(await platformDiscord(env,"/users/@me")).data;
  const bot=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/members/"+me.id)).data;
  const botRoles=roles.filter(r=>bot.roles.includes(r.id));
  const botTop=Math.max(0,...botRoles.map(r=>r.position));
  const permissions=botRoles.reduce((bits,r)=>bits|BigInt(r.permissions||"0"),0n);
  if(!(permissions&8n)&&!(permissions&268435456n))throw Error("Bot needs Manage Roles.");
  const mapping={};
  for(const platform of PLATFORM_CHOICES) {
   const matches=roles.filter(r=>r.name.toLowerCase()===platform.name.toLowerCase());
   if(matches.length>1)throw Error("Multiple "+platform.name+" roles exist; cannot select one.");
   let role=matches[0];
   if(role&&(role.managed||BigInt(role.permissions||"0")!==0n||role.position>=botTop))throw Error(platform.name+" must be a permission-free role below the bot's highest role.");
   if(!role) {
    role=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/roles","POST",{
     name:platform.name,color:platform.color,permissions:"0",hoist:false,mentionable:false
    })).data;
   }
   mapping[platform.key]=role.id;
  }
  await env.DB.prepare("UPDATE platform_role_panel SET role_map=?,updated_at=? WHERE channel_id=?").bind(JSON.stringify(mapping),new Date().toISOString(),PLATFORM_CHANNEL).run();
  const prior=await env.DB.prepare("SELECT message_id FROM platform_role_panel WHERE channel_id=?").bind(PLATFORM_CHANNEL).first();
  let messageId=prior?.message_id;
  if(!messageId) {
   // Recover a prior panel if Discord accepted it before a database write failed.
   const recent=(await platformDiscord(env,"/channels/"+PLATFORM_CHANNEL+"/messages?limit=100")).data;
   const previous=recent.find(m=>m.author?.id===me.id&&m.components?.some(row=>row.components?.some(b=>b.custom_id==="syndicate_platform_ios")));
   if(previous)messageId=previous.id;
  }
  const payload=platformPayload();
  if(messageId)await platformDiscord(env,"/channels/"+PLATFORM_CHANNEL+"/messages/"+messageId,"PATCH",payload);
  else {
   const digest=await sha("platform-panel:"+GUILD_ID+":"+PLATFORM_CHANNEL);
   const message=await platformDiscord(env,"/channels/"+PLATFORM_CHANNEL+"/messages","POST",{
    ...payload,nonce:BigInt("0x"+digest.slice(0,18)).toString(),enforce_nonce:true
   });
   messageId=message.data.id;
  }
  const verified=(await platformDiscord(env,"/channels/"+PLATFORM_CHANNEL+"/messages/"+messageId)).data;
  const expectedButtons=payload.components[0].components;
  const actualButtons=(verified.components||[]).flatMap(row=>row.components||[]);
  if(verified.author?.id!==me.id||verified.embeds?.[0]?.title!==payload.embeds[0].title||verified.embeds?.[0]?.description!==payload.embeds[0].description||actualButtons.length!==expectedButtons.length||expectedButtons.some((button,index)=>actualButtons[index]?.custom_id!==button.custom_id))throw Error("Platform panel verification failed.");
  await env.DB.prepare("UPDATE platform_role_panel SET message_id=?,revision=?,status='ready',last_error=NULL,lease_until=0,updated_at=? WHERE channel_id=?").bind(messageId,PLATFORM_PANEL_REVISION,new Date().toISOString(),PLATFORM_CHANNEL).run();
 }catch(e){
  await env.DB.prepare("UPDATE platform_role_panel SET status='error',last_error=?,lease_until=?,updated_at=? WHERE channel_id=?").bind(String(e).slice(0,1000),Date.now()+60000,new Date().toISOString(),PLATFORM_CHANNEL).run();
  throw e;
 }
}
async function togglePlatformRole(i,env) {
 const platform=PLATFORM_CHOICES.find(p=>"syndicate_platform_"+p.key===i.data?.custom_id);
 if(!platform||i.guild_id!==GUILD_ID||i.channel_id!==PLATFORM_CHANNEL||!/^\d{15,22}$/.test(i.member?.user?.id||""))return reply("This platform button is not available here.");
 const panel=await env.DB.prepare("SELECT message_id,role_map,status FROM platform_role_panel WHERE channel_id=?").bind(PLATFORM_CHANNEL).first();
 if(panel?.status!=="ready"||panel.message_id!==i.message?.id)return reply("Please use the current platform role panel.");
 const roleId=JSON.parse(panel.role_map)[platform.key];
 if(!/^\d{15,22}$/.test(roleId||""))return reply("This platform role is not configured yet.");
 const lock=i.member.user.id+":"+roleId, ticket=crypto.randomUUID();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS platform_role_locks(lock_key TEXT PRIMARY KEY,ticket TEXT NOT NULL,expires_at INTEGER NOT NULL)").run();
 const claim=await env.DB.prepare("INSERT INTO platform_role_locks(lock_key,ticket,expires_at) VALUES(?,?,?) ON CONFLICT(lock_key) DO UPDATE SET ticket=excluded.ticket,expires_at=excluded.expires_at WHERE platform_role_locks.expires_at<=?").bind(lock,ticket,Date.now()+45000,Date.now()).run();
 if(!claim.meta?.changes)return reply("Your platform role is already being updated. Give it a moment.");
 try {
  const roles=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/roles")).data;
  const role=roles.find(r=>r.id===roleId);
  if(!role||role.managed||BigInt(role.permissions||"0")!==0n||role.name.toLowerCase()!==platform.name.toLowerCase())return reply("This platform role changed. Ask an administrator to check the panel.");
  const member=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/members/"+i.member.user.id)).data;
  const remove=member.roles.includes(roleId);
  await platformDiscord(env,"/guilds/"+GUILD_ID+"/members/"+i.member.user.id+"/roles/"+roleId,remove?"DELETE":"PUT");
  return reply(platform.emoji+" **"+platform.name+"** role "+(remove?"removed":"added")+". You can select multiple platforms.");
 }catch(e){
  console.error("platform role toggle",String(e));
  return reply("I couldn't update that role. Please try again; if it continues, an administrator should check my Manage Roles permission and role position.");
 }finally{
  await env.DB.prepare("DELETE FROM platform_role_locks WHERE lock_key=? AND ticket=?").bind(lock,ticket).run();
 }
}


const VIP_ROLE_ID = "1563210797780303983";
const BETA_HUB_CATEGORY_ID = "1563112370950246440";
const hasVipAccess = i => i.guild_id===GUILD_ID &&
 (isAdmin(i)||Array.isArray(i.member?.roles)&&i.member.roles.includes(VIP_ROLE_ID));

const MANAGE_MESSAGES_PERMISSION = 8192n;
const MANAGE_ROLES_PERMISSION = 268435456n;
const hasManageRoles = i => {
 const permissions=BigInt(i.member?.permissions||"0");
 return i.guild_id===GUILD_ID&&(isAdmin(i)||(permissions&MANAGE_ROLES_PERMISSION)!==0n);
};
const hasManageMessages = i => {
 const permissions=BigInt(i.member?.permissions||"0");
 return i.guild_id===GUILD_ID && ((permissions&8n)!==0n || (permissions&MANAGE_MESSAGES_PERMISSION)!==0n);
};
const interactionOptions = i => {
 const options=i.data?.options||[];
 return options.find(option=>option.type===1)?.options||options;
};
const interactionOption = (i,name) => interactionOptions(i).find(option=>option.name===name);
function purgeMessageTimestamp(message) {
 const parsed=Date.parse(message?.timestamp||"");
 if(Number.isFinite(parsed))return parsed;
 try{return Number((BigInt(String(message.id))>>22n)+1420070400000n)}catch{return 0}
}
async function verifyPurgeCommand(env){
 const revision="purge-multi-user-v1",now=Date.now();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS purge_command_state(id INTEGER PRIMARY KEY CHECK(id=1),revision TEXT NOT NULL DEFAULT '',checked_at INTEGER NOT NULL DEFAULT 0,lease_until INTEGER NOT NULL DEFAULT 0,details TEXT,last_error TEXT)").run();
 const claim=await env.DB.prepare("INSERT INTO purge_command_state(id,lease_until) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET lease_until=excluded.lease_until WHERE (revision<>? OR checked_at<=?) AND lease_until<=?").bind(now+120000,revision,now-3600000,now).run();
 if(!claim.meta.changes)return;
 const definition=PURGE_COMMAND;
 const matches=c=>c?.name===definition.name&&c.type===1&&c.description===definition.description
  &&c.default_member_permissions===definition.default_member_permissions&&c.options?.length===definition.options.length
  &&definition.options.every((o,n)=>Object.entries(o).every(([k,v])=>k==="required"?Boolean(c.options[n]?.[k])===v:c.options[n]?.[k]===v));
 try{
  const base="/applications/"+APPLICATION_ID, verified=[];
  for(const [scope,path] of [["global",base+"/commands"],["guild",base+"/guilds/"+GUILD_ID+"/commands"]]){
   const listed=await discordApi(env,path);
   if(listed.status!==200||!Array.isArray(listed.data))throw Error("Purge command lookup HTTP "+listed.status);
   let command=listed.data.find(c=>c.name===definition.name&&c.type===1);
   if(!command&&scope==="global")continue;
   if(!matches(command)){
    const changed=await discordApi(env,path+(command?"/"+command.id:""),command?"PATCH":"POST",definition);
    if(![200,201].includes(changed.status)||!matches(changed.data))throw Error("Purge registration HTTP "+changed.status);
    command=changed.data;
   }
   const readback=await discordApi(env,path+"/"+command.id);
   if(readback.status!==200||!matches(readback.data))throw Error("Purge command readback failed");
   verified.push({scope,command_id:command.id,user_options:10});
  }
  await env.DB.prepare("UPDATE purge_command_state SET revision=?,checked_at=?,lease_until=0,details=?,last_error=NULL WHERE id=1").bind(revision,Date.now(),JSON.stringify(verified)).run();
 }catch(e){
  await env.DB.prepare("UPDATE purge_command_state SET lease_until=?,last_error=? WHERE id=1").bind(Date.now()+60000,String(e).slice(0,500)).run();
  throw e;
 }
}

async function purgeDiscord(env,path,method="GET",body) {
 for(let attempt=0;attempt<3;attempt++){
  const result=await discordApi(env,path,method,body);
  if(result.status!==429||attempt===2)return result;
  const retry=Number(result.data?.retry_after);
  await new Promise(resolve=>setTimeout(resolve,Math.min(5000,Math.max(250,Number.isFinite(retry)?retry*1000:1000))));
 }
}
async function purgeMessages(i,env) {
 if(!hasManageMessages(i))return reply("⛔ You need Manage Messages permission to use /purge.");
 const amount=Number(interactionOption(i,"amount")?.value);
 if(!Number.isInteger(amount)||amount<1||amount>100)return reply("Choose a purge amount from 1 to 100.");
 const userOptions=interactionOptions(i).filter(option=>/^user(?:[2-9]|10)?$/.test(option.name));
 if(userOptions.some(option=>option.type!==6||!isUserId(option.value)))return reply("One of the selected users could not be resolved. Select users from the command's member fields.");
 const userIds=new Set(userOptions.map(option=>option.value));
 const userMentions=[...userIds].map(id=>"<@"+id+">").join(", ");
 const channelId=String(i.channel_id||"");
 if(!isUserId(channelId))return reply("This command can only run inside a Discord text channel.");
 const selected=[];
 let before="";
 const pages=userIds.size?20:1;
 for(let page=0;page<pages&&selected.length<amount;page++){
  const query="/channels/"+channelId+"/messages?limit=100"+(before?"&before="+encodeURIComponent(before):"");
  const result=await purgeDiscord(env,query);
  if(result.status!==200||!Array.isArray(result.data))return reply("I couldn't read this channel's messages. Check my View Channel and Read Message History permissions.");
  const batch=result.data;
  if(!batch.length)break;
  for(const message of batch){
   if(!userIds.size||userIds.has(message.author?.id))selected.push(message);
   if(selected.length>=amount)break;
  }
  before=batch[batch.length-1]?.id||"";
  if(batch.length<100)break;
 }
 if(!selected.length)return reply(userIds.size?"No messages from "+userMentions+" were found in the recent history I scanned.":"There were no messages to purge in this channel.");
 const cutoff=Date.now()-14*24*60*60*1000;
 const recent=[],individual=[];
 for(const message of selected){
  if(purgeMessageTimestamp(message)>=cutoff)recent.push(message);
  else individual.push(message);
 }
 let deleted=0,failed=0;
 const deleteIndividually=async message=>{
  const result=await purgeDiscord(env,"/channels/"+channelId+"/messages/"+message.id,"DELETE");
  if(result.status===204||result.status===200){deleted++;return}
  failed++;
 };
 for(let index=0;index<recent.length;index+=100){
  const chunk=recent.slice(index,index+100);
  if(chunk.length<2){
   for(const message of chunk)await deleteIndividually(message);
   continue;
  }
  const result=await purgeDiscord(env,"/channels/"+channelId+"/messages/bulk-delete","POST",{messages:chunk.map(message=>message.id)});
  if(result.status===204||result.status===200)deleted+=chunk.length;
  else for(const message of chunk)await deleteIndividually(message);
 }
 for(const message of individual)await deleteIndividually(message);
 const scope=userIds.size?" from "+userMentions:"";
 const suffix=failed?" "+failed+" message(s) could not be deleted; check my Manage Messages permission.":"";
 return reply("🧹 Deleted **"+deleted+"** message"+(deleted===1?"":"s")+scope+"."+suffix);
}

function autocompleteResponse(choices=[]){
 return new Response(JSON.stringify({type:8,data:{choices}}),{headers:{"content-type":"application/json"}});
}
async function roleAssignmentContext(env){
 const roles=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/roles")).data;
 const me=(await platformDiscord(env,"/users/@me")).data;
 const member=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/members/"+me.id)).data;
 const positions=new Map(roles.map(role=>[role.id,Number(role.position)||0]));
 const botPosition=Math.max(0,...(member.roles||[]).map(id=>positions.get(id)||0));
 return {roles,botPosition};
}
async function roleAutocomplete(i,env){
 if(!hasManageRoles(i))return autocompleteResponse();
 try{
  const options=interactionOptions(i),focused=options.find(option=>option.focused),query=String(focused?.value||"").toLowerCase();
  const {roles,botPosition}=await roleAssignmentContext(env);
  const choices=roles.filter(role=>role.id!==GUILD_ID&&!role.managed&&Number(role.position)<botPosition
   &&(BigInt(role.permissions||"0")&8n)===0n
   &&String(role.name||"").toLowerCase().includes(query))
   .sort((a,b)=>(Number(b.position)||0)-(Number(a.position)||0)||a.name.localeCompare(b.name))
   .slice(0,25).map(role=>({name:String(role.name).slice(0,100),value:role.id}));
  return autocompleteResponse(choices);
 }catch(e){console.error("role autocomplete",String(e));return autocompleteResponse();}
}
async function addRoleToMember(i,env){
 if(!hasManageRoles(i))return reply("⛔ You need Manage Roles permission to use /role add.");
 const memberId=String(interactionOption(i,"member")?.value||"");
 const roleId=String(interactionOption(i,"role")?.value||"");
 if(!isUserId(memberId)||!isUserId(roleId))return reply("Choose a server member and a role from the lists.");
 let context;
 try{context=await roleAssignmentContext(env)}catch(e){console.error("role assignment setup",String(e));return reply("I couldn't load the available roles. Check that I have Manage Roles permission.");}
 const role=context.roles.find(item=>item.id===roleId);
 if(!role)return reply("That role is no longer available. Run /role add again and select a role from the list.");
 if(role.id===GUILD_ID||role.managed||(BigInt(role.permissions||"0")&8n)!==0n||Number(role.position)>=context.botPosition)
  return reply("I can't assign that role. Choose an unmanaged, non-administrator role below my highest role.");
 const target=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+memberId);
 if(target.status!==200)return reply("That member isn't currently in this server.");
 const assigned=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+memberId+"/roles/"+roleId,"PUT");
 if(assigned.status!==204)return reply("I couldn't assign that role. Check that I have Manage Roles permission and that my role is above it.");
 return reply("✅ Added <@&"+roleId+"> to <@"+memberId+">.");
}
async function removeRoleFromMember(i,env){
 if(!hasManageRoles(i))return reply("⛔ You need Manage Roles permission to use /role remove.");
 const memberId=String(interactionOption(i,"member")?.value||"");
 const roleId=String(interactionOption(i,"role")?.value||"");
 if(!isUserId(memberId)||!isUserId(roleId))return reply("Choose a server member and a role from the lists.");
 let context;
 try{context=await roleAssignmentContext(env)}catch(e){console.error("role removal setup",String(e));return reply("I couldn't load the available roles. Check that I have Manage Roles permission.");}
 const role=context.roles.find(item=>item.id===roleId);
 if(!role)return reply("That role is no longer available. Run /role remove again and select a role from the list.");
 if(role.id===GUILD_ID||role.managed||(BigInt(role.permissions||"0")&8n)===8n||Number(role.position)>=context.botPosition)
  return reply("I can't remove that role. Choose an unmanaged, non-administrator role below my highest role.");
 const target=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+memberId);
 if(target.status!==200)return reply("That member isn't currently in this server.");
 if(!Array.isArray(target.data?.roles)||!target.data.roles.includes(roleId))return reply("That member doesn't have this role.");
 const removed=await discordApi(env,"/guilds/"+GUILD_ID+"/members/"+memberId+"/roles/"+roleId,"DELETE");
 if(removed.status!==204)return reply("I couldn't remove that role. Check that I have Manage Roles permission and that my role is above it.");
 return reply("✅ Removed <@&"+roleId+"> from <@"+memberId+">.");
}

function needsBetaAccess(i) {
 if(i.type===2)return i.data?.name==="getkey";
 if(i.type===5)return i.data?.custom_id==="syndicate_key_modal";
 return i.type===3&&["syndicate_generate_key","syndicate_get_script","syndicate_revoke_own_key","syndicate_confirm_self_revoke"].includes(i.data?.custom_id);
}
function betaOverwrites(channel,roles,botId) {
 const VIEW=1024n;
 const allowedRoles=new Set(roles.filter(r=>r.tags?.bot_id||(BigInt(r.permissions||"0")&8n)!==0n).map(r=>r.id));
 allowedRoles.add(VIP_ROLE_ID);
 const overwrites=(channel.permission_overwrites||[]).filter(o=>o.id!==RETIRED_PREMIUM_ROLE_ID).map(o=>({...o,allow:String(o.allow||"0"),deny:String(o.deny||"0")}));
 for(const o of overwrites){
  if(o.id===GUILD_ID&&o.type===0){o.allow=String(BigInt(o.allow)&~VIEW);o.deny=String(BigInt(o.deny)|VIEW);}
  else if(o.type===0&&allowedRoles.has(o.id)||o.type===1&&o.id===botId){o.allow=String(BigInt(o.allow)|VIEW);o.deny=String(BigInt(o.deny)&~VIEW);}
  else {
   o.allow=String(BigInt(o.allow)&~VIEW);
   // Individual overrides must not bypass VIP or block an otherwise eligible VIP.
   if(o.type===1)o.deny=String(BigInt(o.deny)&~VIEW);
  }
 }
 if(!overwrites.some(o=>o.type===0&&o.id===GUILD_ID))overwrites.push({id:GUILD_ID,type:0,allow:"0",deny:"1024"});
 if(!overwrites.some(o=>o.type===0&&o.id===VIP_ROLE_ID))overwrites.push({id:VIP_ROLE_ID,type:0,allow:"1024",deny:"0"});
 if(!overwrites.some(o=>o.type===1&&o.id===botId))overwrites.push({id:botId,type:1,allow:"1024",deny:"0"});
 return overwrites;
}
function verifyVipVisibility(channel,roles,botId){
 const overwrites=channel.permission_overwrites||[];
 const everyone=overwrites.find(o=>o.id===GUILD_ID&&o.type===0);
 const vip=overwrites.find(o=>o.id===VIP_ROLE_ID&&o.type===0);
 if(!(BigInt(everyone?.deny||"0")&1024n)||(BigInt(everyone?.allow||"0")&1024n)
  ||!(BigInt(vip?.allow||"0")&1024n)||(BigInt(vip?.deny||"0")&1024n))throw Error("VIP visibility not confirmed for "+channel.id);
 const expected=betaOverwrites(channel,roles,botId);
 if(overwrites.some(o=>{
  const e=expected.find(x=>x.id===o.id&&x.type===o.type);
  return !e||e.allow!==String(o.allow||"0")||e.deny!==String(o.deny||"0");
 }))throw Error("Conflicting channel visibility for "+channel.id);
}
async function ensureBetaHubAccess(env) {
 const revision="vip-hub-access-v3-retire-premium";
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS beta_hub_access(id INTEGER PRIMARY KEY CHECK(id=1),revision TEXT NOT NULL,status TEXT NOT NULL,backup TEXT,details TEXT,last_error TEXT,lease_until INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO beta_hub_access(id,revision,status,updated_at) VALUES(1,?,'pending',?)").bind(revision,new Date().toISOString()).run();
 const claim=await env.DB.prepare("UPDATE beta_hub_access SET lease_until=? WHERE id=1 AND (revision!=? OR status!='ready') AND lease_until<=?").bind(Date.now()+180000,revision,Date.now()).run();
 if(!claim.meta?.changes)return;
 try {
  const roles=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/roles")).data;
  const vip=roles.find(r=>r.id===VIP_ROLE_ID);
  if(!vip||vip.managed||vip.name.toLowerCase()!=="vip")throw Error("VIP role could not be verified.");
  const premium=roles.find(r=>r.id===RETIRED_PREMIUM_ROLE_ID);
  if(premium&&(premium.managed||!/^premium$/i.test(premium.name.trim())))throw Error("Premium role identity mismatch.");
  const me=(await platformDiscord(env,"/users/@me")).data;
  if(me.id!==APPLICATION_ID)throw Error("Bot identity mismatch.");
  const channels=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/channels")).data;
  const category=channels.find(c=>c.id===BETA_HUB_CATEGORY_ID);
  if(!category||category.type!==4||!category.name.toLowerCase().includes("syndicate"))throw Error("Syndicate Hub category could not be verified.");
  if(!channels.some(c=>c.id==="1563145457910153319"&&c.parent_id===category.id))throw Error("Script channel is not in the expected category.");
  const affected=channels.filter(c=>c.id===category.id||c.parent_id===category.id);
  await env.DB.prepare("UPDATE beta_hub_access SET backup=COALESCE(backup,?),updated_at=? WHERE id=1").bind(JSON.stringify({channels:affected,premium_role:premium||null}),new Date().toISOString()).run();
  for(const channel of affected) {
   const overwrites=betaOverwrites(channel,roles,me.id);
   const changed=(await platformDiscord(env,"/channels/"+channel.id,"PATCH",{permission_overwrites:overwrites})).data;
   if(changed.id!==channel.id)throw Error("Channel update identity mismatch.");
   verifyVipVisibility(changed,roles,me.id);
  }
  // Read every channel back before removing the old role, including unsynced children.
  const verified=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/channels")).data;
  for(const channel of affected){
   const found=verified.find(c=>c.id===channel.id);
   if(!found||found.parent_id!==channel.parent_id)throw Error("Channel changed during VIP migration.");
   verifyVipVisibility(found,roles,me.id);
  }
  const latestChildren=verified.filter(c=>c.id===category.id||c.parent_id===category.id);
  if(latestChildren.length!==affected.length)throw Error("Category changed during VIP migration.");
  if(premium){
   const deleted=await discordApi(env,"/guilds/"+GUILD_ID+"/roles/"+RETIRED_PREMIUM_ROLE_ID,"DELETE");
   if(deleted.status!==204&&!(deleted.status===404&&deleted.data?.code===10011))throw Error("Premium role deletion HTTP "+deleted.status);
  }
  const remainingRoles=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/roles")).data;
  if(remainingRoles.some(r=>r.id===RETIRED_PREMIUM_ROLE_ID)||!remainingRoles.some(r=>r.id===VIP_ROLE_ID))throw Error("Role removal not confirmed.");
  const details={vip_role_id:vip.id,premium_role_removed:true,visibility_verified:true,channels:affected.map(c=>({id:c.id,name:c.name}))};
  await env.DB.prepare("UPDATE beta_hub_access SET revision=?,status='ready',details=?,last_error=NULL,lease_until=0,updated_at=? WHERE id=1").bind(revision,JSON.stringify(details),new Date().toISOString()).run();
 }catch(e){
  await env.DB.prepare("UPDATE beta_hub_access SET status='error',last_error=?,lease_until=?,updated_at=? WHERE id=1").bind(String(e).slice(0,1500),Date.now()+60000,new Date().toISOString()).run();
  throw e;
 }
}


const RETIRED_PURCHASE_COMMANDS = ["close","payment","verified"];

async function retirePurchaseChannels(env){
 const channelsPath="/guilds/"+GUILD_ID+"/channels";
 const channels=(await platformDiscord(env,channelsPath)).data;
 if(!Array.isArray(channels))throw Error("Discord channel list unavailable");
 const retained=channels.find(c=>c.id==="1563145457910153319");
 if(!retained||retained.type!==0)throw Error("Retained script channel unavailable");
 const old=channels.find(c=>c.id===FREE_PANEL_CHANNEL);
 const ids=new Set();
 if(old){
  if(old.type!==0||old.name!=="📜・script")throw Error("24-hour channel identity mismatch");
  const message=(await platformDiscord(env,"/channels/"+old.id+"/messages/1564527611982512222")).data;
  if(message?.author?.id!==APPLICATION_ID||!message.components?.some(row=>row.components?.some(c=>c.custom_id==="syndicate_free_generate")))throw Error("24-hour panel identity mismatch");
  ids.add(old.id);
 }
 const legacyTables=new Set((await env.DB.prepare("SELECT name FROM sqlite_master WHERE type='table'").all()).results.map(t=>t.name));
 const tickets=legacyTables.has("premium_support_tickets")?(await env.DB.prepare("SELECT channel_id,discord_user_id FROM premium_support_tickets").all()).results:[];
 const registered=new Map(tickets.map(t=>[t.channel_id,t.discord_user_id]));
 for(const c of channels){
  const owner=/^Private premium access request for Discord user ([0-9]{15,20})$/.exec(c.topic||"")?.[1];
  if(!registered.has(c.id)&&!owner)continue;
  if(!owner||c.type!==0||c.id===retained.id||c.id===STAFF_TICKET_PANEL_CHANNEL_ID||(registered.has(c.id)&&registered.get(c.id)!==owner))throw Error("Ticket identity mismatch "+c.id);
  if(!registered.has(c.id)&&!(/^(closed-)?premium-/.test(c.name)))continue;
  if(legacyTables.has("staff_support_tickets")&&await env.DB.prepare("SELECT 1 FROM staff_support_tickets WHERE channel_id=?").bind(c.id).first())throw Error("Conflicting staff ticket "+c.id);
  ids.add(c.id);
 }
 for(const id of ids){
  const result=await discordApi(env,"/channels/"+id,"DELETE");
  if(!(result.status===200&&result.data?.id===id)&&result.status!==204&&!(result.status===404&&result.data?.code===10003))throw Error("Removing retired channel "+id+" HTTP "+result.status);
 }
 const remaining=(await platformDiscord(env,channelsPath)).data;
 if(!Array.isArray(remaining)||!remaining.some(c=>c.id===retained.id)||remaining.some(c=>ids.has(c.id)||registered.has(c.id)||c.id===FREE_PANEL_CHANNEL))throw Error("Channel removal not confirmed");
 const cleanup=["premium_support_tickets","premium_ticket_locks","syndicate_free_panel","syndicate_free_panel_layout"].filter(table=>legacyTables.has(table));
 if(cleanup.length)await env.DB.batch(cleanup.map(table=>env.DB.prepare("DELETE FROM "+table)));
 return {retained:retained.id,retired_channels_verified:true,prior_ticket_records:tickets.length};
}

async function retirePurchaseFlow(env){
 const revision="purchase-flow-retired-v1", now=Date.now();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS purchase_retirement(id INTEGER PRIMARY KEY,revision TEXT NOT NULL,lease_until INTEGER NOT NULL DEFAULT 0,details TEXT,last_error TEXT)").run();
 const claim=await env.DB.prepare("INSERT INTO purchase_retirement(id,revision,lease_until) VALUES(1,'',?) ON CONFLICT(id) DO UPDATE SET lease_until=excluded.lease_until WHERE revision<>? AND lease_until<=?").bind(now+120000,revision,now).run();
 if(!claim.meta.changes)return;
 try{
  const path="/applications/"+APPLICATION_ID;
  for(const scope of [path+"/commands",path+"/guilds/"+GUILD_ID+"/commands"]){
   const listed=(await platformDiscord(env,scope)).data;
   for(const c of listed.filter(c=>c.type===1&&RETIRED_PURCHASE_COMMANDS.includes(c.name)))await platformDiscord(env,scope+"/"+c.id,"DELETE");
   if(scope.endsWith("/guilds/"+GUILD_ID+"/commands")){
    for(const command of [PURGE_COMMAND,ROLE_COMMAND,LINK_ROBLOX_COMMAND,UNLINK_ROBLOX_COMMAND,ADMIN_LINK_ROBLOX_COMMAND,BIRTHDAY_COMMAND]){
     if(!listed.some(existing=>existing.type===1&&existing.name===command.name))await platformDiscord(env,scope,"POST",command);
    }
   }
   const verified=(await platformDiscord(env,scope)).data;
   if(verified.some(c=>c.type===1&&RETIRED_PURCHASE_COMMANDS.includes(c.name)))throw Error("Purchase command still registered");
  }
  const details=await retirePurchaseChannels(env);
  await env.DB.prepare("UPDATE purchase_retirement SET revision=?,lease_until=0,details=?,last_error=NULL WHERE id=1").bind(revision,JSON.stringify(details)).run();
 }catch(e){
  await env.DB.prepare("UPDATE purchase_retirement SET lease_until=?,last_error=? WHERE id=1").bind(Date.now()+60000,String(e).slice(0,400)).run();
  throw e;
 }
}
async function maintainCommunitySetup(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_setup(id INTEGER PRIMARY KEY CHECK(id=1),revision TEXT NOT NULL,status TEXT NOT NULL,details TEXT,last_error TEXT,updated_at TEXT NOT NULL)").run();
 const revision="welcome-channel-bot-join-and-stickers-v4";
 const saved=await env.DB.prepare("SELECT revision,status FROM community_setup WHERE id=1").first();
 if(saved?.revision===revision&&saved.status==="ready")return;
 const previouslyReady=saved?.status==="ready";
 const channels=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
 if(channels.status!==200||!Array.isArray(channels.data))throw Error("Could not load server channels: "+channels.status);
 const normalize=name=>String(name||"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
 const welcomes=channels.data.filter(c=>[0,5].includes(c.type)&&(String(c.id)===WELCOME_CHANNEL_ID||normalize(c.name)==="welcome"));
 const introductions=channels.data.filter(c=>[0,5].includes(c.type)&&normalize(c.name)==="introductions");
 if(welcomes.length!==1)throw Error("Expected one welcome channel; found "+welcomes.length);
 if(introductions.length!==1)throw Error("Expected one introductions channel; found "+introductions.length);
 const guild=await discordApi(env,"/guilds/"+GUILD_ID+"?with_counts=false");
 if(guild.status!==200)throw Error("Could not read server settings: "+guild.status);
 const suppressJoin=Number(guild.data.system_channel_flags||0)|1;
 if(guild.data.system_channel_id!==welcomes[0].id||Number(guild.data.system_channel_flags||0)!==suppressJoin){
  const changed=await discordApi(env,"/guilds/"+GUILD_ID,"PATCH",{system_channel_id:welcomes[0].id,system_channel_flags:suppressJoin});
  if(changed.status!==200||changed.data?.system_channel_id!==welcomes[0].id||((Number(changed.data?.system_channel_flags||0)&1)===0))throw Error("Could not suppress native join notice for #welcome: "+changed.status);
 }
 const club=channels.data.filter(c=>[0,5].includes(c.type)&&normalize(c.name)==="club-members");
 if(club.length>1)throw Error("More than one club members channel matched; leaving them untouched.");
 if(!previouslyReady&&club.length===1){
  const removed=await discordApi(env,"/channels/"+club[0].id,"DELETE");
  if(removed.status!==204)throw Error("Could not delete the club members channel: "+removed.status);
 }
 const details={welcome_channel_id:welcomes[0].id,introductions_channel_id:introductions[0].id,join_notices:"native_suppressed_custom_bot_welcome",deleted_club_channel_id:!previouslyReady?club[0]?.id||null:null};
 await env.DB.prepare("INSERT INTO community_setup(id,revision,status,details,last_error,updated_at) VALUES(1,?,'ready',?,NULL,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,status='ready',details=excluded.details,last_error=NULL,updated_at=excluded.updated_at").bind(revision,JSON.stringify(details),new Date().toISOString()).run();
}

const SCRIPT_RELEASE_CHANNEL="1576468830811848865";
const RELEASE_AUDIENCE="syndicate-release-notifications";
async function ensureScriptReleaseTable(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS script_release_feed(version TEXT PRIMARY KEY,previous TEXT NOT NULL,summary TEXT NOT NULL,commit_sha TEXT NOT NULL,created_at TEXT NOT NULL,message_id TEXT)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO script_release_feed(version,previous,summary,commit_sha,created_at) VALUES('6.20','6.19','Improved Auto Harvest.','4f6e86bf9bc96840b4a6663d047a6bbf7be91726',?)").bind(new Date().toISOString()).run();
}
async function maintainScriptReleaseFeed(env){
 await ensureScriptReleaseTable(env);
 const path="/channels/"+SCRIPT_RELEASE_CHANNEL;
 const ch=await discordApi(env,path);
 if(ch.status!==200||String(ch.data?.guild_id)!==String(GUILD_ID)||![0,5].includes(ch.data?.type))throw Error("Release channel lookup HTTP "+ch.status);
 if(ch.data.name!=="📜・script-updates"){
  const updated=await discordApi(env,path,"PATCH",{name:"📜・script-updates"});
  if(updated.status!==200)throw Error("Release channel rename HTTP "+updated.status);
 }
 const rows=await env.DB.prepare("SELECT * FROM script_release_feed WHERE message_id IS NULL ORDER BY created_at LIMIT 10").all();
 for(const row of rows.results||[]){
  const recent=await discordApi(env,path+"/messages?limit=50");
  if(recent.status!==200)throw Error("Release history HTTP "+recent.status);
  const title="Syndicate Hub • v"+row.previous+" → v"+row.version;
  const existing=recent.data.find(m=>m.author?.id===APPLICATION_ID&&m.embeds?.some(e=>e.title===title));
  let id=existing?.id;
  if(!id){
   const sent=await discordApi(env,path+"/messages","POST",{embeds:[{title,description:row.summary,color:0x8555D9}],allowed_mentions:{parse:[]},nonce:"release-"+row.version,enforce_nonce:true});
   if(![200,201].includes(sent.status)||!sent.data?.id)throw Error("Release post HTTP "+sent.status);
   id=sent.data.id;
  }
  await env.DB.prepare("UPDATE script_release_feed SET message_id=? WHERE version=?").bind(String(id),row.version).run();
 }
}
async function verifyReleaseWorkflow(req){
 try{
  const token=(req.headers.get("authorization")||"").replace(/^Bearer /,"");
  const parts=token.split(".");if(parts.length!==3||token.length>20000)return null;
  const parse=p=>JSON.parse(new TextDecoder().decode(decodeBase64Url(p)));
  const header=parse(parts[0]),claims=parse(parts[1]),now=Math.floor(Date.now()/1000);
  if(header.alg!=="RS256"||typeof header.kid!=="string"||claims.iss!=="https://token.actions.githubusercontent.com"||claims.aud!==RELEASE_AUDIENCE||String(claims.repository_id)!=="1430686359"||claims.repository!=="ThatOneThing91/Syndicate-Hub"||claims.ref!=="refs/heads/main"||claims.workflow_ref!=="ThatOneThing91/Syndicate-Hub/.github/workflows/script-release.yml@refs/heads/main"||claims.event_name!=="push"||!Number.isFinite(claims.exp)||claims.exp<=now||!Number.isFinite(claims.nbf)||claims.nbf>now+30)return null;
  const response=await fetch("https://token.actions.githubusercontent.com/.well-known/jwks",{signal:AbortSignal.timeout(5000)});
  if(!response.ok)return null;
  const jwk=(await response.json()).keys.find(k=>k.kid===header.kid&&k.kty==="RSA");
  if(!jwk)return null;
  const key=await crypto.subtle.importKey("jwk",jwk,{name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"},false,["verify"]);
  if(!await crypto.subtle.verify("RSASSA-PKCS1-v1_5",key,decodeBase64Url(parts[2]),new TextEncoder().encode(parts[0]+"."+parts[1])))return null;
  return claims;
 }catch{return null}
}
async function acceptScriptRelease(req,env,ctx){
 const claims=await verifyReleaseWorkflow(req);
 if(!claims)return new Response("Unauthorized",{status:401});
 let body;try{body=await req.json()}catch{return new Response("Invalid JSON",{status:400})}
 const v=String(body.version||""),previous=String(body.previous||""),summary=String(body.summary||"").trim();
 if(!/^\d+\.\d+(?:\.\d+)?$/.test(v)||!/^\d+\.\d+(?:\.\d+)?$/.test(previous)||v===previous||!summary||summary.length>300||body.commit!==claims.sha||!/^[a-f0-9]{40}$/.test(String(body.commit)))return new Response("Invalid release",{status:400});
 await ensureScriptReleaseTable(env);
 await env.DB.prepare("INSERT OR IGNORE INTO script_release_feed(version,previous,summary,commit_sha,created_at) VALUES(?,?,?,?,?)").bind(v,previous,summary,body.commit,new Date().toISOString()).run();
 ctx.waitUntil(maintainScriptReleaseFeed(env).catch(e=>console.error("script release feed",String(e))));
 return new Response("Accepted",{status:202});
}

async function cleanupUnwantedReleaseMessage(env){
 const releaseId="5.89";
 const commitSha="ac3fd75b08843dec87b7bf33c735d4c1d7cc2e9d";
 const channelId="1564527153108750366";
 const messageId="1571830482025447560";
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS script_announcement_cleanup(id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL,last_error TEXT,updated_at TEXT NOT NULL)").run();
 const prior=await env.DB.prepare("SELECT status FROM script_announcement_cleanup WHERE id=1").first();
 if(prior?.status==="completed")return;
 try{
  const row=await env.DB.prepare("SELECT commit_sha,message_id FROM script_update_announcements WHERE release_id=?").bind(releaseId).first();
  if(!row||row.commit_sha!==commitSha||row.message_id!==messageId)throw Error("Unexpected release announcement record");
  const channel=await discordApi(env,"/channels/"+channelId);
  if(channel.status!==200||channel.data.guild_id!==GUILD_ID)throw Error("Features channel unavailable or wrong server");
  const message=await discordApi(env,"/channels/"+channelId+"/messages/"+messageId);
  if(message.status===200){
   const footer=String(message.data.embeds?.[0]?.footer?.text||"");
   if(message.data.author?.id!==APPLICATION_ID||!footer.includes(releaseId)||!footer.includes(commitSha.slice(0,7)))throw Error("Release message identity did not match");
   const removed=await discordApi(env,"/channels/"+channelId+"/messages/"+messageId,"DELETE");
   if(removed.status!==200&&removed.status!==204)throw Error("Release message deletion failed: "+removed.status);
  }else if(message.status!==404)throw Error("Release message lookup failed: "+message.status);
  const verified=await discordApi(env,"/channels/"+channelId+"/messages/"+messageId);
  if(verified.status!==404)throw Error("Release message deletion was not confirmed");
  const stamp=new Date().toISOString();
  await env.DB.prepare("INSERT INTO script_announcement_cleanup(id,status,last_error,updated_at) VALUES(1,'completed',NULL,?) ON CONFLICT(id) DO UPDATE SET status='completed',last_error=NULL,updated_at=excluded.updated_at").bind(stamp).run();
  await env.DB.prepare("UPDATE script_update_announcements SET last_error=?,lease_until=0 WHERE release_id=? AND commit_sha=?").bind("Removed at user request; individual release posts disabled.",releaseId,commitSha).run();
 }catch(e){
  await env.DB.prepare("INSERT INTO script_announcement_cleanup(id,status,last_error,updated_at) VALUES(1,'error',?,?) ON CONFLICT(id) DO UPDATE SET status='error',last_error=excluded.last_error,updated_at=excluded.updated_at").bind(String(e).slice(0,1000),new Date().toISOString()).run();
  throw e;
 }
}
async function maintainFeatureChannel(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS feature_channel_maintenance(id INTEGER PRIMARY KEY CHECK(id=1),snapshot TEXT,status TEXT NOT NULL,details TEXT,last_error TEXT,updated_at TEXT NOT NULL)").run();
 const state=await env.DB.prepare("SELECT snapshot,status,details FROM feature_channel_maintenance WHERE id=1").first();
 const revision="features-vip-access-no-premium-v4";
 if(state?.status==="completed"&&JSON.parse(state.details||"{}").revision===revision)return;
 if(!state?.snapshot)throw Error("Feature channel snapshot unavailable");
 try{
  const snapshot=JSON.parse(state.snapshot);
  const featureId="1564527153108750366";
  const messageId="1566059206811848775";
  const expected=snapshot.messages.find(m=>m.id===messageId);
  if(!expected||snapshot.features.id!==featureId)throw Error("Unexpected features snapshot");
  const channel=await discordApi(env,"/channels/"+featureId);
  if(channel.status===404&&channel.data?.code===10003){
   await env.DB.prepare("UPDATE feature_channel_maintenance SET status='completed',details=?,last_error=NULL,updated_at=? WHERE id=1").bind(JSON.stringify({revision,feature_channel:featureId,absent:true}),new Date().toISOString()).run();
   return;
  }
  if(channel.status!==200||channel.data.guild_id!==GUILD_ID)throw Error("Features channel unavailable or wrong server: HTTP "+channel.status);
  const message=await discordApi(env,"/channels/"+featureId+"/messages/"+messageId);
  const content="💜 SYNDICATE HUB — STORAGE HUNTERS\n\n**AUCTION & FARMING**\n• Automated auction runs with garage and tier priorities, retries, affordability checks, and inventory-full stops\n• Auto Bid, Pause Auction, Instant Auction Entry, and Lost & Found collection\n• Military Base auction area and expanded garage selections\n• Auto Plant, Water, Harvest, and selected one-click activities\n\n**SHOP & POTIONS**\n• Auto Wash, Auto Repair, Daily Rewards, Museum gifts, and Shop Offers with a minimum discount setting\n• Separate Auto Buy and Auto Drink lists; drink stock, prices, restock timer, and one-tap Luck/Rush actions\n\n**QUICK SELL & GRADING**\n• Independent Quick Sell and Grading filters with Sell Selected or Keep Selected\n• Filter by rarity, mutations, event mutations, and consumables\n• Protects seeds, cleaning sprays, fishing rods, crates, safes, consumables, worn accessories, and favorites\n• Batch selling, manual sale-rate control, auto-unload options, and filter diagnostics\n\n**PLOT & ACTIVITIES**\n• Garden automation and potion placement; move selected potions to your truck\n• Plot Studio tools for saving and loading builds\n• Auto Basketball, Fishing, Obby, King of the Hill, and Hay Collector\n• Carnival x1/x5 rolls teleport beside the Monkey, retry while the booth is busy, and restore your starting spot when stopped or inventory is full\n• Quest Auto Continue teleports beside the NPC before accepting and restores your starting spot when stopped\n\n**MENU & ACCESS**\n• Draggable, resizable menu with collapsible sidebar, minimize button, and mobile-friendly controls\n• Touch, controller, mouse, and keyboard support; adjustable colors, transparency, animated sky, and pixel stars\n• Main Automation and Preset 2.0 quick setups";
  if(message.status!==200||message.data.author?.id!==APPLICATION_ID)throw Error("Features message unavailable or wrong author");
  const changed=await discordApi(env,"/channels/"+featureId+"/messages/"+messageId,"PATCH",{content,allowed_mentions:{parse:[]}});
  if(changed.status!==200||changed.data.content!==content)throw Error("Feature list update was not confirmed");
  const channelName="📋・features";
  const renamed=await discordApi(env,"/channels/"+featureId,"PATCH",{name:channelName});
  if(renamed.status!==200||renamed.data.name!==channelName)throw Error("Features channel rename was not confirmed");
  const details={revision,feature_channel:featureId,channel_name:channelName,message_id:messageId,content_length:content.length,release_posts:"disabled"};
  await env.DB.prepare("UPDATE feature_channel_maintenance SET status='completed',details=?,last_error=NULL,updated_at=? WHERE id=1").bind(JSON.stringify(details),new Date().toISOString()).run();
 }catch(e){
  await env.DB.prepare("UPDATE feature_channel_maintenance SET status='error',last_error=?,updated_at=? WHERE id=1").bind(String(e).slice(0,1200),new Date().toISOString()).run();
  throw e;
 }
}

async function removeObsoleteGetKeyDescription(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS bot_description_updates(id INTEGER PRIMARY KEY CHECK(id=1),revision TEXT NOT NULL,status TEXT NOT NULL,before_description TEXT,after_description TEXT,last_error TEXT,updated_at TEXT NOT NULL)").run();
 const revision="remove-getkey-reference-v2";
 const previous=await env.DB.prepare("SELECT revision,status FROM bot_description_updates WHERE id=1").first();
 if(previous?.revision===revision&&previous.status==="completed")return;
 try{
  const app=await discordApi(env,"/applications/@me");
  if(app.status!==200||app.data?.id!==APPLICATION_ID||typeof app.data.description!=="string")throw Error("Cannot verify bot application description");
  const before=app.data.description;
  const after=/^(?:`?\/getkey`?|the Get Key button)$/i.test(before.trim())?"":before.replace(/<\/getkey(?::[0-9]+)?>|`\/getkey`|\/getkey\b/gi,"the Get Key button");
  if(after!==before){
   const result=await discordApi(env,"/applications/@me","PATCH",{description:after});
   if(result.status!==200||result.data?.id!==APPLICATION_ID||result.data?.description!==after)throw Error("Bot description edit failed: "+result.status);
  }
  const verified=await discordApi(env,"/applications/@me");
  if(verified.status!==200||verified.data?.id!==APPLICATION_ID||verified.data.description!==after||/\/getkey\b/i.test(verified.data.description))throw Error("Bot description update was not confirmed");
  await env.DB.prepare("INSERT INTO bot_description_updates(id,revision,status,before_description,after_description,updated_at) VALUES(1,?,'completed',?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,status=excluded.status,before_description=excluded.before_description,after_description=excluded.after_description,last_error=NULL,updated_at=excluded.updated_at").bind(revision,before,after,new Date().toISOString()).run();
 }catch(e){
  await env.DB.prepare("INSERT INTO bot_description_updates(id,revision,status,last_error,updated_at) VALUES(1,?,'error',?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,status=excluded.status,last_error=excluded.last_error,updated_at=excluded.updated_at").bind(revision,String(e).slice(0,1200),new Date().toISOString()).run();
  throw e;
 }
}


const ROBLOX_UPDATES_CHANNEL = "1563199116182425690";
const ROBLOX_RELEASE_INDEX = "https://create.roblox.com/docs/release-notes";
const ROBLOX_NEWSROOM_INDEXES = [
 "https://about.roblox.com/newsroom?filter=news",
 "https://about.roblox.com/newsroom?filter=product",
 "https://about.roblox.com/newsroom?filter=community"
];
const ROBLOX_FEED_REVISION = "official-roblox-updates-v1";

function robloxDecodeHtml(value) {
 return String(value ?? "")
  .replace(/&amp;/gi,"&").replace(/&quot;/gi,'"').replace(/&#39;|&apos;/gi,"'")
  .replace(/&lt;/gi,"<").replace(/&gt;/gi,">").replace(/&#(\d+);/g,(_,n)=>String.fromCodePoint(Number(n)))
  .replace(/&#x([0-9a-f]+);/gi,(_,n)=>String.fromCodePoint(parseInt(n,16)));
}
function robloxPlainText(value,max=1000) {
 return robloxDecodeHtml(String(value ?? "").replace(/<[^>]*>/g," ").replace(/\s+/g," ").trim()).slice(0,max);
}
function robloxShortText(value,max=190,sentenceCount=1) {
 const text=robloxPlainText(value,2500).replace(/\([^)]*\)/g," ").replace(/\s+/g," ").trim();
 if(!text)return "";
 const sentences=text.match(/[^.!?]+[.!?](?=\s|$)/g)||[text];
 let short=sentences.slice(0,sentenceCount).join(" ").trim();
 if(short.length>max) {
  short=short.slice(0,max-1).replace(/\s+\S*$/,"").trimEnd()+"…";
 }
 return short;
}
function robloxSafeUrl(value,base) {
 try {
  const u=new URL(String(value),base);
  return u.protocol==="https:"&&!u.username&&!u.password?u.href:null;
 } catch { return null; }
}
async function robloxFetchText(url,maxBytes=900000) {
 const r=await fetch(url,{headers:{Accept:"text/html,application/xhtml+xml","User-Agent":"Syndicate-Hub-Roblox-Updates/1.0"},signal:AbortSignal.timeout(15000)});
 if(!r.ok)throw Error("HTTP "+r.status+" for "+url);
 const length=Number(r.headers.get("content-length")||0);
 if(length>maxBytes)throw Error("Response too large for "+url);
 const text=await r.text();
 if(text.length>maxBytes)throw Error("Response too large for "+url);
 return text;
}
function robloxNextData(html) {
 const match=String(html).match(/<script[^>]+id=["']__NEXT_DATA__["'][^>]*>([\s\S]*?)<\/script>/i);
 if(!match)throw Error("Roblox release page did not expose structured data");
 try { return JSON.parse(match[1]); } catch { throw Error("Roblox release structured data was invalid"); }
}
function robloxReleaseVersions(html) {
 const found=new Set();
 try{
  const title=robloxNextData(html)?.props?.pageProps?.data?.releaseNoteContents?.title;
  const current=String(title||"").match(/(?:version|for)\s+(\d+)/i);
  if(current)found.add(Number(current[1]));
 }catch{}
 for(const match of String(html).matchAll(/\/release-notes\/release-notes-(\d+)/g))found.add(Number(match[1]));
 return [...found].filter(Number.isFinite).sort((a,b)=>b-a).slice(0,4);
}
function robloxMeta(html,name) {
 const safe=String(name).replace(/[^a-zA-Z0-9:_-]/g,"");
 const match=String(html).match(new RegExp("<meta[^>]+(?:property|name)=[\"']"+safe+"[\"'][^>]+content=[\"']([^\"']*)[\"'][^>]*>","i"));
 return match?robloxPlainText(match[1],1400):"";
}
function robloxReleaseEmbed(item) {
 const notes=(item.fields||[]).flatMap(field=>String(field.value||"").split("\n"))
  .map(line=>robloxShortText(line.replace(/^•\s*/,""),190,1))
  .filter(Boolean).slice(0,5);
 return {
  author:{name:"SYNDICATE HUB  /  ROBLOX UPDATES"},
  title:item.title.slice(0,256),url:item.url,
  description:"Quick version of the latest Roblox changes. Open the official notes for the full list.",
  fields:notes.length?[{name:"Quick summary",value:notes.map(note=>"• "+note).join("\n"),inline:false}]:[],
  color:0x9B72CF,
  footer:{text:"Roblox Creator Hub · official source"}
 };
}
function robloxNewsEmbed(item) {
 return {
  author:{name:"SYNDICATE HUB  /  ROBLOX UPDATES"},
  title:item.title.slice(0,256),url:item.url,
  description:robloxShortText(item.description||"Official Roblox Newsroom announcement.",420,2),
  color:0x9B72CF,
  footer:{text:"Roblox Newsroom · official source"},
  ...(item.published_at?{timestamp:item.published_at}:{})
 };
}
async function robloxReleaseItems() {
 const index=await robloxFetchText(ROBLOX_RELEASE_INDEX);
 const versions=robloxReleaseVersions(index);
 if(!versions.length)throw Error("No Roblox release note versions found");
 const queue=[...versions];
 const seen=new Set(),items=[],errors=[];
 while(queue.length&&seen.size<4) {
  const version=queue.shift();
  if(seen.has(version))continue;
  seen.add(version);
  const url=ROBLOX_RELEASE_INDEX+"/release-notes-"+version;
  try {
   const data=robloxNextData(await robloxFetchText(url))?.props?.pageProps?.data?.releaseNoteContents;
   if(!Array.isArray(data?.content))throw Error("Missing release content");
   const notes=[];
   for(const note of data.content) {
    const text=robloxShortText(note?.ReleaseNotesText,190,1);
    if(!text)continue;
    notes.push("• "+text);
    if(notes.length>=5)break;
   }
   const fields=notes.length?[{name:"Quick summary",value:notes.join("\n")}]:[];
   if(!fields.length)throw Error("No readable release notes");
   const title=robloxPlainText(data.title||("Release notes for "+version),256);
   items.push({key:"release:"+version,source:"release_notes",title,url,fields,order:version,published_at:null});
   const next=String(data.next||"").match(/release-notes-(\d+)/);
   if(next&&Number(next[1])>version&&!seen.has(Number(next[1])))queue.unshift(Number(next[1]));
  } catch(e) {
   errors.push("Release "+version+": "+String(e).slice(0,140));
  }
 }
 return {items,errors};
}
async function robloxNewsroomItems() {
 const urls=new Set();
 const sourceErrors=[];
 for(const index of ROBLOX_NEWSROOM_INDEXES) {
  try {
   const html=await robloxFetchText(index);
   const matches=[...String(html).matchAll(/href=["'](\/newsroom\/20\d{2}\/\d{2}\/[a-z0-9-]+)["']/gi)];
   if(!matches.length)throw Error("No article links at "+index);
   for(const match of matches)urls.add(match[1]);
  } catch(e) { sourceErrors.push(String(e).slice(0,180)); }
 }
 const items=[];
 for(const path of [...urls].slice(0,8)) {
  const url=robloxSafeUrl(path,"https://about.roblox.com");
  if(!url)continue;
  try {
   const html=await robloxFetchText(url);
   const title=robloxMeta(html,"og:title");
   if(!title)throw Error("Missing article title at "+path);
   const description=robloxMeta(html,"og:description")||"Official Roblox Newsroom announcement.";
   const published=robloxMeta(html,"article:published_time");
   const publishedAt=Number.isFinite(Date.parse(published))?new Date(published).toISOString():null;
   items.push({key:"newsroom:"+path,source:"newsroom",title,url,description,published_at:publishedAt,order:publishedAt?Date.parse(publishedAt):0});
  } catch(e) { sourceErrors.push(String(e).slice(0,180)); }
 }
 return {items,errors:sourceErrors};
}
async function stageRobloxFeedSource(env,source,result,stamp){
 const items=result.status==="fulfilled"?result.value.items:[];
 const errors=result.status==="fulfilled"?[...result.value.errors]:[String(result.reason)];
 if(!items.length&&!errors.length)errors.push("No readable updates");
 const latest=[...items].sort((a,b)=>b.order-a.order)[0];
 const previous=await env.DB.prepare("SELECT 1 FROM roblox_feed_items WHERE source=? LIMIT 1").bind(source).first();
 const writes=[];
 for(const item of items){
  const suppress=!previous&&item.key!==latest.key;
  writes.push(env.DB.prepare("INSERT OR IGNORE INTO roblox_feed_items(item_key,source,title,url,published_at,posted_at,message_id) VALUES(?,?,?,?,?,?,?)")
   .bind(item.key,source,item.title,item.url,item.published_at,suppress?stamp:null,suppress?"suppressed":null));
  writes.push(env.DB.prepare("INSERT OR IGNORE INTO roblox_feed_queue(item_key,payload) SELECT item_key,? FROM roblox_feed_items WHERE item_key=? AND message_id IS NULL")
   .bind(JSON.stringify(item),item.key));
 }
 const error=errors.length?errors.join(" | ").slice(0,600):null;
 writes.push(env.DB.prepare(`INSERT INTO roblox_feed_health(source,checked_at,success_at,item_count,latest_key,last_error) VALUES(?,?,?,?,?,?)
  ON CONFLICT(source) DO UPDATE SET checked_at=excluded.checked_at,success_at=COALESCE(excluded.success_at,roblox_feed_health.success_at),
  item_count=excluded.item_count,latest_key=COALESCE(excluded.latest_key,roblox_feed_health.latest_key),last_error=excluded.last_error`)
  .bind(source,stamp,error?null:stamp,items.length,latest?.key??null,error));
 await env.DB.batch(writes);
 return error?source+": "+error:null;
}
async function deliverRobloxFeedItem(env,job){
 const item=JSON.parse(job.payload),path="/channels/"+ROBLOX_UPDATES_CHANNEL+"/messages";
 function check(response){
  if(response.status===200)return response.data;
  const e=new Error("Patch-notes delivery HTTP "+response.status);
  if(response.status===429)e.retryAfter=Math.ceil(Number(response.data?.retry_after||1)*1000);
  throw e;
 }
 if(job.attempted_at!==null){
  // A post can succeed before the bot saves its receipt. Search back to the attempt before resending.
  const history=check(await discordApi(env,path+"?limit=100"+(job.history_before?"&before="+job.history_before:"")));
  if(!Array.isArray(history))throw Error("Unreadable Discord history");
  const match=history.find(m=>m.author?.id===APPLICATION_ID&&m.embeds?.some(e=>e.url===item.url));
  if(match)return match.id;
  if(history.length===100){
   const oldest=history.reduce((v,m)=>BigInt(m.id)<v?BigInt(m.id):v,BigInt(history[0].id));
   const floor=BigInt(Math.max(0,job.attempted_at-10000-1420070400000))<<22n;
   if(oldest>=floor){
    await env.DB.prepare("UPDATE roblox_feed_queue SET history_before=? WHERE item_key=?").bind(oldest.toString(),item.key).run();
    return null;
   }
  }
 }
 const digest=await sha("roblox-feed:"+item.key);
 const embed=item.source==="release_notes"?robloxReleaseEmbed(item):robloxNewsEmbed(item);
 await env.DB.prepare("UPDATE roblox_feed_queue SET attempted_at=?,history_before=NULL WHERE item_key=?").bind(Date.now(),item.key).run();
 const sent=check(await discordApi(env,path,"POST",{allowed_mentions:{parse:[]},embeds:[embed],nonce:BigInt("0x"+digest.slice(0,18)).toString(),enforce_nonce:true}));
 if(!sent?.id||sent.channel_id!==ROBLOX_UPDATES_CHANNEL||sent.author?.id!==APPLICATION_ID)throw Error("Missing Discord message receipt");
 return sent.id;
}
async function refreshRobloxUpdates(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_feed_items(item_key TEXT PRIMARY KEY,source TEXT NOT NULL,title TEXT NOT NULL,url TEXT NOT NULL,published_at TEXT,posted_at TEXT,message_id TEXT)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_feed_state(id INTEGER PRIMARY KEY CHECK(id=1),next_run INTEGER NOT NULL DEFAULT 0,initialized INTEGER NOT NULL DEFAULT 0,lease_until INTEGER NOT NULL DEFAULT 0,last_error TEXT,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO roblox_feed_state(id,next_run,initialized,lease_until,updated_at) VALUES(1,0,0,0,?)").bind(new Date().toISOString()).run();
 const now=Date.now(),lease=now+300000,stamp=new Date(now).toISOString();
 const claim=await env.DB.prepare("UPDATE roblox_feed_state SET lease_until=? WHERE id=1 AND next_run<=? AND lease_until<=?").bind(lease,now,now).run();
 if(!claim.meta.changes)return;
 const errors=[];
 let pending=false,retryAfter=0;
 try{
  await env.DB.batch([
   env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_feed_queue(item_key TEXT PRIMARY KEY,payload TEXT NOT NULL,attempted_at INTEGER,history_before TEXT)"),
   env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_feed_health(source TEXT PRIMARY KEY,checked_at TEXT NOT NULL,success_at TEXT,item_count INTEGER NOT NULL,latest_key TEXT,last_error TEXT)")
  ]);
  const results=await Promise.allSettled([robloxReleaseItems(),robloxNewsroomItems()]);
  for(const [index,source] of ["release_notes","newsroom"].entries()){
   const error=await stageRobloxFeedSource(env,source,results[index],stamp);
   if(error)errors.push(error);
  }
  // Retain pending items saved by an earlier bot version even if they have left the source page.
  await env.DB.prepare(`INSERT OR IGNORE INTO roblox_feed_queue(item_key,payload)
   SELECT item_key,json_object('key',item_key,'source',source,'title',title,'url',url,'published_at',published_at) FROM roblox_feed_items WHERE message_id IS NULL`).run();
  const jobs=await env.DB.prepare("SELECT * FROM roblox_feed_queue ORDER BY attempted_at IS NOT NULL,COALESCE(attempted_at,0),rowid LIMIT 8").all();
  const channel=await discordApi(env,"/channels/"+ROBLOX_UPDATES_CHANNEL);
  if(channel.status!==200||channel.data?.guild_id!==GUILD_ID||![0,5].includes(channel.data?.type))throw Error("Patch-notes channel HTTP "+channel.status+" or wrong destination");
  for(const job of jobs.results){
   try{
    const id=await deliverRobloxFeedItem(env,job);
    if(!id)continue;
    await env.DB.batch([
     env.DB.prepare("UPDATE roblox_feed_items SET posted_at=?,message_id=? WHERE item_key=? AND message_id IS NULL").bind(new Date().toISOString(),id,job.item_key),
     env.DB.prepare("DELETE FROM roblox_feed_queue WHERE item_key=?").bind(job.item_key)
    ]);
   }catch(e){errors.push(job.item_key+": "+String(e).slice(0,220));if(e.retryAfter){retryAfter=e.retryAfter;break;}}
  }
  pending=!!await env.DB.prepare("SELECT 1 FROM roblox_feed_queue LIMIT 1").first();
 }catch(e){errors.push(String(e));}
 const error=errors.length?errors.join(" | ").slice(0,1500):null;
 const delay=Math.max(error||pending?60000:600000,retryAfter);
 await env.DB.prepare("UPDATE roblox_feed_state SET initialized=CASE WHEN EXISTS(SELECT 1 FROM roblox_feed_items) THEN 1 ELSE initialized END,next_run=?,lease_until=0,last_error=?,updated_at=? WHERE id=1 AND lease_until=?")
  .bind(Date.now()+delay,error,new Date().toISOString(),lease).run();
 if(error)console.error("Roblox updates",error);
}

async function ensureSuggestionsChannel(e){
 if(!e.DB||!e.DISCORD_BOT_TOKEN)return;
 await e.DB.prepare("CREATE TABLE IF NOT EXISTS suggestions_channel_setup(id INTEGER PRIMARY KEY CHECK(id=1),channel_id TEXT,message_id TEXT,status TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 if((await e.DB.prepare("SELECT message_id FROM suggestions_channel_setup WHERE id=1").first())?.message_id)return;
 const norm=n=>String(n||"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
 const r=await discordApi(e,"/guilds/"+GUILD_ID+"/channels");
 if(r.status!==200||!Array.isArray(r.data))throw Error("Could not list channels: "+r.status);
 const cat=r.data.find(c=>c.type===4&&norm(c.name)==="club-headquarters");
 if(!cat)throw Error("Club Headquarters category not found");
 let ch=r.data.find(c=>c.type===0&&c.parent_id===cat.id&&norm(c.name)==="suggestions");
 if(!ch){const n=await discordApi(e,"/guilds/"+GUILD_ID+"/channels","POST",{name:"💡・suggestions",type:0,parent_id:cat.id,permission_overwrites:cat.permission_overwrites||[]});if(![200,201].includes(n.status)||!n.data?.id)throw Error("Channel create failed: "+n.status);ch=n.data;}
 const h=await discordApi(e,"/channels/"+ch.id+"/messages?limit=50");
 const old=h.status===200&&Array.isArray(h.data)?h.data.find(m=>m.author?.id===APPLICATION_ID&&m.embeds?.some(x=>x.title==="💡 Suggestions & Event Times")):null;
 if(old){await e.DB.prepare("INSERT OR REPLACE INTO suggestions_channel_setup(id,channel_id,message_id,status,updated_at) VALUES(1,?,?,?,?)").bind(ch.id,old.id,"posted",new Date().toISOString()).run();return;}
 const m=await discordApi(e,"/channels/"+ch.id+"/messages","POST",{embeds:[{title:"💡 Suggestions & Event Times",description:"Have an idea for an event time, a Bunker or Acid event, or the server in general? Drop it here! All suggestions are welcome. We’ll review them and do our best to make requests happen. Thanks for helping us make the server better.",color:0x7655D8,footer:{text:"Shadow Syndicate • Community Suggestions"}}]});
 if(![200,201].includes(m.status)||!m.data?.id)throw Error("Embed post failed: "+m.status);
 await e.DB.prepare("INSERT OR REPLACE INTO suggestions_channel_setup(id,channel_id,message_id,status,updated_at) VALUES(1,?,?,?,?)").bind(ch.id,m.data.id,"posted",new Date().toISOString()).run();
}
 const WELCOME_CHANNEL_ID="1564527128253436005";
async function ensureCommunityIntroChannels(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_intro_setup(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 const channelsResult=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
 if(channelsResult.status!==200||!Array.isArray(channelsResult.data))throw Error("Could not read guild channels ("+channelsResult.status+").");
 const channels=channelsResult.data;
 const normalizeIntroChannel=n=>String(n||"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
 const welcome=channels.find(channel=>[0,5].includes(channel.type)&&(String(channel.id)===WELCOME_CHANNEL_ID||normalizeIntroChannel(channel.name)==="welcome"));
 if(!welcome)throw Error("Could not find the welcome channel.");
 if(welcome.name!=="👋・welcome"){
  const renamed=await discordApi(env,"/channels/"+welcome.id,"PATCH",{name:"👋・welcome",topic:"Server welcomes and member updates. Use 💜・introductions to share a longer intro."});
  if(renamed.status!==200)throw Error("Could not rename welcome channel ("+renamed.status+"): "+JSON.stringify(renamed.data));
  welcome.name="👋・welcome";
 }
 let intro=channels.find(channel=>channel.type===0&&normalizeIntroChannel(channel.name)==="introductions");
 if(intro&&intro.name!=="💜・introductions"){
  const renamed=await discordApi(env,"/channels/"+intro.id,"PATCH",{name:"💜・introductions",topic:"Share a little about yourself with the crew. Every prompt is optional except your name or nickname."});
  if(renamed.status!==200)throw Error("Could not style introductions channel ("+renamed.status+"): "+JSON.stringify(renamed.data));
  intro.name="💜・introductions";
 }
 if(!intro){
  const channelBody={name:"💜・introductions",type:0,topic:"Share a little about yourself with the crew. Every prompt is optional except your name or nickname.",...(welcome?.parent_id?{parent_id:welcome.parent_id}:{})};
  const created=await discordApi(env,"/guilds/"+GUILD_ID+"/channels","POST",channelBody);
  if(![200,201].includes(created.status)||!created.data?.id)throw Error("Could not create introductions channel ("+created.status+"): "+JSON.stringify(created.data));
  intro=created.data;
 }
 let petPhotos=channels.find(channel=>channel.type===0&&normalizeIntroChannel(channel.name)==="pet-pictures");
 if(petPhotos&&petPhotos.name!=="🐾・pet-pictures"){
  const renamed=await discordApi(env,"/channels/"+petPhotos.id,"PATCH",{name:"🐾・pet-pictures",topic:"🐾 Pet tax! Share photos of your pets here. Please keep personal information out of photo captions."});
  if(renamed.status!==200)throw Error("Could not style pet-pictures channel ("+renamed.status+"): "+JSON.stringify(renamed.data));
  petPhotos.name="🐾・pet-pictures";
 }
 if(!petPhotos){
  const channelBody={name:"🐾・pet-pictures",type:0,topic:"🐾 Pet tax! Share photos of your pets here. Please keep personal information out of photo captions.",...(intro?.parent_id?{parent_id:intro.parent_id}:{})};
  const created=await discordApi(env,"/guilds/"+GUILD_ID+"/channels","POST",channelBody);
  if(![200,201].includes(created.status)||!created.data?.id)throw Error("Could not create pet-pictures channel ("+created.status+"): "+JSON.stringify(created.data));
  petPhotos=created.data;
 }
 const put=async(key,value)=>env.DB.prepare(`INSERT INTO community_intro_setup(key,value,updated_at) VALUES(?,?,?)
  ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at
  WHERE community_intro_setup.value IS NOT excluded.value`).bind(key,String(value),new Date().toISOString()).run();
 await put("channel_id",intro.id);
 await put("welcome_channel_id",welcome.id);

 const rolesChannel=channels.find(c=>c.type===0&&(String(c.id)==="1564527127276290098"||normalizeIntroChannel(c.name)==="reaction-roles"));
 if(!rolesChannel)throw Error("Reaction Roles not found; keeping the previous panel unchanged.");
 const oldPanel=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='panel_id'").first();
 const oldLocation=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='panel_channel_id'").first();
 const revision=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='panel_revision'").first();
 const currentRevision="intro-studio-v6-compact";
 await put("pet_channel_id",petPhotos.id);
 const panel={embeds:[{
  color:0x9B72CF,author:{name:"SHADOW SYNDICATE • COMMUNITY"},title:"💜 About You",
  description:"Create an introduction with your interests, favorites and a few fun facts.",
  fields:[{name:"🐾 Pet Photos",value:"Share up to 10 photos in <#"+petPhotos.id+">.",inline:false}],
  footer:{text:"Only a name or nickname is required • The rest is up to you"}
 }],components:[{type:1,components:[
  {type:2,style:1,label:"💜 Build My Introduction",custom_id:"intro_studio_open"},
  {type:2,style:2,label:"🐾 Share Pet Photos",custom_id:"intro_pet_open"}
 ]}],allowed_mentions:{parse:[]}};
 let posted=null;
 if(oldPanel?.value&&String(oldLocation?.value||"")===String(rolesChannel.id)){
  const found=await discordApi(env,"/channels/"+rolesChannel.id+"/messages/"+oldPanel.value);
  if(found.status===200&&found.data?.author?.id===APPLICATION_ID){
   posted=revision?.value===currentRevision?{status:200,data:{id:oldPanel.value}}:
    await discordApi(env,"/channels/"+rolesChannel.id+"/messages/"+oldPanel.value,"PATCH",panel);
  }
 }
 if(!posted||posted.status!==200||!posted.data?.id)posted=await discordApi(env,"/channels/"+rolesChannel.id+"/messages","POST",panel);
 if(![200,201].includes(posted.status)||!posted.data?.id)throw Error("Introduction panel post HTTP "+posted.status);
 await put("panel_channel_id",rolesChannel.id);
 await put("panel_id",posted.data.id);
 await put("panel_revision",currentRevision);
 if(oldPanel?.value&&String(oldLocation?.value||intro.id)!==String(rolesChannel.id)){
  const legacy=await discordApi(env,"/channels/"+intro.id+"/messages/"+oldPanel.value);
  if(legacy.status===200&&legacy.data?.author?.id===APPLICATION_ID&&legacy.data.components?.some(row=>row.components?.some(b=>b.custom_id==="long_intro_open"))){
   const removed=await discordApi(env,"/channels/"+intro.id+"/messages/"+oldPanel.value,"DELETE");
   if(![200,204,404].includes(removed.status))console.error("Old introduction panel removal HTTP",removed.status);
  }
 }
 
 const linkRevision="roblox-username-role-panel-v4-compact";
 const linkPanel={embeds:[{
  color:0xB58AF0,
  title:"🎮 Your Roblox Account",
  description:"Choose **Link Roblox** and enter your username or user ID. You receive a role named after your Roblox username, plus earned badge and gamepass roles. See the roles in <#1573557645728682114>."
 }],components:[{type:1,components:[{type:2,style:1,label:"Link Roblox",emoji:{name:"🎮"},custom_id:"roblox_public_link_open"},{type:2,style:2,label:"Unlink My Roblox",emoji:{name:"🔓"},custom_id:"roblox_self_unlink"}]}],allowed_mentions:{parse:[]}};
 const storedLink=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='roblox_panel_id'").first();
 const storedRevision=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='roblox_panel_revision'").first();
 let linkMessage=null;
 if(storedLink?.value){
  const found=await discordApi(env,"/channels/"+rolesChannel.id+"/messages/"+storedLink.value);
  if(found.status===200&&found.data?.author?.id===APPLICATION_ID){
   linkMessage=storedRevision?.value===linkRevision&&found.data.components?.some(row=>row.components?.some(b=>b.custom_id==="roblox_self_unlink"))?found:await discordApi(env,"/channels/"+rolesChannel.id+"/messages/"+storedLink.value,"PATCH",linkPanel);
  }else if(found.status!==404)throw Error("Roblox panel lookup HTTP "+found.status);
 }
 if(!linkMessage){
  const recent=await discordApi(env,"/channels/"+rolesChannel.id+"/messages?limit=50");
  if(recent.status!==200)throw Error("Roblox panel search HTTP "+recent.status);
  const existing=recent.data.find(m=>m.author?.id===APPLICATION_ID&&m.components?.some(row=>row.components?.some(b=>b.custom_id==="roblox_public_link_open")));
  linkMessage=existing?await discordApi(env,"/channels/"+rolesChannel.id+"/messages/"+existing.id,"PATCH",linkPanel):await discordApi(env,"/channels/"+rolesChannel.id+"/messages","POST",{...linkPanel,nonce:"roblox-link-panel-v1",enforce_nonce:true});
 }
 if(![200,201].includes(linkMessage.status)||!linkMessage.data?.id)throw Error("Roblox linking panel HTTP "+linkMessage.status);
 await put("roblox_panel_id",linkMessage.data.id);
 await put("roblox_panel_revision",linkRevision);

}
async function ensureRobloxRoleReferenceChannel(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_role_reference_state(id INTEGER PRIMARY KEY CHECK(id=1),channel_id TEXT NOT NULL,message_id TEXT NOT NULL,revision TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS roblox_role_reference_names(kind TEXT NOT NULL,source_id TEXT NOT NULL,source_name TEXT,attempted_at TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(kind,source_id))").run();
 const state=await env.DB.prepare("SELECT channel_id,message_id,revision FROM roblox_role_reference_state WHERE id=1").first();
 const normalize=name=>String(name||"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
 const roleChannelName="🎭・roles";
 let channel=null;
 if(state?.channel_id){
  const existing=await discordApi(env,"/channels/"+state.channel_id);
  if(existing.status===200&&String(existing.data?.guild_id)===String(GUILD_ID))channel=existing.data;
 }
 if(!channel){
  const listed=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
  if(listed.status!==200||!Array.isArray(listed.data))throw Error("Could not read server channels (HTTP "+listed.status+").");
  channel=listed.data.find(item=>item.type===0&&normalize(item.name)==="roles")||null;
  if(!channel){
   const selection=listed.data.find(item=>item.type===0&&(String(item.id)==="1564527127276290098"||["reaction-roles","choose-your-roles"].includes(normalize(item.name))));
   const created=await discordApi(env,"/guilds/"+GUILD_ID+"/channels","POST",{
    name:roleChannelName,type:0,topic:"Badge and gamepass role reference for Shadow Syndicate.",
    ...(selection?.parent_id?{parent_id:selection.parent_id}:{})
   });
   if(![200,201].includes(created.status)||!created.data?.id)throw Error("Could not create #roles (HTTP "+created.status+").");
   channel=created.data;
  }
 }
 if(String(channel.name)!==roleChannelName){
  const renamed=await discordApi(env,"/channels/"+channel.id,"PATCH",{name:roleChannelName,topic:"Badge and gamepass role reference for Shadow Syndicate."});
  if(renamed.status!==200)throw Error("Could not set the roles channel name (HTTP "+renamed.status+").");
  channel=renamed.data;
 }
 const roles=ROBLOX_ACHIEVEMENT_ROLES;
 const cached=await env.DB.prepare("SELECT kind,source_id,source_name,attempted_at FROM roblox_role_reference_names").all();
 const cacheRows=new Map((cached.results||[]).map(row=>[String(row.kind)+":"+String(row.source_id),row]));
 const sourceNames=new Map((cached.results||[]).filter(row=>row.source_name).map(row=>[String(row.kind)+":"+String(row.source_id),String(row.source_name)]));
 const getSourceName=async item=>{
  const id=encodeURIComponent(item.source_id);
  const urls=item.kind==="badge"
   ?["https://badges.roblox.com/v1/badges/"+id]
   :["https://apis.roblox.com/game-passes/v1/game-passes/"+id+"/product-info","https://economy.roblox.com/v1/game-pass/"+id+"/product-info"];
  for(const url of urls){
   try{
    const response=await fetch(url,{headers:{accept:"application/json"}});
    if(!response.ok)continue;
    const data=await response.json();
    const name=String(data?.name||data?.displayName||data?.Name||"").replace(/[\r\n]+/g," ").replace(/\s+/g," ").trim();
    if(name)return name.slice(0,180);
   }catch{}
  }
  if(item.kind==="gamepass"){
   try{
    const response=await fetch("https://www.roblox.com/game-pass/"+id,{headers:{accept:"text/html"}});
    if(response.ok){
     const html=await response.text();
     const meta=html.match(/<meta[^>]+property=["']og:title["'][^>]*content=["']([^"']+)/i)||html.match(/<meta[^>]+content=["']([^"']+)["'][^>]*property=["']og:title["']/i);
     const title=html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
     const raw=meta?.[1]||title?.[1]||"";
     const name=raw.replace(/&amp;/gi,"&").replace(/&#39;|&#x27;/gi,"'").replace(/&quot;/gi,'"').replace(/\s*[-|]\s*Roblox\s*$/i,"").replace(/\s+/g," ").trim();
     if(name&&!/^roblox$/i.test(name)&&!/not found/i.test(name))return name.slice(0,180);
     const slug=(response.url||"").match(new RegExp("/game-pass/"+item.source_id+"/([^/?#]+)","i"))?.[1];
     if(slug){
      const slugName=decodeURIComponent(slug).replace(/[-_]+/g," ").trim();
      if(slugName)return slugName.slice(0,180);
     }
    }
   }catch{}
  }
  return null;
 };
 const retryWindowMs=30*60*1000;
 const missing=roles.filter(item=>{
  const key=item.kind+":"+item.source_id;
  const lastAttempt=Date.parse(cacheRows.get(key)?.attempted_at||"");
  return !sourceNames.has(key)&&(!Number.isFinite(lastAttempt)||Date.now()-lastAttempt>=retryWindowMs);
 });
 for(let offset=0;offset<missing.length;offset+=8){
  const batch=await Promise.all(missing.slice(offset,offset+8).map(async item=>({item,name:await getSourceName(item)})));
  const stamp=new Date().toISOString();
  const writes=batch.map(result=>env.DB.prepare("INSERT INTO roblox_role_reference_names(kind,source_id,source_name,attempted_at,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(kind,source_id) DO UPDATE SET source_name=COALESCE(excluded.source_name,roblox_role_reference_names.source_name),attempted_at=excluded.attempted_at,updated_at=CASE WHEN excluded.source_name IS NOT NULL THEN excluded.updated_at ELSE roblox_role_reference_names.updated_at END").bind(result.item.kind,result.item.source_id,result.name,stamp,stamp));
  await env.DB.batch(writes);
  for(const result of batch)if(result.name){sourceNames.set(result.item.kind+":"+result.item.source_id,result.name);cacheRows.set(result.item.kind+":"+result.item.source_id,{kind:result.item.kind,source_id:result.item.source_id,source_name:result.name,attempted_at:stamp});}
  else cacheRows.set(result.item.kind+":"+result.item.source_id,{kind:result.item.kind,source_id:result.item.source_id,source_name:null,attempted_at:stamp});
 }
 const stillMissing=roles.filter(item=>!sourceNames.has(item.kind+":"+item.source_id));
 if(stillMissing.length){
  console.warn("Roblox role reference waiting for source names",stillMissing.length);
  return;
 }
 const linkText=value=>String(value||"").replace(/[\r\n]+/g," ").replace(/\s+/g," ").trim().replace(/\\/g,"\\\\").replace(/\[/g,"\\[").replace(/\]/g,"\\]").slice(0,180);
 const buildEmbeds=(items,kind,title,color)=>{
  const typeLabel=kind==="badge"?"badge":"Game Pass";
  const baseUrl=kind==="badge"?"https://www.roblox.com/badges/":"https://www.roblox.com/game-pass/";
  const lines=items.map(item=>"• ["+linkText(sourceNames.get(item.kind+":"+item.source_id))+"]("+baseUrl+item.source_id+") → **"+item.name+"**");
  const prefix="Roblox "+typeLabel+" name → custom Discord role\n\n";
  const parts=[];
  let current=prefix;
  for(const line of lines){
   if(current.length+line.length+1>3900&&current!==prefix){parts.push(current.trimEnd());current=prefix;}
   current+=line+"\n";
  }
  parts.push(current.trimEnd());
  return parts.map((description,index)=>({
   color,
   title:parts.length===1?title:title+" · Part "+(index+1),
   description,
   footer:{text:"Tap a "+typeLabel+" name to open it on Roblox."}
  }));
 };
 const badges=roles.filter(item=>item.kind==="badge");
 const passes=roles.filter(item=>item.kind==="gamepass");
 const payload={embeds:[
  {title:"📚 Grand Archivist",color:0xB58AF0,description:"Complete all 13 index badges to unlock Grand Archivist. Choose whether to swap your individual index roles for this mastery role or keep them. Linking creates your Roblox username role. Unlinking or leaving deletes that role. Manage your linked account with **Link Roblox** or **Unlink My Roblox** in <#1564527127276290098>."},
  ...buildEmbeds(badges,"badge","🏅 Badge Roles ("+badges.length+")",0x8555D9),
  ...buildEmbeds(passes,"gamepass","🎟️ Game Pass Roles ("+passes.length+")",0xA27A3F)
 ],components:[{type:1,components:[
  {type:2,style:1,label:"Equip Grand Archivist",emoji:{name:"📚"},custom_id:"roblox_index_compact"},
  {type:2,style:2,label:"Keep Individual Roles",custom_id:"roblox_index_individual"}
 ]}],allowed_mentions:{parse:[]}};
 const revision="roblox-role-reference-v7-username-role";
 let message=null;
 if(state?.channel_id===String(channel.id)&&state?.message_id){
  const existing=await discordApi(env,"/channels/"+channel.id+"/messages/"+state.message_id);
  if(existing.status===200&&existing.data?.author?.id===APPLICATION_ID){
   if(state.revision===revision)return;
   const edited=await discordApi(env,"/channels/"+channel.id+"/messages/"+state.message_id,"PATCH",payload);
   if(edited.status===200)message=edited.data;
   else if(edited.status!==404)throw Error("Could not update the role reference embed (HTTP "+edited.status+").");
  }
 }
 if(!message){
  const posted=await discordApi(env,"/channels/"+channel.id+"/messages","POST",payload);
  if(![200,201].includes(posted.status)||!posted.data?.id)throw Error("Could not post the role reference embed (HTTP "+posted.status+").");
  message=posted.data;
 }
 await env.DB.prepare("INSERT INTO roblox_role_reference_state(id,channel_id,message_id,revision,updated_at) VALUES(1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id,message_id=excluded.message_id,revision=excluded.revision,updated_at=excluded.updated_at")
  .bind(String(channel.id),String(message.id),revision,new Date().toISOString()).run();
}

function longIntroModal(){
 const fields=[
  ["intro_name","Name / nickname",true,"What should we call you?"],
  ["intro_pronouns","Pronouns",false,"Optional"],
  ["intro_interests","Hobbies & top games",false,"What do you enjoy doing or playing?"],
  ["intro_likes","Likes & favorites",false,"Music, snacks, colors, anything"],
  ["intro_extras","Fun facts, pets & languages",false,"Optional lines: Fun fact: … | Pets: … | From (region): … | Languages: …"]
 ];
 return new Response(JSON.stringify({type:9,data:{custom_id:"long_intro_submit",title:"Your Introduction",components:fields.map(([id,label,required,placeholder],index)=>({type:1,components:[{type:4,custom_id:id,label,style:index>=2?2:1,required,min_length:required?1:0,max_length:index>=2?300:80,placeholder}]}))}}),{headers:{"content-type":"application/json"}});
}
async function openLongIntro(i,env){
 if(!env.DB)return reply("The intro form is temporarily unavailable.");
 const saved=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='channel_id'").first();
 if(!saved||String(i.channel_id)!==String(saved.value))return reply("Please use the introduction form in #introductions.");
 return longIntroModal();
}
async function submitLongIntro(i,env){
 if(!env.DB)return reply("The intro form is temporarily unavailable.");
 const saved=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='channel_id'").first();
 const channelId=String(saved?.value||"");
 if(!channelId||String(i.channel_id)!==channelId)return reply("Please submit the form from #introductions.");
 const user=i.member?.user||i.user;
 if(!user?.id)return reply("I couldn't identify your Discord account.");
 const values=Object.fromEntries((i.data.components||[]).flatMap(row=>row.components||[]).map(component=>[component.custom_id,String(component.value||"").trim()]));
 const name=values.intro_name?.slice(0,80);
 if(!name)return reply("Add a name or nickname before submitting.");
 const sections=[
  ["🪪 Name / nickname",name],
  ["💬 Pronouns",values.intro_pronouns],
  ["🎮 Hobbies & top games",values.intro_interests],
  ["💜 Likes & favorites",values.intro_likes]
 ].filter(([,value])=>String(value||"").trim());
 const extraLabels={fun:"✨ Fun fact",pet:"🐾 Pets",from:"🌎 Where you’re from",region:"🌎 Where you’re from",language:"🗣️ Languages"};
 const extras=String(values.intro_extras||"").split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
 for(const line of extras){
  const match=/^(fun\s*fact|pets?|from(?:\s*\([^)]*\))?|region|languages?)\s*:\s*(.+)$/i.exec(line);
  if(match){const key=match[1].toLowerCase().split(/[\s(]/)[0].replace(/s$/,"");sections.push([extraLabels[key]||"✨ Fun fact",match[2].slice(0,300)]);}
  else sections.push(["✨ Extra details",line.slice(0,300)]);
 }
 const cleanName=name.replace(/[*_~`|]/g,"");
 const introDescription="Welcome, **"+cleanName+"**! Here’s a little about them:\n\n"+sections.map(([label,value])=>"### "+label+"\n"+String(value).slice(0,300)).join("\n\n");
 const payload={content:"<@"+user.id+"> shared an introduction 💜",embeds:[{color:0x8B5CF6,author:{name:"A new face in the Syndicate"},description:introDescription,...(user.avatar?{thumbnail:{url:"https://cdn.discordapp.com/avatars/"+user.id+"/"+user.avatar+".png?size=128"}}:{}),footer:{text:"Shadow Syndicate • Say hi and make them feel welcome"},timestamp:new Date().toISOString()}],allowed_mentions:{parse:[],users:[String(user.id)]}};
 const posted=await discordApi(env,"/channels/"+channelId+"/messages","POST",payload);
 if(posted.status!==200||!posted.data?.id)throw Error("Could not post introduction ("+posted.status+"): "+JSON.stringify(posted.data));
 return reply("Your intro is up in #introductions 💜");
}



// Introduction Studio — independent questions, private drafts and editable profiles.
const INTRO_SECTIONS={
 about:{title:"🪪 About Me",fields:[
  ["name","Name or nickname","What should we call you?",true,80,1],
  ["pronouns","Pronouns","Optional — only if you want to share.",false,80,1],
  ["bio","Describe yourself","Tell everyone a little about yourself.",false,650,2],
  ["region","Where you're from (broadly)","Country, state or region, not an address.",false,140,1],
  ["languages","Languages you speak","Which languages do you know?",false,160,1]]},
 interests:{title:"🎮 Interests & Games",fields:[
  ["games","Favorite games","Roblox, other games, genres, anything!",false,320,2],
  ["hobbies","Hobbies & pastimes","What do you love doing?",false,320,2],
  ["music","Music & artists","Songs, artists, genres and playlists.",false,320,2],
  ["watching","Movies, shows & books","Your favorites or recent discoveries.",false,320,2],
  ["creative","Your creative side","Art, writing, building, sports, projects...",false,320,2]]},
 favorites:{title:"💖 Favorites",fields:[
  ["food","Favorite food & snacks","Something you could eat any day.",false,250,2],
  ["colors","Colors & aesthetics","Your colors, styles or vibes.",false,250,2],
  ["characters","Characters & fandoms","Favorite characters and communities.",false,250,2],
  ["comfort","Little things you love","What makes your day better?",false,250,2],
  ["current","Currently obsessed with","What are you enjoying lately?",false,250,2]]},
 extras:{title:"✨ Fun Facts & Pets",fields:[
  ["funfact","A fun fact about you","Something unexpected or memorable.",false,320,2],
  ["pets","Your pets","Names, types and personalities.",false,320,2],
  ["talent","Talents & quirks","Hidden talents or funny habits.",false,320,2],
  ["askme","Ask me about...","A great conversation starter.",false,320,2],
  ["anything","Anything else?","Make this introduction your own!",false,450,2]]}
};
const INTRO_ORDER=["about","interests","favorites","extras"];
const INTRO_LABELS={
 name:"🪪 Name / nickname",pronouns:"💬 Pronouns",bio:"📝 A little about me",region:"🌎 From",
 languages:"🗣️ Languages",games:"🎮 Favorite games",hobbies:"🧩 Hobbies",music:"🎧 Music",
 watching:"🎬 Movies, shows & books",creative:"🎨 Creative interests",
 food:"🍿 Food & snacks",colors:"🎨 Colors & aesthetic",characters:"🌟 Characters & fandoms",
 comfort:"🌷 Things I love",current:"⚡ Current obsession",funfact:"✨ Fun fact",
 pets:"🐾 My pets",talent:"🌈 Talents & quirks",askme:"💬 Ask me about",anything:"💌 One more thing"
};
async function introTable(env){
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_intro_drafts(user_id TEXT PRIMARY KEY,data TEXT NOT NULL DEFAULT '{}',post_id TEXT,post_hash TEXT,publish_lease_until INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL)").run();
}
function introUser(i){return i.member?.user||i.user;}
async function introDraft(env,userId){
 await introTable(env);
 const row=await env.DB.prepare("SELECT * FROM community_intro_drafts WHERE user_id=?").bind(userId).first();
 let data={};try{data=JSON.parse(row?.data||"{}")}catch{}
 return {row,data:data&&typeof data==="object"&&!Array.isArray(data)?data:{}};
}
function introButtons(){
 return [
  {type:1,components:[
   {type:2,style:2,label:"🪪 About Me",custom_id:"intro_edit:about"},
   {type:2,style:2,label:"🎮 Interests",custom_id:"intro_edit:interests"},
   {type:2,style:2,label:"💖 Favorites",custom_id:"intro_edit:favorites"},
   {type:2,style:2,label:"✨ Fun & Pets",custom_id:"intro_edit:extras"}]},
  {type:1,components:[
   {type:2,style:2,label:"👀 Preview",custom_id:"intro_preview"},
   {type:2,style:3,label:"✅ Publish / Update",custom_id:"intro_publish"},
   {type:2,style:4,label:"🗑 Reset Draft",custom_id:"intro_reset"},
   {type:2,style:2,label:"🐾 Pet Photos",custom_id:"intro_pet_open"}]}
 ];
}
function introReply(content,embeds=[]){
 return discordResponse({type:4,data:{content,embeds,components:introButtons(),flags:64,allowed_mentions:{parse:[]}}});
}
function introEscape(value,max=230){
 return String(value||"").trim().slice(0,max).replace(/@/g,"＠").replace(/([\\*_~\x60|>])/g,"\\$1");
}
function introEmbeds(user,data,preview=false){
 const name=introEscape(data.name||"New Member",65);
 const avatar=user?.avatar?"https://cdn.discordapp.com/avatars/"+user.id+"/"+user.avatar+".png?size=256":"https://cdn.discordapp.com/embed/avatars/0.png";
 const layouts=[
  {key:"about",title:"💜 Meet "+name,color:0x8955DD,description:"There's more to everyone than a username. Here's their story."},
  {key:"interests",title:"🎮 Games, Hobbies & Creativity",color:0x7157C7,description:"A look at the worlds and activities they enjoy."},
  {key:"favorites",title:"💖 A Few Favorite Things",color:0xB36AD0,description:"The little things that make them smile."},
  {key:"extras",title:"✨ Beyond the Username",color:0x9066CF,description:"Fun facts, pets and conversation starters."}
 ];
 const output=[];
 for(const layout of layouts){
  const fields=INTRO_SECTIONS[layout.key].fields.filter(([id])=>String(data[id]||"").trim())
   .map(([id])=>({name:INTRO_LABELS[id],value:introEscape(data[id],id==="bio"?390:195)||"—",inline:false}));
  if(layout.key!=="about"&&!fields.length)continue;
  output.push({title:layout.title,description:layout.description,color:layout.color,fields,
   ...(layout.key==="about"?{
     author:{name:preview?"INTRODUCTION PREVIEW":"SHADOW SYNDICATE  •  MEMBER INTRODUCTION",icon_url:avatar},
     thumbnail:{url:avatar},
     footer:{text:"💜 Say hello, find common interests and make a new friend!"},
     timestamp:new Date().toISOString()
    }:{})});
 }
 return output;
}
async function introModal(i,env,section){
 const spec=INTRO_SECTIONS[section];
 if(!spec)return reply("That section is unavailable.");
 const user=introUser(i);
 if(!user?.id)return reply("Couldn't identify your Discord account.");
 let data={};
 try{
  // This lookup is best-effort. Opening the modal must not depend on D1.
  const row=await Promise.race([
   env.DB.prepare("SELECT data FROM community_intro_drafts WHERE user_id=?").bind(user.id).first(),
   new Promise(resolve=>setTimeout(()=>resolve(null),500))
  ]);
  if(row?.data){
   const parsed=JSON.parse(row.data);
   if(parsed&&typeof parsed==="object"&&!Array.isArray(parsed))data=parsed;
  }
 }catch(e){console.error("intro modal prefill",String(e));}
 // Compatible action-row text inputs, as in the previous working introduction form.
 const components=spec.fields.map(([id,label,placeholder,required,max,style])=>({
  type:1,components:[{type:4,custom_id:id,label,style,required,max_length:max,
   ...(required?{min_length:1}:{}),placeholder,
   ...(typeof data[id]==="string"&&data[id]?{value:data[id].slice(0,max)}:{})}]
 }));
 return discordResponse({type:9,data:{custom_id:"intro_save:"+section,title:spec.title.slice(0,45),components}});
}
// Acknowledge instantly, then edit that same private response after background work.
// Unlike a deferred callback, this produces an immediate visible response on Discord mobile.
function introQueuedWork(i,env,ctx,work,progress){
 const acknowledge=introReply("⏳ "+progress);
 ctx.waitUntil((async()=>{
  let result;
  try{result=await work();}
  catch(e){console.error("intro job",String(e));result=reply("I couldn't finish that action. Your saved information was not intentionally changed.");}
  let data={content:"The action ended without a response."};
  try{
   const body=result instanceof Response?await result.json():result;
   if(body?.data)data=body.data;
  }catch(e){console.error("intro job parse",String(e));}
  const response={
   content:typeof data.content==="string"?data.content:"Done.",
   embeds:Array.isArray(data.embeds)?data.embeds:[],
   components:Array.isArray(data.components)?data.components:[],
   allowed_mentions:{parse:[]}
  };
  await editInteractionReply(i,response);
 })());
 return acknowledge;
}
function introPetLauncher(){
 const petChannel="1572097271401680936";
 return discordResponse({type:4,data:{
  flags:64,allowed_mentions:{parse:[]},
  embeds:[{color:0xAC72D8,title:"🐾 Share Your Pet Pictures",
   description:"Show off your pets with up to **10 photos** and a message of your own. The bot will post your gallery in <#"+petChannel+"> and tag you.\n\n**Tap Upload Photos below** to select pictures and add a caption. If Discord mobile can't open the upload form, you can still post pictures directly in the pet channel.",
   footer:{text:"Shadow Syndicate • Pet Gallery"}}],
  components:[{type:1,components:[
   {type:2,style:1,label:"📸 Upload Photos",custom_id:"intro_pet_upload"},
   {type:2,style:5,label:"🐾 Open Pet Pictures",url:"https://discord.com/channels/"+GUILD_ID+"/"+petChannel}
  ]}]
 }});
}
function introPhotoModal(){
 return discordResponse({type:9,data:{custom_id:"intro_pet_submit",title:"🐾 Share Your Pet Photos",components:[
  {type:18,label:"Pet names (optional)",component:{type:4,custom_id:"pet_names",style:1,required:false,max_length:140,placeholder:"Who are we looking at?"}},
  {type:18,label:"Your message / photo caption",description:"Give your pictures a personal touch.",component:{type:4,custom_id:"pet_caption",style:2,required:false,max_length:650,placeholder:"Tell us about your pets or a funny story."}},
  {type:18,label:"Upload pet photos",description:"1–10 pictures, up to 45 MB total. All photos post in one gallery.",
   component:{type:19,custom_id:"pet_files",min_values:1,max_values:10,file_types:["image"],required:true}}
 ]}});
}
function introValues(i){
 const result={};
 for(const item of i.data?.components||[]){
  for(const child of [item.component,...(item.components||[])].filter(Boolean)){
   if(child.custom_id&&typeof child.value==="string")result[child.custom_id]=child.value.trim();
   else if(child.custom_id&&Array.isArray(child.values))result[child.custom_id]=child.values;
  }
 }
 return result;
}
async function introHome(i,env){
 const user=introUser(i);if(!user?.id)return reply("Could not identify your Discord account.");
 const {data,row}=await introDraft(env,user.id);
 const progress=INTRO_ORDER.map(section=>{
  const spec=INTRO_SECTIONS[section];
  const count=spec.fields.filter(([id])=>String(data[id]||"").trim()).length;
  return (count?"✅":"▫️")+" **"+spec.title+"** — "+count+" / "+spec.fields.length+" prompts";
 }).join("\n");
 return introReply("Welcome to your private introduction studio. Complete whichever sections you'd like, preview, and publish when you're ready.",[
  {title:"💜 Your Introduction Studio",color:0x8955DD,
   description:progress+"\n\n**Your answers save automatically between sections.** Everything except your name or nickname is optional.",
   footer:{text:row?.post_id?"Already introduced? Publishing will edit your existing post.":"Preview your profile before sharing it with the server."}}
 ]);
}
async function introSave(i,env,section){
 const user=introUser(i),spec=INTRO_SECTIONS[section];
 if(!user?.id||!spec)return reply("That section could not be saved.");
 const vals=introValues(i),{data}=await introDraft(env,user.id);
 for(const [id] of spec.fields)if(Object.prototype.hasOwnProperty.call(vals,id))data[id]=String(vals[id]||"").trim();
 if(section==="about"&&!String(data.name||"").trim())return introReply("Add a name or nickname in the **About Me** section first.");
 await env.DB.prepare("INSERT INTO community_intro_drafts(user_id,data,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data,updated_at=excluded.updated_at")
  .bind(user.id,JSON.stringify(data),new Date().toISOString()).run();
 return introReply("✅ **"+spec.title+"** saved! Continue with another section, or preview your profile.");
}
async function introPreview(i,env){
 const user=introUser(i);if(!user?.id)return reply("Could not identify your Discord account.");
 const {data}=await introDraft(env,user.id);
 if(!String(data.name||"").trim())return introReply("Start in **🪪 About Me** and add your name or nickname.");
 return introReply("👀 **Only you can see this preview.** Edit any section or publish when you like the result.",introEmbeds(user,data,true));
}
async function introReset(i,env){
 const user=introUser(i);if(!user?.id)return reply("Could not identify your Discord account.");
 await introTable(env);
 await env.DB.prepare("UPDATE community_intro_drafts SET data='{}',updated_at=? WHERE user_id=?").bind(new Date().toISOString(),user.id).run();
 return introReply("🗑 Your draft is cleared. Any introduction you've already published will stay in the channel.");
}



async function introPublish(i,env){
 const user=introUser(i);if(!user?.id)return reply("Could not identify your Discord account.");
 const {row,data}=await introDraft(env,user.id);
 if(!String(data.name||"").trim())return introReply("Please add a name or nickname in **🪪 About Me** first.");
 const saved=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='channel_id'").first();
 const channel=String(saved?.value||"");
 if(!/^\d{15,22}$/.test(channel))return introReply("Introductions aren't configured yet. Please try again.");
 const hash=JSON.stringify(data);
 if(row?.post_id&&row.post_hash===hash)return introReply("💜 Your introduction is already published and up to date! Feel free to edit any section.");
 // Prevent accidental duplicate posts from quick double-taps.
 const lease=await env.DB.prepare("UPDATE community_intro_drafts SET publish_lease_until=? WHERE user_id=? AND publish_lease_until<?")
  .bind(Date.now()+75000,user.id,Date.now()).run();
 if(Number(lease.meta?.changes||0)!==1)return introReply("Your introduction is being published already. Check the channel in a moment.");
 try{
  const payload={content:"💜 <@"+user.id+"> shared their introduction!",
   embeds:introEmbeds(user,data),allowed_mentions:{parse:[],users:[String(user.id)]}};
  let sent=null;
  if(row?.post_id){
   sent=await discordApi(env,"/channels/"+channel+"/messages/"+row.post_id,"PATCH",payload);
   if(sent.status===404)sent=null;
  }
  if(!sent)sent=await discordApi(env,"/channels/"+channel+"/messages","POST",payload);
  if(![200,201].includes(sent.status)||!sent.data?.id)throw Error("Introduction post HTTP "+sent.status+" "+JSON.stringify(sent.data).slice(0,200));
  await env.DB.prepare("UPDATE community_intro_drafts SET post_id=?,post_hash=?,publish_lease_until=0,updated_at=? WHERE user_id=?")
   .bind(String(sent.data.id),hash,new Date().toISOString(),user.id).run();
  return introReply("✅ **Introduction "+(row?.post_id&&row.post_id===sent.data.id?"updated":"published")+"!**\nhttps://discord.com/channels/"+GUILD_ID+"/"+channel+"/"+sent.data.id+"\n\nYou can update it without creating duplicates.");
 }catch(e){
  console.error("intro publish error",String(e));
  await env.DB.prepare("UPDATE community_intro_drafts SET publish_lease_until=0 WHERE user_id=?").bind(user.id).run();
  return introReply("Couldn't publish just now. Your draft is still saved — please try again.");
 }
}
async function introPetSubmit(i,env){
 const user=introUser(i);if(!user?.id)return reply("Could not identify your Discord account.");
 const saved=await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='pet_channel_id'").first();
 const channel=String(saved?.value||"");
 if(!/^\d{15,22}$/.test(channel))return reply("Pet Pictures isn't configured yet.");
 const values=introValues(i),ids=Array.isArray(values.pet_files)?values.pet_files:[];
 const resolved=i.data?.resolved?.attachments||{};
 if(ids.length<1||ids.length>10||new Set(ids).size!==ids.length)return reply("Please choose between 1 and 10 different pet pictures.");
 const attachments=ids.map(id=>resolved[id]);
 if(attachments.some(a=>!a))return reply("Discord didn't provide every selected photo. Please try the upload again.");
 const allowedExt=new Set(["jpg","jpeg","png","gif","webp","heic","heif","avif"]);
 const mimeForExt={jpg:"image/jpeg",jpeg:"image/jpeg",png:"image/png",gif:"image/gif",webp:"image/webp",heic:"image/heic",heif:"image/heif",avif:"image/avif"};
 let bytesExpected=0;
 const checked=[];
 for(const photo of attachments){
  let uri;try{uri=new URL(String(photo.url||""))}catch{return reply("One of the photos had an invalid upload URL.");}
  const ext=String(photo.filename||"").split(".").pop().toLowerCase();
  const type=String(photo.content_type||mimeForExt[ext]||"").toLowerCase();
  const size=Number(photo.size||0);
  if(uri.protocol!=="https:"||!["cdn.discordapp.com","media.discordapp.net"].includes(uri.hostname)||
    !allowedExt.has(ext)||!type.startsWith("image/")||!Number.isFinite(size)||size<=0||size>20*1024*1024)
   return reply("Please select JPG, PNG, GIF, WebP, HEIC or AVIF pictures, each under 20 MB.");
  bytesExpected+=size;
  checked.push({url:String(photo.url),type,ext,size});
 }
 // One Discord gallery keeps the caption and every picture together. Limit total
 // request size to stay beneath Cloudflare Worker memory/runtime limits.
 if(bytesExpected>45*1024*1024)return reply("Your pictures total more than 45 MB. Please share them in two smaller uploads so none get lost.");
 const names=introEscape(values.pet_names,140),caption=introEscape(values.pet_caption,600);
 let loaded;
 try{
  loaded=await Promise.all(checked.map(async(photo,index)=>{
   const response=await fetch(photo.url,{redirect:"error",signal:AbortSignal.timeout(12000)});
   if(!response.ok)throw Error("Photo "+(index+1)+" unavailable: HTTP "+response.status);
   const body=await response.arrayBuffer();
   if(body.byteLength>20*1024*1024||!body.byteLength)throw Error("Photo "+(index+1)+" invalid size");
   return {body,type:photo.type,filename:"pet-photo-"+(index+1)+"."+photo.ext};
  }));
 }catch(e){
  console.error("pet gallery downloads",String(e));
  return reply("Discord couldn't retrieve every photo. Nothing was posted; please try the upload again.");
 }
 const form=new FormData(),fileRecords=[];
 for(let index=0;index<loaded.length;index++){
  const file=loaded[index];
  form.append("files["+index+"]",new Blob([file.body],{type:file.type}),file.filename);
  fileRecords.push({id:index,filename:file.filename});
 }
 const payload={
  content:"🐾 Pet photos from <@"+user.id+">!",
  embeds:[{title:"🐾 Meet the Pets",color:0xAC72D8,
   description:(names?"**Meet "+names+"**\n\n":"")+(caption||"A little pet happiness for the crew!"),
   footer:{text:"Shadow Syndicate • Pet Pictures • "+loaded.length+" photo"+(loaded.length===1?"":"s")},
   timestamp:new Date().toISOString()}],
  attachments:fileRecords,allowed_mentions:{parse:[],users:[String(user.id)]}
 };
 form.append("payload_json",JSON.stringify(payload));
 try{
  const response=await fetch("https://discord.com/api/v10/channels/"+channel+"/messages",{
   method:"POST",headers:{Authorization:"Bot "+env.DISCORD_BOT_TOKEN},body:form,
   signal:AbortSignal.timeout(15000)});
  const result=await response.json().catch(()=>null);
  if(![200,201].includes(response.status)||!result?.id){
   console.error("pet gallery rejected",response.status,JSON.stringify(result).slice(0,350));
   return reply("Discord couldn't post the photo gallery ("+response.status+"). Nothing was confirmed as posted. Please try again.");
  }
  return reply("🐾 **All "+loaded.length+" photos were posted together!**\nhttps://discord.com/channels/"+GUILD_ID+"/"+channel+"/"+result.id+"\nYour caption and Discord tag are included.");
 }catch(e){
  console.error("pet gallery post",String(e));
  return reply("Discord did not confirm the photo gallery. Please check #pet-pictures before retrying to avoid duplicate pictures.");
 }
}
async function introStudioDiagnostics(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_intro_diagnostics(id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL,details TEXT NOT NULL,updated_at TEXT NOT NULL)").run();
 const existing=await env.DB.prepare("SELECT status,updated_at FROM community_intro_diagnostics WHERE id=1").first();
 if(existing?.status==="ready"&&Date.now()-Date.parse(existing.updated_at)<10*60*1000)return;
 const read=async(key)=>(await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key=?").bind(key).first())?.value;
 const panelId=await read("panel_id"),panelChannel=await read("panel_channel_id"),introChannel=await read("channel_id"),petChannel=await read("pet_channel_id");
 const checks={};
 const snowflake=s=>/^\d{15,22}$/.test(String(s||""));
 if(snowflake(panelId)&&snowflake(panelChannel)){
  const response=await discordApi(env,"/channels/"+panelChannel+"/messages/"+panelId);
  checks.panel=response.status===200&&response.data?.author?.id===APPLICATION_ID&&
    response.data?.components?.some(row=>row.components?.some(button=>button.custom_id==="intro_studio_open"))&&
    response.data?.components?.some(row=>row.components?.some(button=>button.custom_id==="intro_pet_open"))? "ok":"HTTP "+response.status+" / incorrect panel";
 }else checks.panel="not configured";
 for(const [key,id] of [["introductions",introChannel],["pet_pictures",petChannel]]){
  if(!snowflake(id)){checks[key]="not configured";continue;}
  const r=await discordApi(env,"/channels/"+id);
  checks[key]=r.status===200&&String(r.data?.guild_id)===String(GUILD_ID)?"ok":"HTTP "+r.status;
 }
 const introModalValid=INTRO_ORDER.every(key=>INTRO_SECTIONS[key].fields.length===5);
 const petPayload=await introPhotoModal().json();
 const petComponent=petPayload.data?.components?.find(c=>c.component?.type===19)?.component;
 checks.forms=introModalValid&&petComponent?.max_values===10&&petComponent?.file_types?.includes("image")?"ok":"invalid form configuration";
 const appResponse=await discordApi(env,"/applications/@me");
 const liveApplication=appResponse.status===200?appResponse.data:null;
 const endpointUrl=String(liveApplication?.interactions_endpoint_url||"");
 const expectedHost="syndicate-discord.syndicate-hub.workers.dev";
 checks.interaction_endpoint=appResponse.status===200
   ?(endpointUrl.includes(expectedHost)&&endpointUrl.endsWith("/discord/interactions")?"ok":"configured to "+(endpointUrl||"(none)"))
   :"Discord application lookup HTTP "+appResponse.status;
 checks.signing_key=liveApplication?.verify_key
   ?(String(liveApplication.verify_key).toLowerCase()===String(PUBLIC_KEY).toLowerCase()?"ok":"mismatch")
   :"verify_key unavailable (HTTP "+appResponse.status+")";
 const status=Object.values(checks).every(x=>x==="ok")?"ready":"error";
 await env.DB.prepare("INSERT INTO community_intro_diagnostics(id,status,details,updated_at) VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,details=excluded.details,updated_at=excluded.updated_at")
  .bind(status,JSON.stringify(checks),new Date().toISOString()).run();
 if(status!=="ready")console.error("intro studio diagnostics",JSON.stringify(checks));
}



const MUTATIONS_WIKI_URL="https://storagehunters.fandom.com/wiki/Mutations";
const MUTATIONS_WIKI_API="https://storagehunters.fandom.com/api.php?action=parse&page=Mutations&prop=wikitext&format=json&formatversion=2";
const MUTATIONS_CHANNEL_NAME="🧬・mutations";
const MUTATIONS_CHANNEL_TOPIC="Currently obtainable Storage Hunters: Open World mutations and multipliers. Fandom values sync hourly; expired limited-event entries are hidden.";
const MUTATIONS_FALLBACK=[
 {name:"Dirty",multiplier:"0.8x"},{name:"Pure",multiplier:"1.5x"},{name:"Silver",multiplier:"2x"},
 {name:"Gold",multiplier:"4x"},{name:"Corrupted",multiplier:"6x"},{name:"Diamond",multiplier:"8x"},
 {name:"Gem",multiplier:"10x"},{name:"Chrome",multiplier:"12x"},{name:"Hologram",multiplier:"15x"},
 {name:"Void",multiplier:"35x"},{name:"Secret",multiplier:"?"},{name:"Rainbow",multiplier:"?"},
 {name:"Huge",multiplier:"?"},{name:"Tiny",multiplier:"2x"},{name:"Moonlit",multiplier:"1.5x"},
 {name:"Firefly",multiplier:"5x"},{name:"Cobwebbed",multiplier:"1.2x"},{name:"Antique",multiplier:"2x"},
 {name:"Ancient",multiplier:"5x"},{name:"Timeless",multiplier:"12x"},{name:"Spotless",multiplier:"3x"},
 {name:"Wet",multiplier:"6x"},{name:"Shocked",multiplier:"6x"}
];
function mutationCellText(value){
 return String(value||"").replace(/<!--[\s\S]*?-->/g,"").replace(/<ref[^>]*>[\s\S]*?<\/ref>/gi,"")
  .replace(/\[\[([^|\]]+)\|([^\]]+)\]\]/g,"$2").replace(/\[\[([^\]]+)\]\]/g,"$1")
  .replace(/\[[^\s\]]+\s+([^\]]+)\]/g,"$1").replace(/\{\{[^{}]*\}\}/g," ")
  .replace(/<[^>]+>/g," ").replace(/'{2,}/g,"").replace(/&nbsp;|&#160;/gi," ")
  .replace(/&amp;/gi,"&").replace(/&quot;/gi,'"').replace(/&#39;|&apos;/gi,"'")
  .replace(/&#(\d+);/g,(_,n)=>String.fromCodePoint(Number(n)))
  .replace(/&#x([0-9a-f]+);/gi,(_,n)=>String.fromCodePoint(parseInt(n,16)))
  .replace(/\s+/g," ").trim();
}
function mutationRowsFromWiki(source){
 const tables=[...String(source||"").matchAll(/\{\|[\s\S]*?\|\}/g)].map(m=>m[0]);
 const table=tables.find(t=>/mutation/i.test(t)&&/multiplier/i.test(t));
 if(!table)return [];
 const rows=[];
 for(const block of table.split(/^\s*\|-\s*$/m)){
  const cells=[];
  for(const line of block.split(/\r?\n/)){
   const trimmed=line.trim();
   if(!trimmed.startsWith("|")||trimmed.startsWith("|}"))continue;
   cells.push(...trimmed.replace(/^\|+\s*/,"").split(/\s*\|\|\s*/));
  }
  if(cells.length<2)continue;
  const name=mutationCellText(cells[0]),multiplier=mutationCellText(cells[1]),extra=cells.slice(2).map(mutationCellText).join(" ");
  if(!name||/^(mutation|name)$/i.test(name)||/multiplier/i.test(name))continue;
  if(/\b(unobtainable|unavailable|not obtainable|not available|removed|retired|disabled|inactive|event ended|ended)\b/i.test(multiplier+" "+extra))continue;
  rows.push({name,multiplier:/^(unknown|tba|n\/a|\?)$/i.test(multiplier)?"?":multiplier});
 }
 return rows;
}
function normalizeMutationRows(rows){
 const seen=new Set();
 return rows.map(r=>({name:String(r.name||"").trim(),multiplier:String(r.multiplier||"?").trim()}))
  .filter(r=>r.name&&!/^black$/i.test(r.name)&&!/\b(unobtainable|unavailable|not obtainable|not available|removed|retired|disabled|inactive|event ended|ended)\b/i.test(r.multiplier))
  .filter(r=>{const key=r.name.toLowerCase().replace(/[^a-z0-9]+/g,"");if(!key||seen.has(key))return false;seen.add(key);return true;})
  .sort((a,b)=>{const av=parseFloat(a.multiplier),bv=parseFloat(b.multiplier),an=Number.isFinite(av)?av:Infinity,bn=Number.isFinite(bv)?bv:Infinity;return an-bn||a.name.localeCompare(b.name);});
}
async function fetchMutationRowsFromGitHub(){
 const url="https://api.github.com/repos/ThatOneThing91/Syndicate-Hub/contents/data/mutations-active.json?ref=mutation-data&refresh="+Date.now();
 const response=await fetch(url,{headers:{accept:"application/vnd.github+json","x-github-api-version":"2022-11-28","user-agent":"SyndicateHubMutationSync/1.0","cache-control":"no-cache"},cf:{cacheTtl:0,cacheEverything:false},signal:AbortSignal.timeout(12000)});
 if(!response.ok)throw Error("Mutation data HTTP "+response.status);
 const file=await response.json();
 if(file?.encoding!=="base64"||typeof file.content!=="string")throw Error("Mutation data file has an invalid encoding");
 const decoded=Uint8Array.from(atob(file.content.replace(/\s+/g,"")),ch=>ch.charCodeAt(0));
 const data=JSON.parse(new TextDecoder().decode(decoded));
 if(data?.source!==MUTATIONS_WIKI_URL||!Array.isArray(data?.mutations))throw Error("Mutation data file has an invalid shape");
 const rows=normalizeMutationRows(data.mutations);
 if(rows.length<10)throw Error("Mutation data file returned too few active rows");
 return rows;
}
async function moveMutationsChannelBelowRules(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS mutations_reference_state(id INTEGER PRIMARY KEY CHECK(id=1),channel_id TEXT,message_id TEXT,data_signature TEXT,last_attempt INTEGER,last_success INTEGER)").run();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS mutations_category_move_state(id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL,channel_id TEXT,category_id TEXT,rules_channel_id TEXT,position INTEGER,last_error TEXT,updated_at TEXT NOT NULL,lease_until INTEGER NOT NULL DEFAULT 0)").run();
 const now=Date.now(),nowIso=new Date(now).toISOString();
 await env.DB.prepare("INSERT OR IGNORE INTO mutations_category_move_state(id,status,updated_at,lease_until) VALUES(1,'pending',?,0)").bind(nowIso).run();
 const prior=await env.DB.prepare("SELECT status,lease_until FROM mutations_category_move_state WHERE id=1").first();
 if(prior?.status==="done"||Number(prior?.lease_until||0)>now)return;
 const claim=await env.DB.prepare("UPDATE mutations_category_move_state SET lease_until=? WHERE id=1 AND status!='done' AND lease_until<=?").bind(now+45000,now).run();
 if(!claim.meta?.changes)return;
 try{
  const norm=v=>String(v||"").toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g,"").replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
  const list=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
  if(list.status!==200||!Array.isArray(list.data))throw Error("Could not read server channels (HTTP "+list.status+").");
  const state=await env.DB.prepare("SELECT channel_id FROM mutations_reference_state WHERE id=1").first();
  const channel=list.data.find(c=>c.type===0&&state?.channel_id&&String(c.id)===String(state.channel_id))||list.data.find(c=>c.type===0&&norm(c.name)==="mutations");
  if(!channel)throw Error("Could not find the existing mutations channel.");
  const category=list.data.find(c=>c.type===4&&norm(c.name)==="welcome-to-the-society");
  if(!category)throw Error("Could not find the Welcome to the Society category.");
  const children=list.data.filter(c=>c.type!==4&&String(c.parent_id||"")===String(category.id)).sort((a,b)=>Number(a.position||0)-Number(b.position||0)||String(a.id).localeCompare(String(b.id)));
  const rules=children.find(c=>norm(c.name)==="rules")||children.find(c=>norm(c.name).includes("rule"));
  const withoutMutation=children.filter(c=>String(c.id)!==String(channel.id));
  const anchor=rules||withoutMutation[withoutMutation.length-1];
  if(!anchor)throw Error("The Welcome to the Society category has no channel to place mutations after.");
  const anchorIndex=withoutMutation.findIndex(c=>String(c.id)===String(anchor.id));
  if(anchorIndex<0)throw Error("Could not resolve the mutations channel placement point.");
  const ordered=[...withoutMutation.slice(0,anchorIndex+1),channel,...withoutMutation.slice(anchorIndex+1)];
  const desiredPosition=Number(anchor.position||0)+1;
  const changes=[{id:String(channel.id),parent_id:String(category.id),position:desiredPosition,lock_permissions:true}];
  let previousPosition=desiredPosition;
  for(const sibling of ordered.slice(anchorIndex+2)){
   const oldPosition=Number(sibling.position||0),newPosition=Math.max(oldPosition,previousPosition+1);
   if(newPosition!==oldPosition)changes.push({id:String(sibling.id),position:newPosition});
   previousPosition=newPosition;
  }
  const currentIndex=children.findIndex(c=>String(c.id)===String(channel.id));
  const anchorCurrentIndex=children.findIndex(c=>String(c.id)===String(anchor.id));
  const alreadyPlaced=String(channel.parent_id||"")===String(category.id)&&currentIndex===anchorCurrentIndex+1;
  if(!alreadyPlaced){
   const moved=await discordApi(env,"/guilds/"+GUILD_ID+"/channels","PATCH",changes);
   if(moved.status!==204)throw Error("Discord rejected the channel move (HTTP "+moved.status+").");
  }
  const verifyList=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
  if(verifyList.status!==200||!Array.isArray(verifyList.data))throw Error("Could not verify the channel move (HTTP "+verifyList.status+").");
  const verified=verifyList.data.filter(c=>c.type!==4&&String(c.parent_id||"")===String(category.id)).sort((a,b)=>Number(a.position||0)-Number(b.position||0)||String(a.id).localeCompare(String(b.id)));
  const verifiedAnchorIndex=verified.findIndex(c=>String(c.id)===String(anchor.id)),mi=verified.findIndex(c=>String(c.id)===String(channel.id));
  if(mi!==verifiedAnchorIndex+1)throw Error("The mutations channel did not settle in its intended position.");
  await env.DB.prepare("UPDATE mutations_category_move_state SET status='done',channel_id=?,category_id=?,rules_channel_id=?,position=?,last_error=NULL,updated_at=?,lease_until=0 WHERE id=1").bind(String(channel.id),String(category.id),rules?String(rules.id):null,Number(verified[mi].position||0),new Date().toISOString()).run();
 }catch(e){
  await env.DB.prepare("UPDATE mutations_category_move_state SET status='error',last_error=?,updated_at=?,lease_until=0 WHERE id=1").bind(String(e).slice(0,1000),new Date().toISOString()).run();
  throw e;
 }finally{
  await env.DB.prepare("UPDATE mutations_category_move_state SET lease_until=0 WHERE id=1").run().catch(()=>{});
 }
}

async function maintainMutationsReferenceChannel(env){
 if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS mutations_reference_state(id INTEGER PRIMARY KEY CHECK(id=1),channel_id TEXT,message_id TEXT,data_signature TEXT,last_attempt INTEGER,last_success INTEGER)").run();
 const mutationStateCols=await env.DB.prepare("PRAGMA table_info(mutations_reference_state)").all();
 if(!(mutationStateCols.results||[]).some(c=>c.name==="last_error"))await env.DB.prepare("ALTER TABLE mutations_reference_state ADD COLUMN last_error TEXT").run();
 const now=Date.now(),state=await env.DB.prepare("SELECT channel_id,message_id,data_signature,last_attempt,last_success FROM mutations_reference_state WHERE id=1").first();
 const failed=!!(state?.last_success&&state?.last_attempt&&Number(state.last_attempt)>Number(state.last_success));
 const interval=failed||!state?.last_success?900000:300000;
 if(state?.last_attempt&&now-Number(state.last_attempt)<interval)return;
 const norm=v=>String(v||"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
 const list=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
 if(list.status!==200||!Array.isArray(list.data))throw Error("Could not list Discord channels (HTTP "+list.status+").");
 let channel=null;
 if(state?.channel_id){const r=await discordApi(env,"/channels/"+state.channel_id);if(r.status===200&&String(r.data?.guild_id)===String(GUILD_ID))channel=r.data;}
 if(!channel)channel=list.data.find(c=>c.type===0&&norm(c.name)==="mutations")||null;
 if(!channel){
  const updates=list.data.find(c=>String(c.id)===String(SCRIPT_RELEASE_CHANNEL));
  const category=list.data.find(c=>c.type===4&&/storage-hunters|roblox|game-info|game-guide/.test(norm(c.name)))
   ||(updates?.parent_id?list.data.find(c=>c.type===4&&String(c.id)===String(updates.parent_id)):null);
  const created=await discordApi(env,"/guilds/"+GUILD_ID+"/channels","POST",{
   name:MUTATIONS_CHANNEL_NAME,type:0,topic:MUTATIONS_CHANNEL_TOPIC,
   ...(category?{parent_id:category.id,permission_overwrites:category.permission_overwrites||[]}:{})
  });
  if(![200,201].includes(created.status)||!created.data?.id)throw Error("Could not create mutations channel (HTTP "+created.status+").");
  channel=created.data;
 }
 if(channel.name!==MUTATIONS_CHANNEL_NAME||channel.topic!==MUTATIONS_CHANNEL_TOPIC){
  const r=await discordApi(env,"/channels/"+channel.id,"PATCH",{name:MUTATIONS_CHANNEL_NAME,topic:MUTATIONS_CHANNEL_TOPIC});
  if(r.status!==200)throw Error("Could not style mutations channel (HTTP "+r.status+").");channel=r.data;
 }
 let rows,usedFallback=false,fetchError="";
 try{rows=await fetchMutationRowsFromGitHub();}
 catch(e){
  usedFallback=true;fetchError=String(e).slice(0,350);
  if(state?.data_signature){
   await env.DB.prepare("INSERT INTO mutations_reference_state(id,channel_id,message_id,data_signature,last_attempt,last_success) VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id,last_attempt=excluded.last_attempt")
    .bind(String(channel.id),state.message_id||null,state.data_signature,now,state.last_success||null).run();
   await env.DB.prepare("UPDATE mutations_reference_state SET last_error=? WHERE id=1").bind(fetchError).run();
   throw e;
  }
  rows=normalizeMutationRows(MUTATIONS_FALLBACK);
 }
 const signature=rows.map(r=>r.name+"|"+r.multiplier).join("\n"),nowIso=new Date(now).toISOString();
 const intro=usedFallback?"Showing the last indexed Fandom roster while synced data is unavailable; the bot will retry.":"Currently obtainable mutations with Fandom multipliers. Limited-event entries are included only while their event is live; unknown values remain marked with a question mark.";
 const lines=rows.map(r=>"• **"+r.name.replace(/([*_~|])/g,"\\$1")+"** — "+r.multiplier.replace(/([*_~|])/g,"\\$1"));
 const chunks=[];let chunk="";
 for(const line of lines){if(chunk&&chunk.length+line.length+1>1450){chunks.push(chunk);chunk="";}chunk+=(chunk?"\n":"")+line;}
 if(chunk)chunks.push(chunk);
 if(!chunks.length||chunks.length>3)throw Error("Mutation roster could not fit in a single reference message.");
 const embeds=chunks.map((body,i)=>({title:i===0?"🧬 Storage Hunters: Open World — Mutation Multipliers":"Mutations (continued)",url:MUTATIONS_WIKI_URL,description:(i===0?intro+"\n\n":"")+body,color:0x7655D8,footer:{text:"Fandom multipliers • availability checks hourly"},timestamp:nowIso}));
 let message=null;
 if(state?.message_id){const old=await discordApi(env,"/channels/"+channel.id+"/messages/"+state.message_id);if(old.status===200&&old.data?.author?.id===APPLICATION_ID)message=old.data;}
 if(!message){const recent=await discordApi(env,"/channels/"+channel.id+"/messages?limit=50");if(recent.status===200&&Array.isArray(recent.data))message=recent.data.find(m=>m.author?.id===APPLICATION_ID&&m.embeds?.some(x=>String(x.title||"").startsWith("🧬 Storage Hunters: Open World — Mutation Multipliers")))||null;}
 if(message&&state?.data_signature===signature){
  await env.DB.prepare("UPDATE mutations_reference_state SET last_attempt=?,last_success=?,last_error=NULL WHERE id=1").bind(now,now).run();
  return;
 }
 let messageId=message?.id||null;
 if(messageId){const r=await discordApi(env,"/channels/"+channel.id+"/messages/"+messageId,"PATCH",{embeds,allowed_mentions:{parse:[]}});if(r.status!==200)throw Error("Could not update mutation reference (HTTP "+r.status+").");}
 else{const r=await discordApi(env,"/channels/"+channel.id+"/messages","POST",{embeds,allowed_mentions:{parse:[]}});if(![200,201].includes(r.status)||!r.data?.id)throw Error("Could not post mutation reference (HTTP "+r.status+").");messageId=r.data.id;}
 await env.DB.prepare("INSERT INTO mutations_reference_state(id,channel_id,message_id,data_signature,last_attempt,last_success) VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id,message_id=excluded.message_id,data_signature=excluded.data_signature,last_attempt=excluded.last_attempt,last_success=excluded.last_success")
  .bind(String(channel.id),String(messageId),signature,now,usedFallback?(state?.last_success||null):now).run();
 await env.DB.prepare("UPDATE mutations_reference_state SET last_error=? WHERE id=1").bind(fetchError||null).run();
}

async function verifyMutationSyncWorkflow(req){
 try{
  const token=(req.headers.get("authorization")||"").replace(/^Bearer /,""),parts=token.split(".");
  if(parts.length!==3||token.length>20000)return null;
  const parse=p=>JSON.parse(new TextDecoder().decode(decodeBase64Url(p)));
  const header=parse(parts[0]),claims=parse(parts[1]),now=Math.floor(Date.now()/1000);
  if(header.alg!=="RS256"||typeof header.kid!=="string"||claims.iss!=="https://token.actions.githubusercontent.com"||claims.aud!=="syndicate-mutation-sync"||String(claims.repository_id)!=="1430686359"||claims.repository!=="ThatOneThing91/Syndicate-Hub"||claims.ref!=="refs/heads/main"||claims.workflow_ref!=="ThatOneThing91/Syndicate-Hub/.github/workflows/mutations-sync.yml@refs/heads/main"||!["push","schedule","workflow_dispatch"].includes(claims.event_name)||!Number.isFinite(claims.exp)||claims.exp<=now||!Number.isFinite(claims.nbf)||claims.nbf>now+30)return null;
  const response=await fetch("https://token.actions.githubusercontent.com/.well-known/jwks",{signal:AbortSignal.timeout(5000)});
  if(!response.ok)return null;
  const jwk=(await response.json()).keys.find(k=>k.kid===header.kid&&k.kty==="RSA");
  if(!jwk)return null;
  const key=await crypto.subtle.importKey("jwk",jwk,{name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"},false,["verify"]);
  if(!await crypto.subtle.verify("RSASSA-PKCS1-v1_5",key,decodeBase64Url(parts[2]),new TextEncoder().encode(parts[0]+"."+parts[1])))return null;
  return claims;
 }catch{return null}
}
async function acceptMutationSync(req,env){
 const claims=await verifyMutationSyncWorkflow(req);
 if(!claims)return new Response("Unauthorized",{status:401});
 let body;try{body=await req.json()}catch{return new Response("Invalid JSON",{status:400})}
 if(!Array.isArray(body.mutations)||!body.mutations.length||body.mutations.length>150||body.commit!==claims.sha||!/^[a-f0-9]{40}$/i.test(String(body.commit||""))||body.source!==MUTATIONS_WIKI_URL)return new Response("Invalid mutation update",{status:400});
 const inactive=/\b(unobtainable|unavailable|not obtainable|not available|removed|retired|disabled|inactive|event ended|ended)\b/i;
 const rows=[];const seen=new Set();
 for(const item of body.mutations){
  const name=String(item?.name||"").trim(),multiplier=String(item?.multiplier||"?").trim(),status=String(item?.status||"");
  if(!name||name.length>100||multiplier.length>80||/[\r\n]/.test(name+multiplier))continue;
  if(/^black$/i.test(name)||item?.available===false||inactive.test(multiplier+" "+status))continue;
  const key=name.toLowerCase().replace(/[^a-z0-9]+/g,"");
  if(!key||seen.has(key))continue;seen.add(key);
  rows.push({name,multiplier:/^(unknown|tba|n\/a|\?)$/i.test(multiplier)?"?":multiplier});
 }
 rows.sort((a,b)=>{const av=parseFloat(a.multiplier),bv=parseFloat(b.multiplier),an=Number.isFinite(av)?av:Infinity,bn=Number.isFinite(bv)?bv:Infinity;return an-bn||a.name.localeCompare(b.name);});
 if(!rows.length)return new Response("No available mutations in payload",{status:400});
 const state=await env.DB.prepare("SELECT channel_id,message_id FROM mutations_reference_state WHERE id=1").first();
 let channel=null;
 if(state?.channel_id){const found=await discordApi(env,"/channels/"+state.channel_id);if(found.status===200&&String(found.data?.guild_id)===String(GUILD_ID))channel=found.data;}
 if(!channel){
  const list=await discordApi(env,"/guilds/"+GUILD_ID+"/channels");
  if(list.status!==200||!Array.isArray(list.data))return new Response("Discord channel lookup failed",{status:502});
  channel=list.data.find(c=>c.type===0&&String(c.name||"").toLowerCase().includes("mutations"))||null;
 }
 if(!channel)return new Response("Mutations channel not found",{status:404});
 const lines=rows.map(r=>"• **"+r.name.replace(/([*_~|])/g,"\\$1")+"** — "+r.multiplier.replace(/([*_~|])/g,"\\$1"));
 const chunks=[];let chunk="";
 for(const line of lines){if(chunk&&chunk.length+line.length+1>1450){chunks.push(chunk);chunk="";}chunk+=(chunk?"\n":"")+line;}
 if(chunk)chunks.push(chunk);
 if(chunks.length>3)return new Response("Mutation list exceeds Discord embed limits",{status:400});
 const now=Date.now(),nowIso=new Date(now).toISOString();
 const intro="Current Fandom mutation list. Entries marked unavailable or unobtainable are hidden; unknown multipliers stay marked with a question mark.";
 const embeds=chunks.map((text,i)=>({title:i===0?"🧬 Storage Hunters: Open World — Mutation Multipliers":"Mutations (continued)",url:MUTATIONS_WIKI_URL,description:(i===0?intro+"\n\n":"")+text,color:0x7655D8,footer:{text:"Fandom • Bot checks hourly"},timestamp:nowIso}));
 let messageId=state?.message_id||null;
 if(messageId){const old=await discordApi(env,"/channels/"+channel.id+"/messages/"+messageId);if(old.status!==200||old.data?.author?.id!==APPLICATION_ID)messageId=null;}
 if(!messageId){
  const recent=await discordApi(env,"/channels/"+channel.id+"/messages?limit=50");
  if(recent.status===200&&Array.isArray(recent.data)){const old=recent.data.find(m=>m.author?.id===APPLICATION_ID&&m.embeds?.some(e=>String(e.title||"").startsWith("🧬 Storage Hunters: Open World — Mutation Multipliers")));if(old)messageId=old.id;}
 }
 if(messageId){
  const edited=await discordApi(env,"/channels/"+channel.id+"/messages/"+messageId,"PATCH",{embeds,allowed_mentions:{parse:[]}});
  if(edited.status!==200)return new Response("Discord message update failed",{status:502});
 }else{
  const posted=await discordApi(env,"/channels/"+channel.id+"/messages","POST",{embeds,allowed_mentions:{parse:[]}});
  if(![200,201].includes(posted.status)||!posted.data?.id)return new Response("Discord message create failed",{status:502});
  messageId=posted.data.id;
 }
 const signature=rows.map(r=>r.name+"|"+r.multiplier).join("\n");
 await env.DB.prepare("INSERT INTO mutations_reference_state(id,channel_id,message_id,data_signature,last_attempt,last_success,last_error) VALUES(1,?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id,message_id=excluded.message_id,data_signature=excluded.data_signature,last_attempt=excluded.last_attempt,last_success=excluded.last_success,last_error=NULL")
  .bind(String(channel.id),String(messageId),signature,now,now).run();
 return new Response("Accepted",{status:202});
}

function clubServerPayload(inviteUrl){
 return {embeds:[{author:{name:"SHADOW SYNDICATE • CLUB EVENTS"},title:"🔐 Club Server",
  description:"Our private server for club events.",color:0x9B72CF,
  fields:[{name:"📅 Event Schedule",value:"Find upcoming events in <#"+CLUB_EVENTS_CHANNEL+">.",inline:false}]
 }],components:[{type:1,components:[{type:2,style:5,label:"Join Club Server",emoji:{name:"🔗"},url:inviteUrl}]}],allowed_mentions:{parse:[]}};
}
async function refreshClubServerNotice(env){
 const row=await env.DB.prepare("SELECT invite_url,message_id FROM club_server_notice WHERE id=1").first();
 if(!row?.message_id)throw Error("Existing club server message is not registered.");
 const path="/channels/1576918989555241021";
 const channel=(await platformDiscord(env,path)).data;
 if(channel.guild_id!==GUILD_ID||![0,5].includes(channel.type))throw Error("Unexpected club server channel.");
 const messagePath=path+"/messages/"+row.message_id;
 const old=(await platformDiscord(env,messagePath)).data;
 if(old.author?.id!==APPLICATION_ID)throw Error("Club server notice is not owned by this bot.");
 const currentLink=old.components?.flatMap(r=>r.components||[]).find(b=>b.style===5&&b.label==="Join Club Server")?.url;
 const inviteUrl=row.invite_url||currentLink;
 const invite=new URL(inviteUrl);
 if(invite.origin!=="https://www.roblox.com"||invite.pathname!=="/share"||invite.searchParams.get("type")!=="Server"||!/^[a-f0-9]{32}$/.test(invite.searchParams.get("code")||""))throw Error("Invalid club server invitation.");
 const payload=clubServerPayload(inviteUrl);
 await platformDiscord(env,messagePath,"PATCH",payload);
 const verified=(await platformDiscord(env,messagePath)).data;
 if(verified.author?.id!==APPLICATION_ID||verified.embeds?.[0]?.description!==payload.embeds[0].description||verified.components?.[0]?.components?.[0]?.url!==inviteUrl)throw Error("Club server notice read-back did not match.");
 // The invitation remains in Discord; do not copy the private URL into source or diagnostics.
 await env.DB.prepare("UPDATE club_server_notice SET invite_url=NULL,channel_name=?,author_id=?,verified_at=?,lease_until=0,last_error=NULL WHERE id=1").bind(channel.name,verified.author.id,new Date().toISOString()).run();
 return {channel_id:channel.id,message_id:verified.id,link_verified:true};
}
async function refreshCommunityPanelPresentation(env){
 const revision="community-panels-20261205-v1",now=Date.now();
 await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_panel_presentation(revision TEXT PRIMARY KEY,step INTEGER NOT NULL DEFAULT 0,report TEXT NOT NULL DEFAULT '{}',lease_until INTEGER NOT NULL DEFAULT 0,last_error TEXT,updated_at TEXT)").run();
 await env.DB.prepare("INSERT OR IGNORE INTO community_panel_presentation(revision) VALUES(?)").bind(revision).run();
 const state=await env.DB.prepare("SELECT step,report FROM community_panel_presentation WHERE revision=?").bind(revision).first();
 if(state.step>=5)return;
 const claim=await env.DB.prepare("UPDATE community_panel_presentation SET lease_until=? WHERE revision=? AND step=? AND lease_until<=?").bind(now+180000,revision,state.step,now).run();
 if(!claim.meta?.changes)return;
 const report=JSON.parse(state.report);
 try{
  if(state.step===0){
   await ensureClubEventPanel(env);
   // Existing open announcements retain their hosts, times, signups and controls.
   const events=await env.DB.prepare("SELECT event_id,channel_id,message_id FROM club_events WHERE status='active' AND message_id IS NOT NULL").all();
   let edited=0;
   for(const event of events.results||[]){
    const path="/channels/"+event.channel_id+"/messages/"+event.message_id;
    const found=await discordApi(env,path);
    if(found.status===404)continue;
    if(found.status!==200||found.data?.author?.id!==APPLICATION_ID)throw Error("Event announcement lookup failed.");
    const before=JSON.stringify(found.data.embeds||[]);
    const after=before.replaceAll("Military Base Bunker","Military Bunker").replaceAll("MILITARY BUNKER • MILITARY BASE","MILITARY BUNKER");
    if(before!==after){await platformDiscord(env,path,"PATCH",{embeds:JSON.parse(after),allowed_mentions:{parse:[]}});edited++;}
   }
   report.events={active_checked:(events.results||[]).length,edited};
  }else if(state.step===1){
   await ensurePlatformPanel(env);
  }else if(state.step===2){
   await ensureCommunityIntroChannels(env);
  }else if(state.step===3){
   report.club_server=await refreshClubServerNotice(env);
  }else{
   const refs=[
    {name:"events",channel:CLUB_EVENTS_CHANNEL,id:(await env.DB.prepare("SELECT message_id FROM club_event_panels WHERE channel_id=?").bind(CLUB_EVENTS_CHANNEL).first())?.message_id},
    {name:"platforms",channel:PLATFORM_CHANNEL,id:(await env.DB.prepare("SELECT message_id FROM platform_role_panel WHERE channel_id=?").bind(PLATFORM_CHANNEL).first())?.message_id},
    {name:"about_you",channel:PLATFORM_CHANNEL,id:(await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='panel_id'").first())?.value},
    {name:"roblox",channel:PLATFORM_CHANNEL,id:(await env.DB.prepare("SELECT value FROM community_intro_setup WHERE key='roblox_panel_id'").first())?.value}
   ];
   report.panels={};
   for(const ref of refs){
    if(!ref.id)throw Error("Missing panel: "+ref.name);
    const m=(await platformDiscord(env,"/channels/"+ref.channel+"/messages/"+ref.id)).data;
    if(m.author?.id!==APPLICATION_ID)throw Error("Unexpected panel author: "+ref.name);
    report.panels[ref.name]={channel_id:ref.channel,message_id:m.id,embeds:m.embeds,components:m.components};
   }
   const mapping=await env.DB.prepare("SELECT role_map,status FROM platform_role_panel WHERE channel_id=?").bind(PLATFORM_CHANNEL).first();
   const roleMap=JSON.parse(mapping?.role_map||"{}");
   const roles=(await platformDiscord(env,"/guilds/"+GUILD_ID+"/roles")).data;
   const consoleRole=roles.find(r=>r.id===roleMap.console);
   if(mapping?.status!=="ready"||consoleRole?.name!=="Console"||consoleRole.managed||String(consoleRole.permissions)!=="0")throw Error("Console role is not ready.");
   report.console={role_id:consoleRole.id,name:consoleRole.name,permissions:consoleRole.permissions};
  }
  await env.DB.prepare("UPDATE community_panel_presentation SET step=?,report=?,lease_until=0,last_error=NULL,updated_at=? WHERE revision=? AND step=?").bind(state.step+1,JSON.stringify(report),new Date().toISOString(),revision,state.step).run();
 }catch(error){
  await env.DB.prepare("UPDATE community_panel_presentation SET last_error=?,lease_until=?,updated_at=? WHERE revision=?").bind(String(error).slice(0,500),Date.now()+60000,new Date().toISOString(),revision).run();
  throw error;
 }
}

export default {
async scheduled(event,env,ctx){
  if(!env.DISCORD_BOT_TOKEN)return;
  if(event.cron==="*/1 * * * *"){
   // Reserved for intentional, temporary server-layout changes. It is not
   // enabled during normal operation. The squad alarm handles card expiry.
   await runShadowPepper(env,{discordApi,applicationId:APPLICATION_ID,maxJobs:20}).catch(e=>console.error("Shadow Pepper setup",String(e)));
   return;
  }
  if(event.cron===ITEM_INDEX_CRON){
   await maintainItemIndexFeature(env,{discordApi,guildId:GUILD_ID,applicationId:APPLICATION_ID}).catch(e=>console.error("item index maintenance",String(e)));
   return;
  }
  // Refresh one panel group per tick before routine jobs consume the request budget.
  try{await refreshCommunityPanelPresentation(env)}catch(e){console.error("Community panel presentation",String(e))}
  // Finish access migrations before routine jobs consume the per-invocation request budget.
  try{await ensureBetaHubAccess(env)}catch(e){console.error("VIP hub access",String(e))}
  try{await verifyPurgeCommand(env)}catch(e){console.error("Purge command registration",String(e))}
  ctx.waitUntil((async()=>{await sendBirthdayAnnouncements(env)})().catch(e=>console.error("birthday scheduler",String(e))));
  ctx.waitUntil(ensureSuggestionsChannel(env).catch(e=>console.error("suggestions channel setup",String(e))));
  ctx.waitUntil(ensureCommunityIntroChannels(env).catch(e=>console.error("introductions setup",String(e))));
  ctx.waitUntil(introStudioDiagnostics(env).catch(e=>console.error("introductions diagnostics",String(e))));
  ctx.waitUntil(memberJoinDiag(env,"scheduled","Cron handler ran").catch(()=>{}));
  ctx.waitUntil(ensureClubNightPollPreview(env).catch(e=>console.error("club night poll preview",String(e))));
  ctx.waitUntil(applyShadowRoleIcons(env).catch(e=>console.error("role icon setup",String(e))));
  ctx.waitUntil(ensureRobloxAchievementRoles(env).catch(e=>console.error("Roblox role catalog",String(e))));
  ctx.waitUntil(ensureRobloxRoleReferenceChannel(env).catch(e=>console.error("Roblox role reference",String(e))));

  ctx.waitUntil(verifyUnlinkCommand(env).catch(e=>console.error("unlink command",String(e))));
  ctx.waitUntil(verifyAdminLinkCommand(env).catch(e=>console.error("admin link command",String(e))));
  ctx.waitUntil(maintainRobloxUsernameRoles(env).catch(e=>console.error("username roles",String(e))));
  ctx.waitUntil(maintainRobloxUnlinks(env).catch(e=>console.error("unlink maintenance",String(e))));
  ctx.waitUntil(syncLinkedRobloxAccounts(env).catch(e=>console.error("Roblox account sync",String(e))));
  ctx.waitUntil(syncPublicRobloxAccounts(env).catch(e=>console.error("Roblox public account sync",String(e))));
  ctx.waitUntil(flushShadowMemberLeaveNotifications(env).catch(e=>console.error("member leave notifications",String(e))));
  ctx.waitUntil(ensureShadowLeaveTestMessage(env).catch(e=>console.error("member leave test message",String(e))));
  ctx.waitUntil(refreshWelcomeMemberStats(env).catch(e=>console.error("welcome member counts",String(e))));
  ctx.waitUntil(reconcileRecentJoins(env).catch(e=>console.error("join reconciliation",String(e))));
  ctx.waitUntil(configureNativeJoinGreeting(env).catch(e=>console.error("native welcome settings",String(e))));
  ctx.waitUntil(ensureClubEventPanel(env).catch(e=>console.error('club event panel',String(e))));
  ctx.waitUntil(cleanupEndedClubEvents(env).catch(e=>console.error("ended event cleanup",String(e))));
  if(env.MEMBER_JOIN_GATEWAY)ctx.waitUntil(env.MEMBER_JOIN_GATEWAY.getByName("member-join-listener").fetch("https://internal/start",{method:"POST"}).catch(e=>console.error("member gateway start",String(e))));
  ctx.waitUntil(removeObsoleteGetKeyDescription(env).catch(e=>console.error("bot description update",String(e))));
  ctx.waitUntil(maintainFeatureChannel(env).catch(e=>console.error("features maintenance",String(e))));
  ctx.waitUntil(maintainMutationsReferenceChannel(env).catch(e=>console.error("mutations reference channel",String(e))));
  ctx.waitUntil(moveMutationsChannelBelowRules(env).catch(e=>console.error("mutations category placement",String(e))));
  ctx.waitUntil(maintainScriptReleaseFeed(env).catch(e=>console.error("script release feed",String(e))));

  ctx.waitUntil(cleanupUnwantedReleaseMessage(env).catch(e=>console.error("release message cleanup",String(e))));
  ctx.waitUntil(retirePurchaseFlow(env).catch(e=>console.error("purchase retirement",String(e))));
  ctx.waitUntil((async()=>{
   await ensureStaffTicketTables(env);
   await Promise.all([ensureStaffTicketPanel(env),retryStaffTicketDeletions(env)]);
  })().catch(e=>console.error("staff tickets",String(e))));
  ctx.waitUntil(ensurePlatformPanel(env).catch(e=>console.error("platform panel",String(e))));
  ctx.waitUntil(syncExistingKeyAccessPanel(env).catch(e=>console.error("key panel layout sync",String(e))));
  ctx.waitUntil(maintainCommunitySetup(env).catch(e=>console.error("community setup",String(e))));
  ctx.waitUntil(ensureWelcomeStickerPool(env).catch(e=>console.error("welcome sticker setup",String(e))));

  ctx.waitUntil(refreshExecutorStatus(env).catch(async e=>{console.error("executor status refresh",String(e));await env.DB.prepare("UPDATE executor_feed_state SET last_error=?,next_run=? WHERE id=1").bind("Panel delivery: "+String(e).slice(0,1400),Date.now()+60000).run();}));
  ctx.waitUntil(refreshRobloxUpdates(env).catch(e=>console.error("Roblox updates",String(e))));
  try{await sendExecutionLogs(env)}catch(e){console.error("execution logging",e)}
  try{await managementPost(env)}catch(e){console.error("management panel",e)}

  try{await checkDepartedIssuances(env);await backfillMemberRoles(env);await syncMemberRoles(env)}catch(e){console.error("role maintenance",e)}

 },
 async fetch(req,env,ctx) {
  const url=new URL(req.url);
  if(url.pathname.startsWith("/item-index/"))return handleItemIndexPublicRequest(req,env,ctx);
  if(req.method==="POST"&&url.pathname==="/internal/mutations-sync")return acceptMutationSync(req,env);
  if(req.method==="POST"&&url.pathname==="/internal/script-release")return acceptScriptRelease(req,env,ctx);
  if(req.method==="GET"&&url.pathname==="/roblox/oauth/callback")return robloxOAuthCallback(req,env);
  if(req.method==="GET"&&url.pathname==="/health")return new Response(JSON.stringify({ok:true,app:APPLICATION_ID}),{headers:{"content-type":"application/json"}});
  if(req.method==="POST"&&url.pathname==="/internal/execution-flush"){
   const timestamp=req.headers.get("x-syndicate-timestamp")||"";
   const signature=req.headers.get("x-syndicate-signature")||"";
   if(!/^\d{13}$/.test(timestamp)||Math.abs(Date.now()-Number(timestamp))>30000||!env.KEY_PEPPER)return new Response("Unauthorized",{status:401});
   const key=await crypto.subtle.importKey("raw",new TextEncoder().encode(env.KEY_PEPPER),{name:"HMAC",hash:"SHA-256"},false,["sign"]);
   const expected=[...new Uint8Array(await crypto.subtle.sign("HMAC",key,new TextEncoder().encode(timestamp)))].map(x=>x.toString(16).padStart(2,"0")).join("");
   if(signature.length!==expected.length||!crypto.subtle.timingSafeEqual){if(signature!==expected)return new Response("Unauthorized",{status:401})}
   else if(signature!==expected)return new Response("Unauthorized",{status:401});
   try{await sendExecutionLogs(env);return new Response("OK")}catch(e){console.error("immediate execution flush",String(e));return new Response("Retry scheduled",{status:503})}
  }
  if(req.method!=="POST"||url.pathname!=="/discord/interactions")return new Response("Not found",{status:404});
  const raw=await req.text();
  if(!await validSignature(req,raw))return new Response("Invalid Discord signature",{status:401});
  let i;try{i=JSON.parse(raw)}catch{return new Response("Invalid JSON",{status:400})}
  if(i.type===1)return new Response(JSON.stringify({type:1}),{headers:{"content-type":"application/json"}});
  if(i.guild_id===PEPPER_GUILD_ID)return (await handleShadowPepperInteraction(i,env,ctx,{discordApi,applicationId:APPLICATION_ID}))||reply("Use the controls in Shadow Peppers’ roles, squad, or R6 stats channels.");
  if(![2,3,4,5].includes(i.type)||i.guild_id!==GUILD_ID)return reply("This bot is only available in the Syndicate Hub server.");
  if(i.type===3&&String(i.data?.custom_id||"").startsWith("item_index:"))return handleItemIndexInteraction(i,env,ctx,{applicationId:APPLICATION_ID});
  const staffTicketAction=String(i.data?.custom_id||"");
  if([3,5].includes(i.type)&&/^(syndicate_free_|syndicate_premium_)/.test(staffTicketAction))return reply("24-hour keys and premium purchases have been retired.");
  if(i.type===3&&staffTicketAction==="staff_ticket_panel_open"){
   if(i.channel_id!==STAFF_TICKET_PANEL_CHANNEL_ID)return reply("Use the Staff Tickets panel to open a ticket.");
   if(!await isStaffTicketMember(i,env))return reply("Only staff can open member tickets.");
   return discordResponse({type:4,data:{flags:64,content:"Select the server member you want to contact in a private ticket.",components:[{type:1,components:[{type:5,custom_id:"staff_ticket_select_member",placeholder:"Choose a server member",min_values:1,max_values:1}]}],allowed_mentions:{parse:[]}}});
  }
  if(i.type===3&&staffTicketAction==="staff_ticket_select_member"){
   if(i.channel_id!==STAFF_TICKET_PANEL_CHANNEL_ID)return reply("Use the Staff Tickets panel to open a ticket.");
   if(!await isStaffTicketMember(i,env))return reply("Only staff can open member tickets.");
   const targetId=String(i.data?.values?.[0]||"");
   const targetUser=i.data?.resolved?.users?.[targetId];
   if(!isUserId(targetId)||!targetUser)return reply("Choose a valid server member.");
   if(targetId===String(i.member?.user?.id||""))return reply("Choose another server member to open a ticket with.");
   if(targetUser.bot)return reply("Choose a server member, not a bot.");
   return delayedReply(i,env,ctx,()=>createStaffSupportTicket(i,env,targetId,targetUser));
  }
  if(i.type===3&&(staffTicketAction==="staff_ticket_close"||staffTicketAction==="staff_ticket_confirm_close"))return requestStaffTicketClose(i,env,ctx);
  if(i.type===3&&staffTicketAction==="staff_ticket_cancel_close")return reply("Dismissed.");

  // Route all Introduction Studio interactions before unrelated premium/role work.
  const introAction=String(i.data?.custom_id||"");
  if((i.type===3||i.type===5) &&
    /^(?:intro_studio_open|intro_pet_open|intro_pet_upload|intro_edit:(?:about|interests|favorites|extras)|intro_preview|intro_publish|intro_reset|intro_save:(?:about|interests|favorites|extras)|intro_pet_submit)$/.test(introAction)){
   const started=Date.now();
   let response;
   try{
    if(i.type===3&&introAction==="intro_studio_open"){
     response=introReply(
      "💜 **Welcome to your Introduction Studio!** Choose a section below to begin. Save your answers privately, preview, and publish whenever you're ready.",
      [{title:"✨ Your Story, Your Way",color:0x8955DD,
        description:"**🪪 About Me** — name, bio, pronouns, region and languages\n**🎮 Interests** — games, hobbies, music and more\n**💖 Favorites** — food, colors, fandoms and obsessions\n**✨ Fun & Pets** — fun facts, talents, pets and conversation starters\n\n**Only your name or nickname is required.** You can update your post later.",
        footer:{text:"Shadow Syndicate • Private introduction workspace"}}]
     );
    }else if(i.type===3&&introAction==="intro_pet_open"){
     response=introPetLauncher();
    }else if(i.type===3&&introAction==="intro_pet_upload"){
     response=introPhotoModal();
    }else if(i.type===3&&introAction.startsWith("intro_edit:")){
     response=await introModal(i,env,introAction.slice("intro_edit:".length));
    }else if(i.type===3&&introAction==="intro_preview"){
     response=introQueuedWork(i,env,ctx,()=>introPreview(i,env),"Preparing your private preview…");
    }else if(i.type===3&&introAction==="intro_publish"){
     response=introQueuedWork(i,env,ctx,()=>introPublish(i,env),"Publishing or updating your introduction…");
    }else if(i.type===3&&introAction==="intro_reset"){
     response=introQueuedWork(i,env,ctx,()=>introReset(i,env),"Clearing your draft…");
    }else if(i.type===5&&introAction.startsWith("intro_save:")){
     response=introQueuedWork(i,env,ctx,()=>introSave(i,env,introAction.slice("intro_save:".length)),"Saving your answers…");
    }else if(i.type===5&&introAction==="intro_pet_submit"){
     response=introQueuedWork(i,env,ctx,()=>introPetSubmit(i,env),"Posting your pet gallery…");
    }else response=reply("Use the Introduction Studio buttons to continue.");
   }catch(e){
    console.error("intro interaction",introAction,String(e));
    response=reply("The introduction form couldn't open. Please try that section once more.");
   }
   // Store the initial callback type and execution time to pinpoint remaining failures.
   if(env.DB){
    const elapsed=Date.now()-started;
    const type=response.clone().json().then(payload=>payload.type??null).catch(()=>null);
    ctx.waitUntil((async()=>{
     const kind=await type;
     await env.DB.prepare("CREATE TABLE IF NOT EXISTS community_intro_button_results(id INTEGER PRIMARY KEY AUTOINCREMENT,custom_id TEXT NOT NULL,interaction_type INTEGER NOT NULL,response_type INTEGER,elapsed_ms INTEGER,created_at TEXT NOT NULL)").run();
     await env.DB.prepare("INSERT INTO community_intro_button_results(custom_id,interaction_type,response_type,elapsed_ms,created_at) VALUES(?,?,?,?,?)")
      .bind(introAction.slice(0,90),i.type,kind,elapsed,new Date().toISOString()).run();
    })().catch(e=>console.error("intro result audit",String(e))));
   }
   return response;
  }
  if(i.type===4){if(i.data?.name==="role")return roleAutocomplete(i,env);return autocompleteResponse();}
  if(i.type===2){
   if(i.data?.name==="birthday")return delayedReply(i,env,ctx,()=>birthdayLookupCommand(i,env));
   if(i.data?.name==="purge")return delayedReply(i,env,ctx,()=>purgeMessages(i,env));
   if(i.data?.name==="role"&&interactionOption(i,"action")?.value==="add")return delayedReply(i,env,ctx,()=>addRoleToMember(i,env));
   if(i.data?.name==="role"&&interactionOption(i,"action")?.value==="remove")return delayedReply(i,env,ctx,()=>removeRoleFromMember(i,env));
   if(RETIRED_PURCHASE_COMMANDS.includes(i.data?.name))return reply("Premium purchases and purchase tickets have been retired.");
   if(i.data?.name==="link-roblox"){
    const account=interactionOption(i,"username_or_id")?.value;
    return delayedReply(i,env,ctx,()=>linkedMemberAction(i,env,()=>account!=null?beginRobloxPublicLink(i,env,String(account)):beginRobloxLink(i,env)));
   }
   if(i.data?.name==="link-member-roblox"){
    if((BigInt(i.member?.permissions||"0")&8n)===0n)return reply("Only server administrators can link Roblox for a member.");
    return delayedReply(i,env,ctx,()=>adminLinkRoblox(i,env));
   }
   if(i.data?.name==="unlink-roblox"){
    if((BigInt(i.member?.permissions||"0")&8n)===0n)return reply("Administrators use this command to unlink a member. Use **Unlink My Roblox** in <#1564527127276290098> for your own account.");
    const option=interactionOption(i,"member"),did=String(option?.value||"");
    const target=i.data.resolved?.users?.[did];
    if(option?.type!==6||!isUserId(did)||target?.id!==did||target.bot||!i.data.resolved?.members?.[did])return reply("Choose a server member with /unlink-roblox member.");
    return delayedReply(i,env,ctx,()=>requestRobloxUnlink(i,env,ctx,did));
   }
   return reply("That slash command is not available.");
  }
  const eventCreateId=String(i.data?.custom_id||"");
  const bunkerChoice=/^club_event_bunker:(yes|no)$/.exec(eventCreateId);
  if(i.type===3&&bunkerChoice){
   if(i.channel_id!==CLUB_EVENTS_CHANNEL)return reply("Use the Club Events channel to create an event.");
   return clubEventModal(i,env,bunkerChoice[1]==="yes"?"dual":"acid");
  }
  const createEventMatch=/^club_event_create:(acid|bunker|dual)$/.exec(eventCreateId);
  if(i.type===3&&(eventCreateId==="club_event_create"||createEventMatch)){
   if(i.channel_id!==CLUB_EVENTS_CHANNEL)return reply("Use the Club Events channel to create an event.");
   return clubEventBunkerChoice();
  }
  if(i.type===5&&(eventCreateId==="club_event_create_modal"||/^club_event_create_modal:(acid|bunker|dual)$/.test(eventCreateId))){
   if(i.channel_id!==CLUB_EVENTS_CHANNEL)return reply("Submit event forms in the Club Events channel.");
   if(!env.DB)return reply("The event service is temporarily unavailable.");
   return delayedReply(i,env,ctx,()=>createClubEvent(i,env));
  }
  const birthdayId=String(i.data?.custom_id||"");
  if(i.type===3&&birthdayId==="syndicate_birthday_register"){
   try{return await birthdayRegisterButton(i,env)}catch(e){console.error("birthday register button",e);return reply("Birthday service is temporarily unavailable. Please try again.")}
  }
  if(i.type===3&&birthdayId==="syndicate_birthday_change"){
   try{return await birthdayChangeButton(i,env)}catch(e){console.error("birthday change button",e);return reply("Birthday service is temporarily unavailable. Please try again.")}
  }
  if(i.type===3&&birthdayId==="syndicate_birthday_remove")return delayedReply(i,env,ctx,()=>birthdayRemoveButton(i,env));
  if(i.type===5&&birthdayId==="syndicate_birthday_modal")return delayedReply(i,env,ctx,()=>birthdayModalSubmit(i,env));
  if(i.type===3&&i.data?.custom_id==="roblox_self_unlink"){
   if(i.channel_id!==PLATFORM_CHANNEL||!i.member?.user?.id)return reply("Use **Unlink My Roblox** in <#1564527127276290098>.");
   return delayedReply(i,env,ctx,()=>requestRobloxUnlink(i,env,ctx,i.member.user.id));
  }
  if(i.type===3&&i.data?.custom_id==="roblox_public_link_open")return robloxPublicLinkModal();
  if(i.type===3&&["roblox_index_compact","roblox_index_individual"].includes(i.data?.custom_id))return delayedReply(i,env,ctx,()=>linkedMemberAction(i,env,()=>indexRoleChoice(i,env,i.data.custom_id==="roblox_index_compact")));
   if(i.type===5&&i.data?.custom_id==="roblox_public_link_modal"){
    const accountInput=String(i.data.components?.flatMap(row=>row.components||[]).find(component=>component.custom_id==="roblox_username_or_id")?.value||"").trim();
    if(!accountInput||accountInput.length>50)return reply("Enter a Roblox username or user ID (up to 50 characters).");
    return delayedReply(i,env,ctx,()=>linkedMemberAction(i,env,()=>beginRobloxPublicLink(i,env,accountInput)));
   }
   if(needsBetaAccess(i)&&!hasVipAccess(i))return scriptAccessRequired();
  if(!env.DB)return reply("The bot database is temporarily unavailable.");

  try {
   if(i.type===3&&/^birthday_celebrate:\d{17,20}:\d{4}$/.test(i.data?.custom_id||"")){
    return discordResponse({type:9,data:{custom_id:i.data.custom_id.replace("birthday_celebrate:","birthday_wish:")+":"+i.message.id,title:"Send a birthday wish",components:[{type:1,components:[{type:4,custom_id:"birthday_note",label:"Your personal birthday wish",style:2,required:false,max_length:1000,placeholder:"Write your own wish, or leave blank for a surprise greeting."}]}]}});
   }
   if(i.type===5&&/^birthday_wish:\d{17,20}:\d{4}:\d{17,20}$/.test(i.data?.custom_id||"")){
    const [,target,year,source]=i.data.custom_id.split(":");
    return delayedReply(i,env,ctx,()=>birthdayCelebrationInteraction({...i,message:{id:source},data:{...i.data,custom_id:"birthday_celebrate:"+target+":"+year}},env));
   }
   if(i.type===3&&i.data?.custom_id?.startsWith("welcome_wave:"))return delayedReply(i,env,ctx,()=>welcomeWaveInteraction(i,env));
   if(i.type===3&&["long_intro_open","intro_studio_open"].includes(i.data?.custom_id))return delayedReply(i,env,ctx,()=>introHome(i,env));
   if(i.type===3&&i.data?.custom_id?.startsWith("intro_edit:"))return await introModal(i,env,i.data.custom_id.slice(11));
   if(i.type===3&&i.data?.custom_id==="intro_pet_open")return introPhotoModal();
   if(i.type===3&&i.data?.custom_id==="intro_preview")return delayedReply(i,env,ctx,()=>introPreview(i,env));
   if(i.type===3&&i.data?.custom_id==="intro_publish")return delayedReply(i,env,ctx,()=>introPublish(i,env));
   if(i.type===3&&i.data?.custom_id==="intro_reset")return delayedReply(i,env,ctx,()=>introReset(i,env));
   if(i.type===5&&i.data?.custom_id?.startsWith("intro_save:"))return delayedReply(i,env,ctx,()=>introSave(i,env,i.data.custom_id.slice(11)));
   if(i.type===5&&i.data?.custom_id==="intro_pet_submit")return delayedReply(i,env,ctx,()=>introPetSubmit(i,env));
   if(i.type===5&&i.data?.custom_id==="long_intro_submit")return delayedReply(i,env,ctx,()=>submitLongIntro(i,env));
   if(i.type===3&&i.data?.custom_id?.startsWith("club_event_end:")){
    const eventId=String(i.data.custom_id.slice("club_event_end:".length));
    if(!/^[A-Za-z0-9_-]{1,60}$/.test(eventId))return reply("Invalid event.");
    return delayedReply(i,env,ctx,()=>endClubEvent(i,env,eventId));
   }
   if(i.type===3&&i.data?.custom_id?.startsWith("club_event_join:")){const eventId=String(i.data.custom_id.slice("club_event_join:".length));if(!/^[A-Za-z0-9_-]{1,60}$/.test(eventId))return reply("Invalid event sign-up button.");return delayedReply(i,env,ctx,()=>joinClubEvent(i,env,eventId));}
   if(i.type===3&&i.data?.custom_id?.startsWith("club_event_view:")){const match=/^club_event_view:([A-Za-z0-9_-]{1,60})(?::([0-9]{1,4}))?$/.exec(i.data.custom_id);if(!match)return reply("Invalid participant-list button.");return delayedReply(i,env,ctx,()=>viewClubEventParticipants(i,env,match[1],Number(match[2]||0)));}
   if(i.type===3&&i.data?.custom_id?.startsWith("syndicate_executor_"))return executorPlatformInteraction(i,env,ctx);
   if(i.type===3&&i.data?.custom_id?.startsWith("syndicate_platform_"))return delayedReply(i,env,ctx,()=>togglePlatformRole(i,env));
   if(i.type===3&&i.data?.custom_id?.startsWith("mg_"))return discordResponse(await deferredManagement(i,env,ctx));
   if(i.type===5&&i.data?.custom_id==="mg_revoke_modal")return discordResponse(await managementModal(i));
   if(i.type===3&&i.data?.custom_id==="syndicate_generate_key"){
    const did=i.member?.user?.id;
    if(!did)return reply("Discord member information unavailable.");
    const active=await interactionBounded(env.DB.prepare("SELECT 1 FROM discord_key_issuance d JOIN member_keys m ON m.key_hash=d.key_hash WHERE d.discord_user_id=? AND d.guild_id=? AND m.revoked=0 AND (m.expires_at IS NULL OR m.expires_at>?) LIMIT 1").bind(did,GUILD_ID,new Date().toISOString()).first());
    if(!active)return modal(i);
    return delayedReply(i,env,ctx,()=>viewKey(i,env));
   }
   if(i.type===3&&i.data?.custom_id==="syndicate_revoke_own_key")return confirmOwnRevoke();
   if(i.type===3&&i.data?.custom_id==="syndicate_confirm_self_revoke")return delayedReply(i,env,ctx,()=>revokeOwnKey(i,env,ctx));
   if(i.type===3&&i.data?.custom_id==="syndicate_cancel_self_revoke")return reply("Cancelled. Your key is still active.");
   if(i.type===3&&i.data?.custom_id==="syndicate_get_script")return reply("📜 **Syndicate Hub — Get Script**\n\n**Desktop — copy from code block:**\n```lua\nloadstring(game:HttpGet(\"https://raw.githubusercontent.com/ThatOneThing91/Syndicate-Hub/main/StorageHunters\"))()\n```\n**📱 Mobile — press and hold to copy this separate line:**\n`loadstring(game:HttpGet(\"https://raw.githubusercontent.com/ThatOneThing91/Syndicate-Hub/main/StorageHunters\"))()`\n\nBoth options run the same script. An active member key is required.");
   if(i.type===5&&i.data?.custom_id==="syndicate_key_modal"){
    if(!hasVipAccess(i))return scriptAccessRequired();
    const id=i.data.components?.flatMap(x=>x.components||[]).find(x=>x.custom_id==="roblox_id")?.value;
    return delayedReply(i,env,ctx,()=>getkey(i,env,id,ctx));
   }
   return reply("Please use the server panels and buttons.");
  }catch(e){console.error("interaction",e);return reply("An internal error occurred. Please try again.")}
 }
};

export class ExecutionNotifier extends WorkerEntrypoint { async flush(){ await sendExecutionLogs(this.env); return true; } }




// Narrow, durable, one-time Shadow Peppers -> Shadow Syndicate emoji migration.
// No public route. No source writes. All mutations are emoji creation on the fixed target.
async function discoverShadowPeppersEmojisOnce(env) {
  if (!env.DB || !env.DISCORD_BOT_TOKEN) return;
  await env.DB.prepare(`CREATE TABLE IF NOT EXISTS shadow_peppers_emoji_transfer (
    id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL DEFAULT 'inspect',
    status TEXT NOT NULL DEFAULT 'pending', source_guild_id TEXT,
    target_guild_id TEXT NOT NULL DEFAULT '1563067666170646558' CHECK(target_guild_id='1563067666170646558'),
    inspect_report TEXT, source_snapshot TEXT, source_snapshot_at INTEGER,
    summary TEXT, progress_json TEXT, next_run_at INTEGER NOT NULL DEFAULT 0,
    lease_token TEXT, lease_until INTEGER NOT NULL DEFAULT 0,
    blocked_static INTEGER NOT NULL DEFAULT 0, blocked_animated INTEGER NOT NULL DEFAULT 0,
    completed_at INTEGER, updated_at INTEGER NOT NULL DEFAULT 0
  )`).run();
  const now=Date.now(), token=crypto.randomUUID();
  const job=await env.DB.prepare("UPDATE shadow_peppers_emoji_transfer SET lease_token=?,lease_until=?,updated_at=? WHERE id=1 AND mode='inspect' AND next_run_at<=? AND lease_until<? RETURNING *")
    .bind(token,now+60000,now,now,now).first();
  if (!job) return;
  const clean=e=>({id:e.id,name:e.name,animated:!!e.animated,managed:!!e.managed,available:e.available!==false,roles:e.roles||[]});
  const norm=s=>String(s).normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g,'');
  const request=async path=>{
    const r=await fetch('https://discord.com/api/v10'+path,{headers:{Authorization:'Bot '+env.DISCORD_BOT_TOKEN},signal:AbortSignal.timeout(6000)});
    const data=await r.json().catch(()=>null);
    if(!r.ok){const error=Error('Discord HTTP '+r.status+' '+String(data?.message||''));
      error.retryAt=Date.now()+Math.max(60000,Number(data?.retry_after||0)*1000,Number(r.headers.get('Retry-After')||0)*1000)+1000;
      throw error;}
    return data;
  };
  try {
    const guilds=[];let after='';
    for(;;){
      const page=await request('/users/@me/guilds?limit=200'+(after?'&after='+after:''));
      if(!Array.isArray(page))throw Error('Invalid bot guild response');
      guilds.push(...page.map(g=>({id:g.id,name:g.name,permissions:g.permissions,owner:!!g.owner})));
      if(page.length<200)break;
      after=page[page.length-1].id;
      if(Date.now()-now>15000)throw Error('Guild discovery exceeded this invocation budget');
    }
    const targetGuild=await request('/guilds/'+job.target_guild_id);
    const targetEmojis=await request('/guilds/'+job.target_guild_id+'/emojis');
    const candidates=[];
    for(const g of guilds.filter(g=>norm(g.name)==='shadowpeppers')){
      const guild=await request('/guilds/'+g.id);
      const emojis=await request('/guilds/'+g.id+'/emojis');
      candidates.push({...g,premium_tier:guild.premium_tier,features:guild.features,emojis:emojis.map(clean),counts:{static:emojis.filter(e=>!e.animated).length,animated:emojis.filter(e=>e.animated).length,total:emojis.length}});
    }
    const report={inspected_at:new Date().toISOString(),guilds,target:{id:targetGuild.id,name:targetGuild.name,premium_tier:targetGuild.premium_tier,features:targetGuild.features,emojis:targetEmojis.map(clean),counts:{static:targetEmojis.filter(e=>!e.animated).length,animated:targetEmojis.filter(e=>e.animated).length,total:targetEmojis.length}},candidates};
    const summary='Inspection ready: '+candidates.length+' Shadow Peppers candidate(s); target has '+targetEmojis.length+' emojis.';
    await env.DB.prepare("UPDATE shadow_peppers_emoji_transfer SET mode='ready',status='inspected',inspect_report=?,summary=?,lease_token=NULL,lease_until=0,updated_at=? WHERE id=1 AND lease_token=?")
      .bind(JSON.stringify(report),summary,Date.now(),token).run();
  } catch(e) {
    await env.DB.prepare("UPDATE shadow_peppers_emoji_transfer SET status='inspection_retry',summary=?,next_run_at=?,lease_token=NULL,lease_until=0,updated_at=? WHERE id=1 AND lease_token=?")
      .bind(String(e).slice(0,500),e.retryAt||Date.now()+60000,Date.now(),token).run();
  }
}

async function runShadowPeppersEmojiTransfer(env) {
  if (!env.DB || !env.DISCORD_BOT_TOKEN) return;
  await discoverShadowPeppersEmojisOnce(env);
  const cleanupTable=await env.DB.prepare("SELECT 1 FROM pragma_table_info('shadow_peppers_letter_cleanup') LIMIT 1").first();
  if(cleanupTable){
    const cleanup=await env.DB.prepare('SELECT status FROM shadow_peppers_letter_cleanup WHERE id=1').first();
    if(cleanup && cleanup.status!=='complete')return;
  }
  const started=Date.now(), targetId='1563067666170646558', botId='1563150574805983252', lease=crypto.randomUUID();
  const job=await env.DB.prepare("UPDATE shadow_peppers_emoji_transfer SET lease_token=?,lease_until=?,updated_at=? WHERE id=1 AND mode='copy' AND next_run_at<=? AND lease_until<? RETURNING *")
    .bind(lease,started+60000,started,started,started).first();
  if (!job) return;
  const sourceId=String(job.source_guild_id||'');
  let routeRetryAt=0, posts=0, blockedStatic=!!job.blocked_static, blockedAnimated=!!job.blocked_animated;
  const budget=()=>{if(Date.now()-started>18500){const e=Error('Invocation budget reached; continuing next tick');e.budget=true;throw e;}};
  const patchJob=async values=>{
    const names=Object.keys(values);
    const r=await env.DB.prepare('UPDATE shadow_peppers_emoji_transfer SET '+names.map(k=>k+'=?').join(',')+',updated_at=? WHERE id=1 AND lease_token=?')
      .bind(...names.map(k=>values[k]),Date.now(),lease).run();
    if(r.meta?.changes===0){const e=Error('Transfer lease no longer owned');e.lostLease=true;throw e;}
  };
  const patchItem=async (id,values)=>{
    const names=Object.keys(values);
    await env.DB.prepare('UPDATE shadow_peppers_emoji_items SET '+names.map(k=>k+'=?').join(',')+',updated_at=? WHERE source_guild_id=? AND source_emoji_id=? AND EXISTS(SELECT 1 FROM shadow_peppers_emoji_transfer WHERE id=1 AND lease_token=?)')
      .bind(...names.map(k=>values[k]),Date.now(),sourceId,id,lease).run();
  };
  const deadline=(r,data,fallback=60000)=>{
    const h=r?.headers?.get('Retry-After'), reset=r?.headers?.get('X-RateLimit-Reset-After');
    const header=h?(Number.isFinite(Number(h))?Number(h)*1000:Math.max(0,Date.parse(h)-Date.now())):0;
    return Date.now()+Math.max(fallback,Number(data?.retry_after||0)*1000,header||0,Number(reset||0)*1000)+1000;
  };
  const api=async (path,method='GET',body)=>{
    budget();
    if(method!=='GET' && !(method==='POST' && path==='/guilds/'+targetId+'/emojis'))throw Error('Emoji transfer rejected an out-of-scope write');
    const timeout=Math.max(250,Math.min(6000,19000-(Date.now()-started)));
    const r=await fetch('https://discord.com/api/v10'+path,{method,headers:{Authorization:'Bot '+env.DISCORD_BOT_TOKEN,...(body?{'Content-Type':'application/json'}:{})},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(timeout)});
    const data=await r.json().catch(()=>null);
    if(r.status===429)routeRetryAt=Math.max(routeRetryAt,deadline(r,data));
    if(r.headers.get('X-RateLimit-Remaining')==='0')routeRetryAt=Math.max(routeRetryAt,deadline(r,data,0));
    return {r,data};
  };
  const get=async path=>{
    const {r,data}=await api(path);
    if(!r.ok){const e=Error('Discord HTTP '+r.status+' '+String(data?.message||''));e.retryAt=r.status===429?routeRetryAt:Date.now()+60000;e.fatal=[401,403,404].includes(r.status);throw e;}
    return data;
  };
  const hashes=new Map();
  const asset=async (emoji,sizes=[128,64,32])=>{
   for(const dimension of sizes){
    budget();
    const url='https://cdn.discordapp.com/emojis/'+emoji.id+'.webp?size='+dimension+(emoji.animated?'&animated=true':'');
    let response;
    try{response=await fetch(url,{signal:AbortSignal.timeout(Math.max(250,Math.min(6000,19000-(Date.now()-started))))});}
    catch(e){e.transient=true;throw e;}
    if(!response.ok){
      const details=response.status===429?await response.json().catch(()=>null):null;
      const e=Error('Emoji asset HTTP '+response.status);
      e.transient=response.status===429||response.status>=500;
      if(response.status===429)e.retryAt=deadline(response,details);
      throw e;
    }
    let bytes;
    try{bytes=new Uint8Array(await response.arrayBuffer());}
    catch(e){e.transient=true;throw e;}
    const mime=String(response.headers.get('content-type')||'').split(';')[0].trim();
    if(!['image/webp','image/png','image/gif','image/jpeg','image/avif'].includes(mime))throw Error('Unexpected emoji image format');
    if(emoji.animated){
      if(mime!=='image/webp')throw Error('Animated CDN asset did not return WebP');
      const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
      let animation=false;
      for(let p=12;p+8<=bytes.length;){
        const tag=String.fromCharCode(...bytes.subarray(p,p+4)), size=view.getUint32(p+4,true);
        if(tag==='ANIM')animation=true;
        if(size>bytes.length-p-8)break;
        p+=8+size+(size%2);
      }
      if(!animation)throw Error('Animated emoji asset has no WebP animation chunk');
    }
    // Only an oversized valid image may fall back to a smaller CDN rendering.
    if(bytes.length>256*1024)continue;
    const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');
    return {bytes,mime,hash,dimension};
   }
   throw Error('Emoji asset exceeds Discord 256 KiB upload limit even at '+sizes[sizes.length-1]+'px');
  };
  const targetHash=async (emoji,dimension)=>{
    const key=emoji.id+':'+dimension;
    if(!hashes.has(key))hashes.set(key,asset(emoji,[dimension]).then(a=>a.hash));
    return hashes.get(key);
  };
  const imageUri=a=>{
    let binary='';for(let i=0;i<a.bytes.length;i+=32768)binary+=String.fromCharCode(...a.bytes.subarray(i,i+32768));
    return 'data:'+a.mime+';base64,'+btoa(binary);
  };
  try {
    const inspect=JSON.parse(job.inspect_report||'{}');
    if(job.target_guild_id!==targetId || !/^\d{17,20}$/.test(sourceId) || sourceId===targetId || !inspect.candidates?.some(g=>String(g.id)===sourceId)){
      const e=Error('An explicit inspected source guild and the fixed Shadow Syndicate target are required');e.fatal=true;throw e;
    }
    await env.DB.prepare(`CREATE TABLE IF NOT EXISTS shadow_peppers_emoji_items (
      source_guild_id TEXT NOT NULL, source_emoji_id TEXT NOT NULL, source_name TEXT NOT NULL,
      animated INTEGER NOT NULL, source_available INTEGER NOT NULL DEFAULT 1,
      status TEXT NOT NULL DEFAULT 'pending', target_id TEXT, target_name TEXT,
      source_hash TEXT, asset_mime TEXT, asset_size INTEGER, target_available INTEGER,
      attempts INTEGER NOT NULL DEFAULT 0, uncertain_checks INTEGER NOT NULL DEFAULT 0,
      before_target_ids TEXT, next_attempt_at INTEGER NOT NULL DEFAULT 0,
      error TEXT, verified_at INTEGER, updated_at INTEGER NOT NULL,
      PRIMARY KEY(source_guild_id,source_emoji_id)
    )`).run();
    const sourceGuild=await get('/guilds/'+sourceId), targetGuild=await get('/guilds/'+targetId);
    if(String(sourceGuild.id)!==sourceId || String(targetGuild.id)!==targetId)throw Error('Guild identity verification failed');
    const inventory=await get('/guilds/'+sourceId+'/emojis');
    let target=await get('/guilds/'+targetId+'/emojis');
    if(!Array.isArray(inventory)||!Array.isArray(target))throw Error('Invalid emoji inventory response');
    const omittedIds=new Set(((await env.DB.prepare("SELECT source_emoji_id FROM shadow_peppers_emoji_items WHERE source_guild_id=? AND status='excluded'").bind(sourceId).all()).results||[]).map(r=>r.source_emoji_id));
    const isOmitted=e=>/^[A-Za-z]_$/.test(String(e.name||''))||omittedIds.has(String(e.id));
    const source=inventory.filter(e=>!isOmitted(e)),omitted=inventory.filter(isOmitted);
    if(omitted.length)await env.DB.batch(omitted.map(e=>env.DB.prepare(`INSERT INTO shadow_peppers_emoji_items(source_guild_id,source_emoji_id,source_name,animated,source_available,status,error,updated_at)
      SELECT ?,?,?,?,?,'excluded','Alphabet letter excluded by user request',? WHERE EXISTS(SELECT 1 FROM shadow_peppers_emoji_transfer WHERE id=1 AND lease_token=?)
      ON CONFLICT(source_guild_id,source_emoji_id) DO UPDATE SET status='excluded',error=excluded.error,next_attempt_at=0,verified_at=NULL,updated_at=excluded.updated_at`)
      .bind(sourceId,e.id,e.name,e.animated?1:0,e.available===false?0:1,Date.now(),lease)));
    await patchJob({status:'copying',source_snapshot:JSON.stringify(source.map(e=>({id:e.id,name:e.name,animated:!!e.animated,available:e.available!==false}))),source_snapshot_at:Date.now()});
    const insert=env.DB.prepare(`INSERT INTO shadow_peppers_emoji_items(source_guild_id,source_emoji_id,source_name,animated,source_available,updated_at)
      SELECT ?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM shadow_peppers_emoji_transfer WHERE id=1 AND lease_token=?)
      ON CONFLICT(source_guild_id,source_emoji_id) DO UPDATE SET source_name=excluded.source_name,source_available=excluded.source_available`);
    for(let p=0;p<source.length;p+=50){
      budget();
      await env.DB.batch(source.slice(p,p+50).map(e=>insert.bind(sourceId,e.id,e.name,e.animated?1:0,e.available===false?0:1,Date.now(),lease)));
    }
    const records=(await env.DB.prepare('SELECT * FROM shadow_peppers_emoji_items WHERE source_guild_id=?').bind(sourceId).all()).results||[];
    const byId=new Map(records.map(r=>[r.source_emoji_id,r]));
    const occupied=new Set([...target.map(e=>e.name),...records.map(r=>r.target_name).filter(Boolean)]);
    const nameFor=(name,row)=>{
      if(row.target_name && !target.some(e=>e.name===row.target_name))return row.target_name;
      if(!occupied.has(name))return name;
      for(let n=1;n<10000;n++){
        const suffix='_peppers'+(n===1?'':'_'+n), proposed=name.slice(0,32-suffix.length)+suffix;
        if(!occupied.has(proposed))return proposed;
      }
      throw Error('Could not reserve an emoji name');
    };
    for(const emoji of source){
      budget();
      if(posts>=16 || routeRetryAt>Date.now())break;
      const row=byId.get(emoji.id);
      if(!row || ['copied','existing','failed','capacity','verification_failed','excluded'].includes(row.status))continue;
      if(row.next_attempt_at>Date.now())continue;
      const uncertain=['uploading','uncertain'].includes(row.status);
      let a;
      try{a=await asset(emoji);}
      catch(e){
        if(e.budget)throw e;
        await patchItem(emoji.id,{status:e.transient?(uncertain?'uncertain':'pending'):'failed',error:String(e).slice(0,500),next_attempt_at:e.transient?Math.max(Date.now()+60000,e.retryAt||0):0});
        continue;
      }
      await patchItem(emoji.id,{source_hash:a.hash,asset_mime:a.mime,asset_size:a.bytes.length});
      const sameName=target.filter(t=>t.name===(uncertain?row.target_name:emoji.name) && !!t.animated===!!emoji.animated);
      let same=null, comparisonError=null;
      for(const candidate of sameName){
        try{if(await targetHash(candidate,a.dimension)===a.hash){same=candidate;break;}}
        catch(e){if(e.budget)throw e;comparisonError=e;break;}
      }
      if(!same && uncertain){
        // Discord can re-encode uploads. A uniquely new ID from this bot, with the
        // reserved name and animation, also proves the earlier POST succeeded.
        const before=new Set(JSON.parse(row.before_target_ids||'[]'));
        const created=sameName.filter(t=>!before.has(t.id) && String(t.user?.id||'')===botId);
        if(created.length===1)same=created[0];
      }
      if(same){
        await patchItem(emoji.id,{status:uncertain?'copied':'existing',target_id:same.id,target_name:same.name,target_available:same.available===false?0:1,error:null,next_attempt_at:0,verified_at:Date.now()});
        continue;
      }
      if(comparisonError){
        await patchItem(emoji.id,{status:uncertain?'uncertain':'pending',error:'Cannot safely compare target asset: '+String(comparisonError).slice(0,350),next_attempt_at:Date.now()+60000});
        continue;
      }
      if(uncertain){
        const collisions=target.filter(t=>t.name===row.target_name);
        if(collisions.length){
          await patchItem(emoji.id,{status:'failed',error:'Ambiguous earlier upload: reserved name exists but asset does not match. No duplicate upload attempted.'});
          continue;
        }
        if(Number(row.uncertain_checks||0)<1){
          await patchItem(emoji.id,{status:'uncertain',uncertain_checks:Number(row.uncertain_checks||0)+1,error:'Earlier upload is absent from a fresh target inventory; waiting for one more reconciliation.',next_attempt_at:Date.now()+60000});
          continue;
        }
        // Two fresh inventories, separated by a minute, found no reserved name.
        await patchItem(emoji.id,{status:'pending',uncertain_checks:0,error:null});
      }
      if(emoji.animated?blockedAnimated:blockedStatic){
        await patchItem(emoji.id,{status:'capacity',error:'Discord '+(emoji.animated?'animated':'static')+' emoji capacity reached'});
        continue;
      }
      const targetName=nameFor(emoji.name,row);
      occupied.add(targetName);
      const ownership=await env.DB.prepare("SELECT id FROM shadow_peppers_emoji_transfer WHERE id=1 AND mode='copy' AND lease_token=? AND lease_until>?").bind(lease,Date.now()+1000).first();
      if(!ownership){const e=Error('Transfer paused or lease expired');e.lostLease=true;throw e;}
      budget();
      await patchItem(emoji.id,{status:'uploading',target_name:targetName,before_target_ids:JSON.stringify(target.map(e=>e.id)),attempts:Number(row.attempts||0)+1,next_attempt_at:Date.now()+60000,error:null});
      posts++;
      let result;
      try{result=await api('/guilds/'+targetId+'/emojis','POST',{name:targetName,image:imageUri(a),roles:[]});}
      catch(e){
        await patchItem(emoji.id,{status:'uncertain',error:'Upload response unavailable; reconciliation required: '+String(e).slice(0,300),next_attempt_at:Date.now()+60000,uncertain_checks:0});
        continue;
      }
      const {r,data}=result;
      if(r.ok && data?.id){
        target.push(data);
        const valid=data.name===targetName && !!data.animated===!!emoji.animated;
        await patchItem(emoji.id,{status:valid?'copied':'verification_failed',target_id:data.id,target_name:targetName,target_available:data.available===false?0:1,error:valid?null:'Created emoji name or animation does not match source',next_attempt_at:0,uncertain_checks:0});
      }else if(r.status===429){
        await patchItem(emoji.id,{status:'pending',error:'Discord rate limit; retry scheduled',next_attempt_at:routeRetryAt});
        break;
      }else if([30008,30018].includes(data?.code)){
        if(emoji.animated)blockedAnimated=true;else blockedStatic=true;
        await patchItem(emoji.id,{status:'capacity',error:String(data.message||'Emoji capacity reached')});
        await patchJob({blocked_static:blockedStatic?1:0,blocked_animated:blockedAnimated?1:0});
      }else if(r.status>=500 || (r.ok&&!data?.id)){
        await patchItem(emoji.id,{status:'uncertain',error:'Discord upload HTTP '+r.status+'; reconciliation required',next_attempt_at:Date.now()+60000,uncertain_checks:0});
      }else{
        await patchItem(emoji.id,{status:'failed',error:('Discord HTTP '+r.status+' '+String(data?.message||'Invalid upload response')).slice(0,500)});
        if([401,403].includes(r.status)){const e=Error('Target emoji creation is not authorized (HTTP '+r.status+')');e.fatal=true;throw e;}
      }
    }
    const currentIds=new Set(source.map(e=>e.id));
    let rows=((await env.DB.prepare('SELECT * FROM shadow_peppers_emoji_items WHERE source_guild_id=?').bind(sourceId).all()).results||[]).filter(r=>currentIds.has(r.source_emoji_id));
    const unfinished=rows.filter(r=>['pending','uploading','uncertain'].includes(r.status));
    if(!unfinished.length){
      const verified=await get('/guilds/'+targetId+'/emojis');
      const index=new Map(verified.map(e=>[e.id,e]));
      for(const row of rows.filter(r=>['copied','existing'].includes(r.status))){
        const found=index.get(row.target_id), ok=found && found.name===row.target_name && !!found.animated===!!row.animated;
        if(!ok){row.status='verification_failed';row.error='Final target inventory does not match expected ID, name and animation';}
        row.target_available=found?.available===false?0:found?1:null;
        await patchItem(row.source_emoji_id,{status:row.status,error:row.error,target_available:row.target_available,verified_at:ok?Date.now():null});
      }
    }
    const count=s=>rows.filter(r=>r.status===s).length;
    const progress={source_guild_id:sourceId,source_guild_name:sourceGuild.name,target_guild_id:targetId,target_guild_name:targetGuild.name,total:source.length,excluded:omitted.length,copied:count('copied'),already_present:count('existing'),pending:count('pending'),uncertain:count('uncertain')+count('uploading'),capacity_blocked:count('capacity'),failed:count('failed')+count('verification_failed'),unavailable:rows.filter(r=>['copied','existing'].includes(r.status)&&r.target_available===0).length,renamed:rows.filter(r=>r.target_name&&r.target_name!==r.source_name&&['copied','existing'].includes(r.status)).length,updated_at:new Date().toISOString()};
    const complete=progress.copied+progress.already_present===source.length && !progress.unavailable;
    const summary=progress.copied+' copied, '+progress.already_present+' already present of '+source.length+'; '+(progress.pending+progress.uncertain)+' pending, '+progress.capacity_blocked+' capacity blocked, '+progress.failed+' failed, '+progress.unavailable+' unavailable.';
    const retryTimes=unfinished.map(r=>Number(r.next_attempt_at||0)).filter(t=>t>Date.now());
    await patchJob({mode:unfinished.length?'copy':complete?'complete':'partial',status:unfinished.length?(routeRetryAt>Date.now()?'rate_limited':'copying'):complete?'complete':'partial',summary,progress_json:JSON.stringify(progress),next_run_at:unfinished.length?Math.max(routeRetryAt,retryTimes.length===unfinished.length?Math.min(...retryTimes):Date.now()+1000):0,completed_at:unfinished.length?null:Date.now()});
  } catch(e) {
    if(!e.lostLease)await patchJob({mode:e.fatal?'partial':'copy',status:e.fatal?'blocked':'retrying',summary:String(e).slice(0,500),next_run_at:e.fatal?0:Math.max(routeRetryAt,e.retryAt||Date.now()+(e.budget?1000:60000))});
  } finally {
    await env.DB.prepare('UPDATE shadow_peppers_emoji_transfer SET lease_token=NULL,lease_until=0 WHERE id=1 AND lease_token=?').bind(lease).run();
  }
}


// Explicitly enabled, narrowly scoped removal of the copied alphabet-letter emojis.
async function runShadowPeppersLetterCleanup(env) {
  if(!env.DB||!env.DISCORD_BOT_TOKEN)return;
  await env.DB.prepare(`CREATE TABLE IF NOT EXISTS shadow_peppers_letter_cleanup (
    id INTEGER PRIMARY KEY CHECK(id=1),status TEXT NOT NULL DEFAULT 'pending',
    next_run_at INTEGER NOT NULL DEFAULT 0,lease_token TEXT,lease_until INTEGER NOT NULL DEFAULT 0,
    report_json TEXT,updated_at INTEGER NOT NULL DEFAULT 0
  )`).run();
  const started=Date.now(),lease=crypto.randomUUID(),targetId='1563067666170646558',sourceId='1481877784413606041';
  const job=await env.DB.prepare("UPDATE shadow_peppers_letter_cleanup SET lease_token=?,lease_until=?,updated_at=? WHERE id=1 AND status IN ('pending','running','retrying','rate_limited') AND next_run_at<=? AND lease_until<? RETURNING *")
    .bind(lease,started+60000,started,started,started).first();
  if(!job)return;
  let report;try{report=JSON.parse(job.report_json||'{}');}catch{report={};}
  if(!Array.isArray(report.targets))report.targets=[];
  let routeRetryAt=0,deletes=0;
  const letter=name=>/^[A-Za-z]_$/.test(String(name||''));
  const budget=()=>{if(Date.now()-started>18500){const e=Error('Cleanup continuing next tick');e.budget=true;throw e;}};
  const save=async(status,next=0,error=null)=>{
    report.deleted_ids=report.targets.filter(t=>['deleted','absent'].includes(t.status)).map(t=>t.target_id);
    report.deleted_count=report.deleted_ids.length;
    report.remaining_count=report.targets.filter(t=>!['deleted','absent'].includes(t.status)).length;
    report.error=error;report.updated_at=new Date().toISOString();
    const r=await env.DB.prepare('UPDATE shadow_peppers_letter_cleanup SET status=?,next_run_at=?,report_json=?,updated_at=? WHERE id=1 AND lease_token=?')
      .bind(status,next,JSON.stringify(report),Date.now(),lease).run();
    if(r.meta?.changes===0){const e=Error('Cleanup lease lost');e.lostLease=true;throw e;}
  };
  const request=async(path,method='GET')=>{
    budget();
    if(!path.startsWith('/guilds/'+targetId) || !['GET','DELETE'].includes(method))throw Error('Out-of-scope cleanup request');
    if(method==='DELETE'&&!new RegExp('^/guilds/'+targetId+'/emojis/[0-9]{17,20}$').test(path))throw Error('Out-of-scope emoji deletion');
    const r=await fetch('https://discord.com/api/v10'+path,{method,headers:{Authorization:'Bot '+env.DISCORD_BOT_TOKEN},signal:AbortSignal.timeout(Math.max(250,Math.min(6000,19000-(Date.now()-started))))});
    const data=r.status===204?null:await r.json().catch(()=>null);
    if(r.status===429){
      const h=r.headers.get('Retry-After'),reset=r.headers.get('X-RateLimit-Reset-After');
      const header=h?(Number.isFinite(Number(h))?Number(h)*1000:Math.max(0,Date.parse(h)-Date.now())):0;
      routeRetryAt=Date.now()+Math.max(1000,Number(data?.retry_after||0)*1000,header||0,Number(reset||0)*1000)+1000;
      const e=Error('Discord cleanup rate limit; retry scheduled');e.retryAt=routeRetryAt;throw e;
    }
    if(!r.ok && !(method==='DELETE'&&r.status===404)){
      const e=Error('Discord cleanup HTTP '+r.status+' '+String(data?.message||''));
      e.fatal=[400,401,403].includes(r.status);throw e;
    }
    if(method==='DELETE'&&![204,404].includes(r.status))throw Error('Unexpected emoji deletion response; fresh inventory required');
    return {status:r.status,data};
  };
  try {
    const transfer=await env.DB.prepare('SELECT source_guild_id,target_guild_id,inspect_report FROM shadow_peppers_emoji_transfer WHERE id=1').first();
    const inspection=JSON.parse(transfer?.inspect_report||'{}');
    const inspected=inspection.candidates?.find(g=>String(g.id)===sourceId);
    if(transfer?.source_guild_id!==sourceId || transfer?.target_guild_id!==targetId || !inspected){const e=Error('Cleanup source/destination mapping is not verified');e.fatal=true;throw e;}
    const sourceLetters=new Map((inspected.emojis||[]).filter(e=>letter(e.name)).map(e=>[String(e.id),e]));
    const rows=(await env.DB.prepare('SELECT * FROM shadow_peppers_emoji_items WHERE source_guild_id=?').bind(sourceId).all()).results||[];
    const letters=rows.filter(r=>sourceLetters.has(r.source_emoji_id)&&letter(r.source_name));
    report.excluded_source_ids=letters.map(r=>r.source_emoji_id);
    if(letters.length)await env.DB.batch(letters.map(r=>env.DB.prepare("UPDATE shadow_peppers_emoji_items SET status='excluded',error='Alphabet letter excluded by user request',next_attempt_at=0,verified_at=NULL,updated_at=? WHERE source_guild_id=? AND source_emoji_id=? AND EXISTS(SELECT 1 FROM shadow_peppers_letter_cleanup WHERE id=1 AND lease_token=?)")
      .bind(Date.now(),sourceId,r.source_emoji_id,lease)));
    const mapping=new Map(letters.filter(r=>r.target_id).map(r=>[r.target_id,r]));
    const guild=(await request('/guilds/'+targetId)).data;
    if(String(guild?.id)!==targetId){const e=Error('Cleanup destination identity mismatch');e.fatal=true;throw e;}
    let inventory=(await request('/guilds/'+targetId+'/emojis')).data;
    if(!Array.isArray(inventory))throw Error('Invalid destination emoji inventory');
    const current=new Map(inventory.map(e=>[String(e.id),e]));
    const known=new Map(report.targets.map(t=>[t.target_id,t]));
    for(const emoji of inventory.filter(e=>letter(e.name))){
      const row=mapping.get(String(emoji.id)),original=row&&sourceLetters.get(row.source_emoji_id);
      if(!row||row.target_name!==emoji.name||row.source_name!==emoji.name||original?.name!==emoji.name){
        report.unmatched_letters=(report.unmatched_letters||[]).concat([{id:emoji.id,name:emoji.name}]);
        const e=Error('An alphabet emoji has no exact verified transfer mapping; cleanup paused');e.fatal=true;throw e;
      }
      if(!known.has(String(emoji.id))){const item={source_emoji_id:row.source_emoji_id,target_id:String(emoji.id),name:emoji.name,animated:!!emoji.animated,status:'pending'};report.targets.push(item);known.set(item.target_id,item);}
    }
    for(const item of report.targets){
      const live=current.get(item.target_id);
      if(!live&&!['deleted','absent'].includes(item.status)){item.status='absent';item.error=null;}
    }
    await save('running');
    for(const item of report.targets){
      budget();if(deletes>=16)break;
      if(['deleted','absent'].includes(item.status))continue;
      const live=current.get(item.target_id),row=mapping.get(item.target_id);
      if(!live){item.status='absent';await save('running');continue;}
      if(!letter(live.name)||live.name!==item.name||row?.target_name!==live.name||row?.source_name!==live.name){const e=Error('Emoji changed since cleanup mapping; deletion refused');e.fatal=true;throw e;}
      const owner=await env.DB.prepare("SELECT id FROM shadow_peppers_letter_cleanup WHERE id=1 AND status IN ('running','pending','retrying','rate_limited') AND lease_token=? AND lease_until>?").bind(lease,Date.now()+1000).first();
      if(!owner){const e=Error('Cleanup paused or lease expired');e.lostLease=true;throw e;}
      item.status='deleting';await save('running');deletes++;
      try{
        const result=await request('/guilds/'+targetId+'/emojis/'+item.target_id,'DELETE');
        item.status=result.status===204?'deleted':'absent';item.error=null;current.delete(item.target_id);
        await save('running');
      }catch(e){
        item.status='uncertain';item.error=String(e).slice(0,400);
        await save(e.retryAt?'rate_limited':e.fatal?'blocked':'retrying',e.retryAt||Date.now()+60000,item.error);
        return;
      }
    }
    inventory=(await request('/guilds/'+targetId+'/emojis')).data;
    if(!Array.isArray(inventory))throw Error('Invalid final cleanup inventory');
    const finalIds=new Set(inventory.map(e=>String(e.id)));
    for(const item of report.targets)if(!finalIds.has(item.target_id)&&!['deleted','absent'].includes(item.status)){item.status='absent';item.error=null;}
    const remaining=inventory.filter(e=>letter(e.name));
    report.remaining_letters=remaining.map(e=>({id:e.id,name:e.name}));
    report.nonletter_count=inventory.length-remaining.length;
    await save(remaining.length?'pending':'complete',remaining.length?Date.now()+1000:0);
  }catch(e){
    if(!e.lostLease)await save(e.retryAt?'rate_limited':e.fatal?'blocked':'retrying',e.retryAt||Date.now()+(e.budget?1000:60000),String(e).slice(0,500));
  }finally{
    await env.DB.prepare('UPDATE shadow_peppers_letter_cleanup SET lease_token=NULL,lease_until=0 WHERE id=1 AND lease_token=?').bind(lease).run();
  }
}
