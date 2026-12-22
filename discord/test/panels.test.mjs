import assert from "node:assert/strict";
import {after,test} from "node:test";
import {DatabaseSync} from "node:sqlite";
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {pathToFileURL} from "node:url";

const scratch=mkdtempSync(join(tmpdir(),"syndicate-panels-"));
const fetchKey=Symbol.for("syndicate.panels.test.fetch");
after(()=>{delete globalThis[fetchKey];rmSync(scratch,{recursive:true,force:true});});
const source=readFileSync(new URL("../src/index.js",import.meta.url),"utf8")
 .replace(/from "\.\/(item-index|shadow-pepper)\.mjs"/g, (_,name)=>"from "+JSON.stringify(new URL("../src/"+name+".mjs",import.meta.url).href))
 .replaceAll(/import \{ (DurableObject|WorkerEntrypoint) \} from "cloudflare:workers";/g,(_,name)=>"class "+name+" {}")
 +"\nexport {ensurePlatformPanel,togglePlatformRole,platformPayload,PLATFORM_PANEL_REVISION,refreshClubServerNotice,refreshCommunityPanelPresentation,ensureClubEventTables};\n";
const path=join(scratch,"fixture.mjs");
writeFileSync(path,'const fetch=(...args)=>globalThis[Symbol.for("syndicate.panels.test.fetch")](...args);\n'+source);
const bot=await import(pathToFileURL(path));
const guild="1563067666170646558",app="1563150574805983252",channel="1564527127276290098";
const messageId="600000000000000001",memberId="600000000000000002",consoleId="600000000000000003";
const existing={ios:"600000000000000011",android:"600000000000000012",pc:"600000000000000013"};
const unrelated="600000000000000099",botRole="600000000000000098";
const http=(body,status=200)=>new Response(status===204?null:JSON.stringify(body),{status,headers:{"content-type":"application/json"}});

function fixture(){
 const sql=new DatabaseSync(":memory:");
 const prepare=(query,args=[])=>({
  bind(...values){return prepare(query,values);},
  async first(){return sql.prepare(query).get(...args)||null;},
  async all(){return {results:sql.prepare(query).all(...args)};},
  async run(){return {meta:{changes:sql.prepare(query).run(...args).changes}};}
 });
 const env={DB:{prepare},DISCORD_BOT_TOKEN:"fixture"};
 // Start from the production schema before panel revision support existed.
 sql.exec("CREATE TABLE platform_role_panel(channel_id TEXT PRIMARY KEY,message_id TEXT,role_map TEXT NOT NULL DEFAULT '{}',status TEXT NOT NULL DEFAULT 'pending',lease_until INTEGER NOT NULL DEFAULT 0,last_error TEXT,updated_at TEXT NOT NULL)");
 sql.prepare("INSERT INTO platform_role_panel(channel_id,message_id,role_map,status,updated_at) VALUES(?,?,?,'ready','old')").run(channel,messageId,JSON.stringify(existing));
 const roles=[
  {id:existing.ios,name:"iOS",managed:false,permissions:"0",position:1},
  {id:existing.android,name:"Android",managed:false,permissions:"0",position:2},
  {id:existing.pc,name:"PC",managed:false,permissions:"0",position:3},
  {id:botRole,name:"Syndicate Hub",managed:true,permissions:"268435456",position:10}
 ];
 const state={roles,message:{id:messageId,author:{id:app},embeds:[{title:"Old platform panel"}],components:[]},members:new Map([[memberId,{roles:[existing.pc,unrelated]}]]),calls:[],patchFailures:0,badReadback:false};
 globalThis[fetchKey]=async(input,options={})=>{
  const url=new URL(input),route=url.pathname.replace(/^\/api\/v10/,""),method=options.method||"GET";
  const body=options.body?JSON.parse(options.body):null;
  assert.equal(url.origin,"https://discord.com");
  state.calls.push({route,method,body});
  if(route==="/channels/"+channel&&method==="GET")return http({id:channel,guild_id:guild,type:0});
  if(route==="/users/@me"&&method==="GET")return http({id:app});
  if(route==="/guilds/"+guild+"/members/"+app&&method==="GET")return http({roles:[botRole]});
  if(route==="/guilds/"+guild+"/roles"){
   if(method==="GET")return http(roles);
   assert.equal(method,"POST");
   const role={id:consoleId,managed:false,position:4,...body};roles.push(role);return http(role);
  }
  if(route==="/channels/"+channel+"/messages/"+messageId){
   if(method==="PATCH"){
    if(state.patchFailures-->0)return http({message:"Try later"},503);
    Object.assign(state.message,body);return http(state.message);
   }
   assert.equal(method,"GET");
   return http(state.badReadback?{...state.message,components:[]}:state.message);
  }
  const memberRoute="/guilds/"+guild+"/members/"+memberId;
  const member=state.members.get(memberId);
  if(route===memberRoute&&method==="GET")return http(member);
  if(route===memberRoute+"/roles/"+consoleId){
   if(method==="PUT")member.roles.push(consoleId);
   else{assert.equal(method,"DELETE");member.roles=member.roles.filter(id=>id!==consoleId);}
   return http(null,204);
  }
  throw Error("Unexpected Discord call: "+method+" "+route);
 };
 const row=()=>sql.prepare("SELECT * FROM platform_role_panel").get();
 return {sql,env,state,row};
}

