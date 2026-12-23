// Curated self-service roles for Shadow Peppers. No generic Discord Role Selects.
// All role changes are scoped to the invoking member and a configured role group.
const GUILD = '1481877784413606041';
const BASE = `/guilds/${GUILD}`;
const ID = /^\d{16,22}$/;
const KEY = /^[a-z0-9_-]{1,40}$/i;
const COLOR = 8410574;
const mentions = () => ({parse:[]});
const response = (type, data) => new Response(JSON.stringify({type,data}), {headers:{'content-type':'application/json'}});
const reply = content => response(4,{flags:64,content,allowed_mentions:mentions()});
const text = (value, limit=100) => String(value||'').replace(/[\u0000-\u001f]/g,' ').slice(0,limit);
const descriptionText = (value, limit=2000) => String(value||'').replace(/\r\n?/g,'\n').replace(/[\u0000-\u0009\u000b-\u001f\u007f-\u009f]/g,' ').slice(0,limit);
const label = (group, value) => text(group.labels?.[value]||value.replaceAll('_',' '));
const groupLabel = (key, group) => text(group.label||key.replaceAll('_',' '),80);
const row = components => ({type:1,components});
const button = (custom_id,label,style=2) => ({type:2,custom_id,label,style});

export async function ensurePepperRoleTables(env) {
  await env.DB.prepare('CREATE TABLE IF NOT EXISTS shadow_pepper_role_locks(member_id TEXT NOT NULL,group_key TEXT NOT NULL,token TEXT NOT NULL,lease_until INTEGER NOT NULL,PRIMARY KEY(member_id,group_key))').run();
}

function entriesFor(group) {
  const entries=Object.entries(group?.roles||{});
  if (!entries.length || entries.length>50 || !['single','multi'].includes(group.mode) || entries.some(([key,id])=>!KEY.test(key)||!ID.test(String(id))||String(id)===GUILD) || new Set(entries.map(([,id])=>String(id))).size!==entries.length) throw Error('This role group needs a staff review.');
  return entries.map(([value,id])=>[value,String(id)]);
}

// Aliases preserve original badges behind the current, human-friendly choices.
// Several choices can share an alias, such as PlayStation and Xbox -> Console.
function scopeFor(group,entries=entriesFor(group)) {
  const aliases=group.aliases??{},primaryIds=new Set(entries.map(([,id])=>id));
  if(typeof aliases!=='object'||Array.isArray(aliases))throw Error('This role group needs a staff review.');
  const aliasOwners=new Map(),ids=new Set(primaryIds);
  for(const [value,targets]of Object.entries(aliases)){
    if(!Object.hasOwn(group.roles,value)||!Array.isArray(targets)||new Set(targets.map(String)).size!==targets.length)throw Error('This role group needs a staff review.');
    for(const target of targets){
      const id=String(target);
      if(!ID.test(id)||id===GUILD||primaryIds.has(id))throw Error('This role group needs a staff review.');
      if(!aliasOwners.has(id))aliasOwners.set(id,new Set());
      aliasOwners.get(id).add(value);ids.add(id);
    }
  }
  if(ids.size>50)throw Error('This role group needs to be split into categories.');
  return {ids:[...ids],aliases,aliasOwners};
}

function selectedValues(group,held) {
  const selected=new Set(Object.entries(group.roles).filter(([,id])=>held.has(String(id))).map(([value])=>value));
  const {aliasOwners}=scopeFor(group);
  for(const [id,owners]of aliasOwners){
    // An original Console badge alone cannot distinguish PlayStation from Xbox.
    if(held.has(id)&&owners.size===1)selected.add([...owners][0]);
  }
  return selected;
}

function tiersFor(group) {
  if (!group.tiers) return [];
  const tiers=Object.entries(group.tiers);
  const values=new Set();
  if (group.mode!=='single' || !tiers.length || tiers.length>25) throw Error('This rank menu needs a staff review.');
  for (const [key,tier] of tiers) {
    if (!KEY.test(key)||!Array.isArray(tier.values)||!tier.values.length||tier.values.length>25) throw Error('This rank menu needs a staff review.');
    for (const value of tier.values) {
      if (!Object.hasOwn(group.roles,value)||values.has(value)) throw Error('This rank menu needs a staff review.');
      values.add(value);
    }
  }
  if (values.size!==Object.keys(group.roles).length) throw Error('This rank menu needs a staff review.');
  return tiers;
}

