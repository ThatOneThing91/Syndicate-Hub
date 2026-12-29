import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {PEPPER_GUILD_ID} from '../src/shadow-pepper.mjs';

const P={VIEW:1n<<10n,SEND:1n<<11n,HISTORY:1n<<16n,REACT:1n<<6n,EMBED:1n<<14n,ATTACH:1n<<15n,COMMANDS:1n<<31n,CONNECT:1n<<20n,SPEAK:1n<<21n,VAD:1n<<25n,STREAM:1n<<9n,PUBLIC_THREADS:1n<<35n,PRIVATE_THREADS:1n<<36n,THREAD_SEND:1n<<38n};
const WRITES=P.SEND|P.REACT|P.PUBLIC_THREADS|P.PRIVATE_THREADS|P.THREAD_SEND;
const TEXT=P.VIEW|P.HISTORY|P.SEND|P.REACT|P.EMBED|P.ATTACH|P.COMMANDS;
const VOICE=P.VIEW|P.CONNECT|P.SPEAK|P.VAD|P.STREAM;
const ID=/^\d{16,22}$/;
// Discord adds system-managed channel types. Never mutate unknown types.
const ARCHIVABLE_TYPES=new Set([0,2,5,13,15,16]);
const ref=key=>'$ref:'+key;
const normalize=name=>String(name||'').normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
const bits=value=>BigInt(String(value||'0'));
const mentions=Object.fromEntries(['welcome','rules','roles','stats','ranked','voice_lobby','casual','customs','siege_chat','general','strats','clips'].map(k=>[k,'<#'+ref(k)+'>']));
const substitute=value=>typeof value==='string'?value.replace(/\{\{([a-z_]+)\}\}/g,(_,k)=>{if(!mentions[k])throw Error('Unknown channel token '+k);return mentions[k];}):Array.isArray(value)?value.map(substitute):value&&typeof value==='object'?Object.fromEntries(Object.entries(value).map(([k,v])=>[k,substitute(v)])):value;

export function clearlyPublic(channel,everyone) {
  const overwrites=channel.permission_overwrites||[];
  if(overwrites.some(o=>(bits(o.deny)&P.VIEW)!==0n))return false;
  const own=overwrites.find(o=>String(o.id)===PEPPER_GUILD_ID&&Number(o.type)===0);
  const effective=(bits(everyone.permissions)&~bits(own?.deny))|bits(own?.allow);
  return (effective&P.VIEW)!==0n;
}

export function readonlyOriginal(overwrites=[],voice=false) {
  const denied=WRITES|(voice?P.CONNECT|P.SPEAK|P.STREAM:0n);
  const result=overwrites.map(o=>({...o,allow:String(bits(o.allow)&~denied),deny:String(bits(o.deny)|denied)}));
  if(!result.some(o=>String(o.id)===PEPPER_GUILD_ID&&Number(o.type)===0))result.push({id:PEPPER_GUILD_ID,type:0,allow:'0',deny:String(denied)});
  return result;
}