test("existing ready panel gains Console without changing role IDs or its message, then stays idempotent",async()=>{
 const f=fixture();await bot.ensurePlatformPanel(f.env);
 const saved=f.row();
 assert.equal(saved.status,"ready");assert.equal(saved.revision,bot.PLATFORM_PANEL_REVISION);
 assert.equal(saved.message_id,messageId);
 assert.deepEqual(JSON.parse(saved.role_map),{...existing,console:consoleId});
 const creates=f.state.calls.filter(c=>c.method==="POST");assert.equal(creates.length,1);
 assert.deepEqual(creates[0].body,{name:"Console",color:0xA78BFA,permissions:"0",hoist:false,mentionable:false});
 assert.equal(f.state.calls.filter(c=>c.method==="PATCH").length,1);
 const initialCalls=f.state.calls.length;
 await bot.ensurePlatformPanel(f.env);assert.equal(f.state.calls.length,initialCalls);
 const payload=bot.platformPayload(),embed=payload.embeds[0];
 assert.equal((JSON.stringify(payload).match(/Choose Your Platform/g)||[]).length,1);
 assert.doesNotMatch(JSON.stringify(payload),/Tap below|Choose your platform below/);
 assert.match(embed.description,/🎮 \*\*Console\*\*/);assert.equal(embed.fields,undefined);
 assert.deepEqual(payload.components[0].components.map(c=>c.custom_id),["ios","android","pc","console"].map(key=>"syndicate_platform_"+key));
 assert.deepEqual(payload.allowed_mentions,{parse:[]});
 f.sql.close();
});

test("Console button adds and removes only Console while retaining other platform and unrelated roles",async()=>{
 const f=fixture();await bot.ensurePlatformPanel(f.env);
 const interaction={guild_id:guild,channel_id:channel,message:{id:messageId},member:{user:{id:memberId}},data:{custom_id:"syndicate_platform_console"}};
 let result=await (await bot.togglePlatformRole(interaction,f.env)).json();
 assert.match(result.data.content,/Console.*added/);
 assert.deepEqual(f.state.members.get(memberId).roles,[existing.pc,unrelated,consoleId]);
 result=await (await bot.togglePlatformRole(interaction,f.env)).json();
 assert.match(result.data.content,/Console.*removed/);
 assert.deepEqual(f.state.members.get(memberId).roles,[existing.pc,unrelated]);
 assert.equal(f.sql.prepare("SELECT COUNT(*) n FROM platform_role_locks").get().n,0);
 f.sql.close();
});

test("failed panel edit retries with the same Console role and message",async()=>{
 const f=fixture();f.state.patchFailures=1;
 await assert.rejects(bot.ensurePlatformPanel(f.env),/HTTP 503/);
 assert.equal(f.row().status,"error");assert.equal(f.row().revision,"");
 assert.equal(f.row().message_id,messageId);
 assert.deepEqual(JSON.parse(f.row().role_map),{...existing,console:consoleId});
 f.sql.exec("UPDATE platform_role_panel SET lease_until=0");
 await bot.ensurePlatformPanel(f.env);
 assert.equal(f.row().status,"ready");
 assert.equal(f.state.roles.filter(r=>r.name==="Console").length,1);
 assert.equal(f.state.calls.filter(c=>c.method==="POST").length,1);
 f.sql.close();
});

