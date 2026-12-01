import assert from "node:assert/strict";
import {after,test} from "node:test";
import {DatabaseSync} from "node:sqlite";
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {pathToFileURL} from "node:url";
import {generateKeyPairSync,sign} from "node:crypto";

const {publicKey,privateKey}=generateKeyPairSync("ed25519");
const scratch=mkdtempSync(join(tmpdir(),"community-bot-"));
const fetchKey=Symbol.for("syndicate.test.fetch");
after(()=>{delete globalThis[fetchKey];rmSync(scratch,{recursive:true,force:true});});
const key=publicKey.export({format:"der",type:"spki"}).subarray(-32).toString("hex");
const tested=readFileSync(new URL("../src/index.js",import.meta.url),"utf8")
 .replaceAll(/import \{ (DurableObject|WorkerEntrypoint) \} from "cloudflare:workers";/g,(_,name)=>"class "+name+" {}")
 .replace(/const PUBLIC_KEY = "[a-f0-9]+";/,"const PUBLIC_KEY = "+JSON.stringify(key)+";")
 +"\nexport {ensureRobloxLinkTables,withRobloxMemberLock,maintainRobloxUnlinks,encryptRobloxRefreshToken,verifyUnlinkCommand,refreshRobloxUpdates,refreshWelcomeMemberStats,UNLINK_ROBLOX_COMMAND,nicknameBeforeRobloxLink};\n";
