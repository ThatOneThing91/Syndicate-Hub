/** Discord presentation for the Storage Hunters wiki catalogue. Pure data builders. */
export const INDEX_PAGE_SIZE=6;
export const UI_PAGE_SIZE=INDEX_PAGE_SIZE;
export const INDEX_PURPLE=0x9b6dff;
export const INDEX_CATEGORIES=[
 {id:'areas',name:'Areas',emoji:'🗺️',group:'Area Items',description:'All regular area indexes'},
 {id:'limited',name:'Limited & markets',emoji:'🎃',group:'Limited Items',description:'Seasonal collections and markets'},
 {id:'special',name:'Special sources',emoji:'✨',group:'Special Item Sources',description:'Lost items, fishing, weather and more'},
 {id:'admin',name:'Admin events',emoji:'🥒',group:'Admin Event Items',description:'Admin event collections'}
];
const AREA_EMOJIS={'Junk_Yard':'🗑️','Back_Alley':'🌆','Power_Plant':'⚡','Farmyard':'🌾','The_Mines':'⛏️','Shipyard':'⚓','Lucky_Beach':'🏖️','Business_Bay':'🏙️','Military_Base':'🪖','Cargo_Ship':'🚢','Cargo_Train':'🚂','Carnival':'🎪','Jurassic':'🦖','Alien_Invasion':'👽','Alien_Market':'🛸','Wild_West':'🤠','Wild_West_Market':'🤠','Halloween':'🎃','Thanksgiving':'🦃','Thanksgiving_Market':'🦃','Lost':'📦','Lost_2':'📦','Fish_1':'🐟','Fish_2':'🐠','Moonlit_Items':'🌙','Rainy_Items':'🌧️','Acid_Rain_Items':'☣️','Nuclear_Meltdown_Items':'☢️','Sandstorm_Items':'🏜️','Fishing':'🎣','Autumn_Items':'🍂','Winter_Items':'❄️','Police_Items':'🚓','Garden_Items':'🌱','Pickle_Rain_Items':'🥒'};
export const INDEX_RARITY_COLORS={junk:'#b68254',common:'#c0c7d2',uncommon:'#63d58b',rare:'#73adff',epic:'#bb8aff',legendary:'#f3c65b',mythical:'#ff8acf',lost:'#ffa368',limited:'#ff7c91'};
const text=v=>String(v??'');
const clip=(v,n)=>text(v).slice(0,n);
const md=v=>text(v).replace(/[\\`*_\[\]<>]/g,'\\$&').replace(/@/g,'@\u200b');
const rowsOf=(xs,size)=>Array.from({length:Math.ceil(xs.length/size)},(_,i)=>xs.slice(i*size,(i+1)*size));
const count=s=>Number(s.count??s.itemCount??s.items?.length??0);
export function indexAreaEmoji(area){return AREA_EMOJIS[area?.id]||INDEX_CATEGORIES.find(c=>c.group===area?.group)?.emoji||'📚';}
export function indexCategoryId(area){return INDEX_CATEGORIES.find(c=>c.group===area?.group)?.id||'special';}
export function indexPageCount(area){return Math.max(1,Math.ceil((area?.items?.length||0)/INDEX_PAGE_SIZE));}
export function normalizeIndexPage(area,page){const n=Number(page);return Math.max(0,Math.min(indexPageCount(area)-1,Number.isSafeInteger(n)?n:0));}
export function indexPageItems(area,page){const p=normalizeIndexPage(area,page);return (area.items||[]).slice(p*INDEX_PAGE_SIZE,(p+1)*INDEX_PAGE_SIZE);}
function categoriesRow(selected,manifest={}){return {type:1,components:INDEX_CATEGORIES.map(c=>{const url=manifest.categoryLinks?.[c.id];return /^https:\/\/discord\.com\/channels\/\d{15,22}\/\d{15,22}\/\d{15,22}$/.test(url||'')?{type:2,style:5,label:c.name,emoji:{name:c.emoji},url}:{type:2,style:c.id===selected?1:2,label:c.name,emoji:{name:c.emoji},custom_id:'item_index:category:'+c.id};})};}
function categorySections(manifest,id){return (manifest.sections||[]).filter(s=>indexCategoryId(s)===id);}
function selectorRows(manifest,id,offset=0){
 const sections=categorySections(manifest,id),start=Math.max(0,Math.floor(Number(offset)||0));
 const batches=rowsOf(sections.slice(start*75,(start+1)*75),25);
 const rows=batches.map((ss,i)=>({type:1,components:[{type:3,custom_id:'item_index:area:'+i,placeholder:i?'Choose another collection…':'Choose an area or collection…',min_values:1,max_values:1,options:ss.map(s=>({label:clip(s.name,100),value:clip(s.id,100),emoji:{name:indexAreaEmoji(s)},description:clip(count(s).toLocaleString('en-US')+' items · '+s.group,100)}))}]}));
 if(sections.length>75)rows.push({type:1,components:[{type:2,style:2,label:'Earlier collections',custom_id:'item_index:category:'+id+':'+Math.max(0,start-1),disabled:start===0},{type:2,style:2,label:'More collections',custom_id:'item_index:category:'+id+':'+(start+1),disabled:(start+1)*75>=sections.length}]});
 return rows;
}
function timestamp(v){const t=Date.parse(v||'');return Number.isFinite(t)?Math.floor(t/1000):null;}
function freshness(manifest,opts){const t=timestamp(opts.checkedAt||manifest.checkedAt||manifest.fetchedAt);return (opts.lastError?'🟠 Showing the last saved wiki data.\n':'')+(t?'Wiki checked <t:'+t+':R>.':'Waiting for the first wiki check.');}
function sourceURL(area){try{const u=new URL(area?.sourceURL||'https://storagehunters.fandom.com/wiki/Items');if(u.origin==='https://storagehunters.fandom.com')return u.href;}catch{}return 'https://storagehunters.fandom.com/wiki/Items';}
function readyThreadURL(section){
 try {const u=new URL(section?.threadUrl||'');if(u.origin==='https://discord.com'&&/^\/channels\/\d{15,22}\/\d{15,22}(?:\/\d{15,22})?$/.test(u.pathname)&&(section.threadStatus==='ready'||section.threadReady))return u.href;}catch{}
 if((section?.threadStatus==='ready'||section?.threadReady)&&/^\d{15,22}$/.test(String(section.threadId||'')))return 'https://discord.com/channels/1563067666170646558/'+section.threadId;
 return null;
}
function fullTableRows(manifest,category,offset=0){
 const sections=categorySections(manifest,category);
 if(sections.length>16)return selectorRows(manifest,category,offset);
 return rowsOf(sections.map(section=>{
  const url=readyThreadURL(section);
  return url?{type:2,style:5,label:clip(section.name,80),emoji:{name:indexAreaEmoji(section)},url}:
   {type:2,style:2,label:clip(section.name+' · preparing',80),custom_id:'item_index:pending:'+section.id,disabled:true};
 }),4).map(components=>({type:1,components}));
}
export function buildIndexLanding(manifest,opts={}){
 const sections=manifest.sections||[],total=Number(manifest.totalItems??sections.reduce((n,s)=>n+count(s),0));
 return {allowed_mentions:{parse:[]},embeds:[{title:'📚 Storage Hunters • Item Index',color:INDEX_PURPLE,
  description:'**Choose an area to open its complete table.**\nScroll through every item in one Discord thread: **name · value · rarity**.\n\nUse the collection buttons to browse events, fishing, weather and other special sources.',
  fields:[{name:'Items listed',value:total.toLocaleString('en-US'),inline:true},{name:'Collections',value:String(sections.length),inline:true},
   {name:'Source & updates',value:'[Storage Hunters Wiki]('+sourceURL(manifest)+') · Checked hourly\n'+freshness(manifest,opts)}],
  footer:{text:'Shadow Syndicate • Syndicate Hub bot • Full scrollable tables'}}],components:[categoriesRow('areas',manifest),...fullTableRows(manifest,'areas')]};
}
export function buildIndexCategory(manifest,categoryId,opts={}){
 const selected=INDEX_CATEGORIES.find(c=>c.id===categoryId)||INDEX_CATEGORIES[0],sections=categorySections(manifest,selected.id);
 return {allowed_mentions:{parse:[]},embeds:[{title:selected.emoji+' '+selected.name+' • Item Index',color:INDEX_PURPLE,
  description:'**Select a collection to open its full table.**\n'+md(selected.description)+'. All items appear in one scrollable Discord thread.\n\n'+(selected.id==='limited'?'Some archived event collections are no longer obtainable.\n\n':'')+freshness(manifest,opts),
  footer:{text:'Shadow Syndicate • '+sections.length+' collections • Names, values and rarity'}}],components:[categoriesRow(selected.id,manifest),...fullTableRows(manifest,selected.id,opts.categoryPage)]};
}
// Old select menus and image-page buttons remain usable: they now open the full table.
export function buildIndexPage(manifest,area,_legacyPage=0,opts={}){
 const section=(manifest.sections||[]).find(s=>s.id===area.id)||area,url=readyThreadURL(section);
 const description=url?'**'+(area.items?.length||count(section))+' items in one complete, scrollable table.**\nOpen the table below to see every item’s name, value and rarity.':'This collection’s full table is being prepared. Please return to the main index shortly.';
 return {allowed_mentions:{parse:[]},content:freshness(manifest,opts),embeds:[{title:clip(indexAreaEmoji(area)+' '+area.name,256),color:INDEX_PURPLE,description,footer:{text:'Storage Hunters Wiki contributors • CC BY-SA'},url:sourceURL(area)}],
  components:[...(url?[{type:1,components:[{type:2,style:5,label:'Open full '+clip(area.name,55)+' table',emoji:{name:'📋'},url}]}]:[]),categoriesRow(indexCategoryId(area),manifest)]};
}
