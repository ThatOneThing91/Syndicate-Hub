// One-way handoff. This worker never has access to a GitHub write credential.
const repo = "ThatOneThing91/Syndicate-Hub";
const issuer = "https://token.actions.githubusercontent.com";
const encoder = new TextEncoder();
const fileName = /^[A-Za-z0-9_-]{1,58}-[a-f0-9]{32}\.json$/;
const maxBytes = 8 * 1024 * 1024;
const kinds = new Set(["Item", "Wall", "Roof", "Floor", "UnknownOpening"]);
const reply = (status, body) => Response.json(body, {status, headers: {"Cache-Control":"no-store"}});
const deny = () => reply(403, {error:"unauthorized"});
const decode = value => Uint8Array.from(atob(value.replace(/-/g,"+").replace(/_/g,"/")), c => c.charCodeAt(0));
async function digest(bytes) {
    const hash = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,"0")).join("");
}

async function authorizedWorkflow(token) {
    try {
        const parts = token.split(".");
        if (parts.length !== 3 || token.length > 20000) return false;
        const parse = b => JSON.parse(new TextDecoder().decode(decode(b)));
        const h = parse(parts[0]), c = parse(parts[1]), now = Date.now()/1000;
        if (h.alg !== "RS256" || typeof h.kid !== "string" || c.iss !== issuer ||
            c.aud !== "plotstudio-saves" || String(c.repository_id) !== "1430686359" ||
            c.repository !== repo || c.ref !== "refs/heads/main" ||
            c.workflow_ref !== repo + "/.github/workflows/plot-saves.yml@refs/heads/main" ||
            !["push","schedule","workflow_dispatch"].includes(c.event_name) ||
            !Number.isFinite(c.exp) || c.exp <= now || !Number.isFinite(c.nbf) || c.nbf > now+30) return false;
        const keys = await fetch(issuer+"/.well-known/jwks", {redirect:"error", signal:AbortSignal.timeout(5000)});
        if (!keys.ok) return false;
        const jwk = (await keys.json()).keys.find(k => k.kid === h.kid && k.kty === "RSA");
        if (!jwk) return false;
        const key = await crypto.subtle.importKey("jwk", jwk,
            {name:"RSASSA-PKCS1-v1_5", hash:"SHA-256"}, false, ["verify"]);
        return await crypto.subtle.verify("RSASSA-PKCS1-v1_5",key,decode(parts[2]),
            encoder.encode(parts[0]+"."+parts[1]));
    } catch { return false; }
}

function valid(bytes) {
    try {
        const b = JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
        return b.format === "plotcopier-1" && Array.isArray(b.parts) &&
            b.parts.length >= 1 && b.parts.length <= 12000 &&
            b.parts.every(p => p && kinds.has(p.kind) && Array.isArray(p.cf) &&
                p.cf.length === 12 && p.cf.every(Number.isFinite));
    } catch { return false; }
}

async function handle(req,env) {
    const path = new URL(req.url).pathname;
    const token = (req.headers.get("Authorization") || "").match(/^Bearer ([^ ]+)$/)?.[1];
    if (!token) return deny();
    const kv = env.SAVES;
    const upload = path.match(/^\/upload\/([A-Za-z0-9_-]{1,58})$/);
    const status = path.startsWith("/status/") && path.slice(8);
    if (upload || status) {
        // A private loader may only submit blueprints and check their receipts.
        if (!/^[a-f0-9]{64}$/.test(token) || await digest(encoder.encode(token)) !== env.UPLOAD_DIGEST) return deny();
        if (status && req.method === "GET" && fileName.test(status)) {
            const done = await kv.get("done/"+status);
            return reply(200,{file:status,state:done ? "published" : "pending"});
        }
        if (req.method !== "POST" || !upload) return reply(400,{error:"invalid request"});
        const length = Number(req.headers.get("Content-Length"));
        if (!length || length > maxBytes) return reply(413,{error:"size"});
        const body = await req.arrayBuffer();
        if (body.byteLength !== length || body.byteLength > maxBytes || !valid(body)) return reply(422,{error:"invalid save"});
        const file = upload[1]+"-"+(await digest(body)).slice(0,32)+".json";
        if (await kv.get("done/"+file)) return reply(200,{file,state:"published"});
        const key = "pending/"+file;
        if (!await kv.get(key,"stream")) {
            if ((await kv.list({prefix:"pending/",limit:32})).keys.length >= 32) return reply(429,{error:"queue full"});
            await kv.put(key,body,{expirationTtl:7*86400});
        }
        return reply(202,{file,state:"queued"});
    }
    if (!await authorizedWorkflow(token)) return deny();
    if (req.method === "GET" && path === "/queue") {
        const list = await kv.list({prefix:"pending/", limit:8});
        return reply(200,{files:list.keys.map(k => k.name.slice(8)).filter(name => fileName.test(name))});
    }
    const file = path.slice(path.lastIndexOf("/")+1);
    if (!fileName.test(file)) return reply(400,{error:"invalid file"});
    if (req.method === "GET" && path === "/queue/"+file) {
        const stream = await kv.get("pending/"+file,"stream");
        return stream ? new Response(stream,{headers:{"Content-Type":"application/json","Cache-Control":"no-store"}})
            : reply(404,{error:"unavailable"});
    }
    if (req.method === "POST" && path === "/done/"+file) {
        await kv.put("done/"+file,"1",{expirationTtl:30*86400});
        await kv.delete("pending/"+file);
        return reply(200,{ok:true});
    }
    return reply(404,{error:"unknown request"});
}

export default {
    async fetch(req,env) {
        try { return await handle(req,env); }
        catch { return reply(503,{error:"temporarily unavailable"}); }
    }
};