const fname=join(scratch,"fixture-worker.mjs");writeFileSync(fname,'const fetch=(...args)=>globalThis[Symbol.for("syndicate.test.fetch")](...args);\n'+tested);
const bot=await import(pathToFileURL(fname));
const guild="1563067666170646558",app="1563150574805983252",rolesChan="1564527127276290098",patchChan="1563199116182425690",welcomeChan="1564527128253436005";
const member="900000000000000001",other="900000000000000002";
const controlled="900000000000000033",unrelated="900000000000000088";
let id=600000000000000000n;
const http=(data,status=200)=>new Response(status===204?null:JSON.stringify(data),{status,headers:{"content-type":"application/json"}});
function dbKit(){
 const sql=new DatabaseSync(":memory:");
 const prepare=(sqlText,args=[])=>{
  const query={
   sqlText,
   bind(...values){return prepare(sqlText,values);},
   first(){return Promise.resolve(sql.prepare(sqlText).get(...args)||null);},
   all(){return Promise.resolve({results:sql.prepare(sqlText).all(...args)});},
   run(){return Promise.resolve({meta:{changes:sql.prepare(sqlText).run(...args).changes}});},
   _run(){return {meta:{changes:sql.prepare(sqlText).run(...args).changes}};}
  };return query;
 };
 const DB={prepare,async batch(ops){sql.exec("BEGIN");try{const r=ops.map(x=>x._run());sql.exec("COMMIT");return r;}catch(e){sql.exec("ROLLBACK");throw e;}}};
 return {sql,DB};
}
function context(){const all=[];return {waitUntil(p){all.push(p);},async settle(){for(let i=0;i<all.length;i++)await all[i];}}}
async function fixture(){
 const {DB,sql}=dbKit(),env={DB,KEY_PEPPER:"test fixture only",DISCORD_BOT_TOKEN:"fixture",ROBLOX_CLIENT_ID:"fixture",ROBLOX_CLIENT_SECRET:"fixture"};
 await bot.ensureRobloxLinkTables(env);
 sql.exec("CREATE TABLE roblox_achievement_role_catalog(role_key TEXT,kind TEXT,role_id TEXT,source_id TEXT); CREATE TABLE roblox_achievement_role_setup(id INTEGER PRIMARY KEY,status TEXT); CREATE TABLE community_intro_drafts(user_id TEXT PRIMARY KEY,data TEXT); CREATE TABLE club_event_host_profiles(discord_user_id TEXT,roblox_username TEXT);");
 sql.prepare("INSERT INTO roblox_achievement_role_catalog VALUES ('fixture','badge',?,'10')").run(controlled);
 const members=new Map([[member,{roles:[controlled,unrelated],nick:"RobloxOne"}],[other,{roles:[unrelated],nick:"OtherName"}]]);
 const state={responses:[],calls:[],members,failRole:null,failNick:null,ackFailures:0,revokeFails:0,revokes:0,commands:[{id:"111",type:1,name:"birthday"},{id:"222",type:1,name:"unlink-roblox",description:"Legacy command"}]};
 function add(id=member,username="RobloxOne",nickname="Earlier nickname"){sql.prepare("INSERT INTO roblox_public_links VALUES(?,?,?,?,?,NULL,NULL,?,?)").run(id,"12345",username,nickname,"2100","2026-10-01","2026-10-01");}
 const handler=async(input,opts={})=>{
  const u=new URL(input),method=opts.method||"GET",body=opts.body&&typeof opts.body==="string"?JSON.parse(opts.body):opts.body;
  if(u.hostname==="apis.roblox.com"&&u.pathname.endsWith("/token/revoke")){
   assert.equal(method,"POST");assert.ok(opts.body instanceof URLSearchParams);assert.equal(opts.body.get("token"),"fixture-refresh");
   state.revokes++;if(state.revokeFails-->0)return http({},503);return http({});
  }
  if(u.hostname!=="discord.com")throw Error("Unexpected external call "+u.origin+u.pathname);
  const p=u.pathname.replace("/api/v10","");
  state.calls.push([method,p]);
  if(p.includes("/webhooks/")&&p.endsWith("/messages/@original")){
   if(state.ackFailures-->0)return http({code:10008},404);
   state.responses.push(body);return http({});
  }
  if(p==="/applications/"+app+"/guilds/"+guild+"/commands")return http(state.commands);
  if(p==="/applications/"+app+"/guilds/"+guild+"/commands/222"&&method==="PATCH"){Object.assign(state.commands[1],body);return http(state.commands[1]);}
  const m=p.match(/^\/guilds\/\d+\/members\/(\d+)(?:\/roles\/(\d+))?$/);
  if(m){
   const person=members.get(m[1]);
   if(!person)return http({code:10007},404);
   if(method==="GET")return http(person);
   if(method==="DELETE"&&m[2]){
    if(state.failRole){const err=state.failRole;state.failRole=null;return http(err[1],err[0]);}
    person.roles=person.roles.filter(r=>r!==m[2]);return http(null,204);
   }
   if(method==="PATCH"){
    if(state.failNick)return http({code:50013},403);
    assert.deepEqual(Object.keys(body),["nick"]);person.nick=body.nick;return http(person);
   }
  }
  throw Error("Unmocked Discord route "+method+" "+p);
 };
 globalThis[fetchKey]=handler;
 return {env,sql,state,add,handler};
}
function interaction(fid,options={}){
 return {id:String(++id),type:3,application_id:app,token:"fixture-interaction",guild_id:guild,channel_id:rolesChan,member:{user:{id:member},roles:[],permissions:"0"},data:{custom_id:fid},...options};
}
function adminAction(target=member,perm="8"){
 return interaction(null,{type:2,member:{user:{id:other},roles:[],permissions:perm},data:{name:"unlink-roblox",type:1,options:[{name:"member",type:6,value:target}],resolved:{users:{[target]:{id:target}},members:{[target]:{roles:[]}}}}});
}
async function invoke(f,i){
 const raw=JSON.stringify(i),stamp=Math.floor(Date.now()/1000).toString(),sig=sign(null,Buffer.from(stamp+raw),privateKey).toString("hex"),ctx=context();
 const r=await bot.default.fetch(new Request("https://unit.invalid/discord/interactions",{method:"POST",body:raw,headers:{"X-Signature-Timestamp":stamp,"X-Signature-Ed25519":sig}}),f.env,ctx);
 assert.equal(r.status,200);const ack=await r.json();await ctx.settle();return ack;
}
const count=(sql,t)=>sql.prepare("SELECT COUNT(*) n FROM "+t).get().n;
const textOf=f=>f.state.responses.at(-1)?.content||"";
test("ordinary member unlinks both link types, pending sign-in and preferences in one click",async()=>{
 const f=await fixture();f.add();f.add(other,"OtherName","OriginalOther");
 const token=await bot.encryptRobloxRefreshToken(f.env,"fixture-refresh");
 f.sql.prepare("INSERT INTO roblox_discord_links VALUES(?,?,?,?,?,?,?,NULL,NULL,?,?)").run(member,"23456","RobloxTwo",token.cipher,token.iv,"Later nickname","2100","2026-11-01","2026-11-01");
 f.sql.prepare("INSERT INTO roblox_link_states VALUES('pending',?,'verifier','2100','2026')").run(member);
 f.sql.prepare("INSERT INTO roblox_index_role_preferences VALUES(?,?,1,'now')").run(member,"12345");
 f.state.revokeFails=1;
 const i=interaction("roblox_self_unlink");assert.equal((await invoke(f,i)).type,5);assert.match(textOf(f),/is unlinked/);
 assert.equal(count(f.sql,"roblox_public_links"),1);assert.ok(f.sql.prepare("SELECT 1 FROM roblox_public_links WHERE discord_user_id=?").get(other));
 for(const t of ["roblox_discord_links","roblox_link_states","roblox_index_role_preferences","roblox_unlinks"])assert.equal(count(f.sql,t),0,t);
 assert.deepEqual(f.state.members.get(member),{roles:[unrelated],nick:"Earlier nickname"});
 assert.equal(count(f.sql,"roblox_unlink_revocations"),1);
 await bot.maintainRobloxUnlinks(f.env);assert.equal(count(f.sql,"roblox_unlink_revocations"),1);
 f.sql.exec("UPDATE roblox_unlink_revocations SET retry_at=0");await bot.maintainRobloxUnlinks(f.env);assert.equal(count(f.sql,"roblox_unlink_revocations"),0);assert.equal(f.state.revokes,2);
 f.add();await invoke(f,i);assert.equal(count(f.sql,"roblox_public_links"),2);assert.match(textOf(f),/already been received/);
});
test("only a Discord administrator can unlink a named member",async()=>{
 const f=await fixture();f.add();f.add(other,"OtherName","");
 for(const perm of ["0","8192","268435456"]){assert.equal((await invoke(f,adminAction(member,perm))).type,4);assert.equal(count(f.sql,"roblox_public_links"),2);}
 assert.equal((await invoke(f,adminAction())).type,5);assert.equal(count(f.sql,"roblox_public_links"),1);assert.match(textOf(f),new RegExp(member));
 assert.equal(f.sql.prepare("SELECT discord_user_id FROM roblox_public_links").get().discord_user_id,other);
});
test("stale slash command, bot target, missing member and wrong panel do no writes",async()=>{
 const f=await fixture();f.add();
 const missing=adminAction();missing.data.options=[];const botTarget=adminAction();botTarget.data.resolved.users[member].bot=true;
 const absent=adminAction();delete absent.data.resolved.members[member];
 for(const i of [missing,botTarget,absent,interaction("roblox_self_unlink",{channel_id:"999"}),interaction("roblox_self_unlink",{guild_id:"999"})])assert.equal((await invoke(f,i)).type,4);
 assert.equal(count(f.sql,"roblox_public_links"),1);assert.equal(count(f.sql,"roblox_unlink_receipts"),0);
});
test("a repeated click reports already unlinked and retains a manually changed nickname",async()=>{
 const f=await fixture();f.add();f.state.members.get(member).nick="Member chose this";
 await invoke(f,interaction("roblox_self_unlink"));await invoke(f,interaction("roblox_self_unlink"));
 assert.match(textOf(f),/already unlinked/);assert.equal(f.state.members.get(member).nick,"Member chose this");
});
test("an in-flight role sync cannot undo a queued unlink",async()=>{
 const f=await fixture();f.add();let release;let signal;const ready=new Promise(ok=>signal=ok);
 const active=bot.withRobloxMemberLock(f.env,member,false,async()=>{signal();await new Promise(ok=>release=ok);f.state.members.get(member).nick="RobloxOne";});await ready;
 await invoke(f,interaction("roblox_self_unlink"));assert.match(textOf(f),/queued/);await bot.maintainRobloxUnlinks(f.env);assert.equal(count(f.sql,"roblox_unlinks"),1);
 release();await active;let used=false;assert.equal(await bot.withRobloxMemberLock(f.env,member,false,()=>{used=true;}),null);assert.equal(used,false);
 await bot.maintainRobloxUnlinks(f.env);assert.equal(count(f.sql,"roblox_public_links"),0);assert.equal(count(f.sql,"roblox_unlinks"),0);
});
test("rate limits and a large set of achievement roles recover without another click",async()=>{
 const f=await fixture();f.add();for(let n=0;n<17;n++){const role=String(800000000000000000n+BigInt(n));f.state.members.get(member).roles.push(role);f.sql.prepare("INSERT INTO roblox_achievement_role_catalog VALUES(?,'gamepass',?,'id')").run(role,role);}
 f.state.failRole=[429,{retry_after:4}];await invoke(f,interaction("roblox_self_unlink"));assert.equal(count(f.sql,"roblox_public_links"),0);assert.equal(count(f.sql,"roblox_unlinks"),1);
 f.sql.exec("UPDATE roblox_unlinks SET retry_at=0");for(let n=0;n<4;n++)await bot.maintainRobloxUnlinks(f.env);
 assert.deepEqual(f.state.members.get(member).roles,[unrelated]);assert.equal(count(f.sql,"roblox_unlinks"),0);
});
test("Discord hierarchy failures do not keep the account linked or strip roles on a later link",async()=>{
 const f=await fixture();f.add();f.state.failNick=true;await invoke(f,interaction("roblox_self_unlink"));assert.equal(count(f.sql,"roblox_public_links"),0);
 assert.equal(f.sql.prepare("SELECT phase FROM roblox_unlinks").get().phase,"blocked");
 const ok=await bot.withRobloxMemberLock(f.env,member,false,()=>{f.add();return true});assert.equal(ok,true);
 f.state.members.get(member).roles.push(controlled);f.sql.exec("UPDATE roblox_unlinks SET retry_at=0");await bot.maintainRobloxUnlinks(f.env);
 assert.ok(f.state.members.get(member).roles.includes(controlled));assert.equal(count(f.sql,"roblox_unlinks"),0);
});
test("pending OAuth is cancelled by one click and a late callback cannot re-link",async()=>{
 const f=await fixture(),state="A".repeat(40);f.sql.prepare("INSERT INTO roblox_link_states VALUES(?,?,'verifier','2100-01-01','2026')").run(state,member);
 await invoke(f,interaction("roblox_self_unlink"));assert.match(textOf(f),/cancelled/);assert.equal(count(f.sql,"roblox_link_states"),0);
 const r=await bot.default.fetch(new Request("https://unit.invalid/roblox/oauth/callback?code=test&state="+state),f.env,context());assert.equal(r.status,400);
});
test("departed member and delayed Discord acknowledgment are handled",async()=>{
 const f=await fixture();f.add();f.state.members.delete(member);f.state.ackFailures=1;await invoke(f,interaction("roblox_self_unlink"));
 assert.match(textOf(f),/is unlinked/);assert.equal(count(f.sql,"roblox_unlinks"),0);
 assert.equal(f.state.calls.filter(([,p])=>p.includes("/webhooks/")).length,2);
});
test("admin command registration edits the existing command in place",async()=>{
 const f=await fixture();await bot.verifyUnlinkCommand(f.env);assert.equal(f.state.commands.length,2);const cmd=f.state.commands[1];
 assert.equal(cmd.id,"222");assert.equal(cmd.default_member_permissions,"8");assert.equal(cmd.options.length,1);
 assert.deepEqual([cmd.options[0].type,cmd.options[0].name,cmd.options[0].required],[6,"member",true]);await bot.verifyUnlinkCommand(f.env);
 assert.equal(f.state.calls.filter(([m])=>m==="PATCH").length,1);
});
test("member-facing introduction, birthdays, club events and staff entry controls",async()=>{
 const f=await fixture();
 for(const [fid,t] of [["intro_studio_open",4],["intro_edit:about",9],["intro_edit:interests",9],["intro_edit:favorites",9],["intro_edit:extras",9],["intro_pet_open",4],["intro_pet_upload",9],["roblox_public_link_open",9],["syndicate_birthday_register",9]]){
  const data=await invoke(f,interaction(fid));assert.equal(data.type,t,fid);
 }
 const log=f.sql.prepare("SELECT * FROM community_intro_button_results").all();assert.equal(log.length,7);assert.ok(log.every(l=>l.response_type===4||l.response_type===9));
 for(const v of ["acid","bunker","dual"])assert.equal((await invoke(f,interaction("club_event_create:"+v,{channel_id:"1564527132720234556"}))).type,9);
 f.sql.exec("CREATE TABLE staff_ticket_panel_state(id INTEGER,staff_role_ids_json TEXT,staff_user_ids_json TEXT); INSERT INTO staff_ticket_panel_state VALUES(1,'[]','[]');");
 const c="1576809253623046400";const denied=await invoke(f,interaction("staff_ticket_panel_open",{channel_id:c}));assert.match(denied.data.content,/Only staff/);
 const allowed=await invoke(f,interaction("staff_ticket_panel_open",{channel_id:c,member:{user:{id:other},permissions:"8",roles:[]}}));assert.equal(allowed.data.components[0].components[0].type,5);
});
function feedFixture(f){
 const state={versions:[12,11,10,9],bad:new Set(),news:["latest","older"],posts:[],attempts:0,fail:null,missingNews:false,noIndexLinks:false};
 let counter=0n;
 globalThis[fetchKey]=async(input,opts={})=>{
  const u=new URL(input),p=u.pathname,method=opts.method||"GET";
  if(u.hostname==="create.roblox.com"){
   if(p==="/docs/release-notes")return new Response('<script id="__NEXT_DATA__">'+JSON.stringify({props:{pageProps:{data:{releaseNoteContents:{title:"Release notes for "+state.versions[0]}}}}})+"</script>"+state.versions.filter((v,i)=>!(state.noIndexLinks&&i===0)).map(v=>'<a href="/release-notes/release-notes-'+v+'">x</a>').join(""));
   const version=Number(p.split("-").at(-1));
   if(state.bad.has(version))return new Response("Unavailable",{status:503});
   return new Response('<script id="__NEXT_DATA__">'+JSON.stringify({props:{pageProps:{data:{releaseNoteContents:{title:"Release notes for "+version,content:[{ReleaseNotesText:"Fixture release change."}]}}}}})+"</script>");
  }
  if(u.hostname==="about.roblox.com"){
   if(p==="/newsroom")return new Response(state.missingNews?"<html/>":state.news.map(v=>'<a href="/newsroom/2026/11/'+v+'">x</a>').join(""));
   const slug=p.split("/").at(-1);return new Response('<meta property="og:title" content="'+slug+'"><meta property="og:description" content="Fixture summary."><meta property="article:published_time" content="2026-11-'+(slug==="latest"?"20":"17")+'T12:00:00Z">');
  }
  assert.equal(u.hostname,"discord.com");const route="/api/v10/channels/"+patchChan;
  if(p===route)return http({id:patchChan,guild_id:guild,type:0});
  assert.equal(p,route+"/messages");
  if(method==="GET"){
   const before=u.searchParams.get("before");
   return http(state.posts.filter(m=>!before||BigInt(m.id)<BigInt(before)).slice(0,100));
  }
  assert.equal(method,"POST");state.attempts++;
  if(state.fail==="rate-limit"){state.fail=null;return http({retry_after:900},429);}
  const payload=JSON.parse(opts.body);assert.equal(payload.enforce_nonce,true);assert.deepEqual(payload.allowed_mentions,{parse:[]});
  const id=String((BigInt(Date.now()-1420070400000)<<22n)+(++counter));
  const message={id,channel_id:patchChan,author:{id:app},embeds:payload.embeds};state.posts.unshift(message);
  if(state.fail==="lost receipt"){state.fail=null;throw Error("Simulated lost delivery receipt");}
  return http(message);
 };
 const poll=async()=>{if(f.sql.prepare("SELECT name FROM sqlite_master WHERE name='roblox_feed_state'").get())f.sql.exec("UPDATE roblox_feed_state SET next_run=0");await bot.refreshRobloxUpdates(f.env);};
 return {state,poll};
}
test("both feed sources establish separate baselines and quiet polls do not post duplicates",async()=>{
 const f=await fixture(),{state,poll}=feedFixture(f);state.noIndexLinks=true;await poll();assert.equal(state.posts.length,2);
 assert.ok(state.posts.some(m=>m.embeds[0].title==="Release notes for 12"));
 assert.equal(count(f.sql,"roblox_feed_health"),2);assert.equal(count(f.sql,"roblox_feed_queue"),0);await poll();assert.equal(state.posts.length,2);
});
test("a failed release page and an empty Newsroom index are visible, then recover independently",async()=>{
 const f=await fixture(),{state,poll}=feedFixture(f);await poll();state.versions=[13,12,11,10];state.bad.add(13);state.missingNews=true;await poll();
 assert.match(f.sql.prepare("SELECT last_error FROM roblox_feed_health WHERE source='release_notes'").get().last_error,/13/);
 assert.match(f.sql.prepare("SELECT last_error FROM roblox_feed_health WHERE source='newsroom'").get().last_error,/No article links/);
 state.missingNews=false;state.bad.clear();await poll();assert.equal(state.posts.length,3);assert.equal(f.sql.prepare("SELECT last_error FROM roblox_feed_state").get().last_error,null);
});
test("rate-limited patch delivery survives leaving the index and honors Discord’s delay",async()=>{
 const f=await fixture(),{state,poll}=feedFixture(f);await poll();state.versions=[13,12,11,10];state.fail="rate-limit";await poll();
 assert.equal(count(f.sql,"roblox_feed_queue"),1);assert.ok(f.sql.prepare("SELECT next_run FROM roblox_feed_state").get().next_run>Date.now()+898000);
 state.versions=[12,11,10,9];await poll();assert.equal(count(f.sql,"roblox_feed_queue"),0);
 assert.equal(state.posts.filter(m=>m.embeds[0].title==="Release notes for 13").length,1);
});
test("an accepted patch post with a lost receipt is recovered from Discord without reposting",async()=>{
 const f=await fixture(),{state,poll}=feedFixture(f);await poll();state.versions=[13,12,11,10];state.fail="lost receipt";await poll();const n=state.attempts;
 assert.equal(count(f.sql,"roblox_feed_queue"),1);await poll();assert.equal(state.attempts,n);assert.equal(count(f.sql,"roblox_feed_queue"),0);assert.equal(state.posts.length,3);
});
test("welcome count refresh updates the tracked welcome and preserves its button",async()=>{
 const f=await fixture();await bot.refreshWelcomeMemberStats({...f.env,DISCORD_BOT_TOKEN:""});let edit;
 f.sql.exec("CREATE TABLE welcome_member_stats(id INTEGER PRIMARY KEY,channel_id TEXT,message_id TEXT,last_total INTEGER,last_online INTEGER,updated_at TEXT)");
 f.sql.prepare("INSERT INTO welcome_member_stats VALUES(1,?,'800',8,2,'1970-01-01T00:00:00Z')").run(welcomeChan);
 globalThis[fetchKey]=async(input,opts={})=>{
  const u=new URL(input);
  if(u.pathname.endsWith("/guilds/"+guild))return http({approximate_member_count:9,approximate_presence_count:3});
  assert.ok(u.pathname.endsWith("/channels/"+welcomeChan+"/messages/800"));
  if(opts.method==="PATCH"){edit=JSON.parse(opts.body);return http({id:"800"});}
  return http({author:{id:app},components:[{components:[{custom_id:"welcome_wave:900"}]}],embeds:[{title:"Welcome, fixture!",fields:[{name:"Getting started",value:"hello"}]}]});
 };
 await bot.refreshWelcomeMemberStats(f.env);assert.equal(edit.components,undefined);assert.equal(edit.embeds[0].fields.length,3);
 assert.equal(edit.embeds[0].fields.find(x=>x.name.includes("Online")).value,"3");
 assert.deepEqual({...f.sql.prepare("SELECT last_total,last_online FROM welcome_member_stats").get()},{last_total:9,last_online:3});
});

