import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {handleItemIndexInteraction,itemIndexInteractionPayload,handleItemIndexPublicRequest} from '../src/item-index.mjs';
import {buildIndexLanding} from '../src/item-index-ui.mjs';
import {validateItemIndexPayload} from '../src/item-index-transport.mjs';

const app='1563150574805983252',snapshot='a'.repeat(64);
const area={id:'Junk_Yard',name:'Junk Yard',group:'Area Items',sourceURL:'https://storagehunters.fandom.com/wiki/Items#Junk_Yard',items:Array.from({length:13},(_,i)=>({name:'Item '+(i+1),value:'$'+i,rarity:'common',itemURL:null,imageURL:null}))};
const manifest={snapshot_id:snapshot,totalItems:13,totalSections:1,sourceURL:'https://storagehunters.fandom.com/wiki/Items',checkedAt:'2026-12-20T10:00:00Z',sections:[{...area,items:undefined,count:13,threadId:'1584161793129849000',threadStatus:'ready'}]};
const options={applicationId:app,readManifest:async()=>manifest,readArea:async(env,id,snap)=>id===area.id&&snap===snapshot?area:null};
const context=()=>({pending:[],waitUntil(p){this.pending.push(p);}});
const interaction=(id,privateView=false)=>({data:{custom_id:id,values:[area.id]},message:{id:'500000000000000001',flags:privateView?64:0},token:'test-token'});

test('public area selection acknowledges privately before database lookup finishes',async()=>{
 let release;const blocked=new Promise(resolve=>{release=resolve});const requests=[],ctx=context();
 const response=await handleItemIndexInteraction(interaction('item_index:area:0'),{},ctx,{...options,initialResponseBudgetMs:1,readManifest:()=>blocked,fetchImpl:async(url,init)=>{requests.push({url,body:JSON.parse(init.body)});return new Response('{}');}});
 assert.deepEqual(await response.json(),{type:5,data:{flags:64}});assert.equal(requests.length,0);
 release(manifest);await Promise.all(ctx.pending);
 assert.equal(requests.length,1);assert.match(requests[0].url,/webhooks\/1563150574805983252\/test-token\/messages\/@original$/);
 assert.deepEqual(requests[0].body.allowed_mentions,{parse:[]});assert.match(JSON.stringify(requests[0].body),/Junk Yard/);
});

test('legacy private page controls resolve the full collection instead of another screenshot page',async()=>{
 const requests=[],ctx=context();
 const response=await handleItemIndexInteraction(interaction('item_index:page:Junk_Yard:2',true),{},ctx,{...options,fetchImpl:async(url,init)=>{requests.push({url,body:JSON.parse(init.body)});return new Response('{}');}});
 assert.deepEqual(await response.json(),{type:6});await Promise.all(ctx.pending);
 const body=requests[0].body;assert.match(JSON.stringify(body),/Junk Yard/);
 assert.ok((body.embeds||[]).every(e=>!e.image));
 assert.equal((body.components||[]).flatMap(r=>r.components||[]).filter(c=>['Previous','Next'].includes(c.label)).length,0);
 assert.equal(requests.length,1);
});

test('all area selector slots and category pagination route; invalid area fails without arbitrary lookup',async()=>{
 for(let n=0;n<4;n++)assert.match(JSON.stringify(await itemIndexInteractionPayload(interaction('item_index:area:'+n),{},options)),/Junk Yard/);
 assert.match(JSON.stringify(await itemIndexInteractionPayload(interaction('item_index:category:areas:0'),{},options)),/Junk Yard/);
 await assert.rejects(()=>itemIndexInteractionPayload({...interaction('item_index:area:0'),data:{custom_id:'item_index:area:0',values:['https://evil.invalid']}},{},options),/Unknown index area/);
});

