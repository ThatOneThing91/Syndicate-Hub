import { parseWikiResponse, catalogValidationError } from './wiki-parser.mjs';
import { maintainItemIndex, readItemIndex, readItemIndexArea } from './item-index-service.mjs';
import { buildIndexLanding, buildIndexCategory, buildIndexPage } from './item-index-ui.mjs';

export const INDEX_PUBLIC_ORIGIN = 'https://syndicate-discord.loganmatthewsmall.workers.dev';
const PAGE_SIZE = 6;
const json = (body,status=200) => new Response(JSON.stringify(body),{status,headers:{'content-type':'application/json','cache-control':'no-store'}});

export function maintainItemIndexFeature(env,options) {
  return maintainItemIndex(env,{...options,parseCatalog:parseWikiResponse,validateCatalog:catalogValidationError,
    buildLanding:buildIndexLanding,chartBaseUrl:INDEX_PUBLIC_ORIGIN});
}

// Acknowledge first. Each member's navigation edits their private response only.
export function handleItemIndexInteraction(i,env,ctx,options={}) {
  const isPrivate = !!(Number(i.message?.flags || 0) & 64);
  ctx.waitUntil((async()=>{
    let body;
    try {
      body = await itemIndexInteractionPayload(i,env,options);
    } catch(error) {
      console.error('item index browse',error?.name || 'Error');
      body = {content:'The item index could not load this page. Please select an area from the main panel again.',embeds:[],components:[],allowed_mentions:{parse:[]}};
    }
    await patchItemIndexReply(i,body,options);
  })().catch(error=>console.error('item index reply',error?.name || 'Error')));
  return json(isPrivate ? {type:6} : {type:5,data:{flags:64}});
}

export async function itemIndexInteractionPayload(i,env,options={}) {
  const readManifest=options.readManifest || readItemIndex, readArea=options.readArea || readItemIndexArea;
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
    if(!manifest.sections?.some(section=>section.id===areaId))throw Error('Unknown index area');
    const area=await readArea(env,areaId,manifest.snapshot_id);
    if(!area?.items?.length)throw Error('Missing index area');
    body=buildIndexPage(manifest,area,page,uiOptions);
  }
  return {...body,content:body.content || '',allowed_mentions:{parse:[]}};
}

export async function patchItemIndexReply(i,body,{applicationId,fetchImpl=fetch}={}) {
  if(!/^\d{15,22}$/.test(String(applicationId || '')) || !i.token)throw Error('Missing interaction context');
  const endpoint=`https://discord.com/api/v10/webhooks/${applicationId}/${encodeURIComponent(i.token)}/messages/@original`;
  const deadline=Date.now()+22000;
  for(let attempt=0;attempt<4;attempt++) {
    let delay=300*2**attempt;
    try {
      const response=await fetchImpl(endpoint,{method:'PATCH',headers:{'content-type':'application/json'},
        body:JSON.stringify(body),signal:AbortSignal.timeout(Math.min(6000,Math.max(1,deadline-Date.now())))});
      if(response.ok)return;
      const detail=await response.json().catch(()=>({}));
      if(response.status===429)delay=Math.max(delay,Math.ceil(Number(detail.retry_after || 1)*1000));
      else if(!(response.status===404 && [10008,10015].includes(detail.code)) && response.status<500)throw Error(`Discord reply HTTP ${response.status}`);
    } catch(error) {
      if(String(error.message).startsWith('Discord reply HTTP') || attempt===3)throw error;
    }
    if(attempt===3 || Date.now()+delay>=deadline)throw Error('Discord reply retry limit');
    await new Promise(resolve=>setTimeout(resolve,delay));
  }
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