test("unverified readback is retried and a role with permissions is rejected",async()=>{
 const f=fixture();f.state.badReadback=true;
 await assert.rejects(bot.ensurePlatformPanel(f.env),/verification failed/);
 assert.equal(f.row().status,"error");assert.equal(f.row().revision,"");
 f.state.badReadback=false;f.sql.exec("UPDATE platform_role_panel SET lease_until=0");
 f.state.roles.find(r=>r.id===consoleId).permissions="8";
 const patches=f.state.calls.filter(c=>c.method==="PATCH").length;
 await assert.rejects(bot.ensurePlatformPanel(f.env),/Console must be a permission-free role/);
 assert.equal(f.state.calls.filter(c=>c.method==="PATCH").length,patches);
 f.sql.close();
});

test("active setup lease and obsolete message buttons do no Discord writes",async()=>{
 const f=fixture();f.sql.prepare("UPDATE platform_role_panel SET lease_until=?").run(Date.now()+60000);
 await bot.ensurePlatformPanel(f.env);assert.equal(f.state.calls.length,0);
 f.sql.exec("UPDATE platform_role_panel SET lease_until=0");await bot.ensurePlatformPanel(f.env);
 const start=f.state.calls.length;
 const result=await (await bot.togglePlatformRole({guild_id:guild,channel_id:channel,message:{id:"600000000000000999"},member:{user:{id:memberId}},data:{custom_id:"syndicate_platform_console"}},f.env)).json();
 assert.match(result.data.content,/current platform role panel/);assert.equal(f.state.calls.length,start);
 f.sql.close();
});

function presentationDb(){
 const sql=new DatabaseSync(":memory:");
 const prepare=(query,args=[])=>({
  bind(...values){return prepare(query,values);},
  async first(){return sql.prepare(query).get(...args)||null;},
  async all(){return {results:sql.prepare(query).all(...args)};},
  async run(){return {meta:{changes:sql.prepare(query).run(...args).changes}};}
 });
 return {sql,env:{DB:{prepare},DISCORD_BOT_TOKEN:"fixture"}};
}
const presentationRevision="community-panels-20261205-v1";
function seedPresentation(sql,step){
 sql.exec("CREATE TABLE community_panel_presentation(revision TEXT PRIMARY KEY,step INTEGER NOT NULL DEFAULT 0,report TEXT NOT NULL DEFAULT '{}',lease_until INTEGER NOT NULL DEFAULT 0,last_error TEXT,updated_at TEXT)");
 sql.prepare("INSERT INTO community_panel_presentation(revision,step) VALUES(?,?)").run(presentationRevision,step);
}
function clubServerFixture(){
 const f=presentationDb(),clubChannel="1576918989555241021",noticeId="600000000000000050";
 // A fixture invitation proves exact preservation without checking in the private invitation.
 const invite="https://www.roblox.com/share?code=1234567890abcdef1234567890abcdef&type=Server";
 const oldInvite="https://www.roblox.com/share?code=00000000000000000000000000000000&type=Server";
 f.sql.exec("CREATE TABLE club_server_notice(id INTEGER PRIMARY KEY,invite_url TEXT,message_id TEXT,channel_name TEXT,author_id TEXT,verified_at TEXT,lease_until INTEGER,last_error TEXT)");
 f.sql.prepare("INSERT INTO club_server_notice(id,invite_url,message_id,lease_until,last_error) VALUES(1,?,?,0,'old')").run(invite,noticeId);
 const state={guildId:guild,calls:[],readbackFails:0,patched:false,message:{id:noticeId,author:{id:app},embeds:[{title:"Old notice",description:"Old wording"}],components:[{type:1,components:[{type:2,style:5,label:"Join Club Server",url:oldInvite}]}]}};
 const messageRoute="/channels/"+clubChannel+"/messages/"+noticeId;
 globalThis[fetchKey]=async(input,options={})=>{
  const url=new URL(input),route=url.pathname.replace(/^\/api\/v10/,""),method=options.method||"GET",body=options.body?JSON.parse(options.body):null;
  assert.equal(url.origin,"https://discord.com");state.calls.push({route,method,body});
  if(route==="/channels/"+clubChannel&&method==="GET")return http({id:clubChannel,guild_id:state.guildId,type:0,name:"🔐・club-server"});
  assert.equal(route,messageRoute,"only the registered club notice can be accessed");
  if(method==="PATCH"){Object.assign(state.message,body);state.patched=true;return http(state.message);}
  assert.equal(method,"GET");
  if(state.patched&&state.readbackFails-->0)return http({...state.message,components:[]});
  return http(state.message);
 };
 return {...f,state,invite,clubChannel,noticeId,messageRoute,row:()=>f.sql.prepare("SELECT * FROM club_server_notice WHERE id=1").get()};
}