test('chart only renders valid saved pages and caches clean vs partial images differently',async()=>{
 let renders=0;const makeOptions={...options,cache:null,render:async()=>{renders++;return {png:new Uint8Array([137,80,78,71]),failedImages:0}}};
 const path=`https://example.com/item-index/chart/${snapshot}/Junk_Yard/0.png`;
 let result=await handleItemIndexPublicRequest(new Request(path),{},context(),makeOptions);
 assert.equal(result.status,200);assert.equal(result.headers.get('content-type'),'image/png');assert.match(result.headers.get('cache-control'),/86400/);
 result=await handleItemIndexPublicRequest(new Request(path.replace('/0.png','/3.png')),{},context(),makeOptions);
 assert.equal(result.status,404);assert.equal(renders,1);
 result=await handleItemIndexPublicRequest(new Request(path),{},context(),{...makeOptions,render:async()=>({png:new Uint8Array([1]),failedImages:1})});
 assert.match(result.headers.get('cache-control'),/max-age=60/);
 result=await handleItemIndexPublicRequest(new Request(path.replace('Junk_Yard','%zz')),{},context(),makeOptions);
 assert.equal(result.status,404);
 result=await handleItemIndexPublicRequest(new Request(path,{method:'POST'}),{},context(),makeOptions);assert.equal(result.status,405);
});

test('status exposes freshness and counts without internal diagnostics or credentials',async()=>{
 const result=await handleItemIndexPublicRequest(new Request('https://example.com/item-index/status'),{},context(),{...options,readManifest:async()=>({...manifest,lastError:'internal detail'})});
 const value=await result.json();assert.equal(value.stale,true);assert.equal(value.items,13);assert.doesNotMatch(JSON.stringify(value),/internal detail/);
});

const fullManifest=JSON.parse(readFileSync(new URL('./fixtures/items-wiki-sections.json',import.meta.url),'utf8'));
fullManifest.snapshot_id=snapshot;
fullManifest.sections=fullManifest.sections.map((s,n)=>({...s,threadId:String(1584161793129849000n+BigInt(n)),threadStatus:'ready'}));

for(const privateView of [false,true])test(`Special Sources real 14-collection menu returns directly (${privateView?'private':'public'})`,async()=>{
 const ctx=context();let calls=0;
 const response=await handleItemIndexInteraction(interaction('item_index:category:special',privateView),{},ctx,{...options,readManifest:async()=>fullManifest,fetchImpl:async()=>{calls++;throw Error('No webhook should be needed');}});
 const result=await response.json();
 assert.equal(result.type,privateView?7:4);if(!privateView)assert.equal(result.data.flags,64);
 const collections=fullManifest.sections.filter(s=>s.group==='Special Item Sources');
 const menus=result.data.components.flatMap(row=>row.components);
 assert.equal(collections.length,14);assert.equal(menus.length,1);assert.equal(menus[0].type,3);
 assert.equal(menus[0].options.length,14);
 for(const section of collections){
  assert.ok(menus[0].options.some(option=>option.value===section.id&&option.label===section.name),section.name+' is present');
 }
 assert.equal(calls,0);await Promise.all(ctx.pending);
});

test('slow Special Sources lookup acknowledges privately, then delivers without a registration race',async()=>{
 let release;const blocked=new Promise(resolve=>{release=resolve}),requests=[],ctx=context();
 const response=await handleItemIndexInteraction(interaction('item_index:category:special'),{},ctx,{...options,initialResponseBudgetMs:1,readManifest:()=>blocked,fetchImpl:async(url,init)=>{requests.push(JSON.parse(init.body));return new Response('{}');}});
 assert.deepEqual(await response.json(),{type:5,data:{flags:64}});
 release(fullManifest);await Promise.all(ctx.pending);assert.equal(requests.length,1);assert.match(JSON.stringify(requests[0]),/Special sources/i);
});

