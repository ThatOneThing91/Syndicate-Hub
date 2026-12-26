import assert from "node:assert/strict";
import test from "node:test";
import {createHash, randomBytes} from "node:crypto";
import worker from "../PlotStudio/backup/worker.mjs";

const key = randomBytes(32).toString("hex");
const digest = b => createHash("sha256").update(b).digest("hex");
const storage = new Map();
const env = {UPLOAD_DIGEST:digest(key), SAVES:{
    get: async k => storage.get(k) || null,
    put: async (k,v) => storage.set(k,v),
    delete: async k => storage.delete(k),
    list: async ({prefix,limit}) => ({keys:[...storage.keys()].filter(k=>k.startsWith(prefix)).slice(0,limit).map(name=>({name}))}),
}};
const call = (path,token,body) => worker.fetch(new Request("https://local.test/"+path,{
    method:body===undefined?"GET":"POST",headers:{Authorization:"Bearer "+token,
        "Content-Length":String(Buffer.byteLength(body||""))},body}),env);
const blueprint = {format:"plotcopier-1",name:"17",parts:[{kind:"Item",cf:[0,1,2,1,0,0,0,1,0,0,0,1]}]};
const raw = JSON.stringify(blueprint);
test("only the private uploader may add a single valid save", async () => {
    assert.equal((await call("upload/17","guess",raw)).status,403);
    assert.equal((await call("queue",key)).status,403);
    assert.equal((await call("upload/17",key,"{}")).status,422);
    assert.equal((await call("upload/17",key,'{"format":"plotcopier-1","parts":[{"kind":"Wall","cf":[]}]}')).status,422);
    assert.ok((await call("upload/17%2Fmain",key,raw)).status>=400);
    assert.equal(storage.size,0);
    const r = await call("upload/17",key,raw);
    assert.equal(r.status,202);
    const file = "17-"+digest(raw).slice(0,32)+".json";
    assert.deepEqual(await r.json(),{file,state:"queued"});
    assert.equal(new TextDecoder().decode(storage.get("pending/"+file)),raw);
    await call("upload/17",key,raw);
    assert.equal(storage.size,1);
    assert.equal((await call("done/"+file,key,"")).status,403);
    assert.equal((await (await call("status/"+file,key)).json()).state,"pending");
    storage.set("done/"+file,"1");
    assert.equal((await (await call("upload/17",key,raw)).json()).state,"published");
});
test("only a signed Actions identity can read and acknowledge the queue", async () => {
    const {publicKey,privateKey}=await crypto.subtle.generateKey({
        name:"RSASSA-PKCS1-v1_5",modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"
    },true,["sign","verify"]);
    const jwk = await crypto.subtle.exportKey("jwk",publicKey);
    const old=globalThis.fetch;
    globalThis.fetch=async()=>Response.json({keys:[{...jwk,kid:"local"}]});
    const enc=x=>Buffer.from(JSON.stringify(x)).toString("base64url");
    const repo="ThatOneThing91/Syndicate-Hub",ref="refs/heads/main";
    async function mint(claims={}) {
        const payload=enc({alg:"RS256",kid:"local"})+"."+enc({
            iss:"https://token.actions.githubusercontent.com",repository_id:"1430686359",repository:repo,ref,
            workflow_ref:repo+"/.github/workflows/plot-saves.yml@"+ref,aud:"plotstudio-saves",
            nbf:Date.now()/1000-20,exp:Date.now()/1000+60,event_name:"schedule",...claims
        });
        const signature=await crypto.subtle.sign("RSASSA-PKCS1-v1_5",privateKey,Buffer.from(payload));
        return payload+"."+Buffer.from(signature).toString("base64url");
    }
    try {
        const token=await mint(),file="17-"+digest(raw).slice(0,32)+".json";
        storage.set("pending/"+file,Buffer.from(raw));
        for(const claims of [{aud:"other"},{ref:"refs/heads/test"},{workflow_ref:"other"},{exp:1},{event_name:"pull_request"}]){
            assert.equal((await call("queue",await mint(claims))).status,403);
        }
        assert.deepEqual(await (await call("queue",token)).json(),{files:[file]});
        assert.equal(await (await call("queue/"+file,token)).text(),raw);
        assert.equal((await call("done/"+file,token,"")).status,200);
        assert.equal(storage.has("pending/"+file),false);
    } finally {globalThis.fetch=old;}
});