test("club server edits only the registered bot notice and preserves the supplied invitation exactly",async()=>{
 const f=clubServerFixture();
 const result=await bot.refreshClubServerNotice(f.env);
 assert.deepEqual(result,{channel_id:f.clubChannel,message_id:f.noticeId,link_verified:true});
 const edits=f.state.calls.filter(c=>c.method!=="GET");assert.equal(edits.length,1);
 assert.equal(edits[0].method,"PATCH");assert.equal(edits[0].route,f.messageRoute);
 assert.equal(edits[0].body.components[0].components[0].url,f.invite);
 assert.deepEqual(edits[0].body.allowed_mentions,{parse:[]});
 assert.doesNotMatch(JSON.stringify(edits[0].body.embeds),/Storage Hunters|auctions/i);
 assert.equal(f.state.message.components[0].components[0].url,f.invite);
 assert.equal(f.row().invite_url,null);assert.equal(f.row().author_id,app);assert.ok(f.row().verified_at);assert.equal(f.row().last_error,null);
 // A repeat can recover the invitation from the verified link button.
 await bot.refreshClubServerNotice(f.env);
 assert.equal(f.state.message.components[0].components[0].url,f.invite);
 f.sql.close();
});

test("club server rejects a different author or guild before any edit",async()=>{
 for(const wrong of ["author","guild"]){
  const f=clubServerFixture();
  if(wrong==="author")f.state.message.author.id=unrelated;else f.state.guildId=unrelated;
  await assert.rejects(bot.refreshClubServerNotice(f.env),/not owned by this bot|Unexpected club server channel/);
  assert.ok(f.state.calls.every(call=>call.method==="GET"));assert.equal(f.row().invite_url,f.invite);
  f.sql.close();
 }
});

test("failed club server verification keeps the input and rollout step for a successful retry",async()=>{
 const f=clubServerFixture();seedPresentation(f.sql,3);f.state.readbackFails=1;
 await assert.rejects(bot.refreshCommunityPanelPresentation(f.env),/read-back did not match/);
 const presentation=()=>f.sql.prepare("SELECT * FROM community_panel_presentation").get();
 assert.equal(presentation().step,3);assert.match(presentation().last_error,/read-back did not match/);
 assert.equal(f.row().invite_url,f.invite);assert.equal(f.row().verified_at,null);
 const calls=f.state.calls.length;
 await bot.refreshCommunityPanelPresentation(f.env);assert.equal(f.state.calls.length,calls,"retry lease prevents an immediate extra edit");
 f.sql.exec("UPDATE community_panel_presentation SET lease_until=0");
 await bot.refreshCommunityPanelPresentation(f.env);
 assert.equal(presentation().step,4);assert.equal(presentation().last_error,null);assert.equal(f.row().invite_url,null);
 assert.equal(f.state.message.components[0].components[0].url,f.invite);
 assert.deepEqual(JSON.parse(presentation().report).club_server,{channel_id:f.clubChannel,message_id:f.noticeId,link_verified:true});
 assert.doesNotMatch(presentation().report,/1234567890abcdef/);
 f.sql.close();
});

test("completed panel rollout makes no external calls or data changes",async()=>{
 const f=presentationDb();seedPresentation(f.sql,5);
 f.sql.exec("UPDATE community_panel_presentation SET report='{\"complete\":true}',updated_at='done'");
 const before=f.sql.prepare("SELECT * FROM community_panel_presentation").get();
 globalThis[fetchKey]=async()=>{assert.fail("completed rollout must not call Discord");};
 await bot.refreshCommunityPanelPresentation(f.env);
 assert.deepEqual(f.sql.prepare("SELECT * FROM community_panel_presentation").get(),before);
 f.sql.close();
});