test('a rejected deferred rich response resolves to a plain retry message',async()=>{
 let release;const blocked=new Promise(resolve=>{release=resolve;});const ctx=context(),bodies=[];
 const response=await handleItemIndexInteraction(interaction('item_index:area:0'),{},ctx,{...options,initialResponseBudgetMs:1,readManifest:()=>blocked,fetchImpl:async(url,init)=>{
  bodies.push(JSON.parse(init.body));
  return bodies.length===1?new Response(JSON.stringify({code:50035,errors:{embeds:{0:{description:{_errors:[{code:'BASE_TYPE_MAX_LENGTH',message:'invalid'}]}}}}}),{status:400}):new Response('{}');
 }});
 assert.deepEqual(await response.json(),{type:5,data:{flags:64}});release(manifest);await Promise.all(ctx.pending);
 assert.equal(bodies.length,2);assert.match(bodies[1].content,/could not open this view/);assert.deepEqual(bodies[1].components,[]);
});

for(const privateView of [false,true])test(`all 35 landing selections open one correct table directly (${privateView?'private':'public'})`,async()=>{
 const landing=validateItemIndexPayload(buildIndexLanding(fullManifest));
 const menus=landing.components.flatMap(row=>row.components);
 assert.equal(menus.length,4);assert.ok(menus.every(menu=>menu.type===3));
 assert.deepEqual(menus.map(menu=>menu.custom_id).sort(),[0,1,2,3].map(n=>'item_index:area:'+n));
 const selected=new Set();let areaReads=0,webhookCalls=0;
 for(const menu of menus)for(const option of menu.options){
  const section=fullManifest.sections.find(section=>section.id===option.value);assert.ok(section);
  assert.equal(selected.has(section.id),false);selected.add(section.id);
  const ctx=context(),i={...interaction(menu.custom_id,privateView),data:{custom_id:menu.custom_id,values:[option.value]}};
  const response=await handleItemIndexInteraction(i,{},ctx,{...options,readManifest:async()=>fullManifest,
   readArea:async()=>{areaReads++;throw Error('The manifest supplies the complete-table destination');},
   fetchImpl:async()=>{webhookCalls++;throw Error('The selection should use its initial response');}});
  const result=await response.json();assert.equal(result.type,privateView?7:4);
  if(!privateView)assert.equal(result.data.flags,64);
  const buttons=result.data.components.flatMap(row=>row.components);
  assert.equal(buttons.length,1);assert.equal(buttons[0].style,5);
  assert.equal(buttons[0].url,'https://discord.com/channels/1563067666170646558/'+section.threadId);
  assert.ok(!result.data.embeds?.some(embed=>embed.image));await Promise.all(ctx.pending);
 }
 assert.equal(selected.size,35);assert.equal(areaReads,0);assert.equal(webhookCalls,0);
});

test('legacy manifests without collection counts retain the saved-area fallback',async()=>{
 let reads=0;const legacy={...manifest,sections:manifest.sections.map(({count,...section})=>section)};
 const body=await itemIndexInteractionPayload(interaction('item_index:area:0'),{}, {...options,readManifest:async()=>legacy,readArea:async(env,id,snap)=>{
  reads++;assert.equal(id,area.id);assert.equal(snap,snapshot);return area;
 }});
 assert.equal(reads,1);assert.match(JSON.stringify(body),/Junk Yard/);
});


test('index API budget stops before external requests exceed the hosting limit',async()=>{
 const {itemIndexBudgetedAPI}=await import('../src/item-index.mjs');
 let calls=0;const api=itemIndexBudgetedAPI(async(...args)=>{calls++;return args;},2);
 assert.equal(api.remainingRequests(),2);
 assert.deepEqual(await api('env','/channels/1'),['env','/channels/1']);
 assert.equal(api.remainingRequests(),1);
 await api('env','/channels/2');
 await assert.rejects(api('env','/channels/3'),/request budget reached/);
 assert.equal(calls,2);assert.equal(api.remainingRequests(),0);
});