export function makePlan(inventory,copy) {
  if(String(inventory.guild?.id)!==PEPPER_GUILD_ID||!Array.isArray(inventory.channels)||!Array.isArray(inventory.roles))throw Error('Not a complete Shadow Pepper inventory');
  const botId=String(inventory.bot?.user_id||'');
  if(!ID.test(botId))throw Error('Missing bot identity');
  const everyone=inventory.roles.find(r=>String(r.id)===PEPPER_GUILD_ID);
  if(!everyone)throw Error('Missing @everyone role');
  const policy=inventory.policy||{};
  const memberRole=policy.member_role_id?String(policy.member_role_id):null;
  const staffRoles=[...new Set(policy.staff_post_role_ids||[])].map(String);
  const trustedBots=[...new Set(policy.trusted_bot_ids||[])].map(String);
  for(const roleId of [memberRole,...staffRoles].filter(Boolean)){
    if(!ID.test(roleId)||roleId===PEPPER_GUILD_ID||!inventory.roles.some(r=>String(r.id)===roleId))throw Error('Unknown policy role '+roleId);
  }
  for(const trustedBot of trustedBots){
    if(!ID.test(trustedBot)||!(trustedBot===botId||inventory.roles.some(r=>r.managed&&String(r.tags?.bot_id)===trustedBot)))throw Error('Unverified trusted bot '+trustedBot);
  }
  const channels=inventory.channels;
  const jobs=[],refs=[],used=new Set(),roleNames=new Set(inventory.roles.map(r=>r.name)),categoryNames=new Set(channels.filter(c=>c.type===4).map(c=>c.name));
  let jobId=1;
  const add=(method,url,body,key)=>jobs.push({id:jobId++,spec:{method,path:url,...(body!==undefined?{body}:{}),...(key?{ref:key}:{})}});
  const seed=(key,id,kind='channel')=>refs.push({key,id:String(id),kind});
  const unique=(desired,names)=>{let result=desired;let n=2;while(names.has(result))result=desired+' · '+n++;names.add(result);return result;};
  const permissions=(mode='text')=>{
    if(!memberRole)return [
      {id:PEPPER_GUILD_ID,type:0,allow:String(mode==='voice'?VOICE:mode==='read'?P.VIEW|P.HISTORY|P.COMMANDS:TEXT),deny:String(mode==='read'?WRITES:0n)},
      {id:botId,type:1,allow:String(TEXT|VOICE),deny:'0'}
    ];
    const overwrites=[{id:PEPPER_GUILD_ID,type:0,allow:String(P.VIEW|P.HISTORY|P.COMMANDS),deny:String(WRITES|P.CONNECT|P.SPEAK|P.STREAM)}];
    if(mode!=='read')overwrites.push({id:memberRole,type:0,allow:String(mode==='voice'?TEXT|VOICE:TEXT),deny:'0'});
    for(const roleId of staffRoles){
      const existing=overwrites.find(o=>o.id===roleId&&o.type===0);
      if(existing)existing.allow=String(bits(existing.allow)|(mode==='voice'?TEXT|VOICE:TEXT));
      else overwrites.push({id:roleId,type:0,allow:String(mode==='voice'?TEXT|VOICE:TEXT),deny:'0'});
    }
    for(const userId of new Set([botId,...trustedBots]))overwrites.push({id:userId,type:1,allow:String(TEXT),deny:'0'});
    return overwrites;
  };
  const groups={
    platform:{label:'Your platform',mode:'multi',options:[['pc','PC','R6 • PC',0x8055ce],['playstation','PlayStation','R6 • PlayStation',0x3b68bd],['xbox','Xbox','R6 • Xbox',0x3d9950]]},
    region:{label:'Your region',mode:'single',options:[['na','North America','Region • North America',0x8055ce],['eu','Europe','Region • Europe',0x8055ce],['apac','Asia-Pacific','Region • Asia-Pacific',0x8055ce],['sa','South America','Region • South America',0x8055ce]]},
    playstyle:{label:'Your playstyle',mode:'multi',options:[['ranked','Ranked','Mode • Ranked',0xc63b55],['casual','Casual','Mode • Casual',0x8055ce],['customs','Customs','Mode • Customs',0x8055ce]]}
  };
  const roleConfig={channel_id:ref('roles'),groups:{}};
  for(const [groupKey,group] of Object.entries(groups)){
    roleConfig.groups[groupKey]={mode:group.mode,roles:{}};
    for(const [value,label,name,color] of group.options){
      const key='role_'+groupKey+'_'+value;
      add('POST','/guilds/'+PEPPER_GUILD_ID+'/roles',{name:unique(name,roleNames),color,permissions:'0',hoist:false,mentionable:false},key);
      roleConfig.groups[groupKey].roles[value]=ref(key);
    }
  }
  const categories=[
    {key:'cat_start',name:'📍 START HERE',channels:[['welcome','👋・welcome',0,'read',['welcome','welcome-chat']],['rules','📜・rules',0,'read',[]],['roles','🎭・roles',0,'read',[]],['announcements','📣・announcements',0,'read',['announcements','server-announcements']]]},
    {key:'cat_siege',name:'🌶 SIEGE HQ',channels:[['siege_chat','💬・siege-chat',0,'text',[]],['stats','📊・r6-stats',0,'text',[]],['strats','🧠・strats-and-setups',0,'text',[]],['clips','🎬・clips-and-highlights',0,'text',[]],['news','📰・siege-news',0,'read',[]]]},
    {key:'cat_lfg',name:'🎯 FIND A SQUAD',channels:[['ranked','🏆・ranked-lfg',0,'text',[]],['casual','🎮・casual-lfg',0,'text',[]],['customs','⚔・customs-and-events',0,'text',[]]]},
    {key:'cat_voice',name:'🎧 VOICE COMMS',channels:[['voice_lobby','🔊 Lobby',2,'voice',[],0],['voice_ranked_1','🎯 Ranked Squad 1',2,'voice',[],5],['voice_ranked_2','🎯 Ranked Squad 2',2,'voice',[],5],['voice_casual','🎮 Casual Squad',2,'voice',[],5],['voice_customs','⚔ Custom Games',2,'voice',[],10],['voice_afk','💤 AFK',2,'voice',[],0]]},
    {key:'cat_lounge',name:'☕ THE LOUNGE',channels:[['general','💬・general',0,'text',['general','general-chat','chat','main-chat']],['other_games','🕹・other-games',0,'text',[]],['memes','🤣・memes',0,'text',[]],['suggestions','💡・suggestions',0,'text',[]]]}
  ];
  const active=[];
  for(const category of categories){
    category.name=unique(category.name,categoryNames);
    add('POST','/guilds/'+PEPPER_GUILD_ID+'/channels',{name:category.name,type:4,permission_overwrites:permissions(category.key==='cat_voice'?'voice':'text')},category.key);
  }
  for(const category of categories){
    for(const [key,name,type,mode,aliases,userLimit] of category.channels){
      const matches=channels.filter(c=>!used.has(c.id)&&c.type===type&&aliases.includes(normalize(c.name))&&clearlyPublic(c,everyone));
      const old=matches.length===1?matches[0]:null;
      const body={name,parent_id:ref(category.key),permission_overwrites:permissions(mode)};
      if(type===0){body.topic=copy.topics[key]||'';body.rate_limit_per_user=['ranked','casual','customs'].includes(key)?30:key==='stats'?3:0;}
      if(type===2)body.user_limit=userLimit;
      if(old){used.add(old.id);seed(key,old.id);add('PATCH','/channels/'+old.id,body);}
      else add('POST','/guilds/'+PEPPER_GUILD_ID+'/channels',{...body,type},key);
      active.push({key,name,type,category:category.key,reused_id:old?.id||null});
    }
  }
  const systemChannels=channels.filter(c=>c.type!==4&&!ARCHIVABLE_TYPES.has(c.type));
  const systemParents=new Set(systemChannels.map(c=>c.parent_id).filter(Boolean));
  const legacyPublic=channels.filter(c=>ARCHIVABLE_TYPES.has(c.type)&&!used.has(c.id)&&clearlyPublic(c,everyone));
  const legacyPrivate=channels.filter(c=>ARCHIVABLE_TYPES.has(c.type)&&!used.has(c.id)&&!clearlyPublic(c,everyone));
  let archiveName=null;
  if(legacyPublic.length){
    archiveName=unique('🗃 ARCHIVE',categoryNames);
    add('POST','/guilds/'+PEPPER_GUILD_ID+'/channels',{name:archiveName,type:4,permission_overwrites:permissions('read')},'cat_archive');
    for(const channel of legacyPublic){
      seed('archive_'+channel.id,channel.id);
      add('PATCH','/channels/'+channel.id,{parent_id:ref('cat_archive'),permission_overwrites:readonlyOriginal(channel.permission_overwrites,[2,13].includes(channel.type))});
    }
  }
  const oldCategories=channels.filter(c=>c.type===4);
  const retainedCategories=[],hiddenCategories=[],systemCategories=[];
  for(const category of oldCategories){
    if(systemParents.has(category.id)){systemCategories.push(category);continue;}
    const privateChildren=legacyPrivate.filter(c=>c.parent_id===category.id);
    if(privateChildren.length){retainedCategories.push(category);continue;}
    // All children have been reused or archived by earlier ordered jobs.
    const hidden=(category.permission_overwrites||[]).map(o=>({...o,allow:String(bits(o.allow)&~P.VIEW),deny:String(bits(o.deny)|P.VIEW)}));
    if(!hidden.some(o=>o.id===PEPPER_GUILD_ID&&Number(o.type)===0))hidden.push({id:PEPPER_GUILD_ID,type:0,allow:'0',deny:String(P.VIEW)});
    const name=('ARCHIVE • '+category.name).slice(0,100);
    add('PATCH','/channels/'+category.id,{name,permission_overwrites:hidden});
    hiddenCategories.push({...category,name});
  }
  const panels=[['welcome','Welcome'],['rules','Rules'],['roles','Roles'],['stats','Stats'],['ranked','Ranked'],['casual','Casual'],['customs','Customs'],['strats','Strategy'],['clips','Highlights'],['news','News']];
  for(const [key,messageKey] of panels){
    const payload=substitute(structuredClone(copy.panels[key]));
    if(key==='roles')payload.components=Object.entries(groups).map(([groupKey,group])=>({type:1,components:[{type:3,custom_id:'pepper:roles:'+groupKey,placeholder:group.label,min_values:0,max_values:group.mode==='single'?1:group.options.length,options:group.options.map(([value,label])=>({label,value}))}]}));
    add('POST','/channels/'+ref(key)+'/messages',payload,messageKey);
    if(['welcome','rules','roles','stats'].includes(key))add('PUT','/channels/'+ref(key)+'/pins/'+ref(messageKey));
  }
  const order=[];let position=0;
  for(const category of categories){order.push({id:ref(category.key),position:position++});for(const channel of active.filter(c=>c.category===category.key))order.push({id:ref(channel.key),position:position++});}
  for(const category of retainedCategories){order.push({id:category.id,position:position++});for(const channel of legacyPrivate.filter(c=>c.parent_id===category.id))order.push({id:channel.id,position:position++});}
  for(const channel of legacyPrivate.filter(c=>!c.parent_id))order.push({id:channel.id,position:position++});
  if(legacyPublic.length){order.push({id:ref('cat_archive'),position:position++});for(const channel of legacyPublic)order.push({id:channel.id,position:position++});}
  for(const category of hiddenCategories)order.push({id:category.id,position:position++});
  add('PATCH','/guilds/'+PEPPER_GUILD_ID+'/channels',order);
  const settings={system_channel_id:ref('welcome'),afk_channel_id:ref('voice_afk'),afk_timeout:300,default_message_notifications:1};
  if(inventory.guild.features?.includes('COMMUNITY'))settings.rules_channel_id=ref('rules');
  add('PATCH','/guilds/'+PEPPER_GUILD_ID,settings);
  return {jobs,refs,role_config_template:roleConfig,summary:{guild_id:PEPPER_GUILD_ID,guild_name:inventory.guild.name,active_categories:categories.map(c=>({key:c.key,name:c.name})),active_channels:active,self_service_roles:10,panels:10,pinned_panels:4,archived_public_channels:legacyPublic.map(c=>({id:c.id,name:c.name})),untouched_private_channels:legacyPrivate.map(c=>({id:c.id,name:c.name})),untouched_private_categories:retainedCategories.map(c=>({id:c.id,name:c.name})),untouched_system_channels:systemChannels.map(c=>({id:c.id,name:c.name,type:c.type})),untouched_system_categories:systemCategories.map(c=>({id:c.id,name:c.name})),hidden_empty_categories:hiddenCategories.map(c=>({id:c.id,name:c.name})),archive_category:archiveName,jobs:jobs.length,notes:['Existing server name and staff roles are unchanged.','Private channel permissions are never replaced.','Unsupported system channel types and their parent categories are not modified or reordered.','Stat Tracker installation is separate from this migration.','R6 stats webpage button is usable immediately.','All self-service roles are newly created without server permissions.']}};
}

if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  const [input,output]=process.argv.slice(2);
  if(!input||!output)throw Error('Usage: node plan-shadow-pepper.mjs <private-inventory.json> <private-plan.json>');
  const inventory=JSON.parse(fs.readFileSync(input,'utf8'));
  const copy=JSON.parse(fs.readFileSync(new URL('../shadow-pepper-panels.json',import.meta.url),'utf8'));
  const plan=makePlan(inventory,copy);
  fs.writeFileSync(output,JSON.stringify(plan,null,2)+'\n',{mode:0o600});
  console.log(JSON.stringify(plan.summary,null,2));
}
