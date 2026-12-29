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
 .replace(/from "\.\/(item-index|shadow-pepper)\.mjs"/g, (_,name)=>"from "+JSON.stringify(new URL("../src/"+name+".mjs",import.meta.url).href))
 .replaceAll(/import \{ (DurableObject|WorkerEntrypoint) \} from "cloudflare:workers";/g,(_,name)=>"class "+name+" {}")
 .replace(/const PUBLIC_KEY = "[a-f0-9]+";/,"const PUBLIC_KEY = "+JSON.stringify(key)+";")
 +"\nexport {purgeMessages,verifyPurgeCommand,PURGE_COMMAND,ensureBetaHubAccess,betaOverwrites,verifyVipVisibility,syncExistingKeyAccessPanel,keyAccessPanelPayload,modal,retirePurchaseFlow,maintainRobloxUsernameRoles,verifyAdminLinkCommand,ensureRobloxLinkTables,withRobloxMemberLock,maintainRobloxUnlinks,encryptRobloxRefreshToken,verifyUnlinkCommand,refreshRobloxUpdates,refreshWelcomeMemberStats,UNLINK_ROBLOX_COMMAND,nicknameBeforeRobloxLink,syncPublicRobloxAccounts,ensureStaffTicketTables,retryStaffTicketDeletions,staffTicketOpeningPayload,staffTicketPanelPayload,ensureStaffTicketPanel,memberJoinDiag,ensureClubNightPollPreview,ensureCommunityIntroChannels,ensureClubEventPanel,sendBirthdayAnnouncements};\n";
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
 const state={roles:new Map(),responses:[],calls:[],members,failRole:null,failNick:null,ackFailures:0,revokeFails:0,revokes:0,commands:[{id:"111",type:1,name:"birthday"},{id:"222",type:1,name:"unlink-roblox",description:"Legacy command"}]};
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
  if(p==="/guilds/"+guild+"/roles"){
   if(method==="GET")return http([...state.roles.values()]);
   const role={id:String(++id),managed:false,...body};state.roles.set(role.id,role);return http(role);
  }
  const roleMatch=p.match(/^\/guilds\/\d+\/roles\/(\d+)$/);
  if(roleMatch){
   const role=state.roles.get(roleMatch[1]);if(!role)return http({code:10011},404);
   if(method==="DELETE"){state.roles.delete(role.id);for(const person of members.values())person.roles=person.roles.filter(r=>r!==role.id);return http(null,204);}
   if(method==="PATCH"){Object.assign(role,body);return http(role);}
  }
  const m=p.match(/^\/guilds\/\d+\/members\/(\d+)(?:\/roles\/(\d+))?$/);
  if(m){
   const person=members.get(m[1]);
   if(!person)return http({code:10007},404);
   if(method==="GET")return http(person);
   if(method==="PUT"&&m[2]){person.roles=[...new Set([...person.roles,m[2]])];return http(null,204);}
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
function adminLinkAction(value="12345",permission="8"){
 const i=adminAction(member,permission);
 i.data.name="link-member-roblox";
 i.data.options.push({name:"username_or_id",type:3,value});
 i.data.resolved.members[member]={roles:[controlled,unrelated],nick:"Original nickname"};
 return i;
}
async function adminLinkFixture(){
 const f=await fixture();f.env.ROBLOX_OPEN_CLOUD_API_KEY="fixture";
 f.sql.exec("ALTER TABLE roblox_achievement_role_setup ADD COLUMN completed INTEGER DEFAULT 48; ALTER TABLE roblox_achievement_role_setup ADD COLUMN total INTEGER DEFAULT 48; INSERT INTO roblox_achievement_role_setup(id,status) VALUES(1,'ready')");
 globalThis[fetchKey]=async(input,opts={})=>{
  const u=new URL(input);
  if(u.hostname==="users.roblox.com"){
   if(["/v1/usernames/users","/v1/users"].includes(u.pathname))return http({data:[{id:12345,name:"RobloxOne"}]});
   return http({id:12345,name:"RobloxOne"});
  }
  if(u.hostname==="apis.roblox.com"&&u.pathname.endsWith("/inventory-items"))return http({inventoryItems:[]});
  return f.handler(input,opts);
 };
 return f;
}
test("administrator links the selected member by username or ID, preserving the admin account and allowing a repeated request",async()=>{
 for(const name of ["12345","RobloxOne"]){
  const f=await adminLinkFixture();f.add(other,"OtherName");
  f.state.members.get(member).nick="Original nickname";
  assert.equal((await invoke(f,adminLinkAction(name))).type,5);
  const row=f.sql.prepare("SELECT * FROM roblox_public_links WHERE discord_user_id=?").get(member);
  assert.equal(row.roblox_user_id,"12345");assert.equal(row.original_nickname,"Original nickname");
  assert.equal(f.state.members.get(member).nick,"Original nickname");assert.match(textOf(f),new RegExp(member));
  assert.equal(f.sql.prepare("SELECT roblox_username FROM roblox_public_links WHERE discord_user_id=?").get(other).roblox_username,"OtherName");
  await invoke(f,adminLinkAction(name));assert.equal(count(f.sql,"roblox_public_links"),2);
 }
});
test("admin link rejects ordinary users, moderators, bot targets, missing members and incomplete input",async()=>{
 const f=await fixture();
 for(const p of ["0","8192","16","268435456"])assert.match((await invoke(f,adminLinkAction("12345",p))).data.content,/Only server administrators/);
 for(const change of [i=>i.data.resolved.users[member].bot=true,i=>delete i.data.resolved.members[member],i=>i.data.options.pop(),i=>i.data.options[1].value=" ",i=>i.data.options[0].type=3]){
  const i=adminLinkAction();change(i);await invoke(f,i);assert.match(textOf(f),/Choose a server member|Enter the member/);
 }
 const wrong=adminLinkAction();wrong.guild_id="900000000000000099";assert.equal((await invoke(f,wrong)).type,4);
 assert.equal(count(f.sql,"roblox_public_links"),0);assert.ok(f.state.calls.every(([,p])=>p.includes("/webhooks/")));
});
test("admin link preserves an existing different link and waits for the member's active account operation",async()=>{
 const f=await adminLinkFixture();f.add();
 f.sql.exec("UPDATE roblox_public_links SET roblox_user_id='54321'");
 await invoke(f,adminLinkAction());assert.match(textOf(f),/unlink-roblox member first/);
 assert.equal(f.sql.prepare("SELECT roblox_user_id FROM roblox_public_links").get().roblox_user_id,"54321");
 await bot.withRobloxMemberLock(f.env,member,false,async()=>{await invoke(f,adminLinkAction());assert.match(textOf(f),/still finishing/);});
});
test("administrator link registration adds only its own command and verifies required permissions and inputs",async()=>{
 const f=await fixture(),path="/api/v10/applications/"+app+"/guilds/"+guild+"/commands";
 let creates=0;
 globalThis[fetchKey]=async(input,opts={})=>{
  if(new URL(input).pathname===path&&opts.method==="POST"){
   creates++;const c={id:"333",...JSON.parse(opts.body)};f.state.commands.push(c);return http(c,201);
  }
  return f.handler(input,opts);
 };
 await bot.verifyAdminLinkCommand(f.env);
 const c=f.state.commands.find(c=>c.name==="link-member-roblox");
 assert.equal(c.default_member_permissions,"8");assert.deepEqual(c.options.map(o=>[o.name,o.type,o.required]),[["member",6,true],["username_or_id",3,true]]);
 f.sql.exec("UPDATE roblox_admin_link_command_state SET checked_at=0");
 await bot.verifyAdminLinkCommand(f.env);assert.equal(creates,1);assert.equal(f.state.commands.length,3);
});
test("admin linking uses Discord's signed member selection even while member lookups are rate limited",async()=>{
 const f=await adminLinkFixture(),handler=globalThis[fetchKey];
 globalThis[fetchKey]=async(input,opts={})=>{
  if(new URL(input).pathname.endsWith("/members/"+member)&&(!opts.method||opts.method==="GET"))throw Error("Unexpected extra member lookup");
  return handler(input,opts);
 };
 await invoke(f,adminLinkAction());assert.match(textOf(f),/is linked/);
 assert.equal(count(f.sql,"roblox_public_links"),1);assert.equal(count(f.sql,"roblox_username_roles"),1);
});
test("new admin link survives role creation rate limits, then completes automatically once the service recovers",async()=>{
 const f=await adminLinkFixture(),handler=globalThis[fetchKey];let limited=true;
 globalThis[fetchKey]=async(input,opts={})=>{
  if(new URL(input).pathname.endsWith("/roles")&&opts.method==="POST"&&limited)return http({retry_after:120},429);
  return handler(input,opts);
 };
 await invoke(f,adminLinkAction());assert.match(textOf(f),/Saved the Roblox link.*retry automatically/s);
 const row=f.sql.prepare("SELECT * FROM roblox_public_links").get();
 assert.equal(row.roblox_user_id,"12345");assert.ok(Date.parse(row.next_sync_at)>Date.now()+119000);
 limited=false;f.sql.exec("UPDATE roblox_public_links SET next_sync_at='1970'");
 await bot.syncPublicRobloxAccounts(f.env);
 assert.equal(f.sql.prepare("SELECT sync_error FROM roblox_public_links").get().sync_error,null);
 assert.equal(f.state.roles.size,1);assert.equal(f.state.roles.values().next().value.name,"RobloxOne");
});
test("unlink cancels an accepted admin link while its initial role assignment is waiting",async()=>{
 const f=await adminLinkFixture(),handler=globalThis[fetchKey];let failed=true;
 globalThis[fetchKey]=async(input,opts={})=>{
  if(new URL(input).pathname.endsWith("/inventory-items")&&failed)return http({},503);
  return handler(input,opts);
 };
 await invoke(f,adminLinkAction());assert.match(textOf(f),/Saved the Roblox link/);
 await invoke(f,adminAction(member));failed=false;
 await bot.syncPublicRobloxAccounts(f.env);await bot.maintainRobloxUsernameRoles(f.env);
 assert.equal(count(f.sql,"roblox_public_links"),0);assert.equal(f.state.roles.size,0);
});
test("an administrator can unlink a member they linked and delete that member's username role",async()=>{
 const f=await adminLinkFixture();f.add(other,"OtherName");
 await invoke(f,adminLinkAction());const role=f.sql.prepare("SELECT role_id FROM roblox_username_roles WHERE discord_user_id=?").get(member).role_id;
 assert.ok(f.state.roles.has(role));
 await invoke(f,adminAction(member));
 assert.match(textOf(f),/is unlinked/);assert.equal(f.sql.prepare("SELECT 1 FROM roblox_public_links WHERE discord_user_id=?").get(member),undefined);
 assert.ok(!f.state.roles.has(role));assert.equal(count(f.sql,"roblox_username_roles"),0);
 assert.equal(f.sql.prepare("SELECT roblox_username FROM roblox_public_links WHERE discord_user_id=?").get(other).roblox_username,"OtherName");
});
test("username roles migrate existing links, retain chosen nicknames, rename in place and are deleted on unlink",async()=>{
 const f=await fixture();f.add();f.state.members.get(member).nick="Chosen nickname";
 f.state.roles.set(unrelated,{id:unrelated,name:"RobloxOne",permissions:"0",managed:false});
 await bot.maintainRobloxUsernameRoles(f.env);
 const row=f.sql.prepare("SELECT * FROM roblox_username_roles").get();
 assert.notEqual(row.role_id,unrelated);assert.equal(f.state.roles.get(row.role_id).name,"RobloxOne");assert.ok(f.state.members.get(member).roles.includes(row.role_id));
 assert.equal(f.state.members.get(member).nick,"Chosen nickname");
 f.sql.exec("UPDATE roblox_public_links SET roblox_username='NewUsername'; UPDATE roblox_username_roles SET checked_at=0");
 await bot.maintainRobloxUsernameRoles(f.env);assert.equal(f.state.roles.get(row.role_id).name,"NewUsername");
 assert.equal(f.state.roles.size,2);
 await invoke(f,interaction("roblox_self_unlink"));
 assert.equal(count(f.sql,"roblox_username_roles"),0);assert.equal(f.state.roles.size,1);assert.ok(f.state.roles.has(unrelated));
 assert.equal(f.state.members.get(member).nick,"Chosen nickname");
});
test("departure deletes only that member's username role and a later rejoin can recreate it",async()=>{
 const f=await fixture();f.add();f.add(other,"OtherName");await bot.maintainRobloxUsernameRoles(f.env);
 const role=f.sql.prepare("SELECT role_id FROM roblox_username_roles WHERE discord_user_id=?").get(member).role_id;
 f.state.members.delete(member);f.sql.exec("UPDATE roblox_username_roles SET checked_at=0");
 await bot.maintainRobloxUsernameRoles(f.env);assert.ok(!f.state.roles.has(role));assert.equal(count(f.sql,"roblox_username_roles"),1);
 f.state.members.set(member,{roles:[unrelated],nick:"Welcome back"});await bot.maintainRobloxUsernameRoles(f.env);
 assert.equal(count(f.sql,"roblox_username_roles"),2);assert.equal(f.state.members.get(member).nick,"Welcome back");
});
test("lost username-role creation receipts and deletion rate limits recover without duplicate roles",async()=>{
 const f=await fixture();f.add();let lose=true,limited=false;
 globalThis[fetchKey]=async(input,opts={})=>{
  if(new URL(input).pathname==="/api/v10/guilds/"+guild+"/roles"&&opts.method==="POST"&&lose){
   lose=false;await f.handler(input,opts);throw Error("Lost role receipt");
  }
  if(new URL(input).pathname.includes("/roles/")&&opts.method==="DELETE"&&limited)return http({retry_after:180},429);
  return f.handler(input,opts);
 };
 await bot.maintainRobloxUsernameRoles(f.env);assert.equal(f.state.roles.size,1);
 f.sql.exec("UPDATE roblox_username_roles SET checked_at=0,retry_at=0");
 await bot.maintainRobloxUsernameRoles(f.env);assert.equal(f.state.roles.size,1);assert.equal(f.state.roles.values().next().value.name,"RobloxOne");
 limited=true;await invoke(f,interaction("roblox_self_unlink"));assert.equal(count(f.sql,"roblox_public_links"),0);assert.equal(f.state.roles.size,1);
 limited=false;f.sql.exec("UPDATE roblox_unlinks SET retry_at=0");await bot.maintainRobloxUnlinks(f.env);
 assert.equal(f.state.roles.size,0);assert.equal(count(f.sql,"roblox_username_roles"),0);
});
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
 assert.deepEqual(f.state.members.get(member),{roles:[unrelated],nick:"RobloxOne"});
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
 const f=await fixture();f.add();f.state.failRole=[403,{code:50013}];await invoke(f,interaction("roblox_self_unlink"));assert.equal(count(f.sql,"roblox_public_links"),0);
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
 const eventChannel={channel_id:"1564527132720234556"};
 const prompt=await invoke(f,interaction("club_event_create",eventChannel));assert.equal(prompt.type,4);
 for(const choice of ["yes","no"])assert.equal((await invoke(f,interaction("club_event_bunker:"+choice,eventChannel))).type,9);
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
test("linked profiles share one username request and an upstream rate limit still permits fresh inventory checks",async()=>{
 const f=await fixture();f.add();f.add(other,"OtherName",null);f.env.ROBLOX_OPEN_CLOUD_API_KEY="fixture";
 f.sql.prepare("UPDATE roblox_public_links SET roblox_user_id='54321' WHERE discord_user_id=?").run(other);
 f.sql.exec("UPDATE roblox_public_links SET next_sync_at='1970'; INSERT INTO roblox_achievement_role_setup VALUES(1,'ready');");
 let lookups=0,inventories=0,limited=false;
 globalThis[fetchKey]=async(input,opts={})=>{
  const u=new URL(input);
  if(u.hostname==="users.roblox.com"&&u.pathname==="/v1/users"){
   assert.equal(opts.method,"POST");assert.deepEqual(JSON.parse(opts.body).userIds.sort(),[12345,54321]);
   lookups++;if(limited)return new Response("{}",{status:429,headers:{"Retry-After":"180"}});
   return http({data:[{id:12345,name:"RobloxOne"},{id:54321,name:"OtherName"}]});
  }
  if(u.hostname==="apis.roblox.com"&&u.pathname.endsWith("/inventory-items")){
   assert.ok(["12345","54321"].some(id=>u.pathname.includes("/"+id+"/")));inventories++;return http({inventoryItems:[]});
  }
  return f.handler(input,opts);
 };
 await bot.syncPublicRobloxAccounts(f.env);assert.equal(lookups,1);assert.equal(inventories,2);
 assert.equal(f.sql.prepare("SELECT COUNT(sync_error) n FROM roblox_public_links").get().n,0);
 limited=true;f.state.members.get(member).nick="A newer nickname";f.sql.exec("UPDATE roblox_public_links SET next_sync_at='1970'");
 await bot.syncPublicRobloxAccounts(f.env);assert.equal(lookups,2);assert.equal(inventories,4);assert.equal(f.state.members.get(member).nick,"A newer nickname");
 assert.ok(f.sql.prepare("SELECT retry_at FROM roblox_username_service").get().retry_at>Date.now()+179000);
 f.sql.exec("UPDATE roblox_public_links SET next_sync_at='1970'");await bot.syncPublicRobloxAccounts(f.env);
 assert.equal(lookups,2);assert.equal(inventories,6);
});

const staffPanel="1576809253623046400",ticketId="800000000000000001",archivedId="800000000000000002";
async function discordRoleSyncFixture(){
 const f=await fixture();f.add();f.env.ROBLOX_OPEN_CLOUD_API_KEY="fixture";
 f.sql.exec("UPDATE roblox_public_links SET next_sync_at='1970'; INSERT INTO roblox_achievement_role_setup VALUES(1,'ready');");
 const state={memberCalls:[],onMember:()=>null};
 globalThis[fetchKey]=async(input,opts={})=>{
  const u=new URL(input),method=opts.method||"GET";
  if(u.hostname==="users.roblox.com")return http({data:[{id:12345,name:"RobloxOne"}]});
  if(u.hostname==="apis.roblox.com")return http({inventoryItems:[]});
  if(u.pathname.endsWith("/members/"+member)){
   state.memberCalls.push(method);const response=state.onMember(method);
   if(response)return response;
  }
  return f.handler(input,opts);
 };
 return {...f,sync:state};
}
test("a short Discord member-lookup limit retries inline and completes the role check",async()=>{
 const f=await discordRoleSyncFixture();
 f.sync.onMember=()=>f.sync.memberCalls.length===1?http({retry_after:0.01},429):null;
 await bot.syncPublicRobloxAccounts(f.env);
 assert.deepEqual(f.sync.memberCalls,["GET","GET"]);
 assert.equal(f.sql.prepare("SELECT sync_error FROM roblox_public_links").get().sync_error,null);
});
test("a long Discord member rate limit schedules a retry from Retry-After and preserves the account",async()=>{
 const f=await discordRoleSyncFixture();f.state.members.get(member).nick="Old nickname";
 f.sync.onMember=method=>method==="GET"?new Response("{}",{status:429,headers:{"Retry-After":"180"}}):null;
 await bot.syncPublicRobloxAccounts(f.env);
 const row=f.sql.prepare("SELECT next_sync_at,sync_started_at,sync_error FROM roblox_public_links").get();
 assert.ok(Date.parse(row.next_sync_at)>Date.now()+179000);assert.ok(Date.parse(row.next_sync_at)<Date.now()+182000);
 assert.equal(row.sync_started_at,null);assert.match(row.sync_error,/rate-limited/);
 await bot.syncPublicRobloxAccounts(f.env);assert.deepEqual(f.sync.memberCalls,["GET"]);
 f.sync.onMember=()=>null;f.sql.exec("UPDATE roblox_public_links SET next_sync_at='1970'");await bot.syncPublicRobloxAccounts(f.env);
 assert.equal(f.sql.prepare("SELECT sync_error FROM roblox_public_links").get().sync_error,null);assert.equal(f.state.members.get(member).nick,"Old nickname");
});
async function staffFixture(){
 const f=await fixture();
 await bot.ensureStaffTicketTables(f.env);
 const channels=new Map(),calls=[],events=[];
 const state={deleteReply:null,deleteStatus:200};
 const record=(channelId=ticketId,status="open",person=member)=>{
  f.sql.prepare("INSERT INTO staff_support_tickets VALUES(?,?,?,?,?,NULL)").run(channelId,person,other,status,"2026-11-30");
  channels.set(channelId,{id:channelId,type:0,guild_id:guild,name:"renamed-ticket",topic:"Staff updated the topic."});
 };
 globalThis[fetchKey]=async(input,opts={})=>{
  const p=new URL(input).pathname.replace("/api/v10",""),method=opts.method||"GET";
  if(p.includes("/webhooks/"))events.push("ack");
  const match=p.match(/^\/channels\/(\d+)$/);
  if(!match)return f.handler(input,opts);
  calls.push([method,match[1]]);const channel=channels.get(match[1]);
  if(!channel)return http({code:10003},404);
  if(method==="GET")return http(channel);
  assert.equal(method,"DELETE");events.push("delete");
  if(state.deleteReply)return state.deleteReply(channel);
  channels.delete(channel.id);return http(channel,state.deleteStatus);
 };
 return {...f,channels,calls,record,events,deletion:state};
}
function staffClick(perm="8",channelId=ticketId,customId="staff_ticket_close"){
 return interaction(customId,{channel_id:channelId,member:{user:{id:other},permissions:perm,roles:["400000000000000004"]}});
}
test("staff can open a ticket, while both versions of Close Ticket require the signed Administrator permission",async()=>{
 const f=await staffFixture();f.record();
 f.sql.prepare("UPDATE staff_ticket_panel_state SET staff_role_ids_json=?").run('["400000000000000004"]');
 const open=await invoke(f,staffClick("0",staffPanel,"staff_ticket_panel_open"));
 assert.equal(open.data.components[0].components[0].custom_id,"staff_ticket_select_member");
 for(const permission of ["0","16","8192","268435456"])for(const action of ["staff_ticket_close","staff_ticket_confirm_close"]){
  const denied=await invoke(f,staffClick(permission,ticketId,action));
  assert.equal(denied.type,4);assert.equal(denied.data.flags,64);assert.match(denied.data.content,/Only a server administrator/);
 }
 assert.deepEqual(f.calls,[]);assert.equal(count(f.sql,"staff_ticket_deletions"),0);assert.equal(count(f.sql,"staff_support_tickets"),1);
});
test("the existing one-click staff button acknowledges first and deletes only the chosen channel and ticket, even on double-click",async()=>{
 const f=await staffFixture();f.record();f.record(archivedId,"closed",member);
 const payload=bot.staffTicketOpeningPayload(member,other);
 assert.equal(payload.components[0].components[0].custom_id,"staff_ticket_close");assert.match(payload.embeds[0].description,/administrator.*permanently deletes/s);
 const replies=await Promise.all([invoke(f,staffClick()),invoke(f,staffClick("8",ticketId,"staff_ticket_confirm_close"))]);
 assert.ok(replies.every(r=>r.type===5&&r.data.flags===64));
 assert.equal(f.events[0],"ack");assert.deepEqual(f.calls.filter(([m])=>m==="DELETE"),[["DELETE",ticketId]]);
 assert.ok(!f.channels.has(ticketId));assert.ok(f.channels.has(archivedId));
 assert.equal(count(f.sql,"staff_ticket_deletions"),0);assert.deepEqual(f.sql.prepare("SELECT channel_id FROM staff_support_tickets").all().map(r=>r.channel_id),[archivedId]);
});
test("staff can open a new private ticket for the same member after an admin closes the first one",async()=>{
 const f=await staffFixture(),handler=globalThis[fetchKey],tickets=[ticketId,archivedId],posts=[];
 let creates=0;
 globalThis[fetchKey]=async(input,opts={})=>{
  const p=new URL(input).pathname.replace("/api/v10",""),method=opts.method||"GET";
  if(p==="/channels/"+staffPanel&&method==="GET")return http({id:staffPanel,type:0,guild_id:guild,parent_id:"800000000000000005"});
  if(p==="/users/@me")return http({id:app});
  if(p==="/guilds/"+guild+"/channels"&&method==="POST"){
   const data=JSON.parse(opts.body),ch={...data,id:tickets[creates++],guild_id:guild};
   assert.equal(ch.permission_overwrites.find(o=>o.id===guild).deny,"1024");
   for(const uid of [member,other,app])assert.ok(ch.permission_overwrites.some(o=>o.id===uid&&o.type===1));
   f.channels.set(ch.id,ch);return http(ch,201);
  }
  if(p.endsWith("/messages")&&method==="POST"){posts.push(JSON.parse(opts.body));return http({id:"800000000000000007"},201);}
  return handler(input,opts);
 };
 const open=()=>({...staffClick("8192",staffPanel),data:{custom_id:"staff_ticket_select_member",values:[member],resolved:{users:{[member]:{id:member,username:"fixture-member"}}}}});
 await invoke(f,open());assert.ok(f.channels.has(ticketId));assert.match(textOf(f),/created/);
 assert.equal(posts[0].components[0].components[0].custom_id,"staff_ticket_close");
 f.deletion.deleteReply=()=>http({},503);await invoke(f,staffClick());
 await invoke(f,open());assert.match(textOf(f),/being deleted/);assert.equal(creates,1);
 f.deletion.deleteReply=null;f.sql.exec("UPDATE staff_ticket_deletions SET retry_at=0");await bot.retryStaffTicketDeletions(f.env);
 await invoke(f,open());assert.match(textOf(f),/created/);assert.ok(!f.channels.has(ticketId));assert.ok(f.channels.has(archivedId));
 assert.equal(count(f.sql,"staff_support_tickets"),1);assert.equal(f.sql.prepare("SELECT channel_id FROM staff_support_tickets").get().channel_id,archivedId);
});
test("the panel, a premium or unrecorded channel, and a channel from another guild are protected",async()=>{
 const f=await staffFixture(),foreign="800000000000000003";f.record(foreign);
 f.channels.get(foreign).guild_id="800000000000000004";
 const untracked=await invoke(f,staffClick("8",ticketId));assert.equal(untracked.type,5);assert.match(textOf(f),/not a recorded staff ticket/);
 const panel=await invoke(f,staffClick("8",staffPanel));assert.match(panel.data.content,/inside the staff ticket/);
 const foreignInteraction=staffClick("8",foreign);foreignInteraction.guild_id="800000000000000004";
 assert.equal((await invoke(f,foreignInteraction)).type,4);assert.equal(f.calls.length,0);
 await invoke(f,staffClick("8",foreign));assert.match(textOf(f),/could not be verified/);
 f.channels.get(foreign).guild_id=guild;f.channels.get(foreign).type=4;
 await invoke(f,staffClick("8",foreign));assert.match(textOf(f),/could not be verified/);
 assert.ok(f.calls.every(([m])=>m==="GET"));assert.equal(count(f.sql,"staff_ticket_deletions"),0);assert.ok(f.channels.has(foreign));
});
test("staff ticket deletion respects Discord's retry delay and survives permission errors without another click",async()=>{
 const f=await staffFixture();f.record();let attempts=0;
 f.deletion.deleteReply=()=>{attempts++;return http({retry_after:120},429);};
 await invoke(f,staffClick());assert.match(textOf(f),/retry automatically/);
 const job=f.sql.prepare("SELECT * FROM staff_ticket_deletions").get();
 assert.ok(job.retry_at>Date.now()+119000);assert.equal(job.requested_by,other);assert.ok(f.channels.has(ticketId));
 await bot.retryStaffTicketDeletions(f.env);assert.equal(attempts,1);
 f.sql.exec("UPDATE staff_ticket_deletions SET retry_at=0");f.deletion.deleteReply=()=>http({code:50013},403);
 await bot.retryStaffTicketDeletions(f.env);
 assert.match(f.sql.prepare("SELECT last_error FROM staff_ticket_deletions").get().last_error,/403/);
 f.sql.exec("UPDATE staff_ticket_deletions SET retry_at=0");f.deletion.deleteReply=null;f.deletion.deleteStatus=204;
 await bot.retryStaffTicketDeletions(f.env);assert.ok(!f.channels.has(ticketId));assert.equal(count(f.sql,"staff_support_tickets"),0);assert.equal(count(f.sql,"staff_ticket_deletions"),0);
});
test("an already archived staff ticket is deleted only after an administrator uses its button",async()=>{
 const f=await staffFixture();f.record(archivedId,"closed");
 await bot.retryStaffTicketDeletions(f.env);assert.deepEqual(f.calls,[]);assert.ok(f.channels.has(archivedId));
 await invoke(f,staffClick("8",archivedId));assert.ok(!f.channels.has(archivedId));assert.equal(count(f.sql,"staff_support_tickets"),0);
});
test("a lost delete receipt recovers from Unknown Channel and an unrelated 404 never counts as deletion",async()=>{
 const f=await staffFixture();f.record();
 f.deletion.deleteReply=()=>http({code:10008},404);
 await invoke(f,staffClick());assert.equal(count(f.sql,"staff_support_tickets"),1);assert.ok(f.channels.has(ticketId));
 f.deletion.deleteReply=channel=>{f.channels.delete(channel.id);throw Error("Simulated lost receipt");};
 f.sql.exec("UPDATE staff_ticket_deletions SET retry_at=0");await bot.retryStaffTicketDeletions(f.env);
 assert.ok(!f.channels.has(ticketId));assert.equal(count(f.sql,"staff_support_tickets"),1);
 f.sql.exec("UPDATE staff_ticket_deletions SET retry_at=0");await bot.retryStaffTicketDeletions(f.env);
 assert.deepEqual(f.calls.at(-1),["GET",ticketId]);assert.equal(count(f.sql,"staff_ticket_deletions"),0);assert.equal(count(f.sql,"staff_support_tickets"),0);
});
test("retired purchase commands and old free-key controls cannot issue keys, take payments or remove staff tickets",async()=>{
 const f=await staffFixture();f.record();
 for(const name of ["close","payment","verified"]){
  const cmd=interaction(null,{type:2,channel_id:ticketId,member:{user:{id:other},permissions:"8"},data:{type:1,name}});
  assert.match((await invoke(f,cmd)).data.content,/retired/);
 }
 for(const [type,action] of [[3,"syndicate_free_generate"],[5,"syndicate_free_modal"],[3,"syndicate_premium_ticket"],[3,"syndicate_premium_payment_select"],[3,"syndicate_premium_ticket_confirm_close"]]){
  assert.match((await invoke(f,interaction(action,{type,channel_id:ticketId}))).data.content,/retired/);
 }
 assert.deepEqual(f.calls,[]);assert.ok(f.channels.has(ticketId));
});
test("purchase retirement checks bot ownership, deletes only purchase channels and preserves unrelated commands",async()=>{
 const f=await staffFixture();f.record();
 const old="1564527144330334258",kept="1563145457910153319",purchase="800000000000000099";
 const commands=["close","payment","verified","purge","role","link-roblox","unlink-roblox","link-member-roblox","birthday","extra"].map((name,n)=>({id:String(100+n),name,type:1}));
 const channels=new Map([[kept,{id:kept,type:0}],[old,{id:old,type:0,name:"📜・script"}],[ticketId,{id:ticketId,type:0}],[purchase,{id:purchase,type:0,name:"premium-test",topic:"Private premium access request for Discord user "+member}]]);
 f.sql.exec("CREATE TABLE premium_support_tickets(channel_id TEXT,discord_user_id TEXT)");
 f.sql.prepare("INSERT INTO premium_support_tickets VALUES(?,?)").run(purchase,member);
 let owner="wrong";
 globalThis[fetchKey]=async(input,opts={})=>{
  const path=new URL(input).pathname.slice("/api/v10".length),method=opts.method||"GET";
  if(path==="/guilds/"+guild+"/channels")return http([...channels.values()]);
  if(path==="/applications/"+app+"/commands")return http([]);
  if(path==="/applications/"+app+"/guilds/"+guild+"/commands")return http(commands);
  if(path.includes("/commands/")&&method==="DELETE"){const idx=commands.findIndex(c=>path.endsWith("/"+c.id));assert.ok(idx>=0);commands.splice(idx,1);return http(null,204);}
  if(path.startsWith("/channels/"+old+"/messages/"))return http({author:{id:owner},components:[{components:[{custom_id:"syndicate_free_generate"}]}]});
  if(method==="DELETE"&&path.startsWith("/channels/")){const id=path.split("/").pop();assert.ok([old,purchase].includes(id));channels.delete(id);return http({id});}
  throw Error("Unexpected retirement operation "+method+" "+path);
 };
 await assert.rejects(bot.retirePurchaseFlow(f.env),/identity mismatch/);assert.equal(channels.size,4);
 owner=app;f.sql.exec("UPDATE purchase_retirement SET lease_until=0");await bot.retirePurchaseFlow(f.env);await bot.retirePurchaseFlow(f.env);
 assert.deepEqual([...channels.keys()],[kept,ticketId]);assert.ok(commands.some(c=>c.name==="extra"));assert.ok(!commands.some(c=>["close","verified","payment"].includes(c.name)));
 assert.equal(count(f.sql,"premium_support_tickets"),0);assert.equal(count(f.sql,"staff_support_tickets"),1);
});
test("the staff panel is edited in place and its new guidance is verified from Discord",async()=>{
 const f=await staffFixture(),parent="800000000000000005",mid="800000000000000006";
 const panel={id:staffPanel,guild_id:guild,type:0,parent_id:parent,name:"🎟️・staff-tickets"};
 const card={id:mid,author:{id:app},channel_id:staffPanel,embeds:[{description:"Old instructions"}],components:bot.staffTicketPanelPayload().components};
 f.sql.prepare("UPDATE staff_ticket_panel_state SET channel_id=?,message_id=?,status='ready',revision='old'").run(staffPanel,mid);
 let patches=0;
 globalThis[fetchKey]=async(input,opts={})=>{
  const u=new URL(input),p=u.pathname.replace("/api/v10",""),method=opts.method||"GET";
  if(p==="/channels/"+staffPanel)return http(panel);
  if(p==="/channels/"+parent)return http({id:parent,type:4,guild_id:guild,name:"Staff & Systems"});
  if(p==="/guilds/"+guild+"/roles")return http([]);
  if(p==="/channels/"+staffPanel+"/messages/"+mid){
   if(method==="PATCH"){patches++;Object.assign(card,JSON.parse(opts.body));}
   return http(card);
  }
  throw Error("Unexpected staff panel request "+p);
 };
 await bot.ensureStaffTicketPanel(f.env);assert.equal(patches,1);assert.match(card.embeds[0].description,/Only a server administrator.*permanently deletes/s);
 const row=f.sql.prepare("SELECT * FROM staff_ticket_panel_state WHERE id=1").get();assert.equal(row.message_id,mid);assert.equal(row.status,"ready");assert.equal(row.last_error,null);
 f.sql.exec("UPDATE staff_ticket_panel_state SET updated_at='1970'");await bot.ensureStaffTicketPanel(f.env);assert.equal(patches,1);
});

const vipRole="1563210797780303983",premiumRole="1564481287710974062",hubCategory="1563112370950246440",scriptChannel="1563145457910153319";
test("VIP replaces Premium access and a submitted modal rechecks access",async()=>{
 const f=await fixture();
 const vipMember={user:{id:member},roles:[vipRole],permissions:"0"};
 const vip=await bot.modal(interaction(null,{member:vipMember})).json();
 assert.equal(vip.type,9);
 for(const roles of [[],[premiumRole]]){
  const denied=await bot.modal(interaction(null,{member:{...vipMember,roles}})).json();
  assert.equal(denied.type,4);assert.match(denied.data.content,/VIP role/);
 }
 const submitted=await invoke(f,interaction("syndicate_key_modal",{type:5,member:{...vipMember,roles:[]}}));
 assert.equal(submitted.type,4);assert.match(submitted.data.content,/VIP role/);
 assert.equal(f.state.calls.length,0);
});
function hubFixture(f,{name="Premium",failDelete=false}={}){
 const roles=[{id:guild,name:"@everyone",permissions:"1024"},{id:vipRole,name:"VIP",permissions:"0"},{id:premiumRole,name,permissions:"0",managed:false},{id:controlled,name:"Enforcer",permissions:"0"}];
 const overwrites=[{id:guild,type:0,allow:"3072",deny:"0"},{id:premiumRole,type:0,allow:"1024",deny:"0"},{id:controlled,type:0,allow:"3072",deny:"0"},{id:member,type:1,allow:"1024",deny:"0"},{id:other,type:1,allow:"0",deny:"1024"}];
 const channels=new Map([[hubCategory,{id:hubCategory,type:4,name:"SYNDICATE HUB",parent_id:null,permission_overwrites:structuredClone(overwrites)}],[scriptChannel,{id:scriptChannel,type:0,name:"script",parent_id:hubCategory,permission_overwrites:structuredClone(overwrites)}],[unrelated,{id:unrelated,type:0,name:"staff",parent_id:null,permission_overwrites:[]}]]),calls=[];
 let dropDelete=failDelete;
 globalThis[fetchKey]=async(input,opts={})=>{
  const p=new URL(input).pathname.replace("/api/v10",""),method=opts.method||"GET";
  calls.push([method,p]);
  if(p==="/users/@me")return http({id:app});
  if(p==="/guilds/"+guild+"/roles")return http(roles);
  if(p==="/guilds/"+guild+"/channels")return http([...channels.values()]);
  if(p==="/guilds/"+guild+"/roles/"+premiumRole&&method==="DELETE"){
   for(const c of [channels.get(hubCategory),channels.get(scriptChannel)])bot.verifyVipVisibility(c,roles,app);
   roles.splice(roles.findIndex(r=>r.id===premiumRole),1);
   if(dropDelete){dropDelete=false;throw Error("lost delete receipt");}
   return http(null,204);
  }
  const match=p.match(/^\/channels\/(\d+)$/);
  if(match&&method==="PATCH"){
   const c=channels.get(match[1]);assert.ok(c);Object.assign(c,JSON.parse(opts.body));return http(c);
  }
  throw Error("Unexpected hub request "+method+" "+p);
 };
 return {roles,channels,calls};
}
test("VIP visibility removes role and individual bypasses before deleting Premium, with safe retry",async()=>{
 const f=await fixture(),h=hubFixture(f,{failDelete:true});
 await assert.rejects(bot.ensureBetaHubAccess(f.env),/lost delete receipt/);
 assert.equal(f.sql.prepare("SELECT status FROM beta_hub_access").get().status,"error");
 f.sql.exec("UPDATE beta_hub_access SET lease_until=0");
 await bot.ensureBetaHubAccess(f.env);
 const calls=h.calls.length;await bot.ensureBetaHubAccess(f.env);assert.equal(h.calls.length,calls);
 assert.equal(f.sql.prepare("SELECT status FROM beta_hub_access").get().status,"ready");
 assert.ok(!h.roles.some(r=>r.id===premiumRole));
 assert.ok(h.roles.some(r=>r.id===vipRole));
 assert.deepEqual(h.channels.get(unrelated).permission_overwrites,[]);
 for(const id of [hubCategory,scriptChannel]){
  const c=h.channels.get(id),o=c.permission_overwrites;
  bot.verifyVipVisibility(c,h.roles,app);
  assert.ok(!o.some(x=>x.id===premiumRole));
  assert.equal(o.find(x=>x.id===controlled).allow,"2048");
  assert.equal(o.find(x=>x.id===member).allow,"0");
  assert.equal(o.find(x=>x.id===other).deny,"0");
 }
});
test("an unexpected Premium role identity prevents channel changes and role deletion",async()=>{
 const f=await fixture(),h=hubFixture(f,{name:"Unrelated role"});
 await assert.rejects(bot.ensureBetaHubAccess(f.env),/identity mismatch/);
 assert.ok(!h.calls.some(([m])=>m!=="GET"));
 assert.ok(h.roles.some(r=>r.id===premiumRole));
});
test("the revised script card replaces the welcome in place and preserves its three controls",async()=>{
 const f=await fixture(),message={
  id:"1563172153464197131",author:{id:app,avatar:"a_11223344556677889900aabbccddeeff"},
  content:"",embeds:[{title:"Syndicate Hub",description:"Welcome to Syndicate Hub. 💜"}],
  components:[{type:1,components:[
   {type:2,style:1,label:"Get Key",custom_id:"syndicate_generate_key"},
   {type:2,style:2,label:"Get Script",custom_id:"syndicate_get_script"},
   {type:2,style:2,label:"Revoke Key",custom_id:"syndicate_revoke_own_key"}
  ]}]
 };
 const originalControls=structuredClone(message.components);
 const requests=[];let altered=false;
 globalThis[fetchKey]=async(input,opts={})=>{
  const p=new URL(input).pathname.replace("/api/v10",""),method=opts.method||"GET";requests.push([method,p]);
  if(p==="/channels/"+scriptChannel)return http({id:scriptChannel,guild_id:guild,type:0,name:"📜・script"});
  if(p==="/channels/"+scriptChannel+"/messages"&&method==="POST")throw Error("Duplicate message post forbidden");
  if(p==="/channels/"+scriptChannel+"/messages/"+message.id){
   if(method==="PATCH"){Object.assign(message,JSON.parse(opts.body));altered=true;}
   return http(message);
  }
  // URL.pathname excludes the history query.
  if(p==="/channels/"+scriptChannel+"/messages"&&method==="GET")return http([message]);
  throw Error("Unexpected panel request "+method+" "+p);
 };
 f.sql.exec("CREATE TABLE key_access_panel_layout(id INTEGER PRIMARY KEY,revision TEXT,status TEXT,channel_id TEXT,message_id TEXT,checked_at TEXT)");
 f.sql.prepare("INSERT INTO key_access_panel_layout VALUES(1,'script-panel-classic-vip-v2','updated',?,?,'old')").run(scriptChannel,message.id);
 await bot.syncExistingKeyAccessPanel(f.env);
 assert.equal(altered,true);assert.equal(message.content,"");
 const embed=message.embeds[0];
 assert.equal(embed.title,"Storage Hunters: Open World");assert.equal(embed.author.name,"SYNDICATE HUB");
 assert.equal(embed.thumbnail.url,"https://cdn.discordapp.com/avatars/"+app+"/"+message.author.avatar+".gif?size=128");
 assert.match(embed.description,/<#1576468830811848865>/);
 assert.doesNotMatch(embed.description,/welcome|syndicate hub|key|premium|24.hour/i);
 assert.deepEqual(message.components,originalControls);
 assert.deepEqual(requests.at(-1),["GET","/channels/"+scriptChannel+"/messages/"+message.id]);
 const before=requests.length;await bot.syncExistingKeyAccessPanel(f.env);assert.equal(requests.length,before);
});

function purgeAction(amount=10,users=[],permissions="8192"){
 return interaction(null,{type:2,member:{user:{id:member},roles:[],permissions},data:{name:"purge",type:1,options:[{name:"amount",type:4,value:amount},...users.map((value,index)=>({name:index?"user"+(index+1):"user",type:6,value}))]}});
}
function purgeFixture(pages,{failedIds=[]}={}){
 const reads=[],deleted=[],bulk=[],failures=new Set(failedIds);
 globalThis[fetchKey]=async(input,opts={})=>{
  const u=new URL(input),method=opts.method||"GET",p=u.pathname.replace("/api/v10","");
  if(p==="/channels/"+rolesChan+"/messages"&&method==="GET"){
   reads.push(u.searchParams.get("before"));
   return http(pages[reads.length-1]||[]);
  }
  if(p==="/channels/"+rolesChan+"/messages/bulk-delete"&&method==="POST"){
   const ids=JSON.parse(opts.body).messages;bulk.push(ids);deleted.push(...ids);return http(null,204);
  }
  const prefix="/channels/"+rolesChan+"/messages/";
  if(p.startsWith(prefix)&&method==="DELETE"){
   const id=p.slice(prefix.length);if(failures.has(id))return http({code:50013},403);
   deleted.push(id);return http(null,204);
  }
  throw Error("Unexpected purge call "+method+" "+p);
 };
 return {reads,deleted,bulk};
}
const purgeMessage=(id,author,age=0)=>({id:String(id),author:{id:author},timestamp:new Date(Date.now()-age).toISOString()});
test("multi-user purge deletes a combined total across pages and never other authors",async()=>{
 const f=await fixture();
 const first=Array.from({length:100},(_,n)=>purgeMessage(8000+n,n===1||n===4?member:unrelated));
 const second=[purgeMessage(7003,other),purgeMessage(7002,unrelated),purgeMessage(7001,member)];
 const h=purgeFixture([first,second]);
 const result=await (await bot.purgeMessages(purgeAction(4,[member,other]),f.env)).json();
 assert.deepEqual(h.deleted,["8001","8004","7003","7001"]);
 assert.deepEqual(h.reads,[null,"8099"]);assert.equal(h.bulk.length,1);
 assert.match(result.data.content,/Deleted \*\*4\*\*/);
 assert.ok(result.data.content.includes("<@"+member+">")&&result.data.content.includes("<@"+other+">"));
 assert.deepEqual(result.data.allowed_mentions,{parse:[]});
});
test("purge keeps no-user and single-user behavior and de-duplicates selected users",async()=>{
 const f=await fixture(),messages=[purgeMessage(1001,member),purgeMessage(1002,other),purgeMessage(1003,member)];
 let h=purgeFixture([messages]);await bot.purgeMessages(purgeAction(2),f.env);assert.deepEqual(h.deleted,["1001","1002"]);
 h=purgeFixture([messages]);await bot.purgeMessages(purgeAction(2,[member]),f.env);assert.deepEqual(h.deleted,["1001","1003"]);
 h=purgeFixture([messages]);const r=await (await bot.purgeMessages(purgeAction(2,[member,member]),f.env)).json();
 assert.deepEqual(h.deleted,["1001","1003"]);assert.equal(r.data.content.split("<@"+member+">").length,2);
});
test("any optional user slot can be used alone, including user10",async()=>{
 const f=await fixture(),h=purgeFixture([[purgeMessage(1001,member),purgeMessage(1002,other)]]);
 const i=purgeAction(1,[other]);i.data.options[1].name="user10";
 await bot.purgeMessages(i,f.env);assert.deepEqual(h.deleted,["1002"]);
});
test("invalid users, amounts and unauthorized purge requests make no Discord requests",async()=>{
 const f=await fixture(),h=purgeFixture([]);
 const invalid=[purgeAction(1,[member],"0"),purgeAction(0,[member]),purgeAction(101,[member]),purgeAction(2,[member,"invalid"])];
 const wrongType=purgeAction(1,[member]);wrongType.data.options[1].type=3;invalid.push(wrongType);
 const wrongGuild=purgeAction(1,[member]);wrongGuild.guild_id=other;invalid.push(wrongGuild);
 for(const i of invalid){const r=await (await bot.purgeMessages(i,f.env)).json();assert.equal(r.type,4);assert.doesNotMatch(r.data.content,/Deleted/);}
 assert.deepEqual(h.reads,[]);assert.deepEqual(h.deleted,[]);
});
test("a filtered purge with no matches never falls back to deleting other messages",async()=>{
 const f=await fixture(),h=purgeFixture([[purgeMessage(1001,unrelated)]]);
 const r=await (await bot.purgeMessages(purgeAction(10,[member,other]),f.env)).json();
 assert.match(r.data.content,/No messages from/);assert.deepEqual(h.deleted,[]);
});
test("selected older messages use individual deletion and report partial failures",async()=>{
 const f=await fixture(),old=15*24*60*60*1000;
 const h=purgeFixture([[purgeMessage(1001,member,old),purgeMessage(1002,other,old),purgeMessage(1003,unrelated,old)]],{failedIds:["1002"]});
 const r=await (await bot.purgeMessages(purgeAction(2,[member,other]),f.env)).json();
 assert.deepEqual(h.bulk,[]);assert.deepEqual(h.deleted,["1001"]);assert.match(r.data.content,/Deleted \*\*1\*\*/);assert.match(r.data.content,/1 message\(s\) could not/);
});
test("purge registration updates only existing purge definitions and verifies both scopes",async()=>{
 const f=await fixture(),base="/applications/"+app;
 const scopes=new Map([[base+"/commands",[{id:"101",type:1,name:"purge"},{id:"102",type:1,name:"other"}]],[base+"/guilds/"+guild+"/commands",[{id:"201",type:1,name:"purge"},{id:"202",type:1,name:"other"}]]]);
 const calls=[];
 globalThis[fetchKey]=async(input,opts={})=>{
  const p=new URL(input).pathname.replace("/api/v10",""),method=opts.method||"GET";calls.push([method,p]);
  for(const [scope,commands] of scopes){
   if(p===scope&&method==="GET")return http(commands);
   const c=commands.find(c=>p===scope+"/"+c.id);
   if(c){if(method==="PATCH"){assert.equal(c.name,"purge");Object.assign(c,JSON.parse(opts.body));for(const o of c.options)if(o.required===false)delete o.required;}return http(c);}
  }
  throw Error("Unexpected command request "+method+" "+p);
 };
 await bot.verifyPurgeCommand(f.env);
 assert.equal(calls.filter(([method])=>method==="PATCH").length,2);
 for(const commands of scopes.values()){
  assert.equal(commands[1].name,"other");assert.equal(commands[0].options.length,11);
  assert.equal(commands[0].options.filter(o=>o.type===6).length,10);assert.equal(commands[0].default_member_permissions,"8192");
 }
 const record=f.sql.prepare("SELECT * FROM purge_command_state").get();assert.equal(record.last_error,null);assert.equal(JSON.parse(record.details).length,2);
 const n=calls.length;await bot.verifyPurgeCommand(f.env);assert.equal(calls.length,n);
});


const writes=sql=>sql.prepare("SELECT total_changes() AS n").get().n;
test("absent members without roles do not churn locks or block rejoining",async()=>{
 const f=await fixture();f.add();f.state.members.delete(member);
 const before=writes(f.sql);
 for(let i=0;i<3;i++)await bot.maintainRobloxUsernameRoles(f.env);
 assert.equal(writes(f.sql),before);
 assert.equal(count(f.sql,"roblox_public_links"),1);
 f.state.members.set(member,{roles:[unrelated],nick:"Returned"});
 await bot.maintainRobloxUsernameRoles(f.env);
 assert.equal(count(f.sql,"roblox_username_roles"),1);
 assert.equal(count(f.sql,"roblox_member_locks"),0);
});

test("only routine scheduled and gateway heartbeat entries are sampled",async t=>{
 t.mock.timers.enable({apis:["Date"],now:Date.UTC(2026,11,29,1,0)});
 const f=await fixture();
 for(let n=0;n<60;n++){
  for(const event of ["scheduled","gateway_start","member_add","gateway_stale","role_failure"])await bot.memberJoinDiag(f.env,event,"fixture");
  t.mock.timers.tick(60000);
 }
 const counts=Object.fromEntries(f.sql.prepare("SELECT event,count(*) n FROM member_join_diagnostics GROUP BY event").all().map(r=>[r.event,r.n]));
 assert.deepEqual(counts,{scheduled:4,gateway_start:4,member_add:60,gateway_stale:60,role_failure:60});
});

test("an expired countdown retries a failed edit and stops after a successful final edit",async t=>{
 t.mock.timers.enable({apis:["Date"],now:Date.UTC(2026,11,29)});
 const f=await fixture();
 f.sql.exec("CREATE TABLE club_night_poll_preview(id INTEGER PRIMARY KEY,status TEXT,message_id TEXT,updated_at TEXT,error TEXT,countdown_message_id TEXT); INSERT INTO club_night_poll_preview VALUES(1,'sent','1','2026-11-14T00:00:00Z',NULL,'2')");
 let calls=0;
 globalThis[fetchKey]=async(url,opts)=>{
  assert.equal(opts.method,"PATCH");assert.match(JSON.parse(opts.body).content,/has arrived/);
  return ++calls===1?http({},503):http({id:"2"});
 };
 await bot.ensureClubNightPollPreview(f.env);
 await bot.ensureClubNightPollPreview(f.env);
 assert.equal(calls,2);
 const before=writes(f.sql);
 await bot.ensureClubNightPollPreview(f.env);
 assert.equal(calls,2);assert.equal(writes(f.sql),before);
});

test("an old countdown table is upgraded once and an active countdown keeps updating",async t=>{
 t.mock.timers.enable({apis:["Date"],now:Date.UTC(2026,10,14)});
 const f=await fixture();
 f.sql.exec("CREATE TABLE club_night_poll_preview(id INTEGER PRIMARY KEY,status TEXT,message_id TEXT,updated_at TEXT,error TEXT); INSERT INTO club_night_poll_preview VALUES(1,'sent','1','2026-11-13T00:00:00Z',NULL)");
 const methods=[];
 globalThis[fetchKey]=async(url,opts)=>{methods.push(opts.method);assert.match(JSON.parse(opts.body).content,/Live countdown/);return http({id:"2"});};
 await bot.ensureClubNightPollPreview(f.env);
 t.mock.timers.tick(60000);
 await bot.ensureClubNightPollPreview(f.env);
 assert.deepEqual(methods,["POST","PATCH"]);
});

test("unchanged introduction settings make zero changes, a new channel updates just its row",async()=>{
 const f=await fixture();
 const channels=["👋・welcome","💜・introductions","🐾・pet-pictures","reaction-roles"].map((name,n)=>({id:String(n+1),name,type:0}));
 const messages=new Map();
 globalThis[fetchKey]=async(url,opts)=>{
  if(url.endsWith("/channels"))return http(channels);
  if(url.includes("/messages?limit=50"))return http([...messages.values()]);
  if(opts.method==="POST"){const id=String(messages.size+1),msg={id,author:{id:app},...JSON.parse(opts.body)};messages.set(id,msg);return http(msg);}
  assert.equal(opts.method,"GET");return http(messages.get(url.split("/").at(-1)));
 };
 await bot.ensureCommunityIntroChannels(f.env);
 assert.equal(count(f.sql,"community_intro_setup"),8);
 const before=writes(f.sql);
 await bot.ensureCommunityIntroChannels(f.env);
 assert.equal(writes(f.sql),before);
 channels[2].id="99";
 await bot.ensureCommunityIntroChannels(f.env);
 assert.equal(writes(f.sql),before+1);
 assert.equal(f.sql.prepare("SELECT value FROM community_intro_setup WHERE key='pet_channel_id'").get().value,"99");
});

test("the club event panel keeps its stored ID until a replacement is posted",async()=>{
 const f=await fixture();let id=0,missing=false;
 globalThis[fetchKey]=async(url,opts)=>{
  if(opts.method==="POST"){missing=false;return http({id:String(++id)});}
  if(opts.method==="PATCH")return http(JSON.parse(opts.body));
  return missing?http({},404):http({id:String(id),components:[]});
 };
 await bot.ensureClubEventPanel(f.env);
 const before=writes(f.sql);
 await bot.ensureClubEventPanel(f.env);assert.equal(writes(f.sql),before);
 missing=true;
 await bot.ensureClubEventPanel(f.env);assert.equal(writes(f.sql),before+1);
 assert.equal(f.sql.prepare("SELECT message_id FROM club_event_panels").get().message_id,"2");
});

test("unchanged username roles are verified without acquiring member write leases",async()=>{
 const f=await fixture();f.add();await bot.maintainRobloxUsernameRoles(f.env);
 const row=f.sql.prepare("SELECT * FROM roblox_username_roles").get();
 f.sql.exec("UPDATE roblox_username_roles SET checked_at=0");
 const before=writes(f.sql),calls=f.state.calls.length;
 await bot.maintainRobloxUsernameRoles(f.env);
 assert.equal(writes(f.sql)-before,1);
 assert.ok(f.state.calls.slice(calls).every(([method])=>method==="GET"));
 assert.equal(f.sql.prepare("SELECT role_id FROM roblox_username_roles").get().role_id,row.role_id);
 f.sql.exec("UPDATE roblox_username_roles SET checked_at=0");
 f.state.members.get(member).roles=f.state.members.get(member).roles.filter(id=>id!==row.role_id);
 await bot.maintainRobloxUsernameRoles(f.env);
 assert.ok(f.state.members.get(member).roles.includes(row.role_id));
 assert.equal(count(f.sql,"roblox_member_locks"),0);
});

test("birthday scheduler skips idle days and existing receipts but still sends due wishes",async t=>{
 t.mock.timers.enable({apis:["Date"],now:Date.UTC(2026,11,29,17)});
 const f=await fixture();
 let posted=0;
 globalThis[fetchKey]=async(input,opts={})=>{
  const path=new URL(input).pathname;
  if(path.endsWith("/channels"))return http([{id:welcomeChan,name:"birthdays",type:0}]);
  if(path.endsWith("/stickers"))return http([]);
  if(opts.method==="POST"&&path.endsWith("/messages")){posted++;return http({id:String(++id)});}
  throw Error("Unexpected birthday route "+path);
 };
 await bot.sendBirthdayAnnouncements(f.env);
 const before=writes(f.sql);
 await bot.sendBirthdayAnnouncements(f.env);
 assert.equal(writes(f.sql),before);
 f.sql.prepare("INSERT INTO community_birthdays VALUES(?,?,?,?)").run(member,12,29,new Date().toISOString());
 await bot.sendBirthdayAnnouncements(f.env);
 assert.equal(posted,1);assert.equal(count(f.sql,"community_birthday_sends"),1);
 const sent=writes(f.sql);
 await bot.sendBirthdayAnnouncements(f.env);assert.equal(writes(f.sql),sent);assert.equal(posted,1);
});