test("an interrupted database write resumes without a second user request",async()=>{
 const f=await fixture();f.add();
 const batch=f.env.DB.batch.bind(f.env.DB);let fail=true;
 f.env.DB.batch=async ops=>{
  if(fail&&ops.some(o=>o.sqlText.startsWith("INSERT OR IGNORE INTO roblox_unlink_revocations"))){fail=false;throw Error("Simulated D1 interruption");}
  return batch(ops);
 };
 await invoke(f,interaction("roblox_self_unlink"));assert.match(textOf(f),/queued/);
 assert.equal(count(f.sql,"roblox_public_links"),1);assert.equal(count(f.sql,"roblox_unlinks"),1);
 await bot.maintainRobloxUnlinks(f.env);assert.equal(count(f.sql,"roblox_public_links"),0);assert.equal(count(f.sql,"roblox_unlinks"),0);
});
test("a new Roblox link supersedes old cleanup and retains the pre-link nickname",async()=>{
 const f=await fixture();f.add();f.state.failRole=[429,{retry_after:1}];
 await invoke(f,interaction("roblox_self_unlink"));
 const saved=await bot.nicknameBeforeRobloxLink(f.env,member,"RobloxOne");assert.equal(saved,"Earlier nickname");
 assert.equal(await bot.nicknameBeforeRobloxLink(f.env,member,"Chosen later"),"Chosen later");
 await bot.withRobloxMemberLock(f.env,member,false,()=>{f.add(member,"SecondProfile",saved);return true;});
 f.sql.exec("UPDATE roblox_unlinks SET retry_at=0");await bot.maintainRobloxUnlinks(f.env);
 assert.equal(count(f.sql,"roblox_unlinks"),0);assert.equal(count(f.sql,"roblox_public_links"),1);
 assert.ok(f.state.members.get(member).roles.includes(controlled));
});
test("two simultaneous unlink clicks share cleanup and preserve the other member",async()=>{
 const f=await fixture();f.add();f.add(other,"OtherName","OriginalOther");
 const replies=await Promise.all([invoke(f,interaction("roblox_self_unlink")),invoke(f,interaction("roblox_self_unlink"))]);assert.ok(replies.every(r=>r.type===5));
 await bot.maintainRobloxUnlinks(f.env);
 assert.equal(count(f.sql,"roblox_public_links"),1);assert.equal(count(f.sql,"roblox_unlinks"),0);
 assert.equal(f.state.calls.filter(([m,path])=>m==="DELETE"&&path.endsWith("/roles/"+controlled)).length,1);
});