function assertGroup(config, key) {
  if (!KEY.test(key)||!Object.hasOwn(config.groups||{},key)) throw Error('This role selection is no longer available. Open the current roles panel.');
  const group=config.groups[key];
  const entries=entriesFor(group),ids=new Set(scopeFor(group,entries).ids);
  // A group may never remove a role that also belongs to a different menu.
  for (const [otherKey,otherGroup] of Object.entries(config.groups||{})) {
    if (otherKey!==key && scopeFor(otherGroup).ids.some(id=>ids.has(id))) throw Error('These role menus overlap and need a staff review.');
  }
  const tiers=tiersFor(group);
  if (!tiers.length && entries.length>25) throw Error('This role menu needs to be split into categories.');
  return {group,entries,tiers};
}

function tierSelect(key,group,held=new Set()) {
  const selected=selectedValues(group,held);
  return row([{type:3,custom_id:`pepper:role:tier:${key}`,placeholder:'Choose your rank tier',min_values:1,max_values:1,options:tiersFor(group).map(([value,tier])=>({label:text(tier.label||value),value,description:text(tier.description||'Choose your division next',100),default:tier.values.some(v=>selected.has(v))}))}]);
}

function clearRow(key,group,{back=false}={}) {
  const buttons=[button(`pepper:role:clear:${key}`,group.tiers?'Clear rank':'Clear this category')];
  if(back)buttons.unshift(button(`pepper:role:open:${key}`,'Change rank tier'));
  return row(buttons);
}

/** Public generic category panel. A private selector shows the member's defaults. */
export function buildPepperRolePanel(key,group) {
  if(!KEY.test(key))throw Error('Invalid group key');
  const entries=entriesFor(group);
  scopeFor(group,entries);
  if(group.tiers)return buildPepperRankPanel(key,group);
  if(entries.length>25)throw Error('Role menus support at most 25 choices');
  return {embeds:[{title:groupLabel(key,group),description:descriptionText(group.description||(group.mode==='single'?'Choose one role. You can change or clear it anytime.':'Choose the roles you want. You can change or clear them anytime.'),2000),color:COLOR}],components:[row([button(`pepper:role:open:${key}`,text(group.button_label||'Choose '+groupLabel(key,group),80),1)])],allowed_mentions:mentions()};
}

/** A compact hub can group up to five categories into one public panel. */
export function buildPepperRoleHub(config,keys,{title='Make it yours',description='Pick a category below. Your current choices appear privately, ready to update.'}={}) {
  if(!Array.isArray(keys)||!keys.length||keys.length>5)throw Error('A role hub supports one to five categories');
  const buttons=keys.map(key=>{const {group}=assertGroup(config,key);return button(`pepper:role:open:${key}`,groupLabel(key,group),1);});
  return {embeds:[{title:text(title,256),description:descriptionText(description,2000),color:COLOR}],components:[row(buttons)],allowed_mentions:mentions()};
}

/** Public rank picker: one tier dropdown, followed by a private division menu. */
export function buildPepperRankPanel(key,group) {
  if(!KEY.test(key))throw Error('Invalid group key');
  scopeFor(group);if(!tiersFor(group).length)throw Error('A rank panel requires tier choices');
  return {embeds:[{title:groupLabel(key,group),description:descriptionText(group.description||'Choose your tier, then your division. Picking a new rank replaces your previous rank role.',2000),color:COLOR}],components:[tierSelect(key,group),clearRow(key,group)],allowed_mentions:mentions()};
}

