import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {validateItemIndexPayload,patchItemIndexReply,discordValidationPaths,recordItemIndexInteraction} from '../src/item-index-transport.mjs';
const app='1563150574805983252';
const payload={content:'Choose a collection',components:[{type:1,components:[{type:2,style:1,label:'Special Sources',emoji:{name:'✨'},custom_id:'item_index:category:special'}]}],allowed_mentions:{parse:[]}};
const request={token:'DO_NOT_RECORD_THIS_TOKEN',data:{custom_id:'item_index:category:special'}};

test('payload checks catch duplicate controls and oversized selectors before Discord rejects them',()=>{
 assert.equal(validateItemIndexPayload(payload),payload);
 assert.throws(()=>validateItemIndexPayload({...payload,components:[...payload.components,...payload.components]}),/custom_id/);
 const select={type:3,custom_id:'item_index:area:0',options:Array.from({length:26},(_,n)=>({label:'Area '+n,value:'area'+n}))};
 assert.throws(()=>validateItemIndexPayload({...payload,components:[{type:1,components:[select]}]}),/options/);
 select.options=[{label:'One',value:'same'},{label:'Two',value:'same'}];
 assert.throws(()=>validateItemIndexPayload({...payload,components:[{type:1,components:[select]}]}),/value/);
});

test('Discord validation failure reports status/code/schema path and never its raw text',async()=>{
 const errors={components:{0:{components:{0:{label:{_errors:[{code:'BASE_TYPE_MAX_LENGTH',message:'secret validation content DO_NOT_RECORD_THIS_TOKEN'}]}}}}}};
 assert.deepEqual(discordValidationPaths(errors),['components.0.components.0.label']);
 await assert.rejects(()=>patchItemIndexReply(request,payload,{applicationId:app,fetchImpl:async()=>new Response(JSON.stringify({code:50035,message:'DO_NOT_RECORD_THIS_TOKEN',errors}),{status:400})}),error=>{
   assert.equal(error.status,400);assert.equal(error.code,50035);assert.deepEqual(error.paths,['components.0.components.0.label']);assert.doesNotMatch(error.message,/DO_NOT_RECORD/);return true;
 });
});

test('a Discord-rejected component emoji retries the same view without emojis once',async()=>{
 const bodies=[];
 const result=await patchItemIndexReply(request,payload,{applicationId:app,fetchImpl:async(url,options)=>{
  bodies.push(JSON.parse(options.body));
  if(bodies.length===1)return new Response(JSON.stringify({code:50035,errors:{components:{0:{components:{0:{emoji:{name:{_errors:[{code:'BUTTON_COMPONENT_INVALID_EMOJI',message:'Invalid emoji'}]}}}}}}}}),{status:400});
  return new Response('{}');
 }});
 assert.equal(result.emojiFallback,true);assert.equal(bodies.length,2);
 assert.equal(bodies[1].components[0].components[0].emoji,undefined);
 assert.equal(bodies[1].components[0].components[0].custom_id,'item_index:category:special');
 assert.deepEqual(bodies[1].allowed_mentions,{parse:[]});
});

test('registration race retries a missing original response then confirms delivery',async()=>{
 let calls=0;
 const result=await patchItemIndexReply(request,payload,{applicationId:app,fetchImpl:async()=>++calls===1?new Response(JSON.stringify({code:10008}),{status:404}):new Response('{}')});
 assert.equal(calls,2);assert.equal(result.status,200);
});

test('D1 diagnostics retain actionable metadata without tokens or raw errors',async()=>{
 const sql=new DatabaseSync(':memory:');
 const prepare=(query,values=[])=>({bind(...next){return prepare(query,next);},async run(){return sql.prepare(query).run(...values);}});
 await recordItemIndexInteraction({DB:{prepare}},request,{stage:'reply_failed',status:400,code:50035,paths:['components.0.components.0.label','https://secret.invalid/DO_NOT_RECORD_THIS_TOKEN'],message:request.token});
 const result=sql.prepare('SELECT * FROM item_index_interactions').get();
 assert.equal(result.http_status,400);assert.equal(result.discord_code,50035);
 assert.equal(result.action,'item_index:category:special');assert.deepEqual(JSON.parse(result.error_paths),['components.0.components.0.label']);
 assert.doesNotMatch(JSON.stringify(result),/DO_NOT_RECORD_THIS_TOKEN/);sql.close();
});
