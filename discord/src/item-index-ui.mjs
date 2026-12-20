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
function categoriesRow(selected){return {type:1,components:INDEX_CATEGORIES.map(c=>({type:2,style:c.id===selected?1:2,label:c.name,emoji:{name:c.emoji},custom_id:'item_index:category:'+c.id}))};}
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
export function buildIndexLanding(manifest,opts={}){
 const sections=manifest.sections||[],total=Number(manifest.totalItems??sections.reduce((n,s)=>n+count(s),0));
 return {allowed_mentions:{parse:[]},embeds:[{title:'📚 Storage Hunters • Item Index',color:INDEX_PURPLE,description:'**Find your next discovery.**\nBrowse every collection listed on the wiki, with item pictures, rarity colors and values.\n\n**Choose an area below** or switch collection type. Your results open just for you.',fields:[{name:'Items listed',value:total.toLocaleString('en-US'),inline:true},{name:'Collections',value:String(sections.length),inline:true},{name:'Wiki sync',value:'Checked hourly',inline:true},{name:'Source & freshness',value:'[Storage Hunters Wiki]('+sourceURL(manifest)+')\n'+freshness(manifest,opts)}],footer:{text:'Shadow Syndicate • Syndicate Hub bot · Wiki entries, not your personal completion'}}],components:[categoriesRow('areas'),...selectorRows(manifest,'areas')]};
}
export function buildIndexCategory(manifest,categoryId,opts={}){
 const selected=INDEX_CATEGORIES.find(c=>c.id===categoryId)||INDEX_CATEGORIES[0],sections=categorySections(manifest,selected.id);
 return {allowed_mentions:{parse:[]},embeds:[{title:selected.emoji+' '+selected.name+' • Item Index',color:INDEX_PURPLE,description:md(selected.description)+'.\n\nChoose a collection to open its picture chart.\n\n'+(selected.id==='limited'?'**Wiki archive:** these collections may include ended events.\n\n':'')+freshness(manifest,opts),footer:{text:'Shadow Syndicate • '+sections.length+' collections • Only you can see this view'}}],components:[categoriesRow(selected.id),...selectorRows(manifest,selected.id,opts.categoryPage)]};
}
export function buildIndexPage(manifest,area,page=0,opts={}){
 const p=normalizeIndexPage(area,page),items=indexPageItems(area,p),start=p*INDEX_PAGE_SIZE,total=area.items?.length||0,category=indexCategoryId(area);
 let imageURL=null;
 if(opts.chartBaseUrl&&manifest.snapshot_id){const b=new URL(opts.chartBaseUrl);if(b.protocol==='https:')imageURL=b.origin+'/item-index/chart/'+encodeURIComponent(manifest.snapshot_id)+'/'+encodeURIComponent(area.id)+'/'+p+'.png';}
 const itemText=items.map((item,i)=>{let u=null;try{const url=new URL(item.itemURL);if(url.origin==='https://storagehunters.fandom.com')u=url.href;}catch{}const name=md(clip(item.name,130));return '**'+(start+i+1)+'. '+(u?'['+name+']('+u+')':name)+'**\n'+md(clip(item.value,110))+' · '+md(item.rarity||'unknown');}).join('\n\n');
 const embed={title:clip(indexAreaEmoji(area)+' '+area.name+' • Item Index',256),color:INDEX_PURPLE,description:'**'+(total?start+1:0)+'–'+Math.min(start+items.length,total)+' of '+total+' items** · Page '+(p+1)+' / '+indexPageCount(area)+'\n'+(area.group==='Limited Items'?'Wiki archive · Event availability may differ.\n':'')+(imageURL?'':'\n'+itemText),footer:{text:'Storage Hunters Wiki contributors • '+area.group+' • CC BY-SA'},url:sourceURL(area)};
 if(imageURL)embed.image={url:imageURL};
 if(!imageURL&&items[0]?.imageURL)embed.thumbnail={url:items[0].imageURL};
 const rewards=(manifest.supplementalTables||[]).find(table=>table.id===area.id+'_Rewards');
 const detailEmbed={title:'Item details',color:INDEX_PURPLE,description:itemText};
 if(rewards?.rows?.length>1)detailEmbed.fields=[{name:clip(rewards.name,256),value:rewards.rows.slice(1,12).map(row=>'**'+md(row[0])+' collected:** '+md(row.slice(1).join(' · '))).join('\n').slice(0,1024)}];
 if(!imageURL&&detailEmbed.fields)embed.fields=detailEmbed.fields;
 const options=categorySections(manifest,category).slice(0,25).map(s=>({label:clip(s.name,100),value:clip(s.id,100),emoji:{name:indexAreaEmoji(s)},default:s.id===area.id,description:clip(count(s)+' items',100)}));
 return {allowed_mentions:{parse:[]},content:clip(freshness(manifest,opts),300),embeds:imageURL?[embed,detailEmbed]:[embed],components:[{type:1,components:[{type:2,style:2,label:'Previous',emoji:{name:'◀️'},custom_id:'item_index:page:'+area.id+':'+Math.max(0,p-1),disabled:p===0},{type:2,style:2,label:'Next',emoji:{name:'▶️'},custom_id:'item_index:page:'+area.id+':'+(p+1),disabled:p>=indexPageCount(area)-1},{type:2,style:5,label:'View wiki',url:sourceURL(area)}]},...(options.length?[{type:1,components:[{type:3,custom_id:'item_index:area:0',placeholder:'Switch area or collection…',min_values:1,max_values:1,options}]}]:[]),categoriesRow(category)]};
}