function privatePicker(key,group,held,tierKey=null) {
  const selectedChoices=selectedValues(group,held);
  const current=[...selectedChoices].map(value=>label(group,value));
  for(const [id,owners]of scopeFor(group).aliasOwners){
    if(held.has(id)&&![...owners].some(value=>selectedChoices.has(value)))current.push(text(group.alias_labels?.[id]||'Original badge — choose your platform below',160));
  }
  const currentText=current.length?current.join(', '):'None selected';
  const heading=groupLabel(key,group);
  const content=`**${heading}**\nCurrent: ${currentText}\n${group.tiers&&!tierKey?'Choose your tier, then your division.':group.mode==='single'?'Choose one role.':'Select every role you want to keep in this category.'}`;
  if(group.tiers&&!tierKey) {
    const selector=tierSelect(key,group,held);
    // Legacy members can hold multiple rank roles. A single-select has one default.
    let selected=false;
    for(const option of selector.components[0].options){if(option.default&&!selected)selected=true;else option.default=false;}
    return {content,embeds:[],components:[selector,clearRow(key,group)],allowed_mentions:mentions()};
  }
  const values=tierKey?group.tiers[tierKey].values:Object.keys(group.roles);
  let selected=false;
  const options=values.map(value=>{
    let isDefault=selectedChoices.has(value);
    if(group.mode==='single'){if(isDefault&&!selected)selected=true;else isDefault=false;}
    const option={label:label(group,value),value,default:isDefault};
    if(group.descriptions?.[value])option.description=text(group.descriptions[value],100);
    return option;
  });
  return {content,embeds:[],components:[row([{type:3,custom_id:`pepper:role:choose:${key}${tierKey?':'+tierKey:''}`,placeholder:group.tiers?'Choose your division':'Choose '+heading,min_values:0,max_values:group.mode==='single'?1:options.length,options}]),clearRow(key,group,{back:!!tierKey})],allowed_mentions:mentions()};
}

function apiFor(env,discordApi) {
  let count=0;
  return async(path,method='GET',body)=>{
    if(++count>60)throw Error('Too many role changes at once. Try again to finish your selection.');
    const r=await discordApi(env,path,method,body);
    if(![200,201,204].includes(r.status))throw Error(r.status===429?'Discord is busy. Please try your selection again in a moment.':r.status===403?'The bot cannot manage one of these roles. Staff need to check its role position.':'Discord could not finish the role update. Please try your selection again.');
    return r.data;
  };
}

async function safeCatalog(api,ids,applicationId) {
  const catalog=await api(BASE+'/roles');
  const bot=await api(BASE+'/members/'+applicationId);
  if(!Array.isArray(catalog)||!Array.isArray(bot?.roles))throw Error('Could not check the bot’s role permissions.');
  const botRoles=catalog.filter(r=>r.id===GUILD||bot.roles.includes(r.id));
  const permissions=botRoles.reduce((all,r)=>all|BigInt(r.permissions||'0'),0n);
  if(!(permissions&8n)&&!(permissions&268435456n))throw Error('The bot needs Manage Roles before these choices can be saved.');
  const top=botRoles.reduce((maximum,r)=>Math.max(maximum,Number(r.position)||0),0);
  for(const id of ids){
    const role=catalog.find(r=>r.id===id);
    if(!role||role.managed||String(role.permissions)!=='0')throw Error('A role in this menu needs a staff review before it can be selected.');
    if(!Number.isFinite(Number(role.position))||Number(role.position)>=top)throw Error('Staff need to move the bot above the roles in this menu.');
  }
  return catalog;
}

async function updateRoles(env,api,user,key,group,entries,choices,applicationId) {
  await ensurePepperRoleTables(env);
  const stamp=Date.now(),token=crypto.randomUUID();
  const lock=await env.DB.prepare('INSERT INTO shadow_pepper_role_locks(member_id,group_key,token,lease_until) VALUES(?,?,?,?) ON CONFLICT(member_id,group_key) DO UPDATE SET token=excluded.token,lease_until=excluded.lease_until WHERE shadow_pepper_role_locks.lease_until<=?').bind(user,key,token,stamp+120000,stamp).run();
  if(!lock.meta?.changes)throw Error('Your previous selection is still updating. Please try again in a moment.');
  try {
    const scope=scopeFor(group,entries);
    await safeCatalog(api,scope.ids,applicationId);
    const member=await api(BASE+'/members/'+user);
    if(!Array.isArray(member?.roles))throw Error('Could not read your current roles. Please try again.');
    const held=new Set(member.roles),wanted=new Set(choices.flatMap(value=>[String(group.roles[value]),...(scope.aliases[value]||[]).map(String)]));
    const removals=scope.ids.filter(id=>held.has(id)&&!wanted.has(id));
    const additions=[...wanted].filter(id=>!held.has(id));
    // Remove old rank choices before adding a new one. Per-member/group locking
    // prevents two concurrent single-choice submissions from creating two ranks.
    for(const id of removals){await api(`${BASE}/members/${user}/roles/${id}`,'DELETE');held.delete(id);}
    for(const id of additions){await api(`${BASE}/members/${user}/roles/${id}`,'PUT');held.add(id);}
    const selected=choices.map(value=>label(group,value));
    const content=selected.length?`**${groupLabel(key,group)} saved:** ${selected.join(', ')}.`:`Your **${groupLabel(key,group)}** roles have been cleared.`;
    return {content,embeds:[],components:[row([button(`pepper:role:open:${key}`,'Change selection')])],allowed_mentions:mentions()};
  } finally {
    await env.DB.prepare('DELETE FROM shadow_pepper_role_locks WHERE member_id=? AND group_key=? AND token=?').bind(user,key,token).run();
  }
}

