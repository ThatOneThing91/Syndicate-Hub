import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {maintainItemIndexCategoryPanels,enrichItemIndexCategoryLinks} from '../src/item-index-directory.mjs';
const APP='1563150574805983252',PARENT='1584161793129848982';
function fixture(){
 const db=new DatabaseSync(':memory:'),prepare=(query,args=[])=>({bind(...v){return prepare(query,v)},async first(){return db.prepare(query).get(...args)||null},async all(){return{results:db.prepare(query).all(...args)}},async run(){return{meta:{changes:db.prepare(query).run(...args).changes}}}});
 const env={DB:{prepare}},messages=[],calls=[];let clock=Date.now(),lost=false;
 const manifest={channelId:PARENT,messageId:'1584161795499626518',checkedAt:'2026-12-20T10:00:00Z',totalItems:3,sections:[['Lost','Special Item Sources'],['Halloween','Limited Items'],['Pickle_Rain_Items','Admin Event Items']].map(([id,group],i)=>({id,name:id,group,count:1,threadStatus:'ready',threadId:String(700000000000000100n+BigInt(i))}))};
 const opts={manifest,applicationId:APP,now:()=>clock,discordApi:async(_env,path,method='GET',body)=>{
  calls.push({path,method,body});
  if(path.endsWith('/messages?limit=100'))return{status:200,data:structuredClone(messages)};
  if(path.endsWith('/messages')&&method==='POST'){
   const message={...structuredClone(body),id:String(700000000000000000n+BigInt(messages.length)),author:{id:APP}};messages.push(message);
   if(lost){lost=false;throw Error('Receipt lost after accept');}return{status:200,data:structuredClone(message)};
  }
  const message=messages.find(m=>path.endsWith('/'+m.id));if(!message)return{status:404,data:{}};
  if(method==='PATCH')Object.assign(message,structuredClone(body));return{status:200,data:structuredClone(message)};
 }};
 return{db,env,manifest,opts,messages,calls,lose(){lost=true},later(){clock+=61000}};
}
test('creates three verified category sections with native direct jumps and updates them in place',async()=>{
 const f=fixture();let r=await maintainItemIndexCategoryPanels(f.env,f.opts);assert.equal(r.error,undefined);assert.equal(f.messages.length,3);
 const m=await enrichItemIndexCategoryLinks(f.env,f.manifest);assert.equal(Object.keys(m.categoryLinks).length,4);
 for(const message of f.messages){assert.equal(message.components[0].components.length,4);for(const button of message.components[0].components){assert.equal(button.style,5);assert.match(button.url,/discord.com\/channels/);}}
 const count=f.calls.length;await maintainItemIndexCategoryPanels(f.env,f.opts);assert.equal(f.calls.length,count);
 f.manifest.sections[0].threadId='700000000000000555';await maintainItemIndexCategoryPanels(f.env,f.opts);assert.equal(f.messages.length,3);assert.match(JSON.stringify(f.messages.find(m=>m.embeds[0].title.includes('Special'))),/700000000000000555/);f.db.close();
});
test('lost creation receipt is adopted without another category message',async()=>{
 const f=fixture();f.lose();let r=await maintainItemIndexCategoryPanels(f.env,f.opts);assert.match(r.error,/Receipt lost/);assert.equal(f.messages.length,1);
 f.later();r=await maintainItemIndexCategoryPanels(f.env,f.opts);assert.equal(r.error,undefined);assert.equal(f.messages.length,3);assert.equal(f.calls.filter(c=>c.method==='POST').length,3);f.db.close();
});
