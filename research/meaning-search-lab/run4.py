import sys, asyncio, time
sys.path.insert(0, sys.argv[1])  # repo checkout with app/ and .env
from exp import *
import run2  # reuses client, SCHEMA, rr, ntags, evaluate output above
from app.enrichment.taxonomy import TAG_DEFINITIONS
client, SCHEMA, rr, parsed_tags = run2.client, run2.SCHEMA, run2.rr, run2.parsed_tags

SYS2 = run2.SYSTEM + "\nThis app reads some searches by fixed rules. When a rule below covers the search, follow it over your own reading:\n{rules}"

async def judge2(model, Q, keys, effort):
    tags = sorted(parsed_tags[Q["q"]])
    system = SYS2.format(rules="\n".join(f"- {TAG_DEFINITIONS[t]}" for t in tags) or "- (none)")
    key = ck("judge2", model, effort, Q["q"], keys, system)
    if key not in cache:
        listing = "\n".join(f"[{i}] {by_key[k]['canonical_card_text']}" for i, k in enumerate(keys))
        t = time.time()
        msg = await client.messages.create(model=model, max_tokens=16000, system=system,
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": f"Search: {Q['q']}\n\nCards:\n{listing}\n\nGrade every card."}])
        g = {x["id"]: x["grade"] for x in json.loads(next(b.text for b in msg.content if b.type == "text"))["grades"]}
        cache[key] = {"g": {k: g.get(i, 0) for i, k in enumerate(keys)}, "usage": [msg.usage.input_tokens, msg.usage.output_tokens], "secs": time.time() - t}; save()
    return cache[key]

async def go(model, effort, topk):
    out = {}
    sem = asyncio.Semaphore(6)
    async def one(Q):
        r = rr(Q)
        keys = sorted(set(sorted(Q["pool"], key=lambda k: -r[k])[:topk]) | {k for k in Q["pool"] if run2.ntags(Q, k)}, key=lambda k: -r[k])
        async with sem:
            out[Q["q"]] = (await judge2(model, Q, keys, effort), r)
    await asyncio.gather(*[one(Q) for Q in QUERIES])
    return out

for model, effort in [("claude-haiku-5-5", "low"), ("claude-haiku-5-5", "medium")]:
    J = asyncio.run(go(model, effort, 30))
    u = [sum(v[0]["usage"][i] for v in J.values()) for i in (0, 1)]
    secs = sorted(v[0]["secs"] for v in J.values())
    print(f"   {model}/{effort}: ${(u[0]*0.10+u[1]*0.50)/1e6/len(J):.4f} per search, latency median {secs[len(secs)//2]:.1f}s max {secs[-1]:.1f}s")
    sc = lambda Q, J=J: {k: (J[Q['q']][0]['g'][k] + J[Q['q']][1][k]) if k in J[Q['q']][0]['g'] else J[Q['q']][1][k] - 1 for k in Q["pool"]}
    evaluate(f"L2  (rerank top30 + tag matches) -> {model}/{effort} + tag rules", sc)
    tp = fp = fn = 0
    for Q in QUERIES:
        g = J[Q["q"]][0]["g"]; hi = {k for k, v in g.items() if v >= 2}
        tp += len(hi & Q["pos"]); fn += len(Q["pos"] - hi); fp += len(hi - Q["pos"] - Q["ok"])
    print(f"   grade>=2 cutoff: precision {tp/(tp+fp):.2f} recall {tp/(tp+fn):.2f}")
