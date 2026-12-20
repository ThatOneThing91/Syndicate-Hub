import { parseWikiResponse, catalogValidationError } from './wiki-parser.mjs';
import { maintainItemIndex, readItemIndex, readItemIndexArea } from './item-index-service.mjs';
import { buildIndexLanding, buildIndexCategory, buildIndexPage } from './item-index-ui.mjs';
import { maintainItemIndexThreads, enrichItemIndexManifest } from './item-index-threads.mjs';
import { maintainItemIndexCleanup } from './item-index-cleanup.mjs';
import { validateItemIndexPayload, recordItemIndexInteraction, patchItemIndexReply } from './item-index-transport.mjs';
export { patchItemIndexReply } from './item-index-transport.mjs';

export const INDEX_PUBLIC_ORIGIN = 'https://syndicate-discord.syndicate-hub.workers.dev';
const PAGE_SIZE = 6;
const json = (body,status=200) => new Response(JSON.stringify(body),{status,headers:{'content-type':'application/json','cache-control':'no-store'}});

export async function readItemIndexBrowsingManifest(env) {
 const manifest=await readItemIndex(env);
 if(!manifest)return null;
 return enrichItemIndexManifest(env,manifest);
}
function landingWithDirectory(directory) {
 return (manifest,opts)=>{
  const entries=new Map((directory?.sections||[]).map(s=>[s.id,s]));
  return buildIndexLanding({...manifest,
   sections:manifest.sections.map(s=>{const d=entries.get(s.id);return {...s,threadId:d?.threadId,threadUrl:d?.threadUrl,threadStatus:d?.threadStatus,threadReady:d?.threadReady};})},opts);
 };
}
// Keep a complete index invocation below the Free plan's external-request cap.
// This job runs on its own cron, so unrelated bot jobs cannot consume its budget.
export function itemIndexBudgetedAPI(discordApi,limit=42) {
 let remaining=limit;
 const bounded=async(...args)=>{
  if(remaining--<=0)throw Error('Item index request budget reached; continuing next update');
  return discordApi(...args);
 };
 bounded.remainingRequests=()=>Math.max(0,remaining);
 return bounded;
}
export async function maintainItemIndexFeature(env,options) {
 options={...options,discordApi:itemIndexBudgetedAPI(options.discordApi)};
 const initial=await readItemIndexBrowsingManifest(env);
 const config={...options,parseCatalog:parseWikiResponse,validateCatalog:catalogValidationError,
  buildLanding:landingWithDirectory(initial),chartBaseUrl:INDEX_PUBLIC_ORIGIN};
 await maintainItemIndex(env,config);
 const manifest=await readItemIndex(env);
 if(!manifest?.channelId)return;
 const threads=await maintainItemIndexThreads(env,{...options,manifest,maxAreas:4,maxRequests:Math.min(36,options.discordApi.remainingRequests()),maxMillis:40000,priorityIds:['Military_Base'],maxPictureAudits:200,maxPictureAuditCollections:35});
 let directory=await readItemIndexBrowsingManifest(env);
 if(threads.directoryChanged){
  directory=await readItemIndexBrowsingManifest(env);
  await env.DB.prepare('UPDATE item_index_state SET panel_next_check=0 WHERE id=1').run();
  await maintainItemIndex(env,{...config,buildLanding:landingWithDirectory(directory)});
 }
 await maintainItemIndexCleanup(env,{...options,manifest:directory,maxDeletes:8,maxRequests:Math.min(40,options.discordApi.remainingRequests()),maxMillis:40000});
}

const indexFailurePayload=()=>({content:'The item index could not open this view. Please try the area picker again in 📚・item-index.',embeds:[],components:[],allowed_mentions:{parse:[]}});
function boundedIndexWork(promise,milliseconds) {
  let timer;
  const limit=new Promise((_,reject)=>{timer=setTimeout(()=>reject(Object.assign(new Error('Index read timed out'),{name:'ItemIndexTimeoutError'})),milliseconds);});
  return Promise.race([promise,limit]).finally(()=>clearTimeout(timer));
}

// Menus normally return in the initial callback: no second Discord
// request, registration race, or deferred spinner. Slow reads acknowledge first.
export async function handleItemIndexInteraction(i,env,ctx,options={}) {
  const isPrivate=!!(Number(i.message?.flags||0)&64),action=String(i.data?.custom_id||'');
  const record=detail=>recordItemIndexInteraction(env,i,detail);
  const work=boundedIndexWork(itemIndexInteractionPayload(i,env,options),options.browseTimeoutMs??8000)
    .then(validateItemIndexPayload).catch(error=>{
      ctx.waitUntil(record({stage:'payload_failed',paths:error.paths||[]}));
      return indexFailurePayload();
    });
  if(action==='item_index:home'||action.startsWith('item_index:category:')||/^item_index:area(?::\d)?$/.test(action)) {
    const pending=Symbol('pending');let timer;
    const result=await Promise.race([work,new Promise(resolve=>{timer=setTimeout(()=>resolve(pending),options.initialResponseBudgetMs??1200);})]);
    clearTimeout(timer);
    if(result!==pending) {
      const callbackType=isPrivate?7:4;
      ctx.waitUntil(record({stage:'initial_response',callbackType}));
      return json({type:callbackType,data:isPrivate?result:{...result,flags:64}});
    }
  }
  ctx.waitUntil((async()=>{
    const deadline=Date.now()+25000,body=await work;
    try {
      const result=await patchItemIndexReply(i,body,{...options,replyTimeoutMs:Math.max(1000,Math.min(options.replyTimeoutMs??18000,deadline-Date.now()-5000))});
      await record({stage:result.emojiFallback?'delivered_without_emoji':'delivered',status:result.status,callbackType:isPrivate?6:5});
    }catch(error) {
      ctx.waitUntil(record({stage:'reply_failed',status:error.status,code:error.code,paths:error.paths||[]}));
      // Resolve a deferred spinner with a simple retry message when Discord
      // rejects a rich payload. This fallback has its own small, bounded budget.
      try {
        const result=await patchItemIndexReply(i,indexFailurePayload(),{...options,replyTimeoutMs:Math.max(1000,Math.min(5000,deadline-Date.now())),maxReplyAttempts:2});
        await record({stage:'failure_notice_delivered',status:result.status});
      }catch(last){await record({stage:'failure_notice_failed',status:last.status,code:last.code,paths:last.paths||[]});}
    }
  })());
  return json(isPrivate?{type:6}:{type:5,data:{flags:64}});
}