test("existing event wording is updated while host, time, signups, controls and mention text survive",async()=>{
 const f=presentationDb(),eventChannel="1564527132720234556",panelId="600000000000000060",eventMessageId="600000000000000061",eventId="dual_fixture";
 seedPresentation(f.sql,0);await bot.ensureClubEventTables(f.env);
 f.sql.exec("UPDATE club_events SET status='ended'; INSERT INTO club_event_setup(key,value) VALUES('legacy_end_button','installed')");
 f.sql.prepare("INSERT INTO club_event_panels VALUES(?,?,?)").run(eventChannel,panelId,"old");
 f.sql.prepare("INSERT INTO club_events(event_id,host_id,channel_id,message_id,start_unix,location,profile_url,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)").run(eventId,memberId,eventChannel,eventMessageId,1796440000,"Acid Rain + Military Base Bunker","https://www.roblox.com/users/12345/profile","active","2100-01-01");
 f.sql.prepare("INSERT INTO club_event_participants VALUES(?,?,?,?)").run(eventId,unrelated,"Guest","old");
 const event={id:eventMessageId,author:{id:app},content:"@everyone",embeds:[{title:"⚔️ CLUB EVENT: ACID RAIN + MILITARY BUNKER",description:"Acid Rain and the Military Base Bunker are opening together! Hosted by <@"+memberId+">.",fields:[{name:"Starts",value:"<t:1796440000:F> · <t:1796440000:R>"},{name:"Event",value:"ACID RAIN + MILITARY BUNKER • MILITARY BASE"},{name:"Host",value:"<@"+memberId+">"},{name:"Participants",value:"1 person signed up"}]}],components:[{type:1,components:[{type:2,custom_id:"club_event_join:"+eventId,label:"Join event",style:3},{type:2,custom_id:"club_event_view:"+eventId,label:"See Participants",style:2},{type:2,custom_id:"club_event_end:"+eventId,label:"End Event",style:4}]}]};
 const panel={id:panelId,author:{id:app},embeds:[{title:"Old host panel"}],components:[]};
 const original=structuredClone(event),calls=[];
 globalThis[fetchKey]=async(input,options={})=>{
  const url=new URL(input),route=url.pathname.replace(/^\/api\/v10/,""),method=options.method||"GET",body=options.body?JSON.parse(options.body):null;
  assert.equal(url.origin,"https://discord.com");calls.push({route,method,body});
  const item=route==="/channels/"+eventChannel+"/messages/"+panelId?panel:route==="/channels/"+eventChannel+"/messages/"+eventMessageId?event:null;
  assert.ok(item,"Only the registered host panel and active event may be touched");
  if(method==="PATCH"){Object.assign(item,body);return http(item);}
  assert.equal(method,"GET");return http(item);
 };
 await bot.refreshCommunityPanelPresentation(f.env);
 const edit=calls.find(call=>call.method==="PATCH"&&call.route.endsWith(eventMessageId));assert.ok(edit);
 assert.deepEqual(Object.keys(edit.body).sort(),["allowed_mentions","embeds"]);
 assert.deepEqual(edit.body.allowed_mentions,{parse:[]});
 assert.equal(event.content,"@everyone");assert.deepEqual(event.components,original.components);
 assert.equal(event.embeds[0].title,original.embeds[0].title);
 assert.equal(event.embeds[0].fields[0].value,original.embeds[0].fields[0].value);
 assert.equal(event.embeds[0].fields[2].value,original.embeds[0].fields[2].value);
 assert.equal(event.embeds[0].fields[3].value,"1 person signed up");
 assert.doesNotMatch(JSON.stringify(event.embeds),/Military Base|MILITARY BASE/);
 assert.equal(event.embeds[0].fields[1].value,"ACID RAIN + MILITARY BUNKER");
 assert.equal(f.sql.prepare("SELECT COUNT(*) n FROM club_event_participants").get().n,1);
 const saved=f.sql.prepare("SELECT * FROM community_panel_presentation").get();assert.equal(saved.step,1);
 assert.deepEqual(JSON.parse(saved.report).events,{active_checked:1,edited:1});
 const eventEdits=calls.filter(call=>call.method==="PATCH"&&call.route.endsWith(eventMessageId)).length;
 f.sql.exec("UPDATE community_panel_presentation SET step=0,lease_until=0");
 await bot.refreshCommunityPanelPresentation(f.env);
 assert.equal(calls.filter(call=>call.method==="PATCH"&&call.route.endsWith(eventMessageId)).length,eventEdits,"retries do not rewrite unchanged event announcements");
 f.sql.close();
});

