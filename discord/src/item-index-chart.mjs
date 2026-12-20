/** Exact-data SVG/PNG chart renderer. No network access outside wiki image CDN. */
import {INDEX_RARITY_COLORS,INDEX_PAGE_SIZE,indexPageItems,normalizeIndexPage,indexPageCount} from './item-index-ui.mjs';
export const INDEX_CHART_WIDTH=1200,INDEX_CHART_HEIGHT=964;
export const CHART_PAGE_SIZE=INDEX_PAGE_SIZE;
export const INDEX_IMAGE_LIMIT=1024*1024;
const xml=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
function lines(value,width,max=3){const words=String(value||'').split(/\s+/),out=[];let line='';for(const word of words){if(line&&(line+' '+word).length>width){out.push(line);line=word;}else line+=(line?' ':'')+word;}if(line)out.push(line);if(out.length>max){out.length=max;out[max-1]=out[max-1].slice(0,width-1)+'…';}return out;}
const t=(x,y,s,size=20,color='#f3f1ff',weight=400,anchor='start')=>'<text x="'+x+'" y="'+y+'" fill="'+color+'" font-family="Inter" font-weight="'+weight+'" font-size="'+size+'" text-anchor="'+anchor+'">'+xml(s)+'</text>';
function boxIcon(x,y){return '<g transform="translate('+x+' '+y+')" stroke="#77678b" stroke-width="3" fill="none"><path d="M0 18L32 0L64 18L32 36Z M0 18V54L32 72L64 54V18 M32 36V72 M16 9L48 27"/></g>';}
export function buildIndexChartSVG(area,page=0,{images=new Map(),revision=''}={}){
 const p=normalizeIndexPage(area,page),items=indexPageItems(area,p),start=p*INDEX_PAGE_SIZE;
 let s='<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1200" height="964" viewBox="0 0 1200 964"><defs><linearGradient id="bg" x2="1" y2="1"><stop stop-color="#1a112b"/><stop offset="1" stop-color="#0d101b"/></linearGradient><linearGradient id="card" x2="0" y2="1"><stop stop-color="#252139"/><stop offset="1" stop-color="#181725"/></linearGradient></defs><rect width="1200" height="964" rx="24" fill="url(#bg)"/><rect x="0" y="0" width="1200" height="7" fill="#a982ff"/>';
 s+=t(34,40,'SYNDICATE HUB  /  STORAGE HUNTERS',15,'#be9dff',700)+t(34,84,area.name,34,'#ffffff',700)+t(1166,44,'ITEM INDEX',13,'#c3b9d5',700,'end')+t(1166,80,'PAGE '+(p+1)+' / '+indexPageCount(area),20,'#f2edff',700,'end');
 s+=t(34,113,area.group+' · Wiki collection order',15,'#ada4bd')+t(1166,113,(items.length?start+1:0)+'–'+(start+items.length)+' OF '+area.items.length+' ITEMS',14,'#ada4bd',400,'end');
 for(let k=0;k<items.length;k++){
  const item=items[k],x=34+(k%3)*386,y=139+Math.floor(k/3)*379,color=INDEX_RARITY_COLORS[item.rarity]||'#b0a6c7',img=images.get(item.imageURL);
  s+='<rect x="'+x+'" y="'+y+'" width="360" height="355" rx="16" fill="url(#card)" stroke="'+color+'" stroke-opacity=".45"/><rect x="'+(x+1)+'" y="'+(y+1)+'" width="358" height="5" rx="3" fill="'+color+'"/>';
  s+=t(x+18,y+30,String(start+k+1).padStart(3,'0'),12,'#a7a0b8',700)+t(x+342,y+30,String(item.rarity||'unknown').toUpperCase(),12,color,700,'end');
  s+='<rect x="'+(x+20)+'" y="'+(y+46)+'" width="320" height="164" rx="12" fill="#13121e" fill-opacity=".65"/>';
  if(img)s+='<image x="'+(x+96)+'" y="'+(y+50)+'" width="168" height="154" preserveAspectRatio="xMidYMid meet" xlink:href="'+xml(img)+'"/>';
  else s+=boxIcon(x+148,y+85)+t(x+180,y+187,'Image unavailable',12,'#8f849f',400,'middle');
  const nameLines=lines(item.name,26,3),nameStart=y+245-(nameLines.length===3?6:0);
  nameLines.forEach((line,n)=>s+=t(x+180,nameStart+n*25,line,21,'#f6f3ff',700,'middle'));
  const value=String(item.value||'Value not listed');
  s+=t(x+180,y+329,value.length>31?value.slice(0,30)+'…':value,value.length>23?18:24,color,700,'middle');
 }
 s+='<line x1="34" y1="918" x2="1166" y2="918" stroke="#383044"/>'+t(34,945,'SOURCE: STORAGE HUNTERS WIKI CONTRIBUTORS · CC BY-SA',12,'#aaa0bb')+t(1166,945,'WIKI REVISION '+revision,12,'#aaa0bb',400,'end')+'</svg>';
 return s;
}
export function isAllowedIndexImage(value){try{const u=new URL(value);return u.protocol==='https:'&&u.hostname==='static.wikia.nocookie.net'&&!u.username&&!u.password&&(!u.port||u.port==='443')&&u.pathname.startsWith('/storagehunters/images/');}catch{return false;}}
function pngDimensions(bytes){if(bytes.length<24||bytes[0]!==137||bytes[1]!==80||bytes[2]!==78||bytes[3]!==71)return null;const d=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);return {width:d.getUint32(16),height:d.getUint32(20)};}
async function boundedBytes(response,limit){if(Number(response.headers.get('content-length'))>limit)throw Error('Image too large');if(!response.body)throw Error('Image body missing');const reader=response.body.getReader(),chunks=[];let size=0;try{for(;;){const part=await reader.read();if(part.done)break;size+=part.value.length;if(size>limit)throw Error('Image too large');chunks.push(part.value);}}catch(e){await reader.cancel().catch(()=>{});throw e;}const out=new Uint8Array(size);let at=0;for(const chunk of chunks){out.set(chunk,at);at+=chunk.length;}return out;}
function base64(bytes){let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));return btoa(binary);}
export async function loadIndexImage(url,{fetchImpl=fetch,timeoutMs=3500}={}){
 if(!isAllowedIndexImage(url))return null;
 const requestURL=new URL(url);requestURL.searchParams.set('format','png');requestURL.pathname=requestURL.pathname.replace(/\/scale-to-width-down\/\d+/, '/scale-to-width-down/240');
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeoutMs);
 try{const r=await fetchImpl(requestURL.href,{redirect:'manual',signal:controller.signal,headers:{Accept:'image/png'},cf:{cacheTtl:86400,cacheEverything:true}});if(!r.ok||!/^image\/png(?:;|$)/i.test(r.headers.get('content-type')||''))return null;const bytes=await boundedBytes(r,INDEX_IMAGE_LIMIT),d=pngDimensions(bytes);if(!d||d.width<1||d.height<1||d.width>2048||d.height>2048||d.width*d.height>1048576)return null;return 'data:image/png;base64,'+base64(bytes);}catch{return null;}finally{clearTimeout(timer);}
}
export async function renderIndexChart(area,page,{Resvg,fontBytes,fetchImpl=fetch,revision=''}={}){
 const items=indexPageItems(area,page),urls=[...new Set(items.map(i=>i.imageURL).filter(Boolean))];
 const fetched=await Promise.all(urls.map(async url=>[url,await loadIndexImage(url,{fetchImpl})]));
 const images=new Map(fetched.filter(([,data])=>data)),svg=buildIndexChartSVG(area,page,{images,revision});
 const fontBuffers=Array.isArray(fontBytes)?fontBytes:[fontBytes];
 const renderer=new Resvg(svg,{font:{fontBuffers:fontBuffers.map(b=>b instanceof Uint8Array?b:new Uint8Array(b)),defaultFontFamily:'Inter'},fitTo:{mode:'original'}});
 try{const image=renderer.render();try{return {png:image.asPng(),failedImages:fetched.filter(([,data])=>!data).length};}finally{image.free();}}finally{renderer.free();}
}