function parseAction(custom) {
  if(custom.startsWith('pepper:roles:'))return {action:'choose',key:custom.slice(13),tier:null,legacy:true};
  const match=custom.match(/^pepper:role:(open|tier|choose|clear):([a-z0-9_-]{1,40})(?::([a-z0-9_-]{1,40}))?$/i);
  return match?{action:match[1],key:match[2],tier:match[3]||null}:null;
}

/** Called only after the main Worker has verified the Discord interaction. */
export async function handlePepperRoleInteraction(i,env,ctx,{discordApi,applicationId}) {
  const custom=String(i.data?.custom_id||'');
  if(String(i.guild_id)!==GUILD||i.type!==3||!/^pepper:roles?:/.test(custom))return null;
  const action=parseAction(custom),user=String(i.member?.user?.id||'');
  if(!action||!ID.test(user)||!ID.test(String(applicationId)))return reply('This role control is no longer available. Open the current roles panel.');
  ctx.waitUntil((async()=>{
    let payload;
    try{
      const configRow=await env.DB.prepare('SELECT role_config FROM shadow_pepper_config WHERE id=1').first();
      const config=JSON.parse(configRow?.role_config||'{}');
      if(String(i.channel_id)!==String(config.channel_id))throw Error('Please use the current roles channel to make this selection.');
      const {group,entries,tiers}=assertGroup(config,action.key);
      const api=apiFor(env,discordApi);
      const values=i.data?.values;
      if(action.action==='open'||action.action==='tier'){
        if(action.tier)throw Error('This role control is no longer available.');
        let tier=null;
        if(action.action==='tier'){
          if(!tiers.length||!Array.isArray(values)||values.length!==1||!Object.hasOwn(group.tiers,values[0]))throw Error('Choose one of the rank tiers in this menu.');
          tier=values[0];
        }
        const member=await api(BASE+'/members/'+user);
        if(!Array.isArray(member?.roles))throw Error('Could not read your current roles. Please try again.');
        payload=privatePicker(action.key,group,new Set(member.roles),tier);
      }else{
        const choices=action.action==='clear'?[]:values;
        if(!Array.isArray(choices)||choices.length>25||new Set(choices).size!==choices.length||choices.some(value=>typeof value!=='string'||!Object.hasOwn(group.roles,value))||(group.mode==='single'&&choices.length>1))throw Error('This selection is invalid. Open the role menu and try again.');
        if(action.action==='clear'&&action.tier)throw Error('This role control is no longer available.');
        if(action.tier&&(!tiers.length||!Object.hasOwn(group.tiers,action.tier)||choices.some(value=>!group.tiers[action.tier].values.includes(value))))throw Error('Choose a division from the selected rank tier.');
        if(tiers.length&&action.action==='choose'&&!action.tier&&!action.legacy)throw Error('Choose your rank tier first.');
        payload=await updateRoles(env,api,user,action.key,group,entries,choices,applicationId);
      }
    }catch(error){payload={content:text(error.message||'Could not update your roles. Please try again.',500),embeds:[],components:[],allowed_mentions:mentions()};}
    await discordApi(env,`/webhooks/${applicationId}/${i.token}/messages/@original`,'PATCH',payload);
  })());
  return response(5,{flags:64});
}