export async function itemIndexInteractionPayload(i,env,options={}) {
  const readManifest=options.readManifest || readItemIndexBrowsingManifest, readArea=options.readArea || readItemIndexArea;
  const manifest=await readManifest(env);
  if(!manifest)return {content:'The wiki index is being prepared. Please try again shortly.',embeds:[],components:[],allowed_mentions:{parse:[]}};
  const uiOptions={checkedAt:manifest.checkedAt,lastError:manifest.lastError,chartBaseUrl:INDEX_PUBLIC_ORIGIN};
  const id=String(i.data?.custom_id || '');
  let body;
  if(id==='item_index:home') body=buildIndexLanding(manifest,uiOptions);
  else if(id.startsWith('item_index:category:')) {
    const match=/^item_index:category:([a-z]+)(?::(\d{1,4}))?$/.exec(id);
    if(!match)throw Error('Invalid index category');
    body=buildIndexCategory(manifest,match[1],{...uiOptions,categoryPage:Number(match[2] || 0)});
  }
  else {
    let areaId,page=0;
    if(/^item_index:area(?::\d)?$/.test(id)) areaId=String(i.data?.values?.[0] || '');
    else {
      const match=/^item_index:page:([^:]{1,80}):(\d{1,5})$/.exec(id);
      if(!match)throw Error('Invalid index action');
      areaId=match[1]; page=Number(match[2]);
    }
    const section=manifest.sections?.find(section=>section.id===areaId);
    if(!section)throw Error('Unknown index area');
    // The directory already contains the count and complete-table URL. Keep
    // older manifests usable without loading item rows for current selections.
    const itemCount=Number(section.count??section.itemCount??section.total??section.items?.length);
    const area=Number.isFinite(itemCount)&&itemCount>0?{...section,count:itemCount}:await readArea(env,areaId,manifest.snapshot_id);
    if(!area||!(Number(area.count)>0||area.items?.length))throw Error('Missing index area');
    body=buildIndexPage(manifest,area,page,uiOptions);
  }
  return {...body,content:body.content || '',allowed_mentions:{parse:[]}};
}

export async function handleItemIndexPublicRequest(req,env,ctx,options={}) {
  const url=new URL(req.url);
  if(req.method!=='GET')return new Response('Method not allowed',{status:405,headers:{allow:'GET'}});
  const readManifest=options.readManifest || readItemIndex, readArea=options.readArea || readItemIndexArea;
  if(url.pathname==='/item-index/status') {
    const manifest=await readManifest(env);
    return json(manifest?{ok:true,collections:manifest.sections.length,items:manifest.totalItems,snapshot:manifest.snapshot_id,
      checkedAt:manifest.checkedAt,source:manifest.sourceURL,stale:!!manifest.lastError}:{ok:false,preparing:true},manifest?200:503);
  }
  const match=/^\/item-index\/chart\/([a-zA-Z0-9_-]{8,80})\/([^/]{1,240})\/(\d{1,5})\.png$/.exec(url.pathname);
  if(!match)return new Response('Not found',{status:404});
  let areaId;try{areaId=decodeURIComponent(match[2]);}catch{return new Response('Not found',{status:404});}
  const snapshotId=match[1], page=Number(match[3]);
  const cache=options.cache ?? globalThis.caches?.default;
  const cacheKey=new Request(`${url.origin}${url.pathname}`);
  const cached=await cache?.match(cacheKey);if(cached)return cached;
  const manifest=await readManifest(env);
  if(!manifest)return new Response('Index page has changed. Reopen the area picker.',{status:404,headers:{'cache-control':'no-store'}});
  const area=await readArea(env,areaId,snapshotId);
  if(!area?.items?.length || page>=Math.ceil(area.items.length/PAGE_SIZE))return new Response('Not found',{status:404});
  try {
    const render=options.render || (await import('./item-index-renderer.mjs')).renderItemIndexChart;
    const result=await render(area,page,{manifest,revision:area.sourceRevision ?? manifest.revision});
    const response=new Response(result.png,{headers:{'content-type':'image/png','cache-control':result.failedImages?'public, max-age=60':'public, max-age=86400','x-content-type-options':'nosniff'}});
    if(cache)ctx.waitUntil(cache.put(cacheKey,response.clone()).catch(()=>{}));
    return response;
  } catch(error) {
    console.error('item index chart',error?.name || 'Error');
    return new Response('Chart temporarily unavailable',{status:503,headers:{'cache-control':'no-store'}});
  }
}
