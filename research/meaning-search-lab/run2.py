import sys, asyncio
sys.argv = sys.argv[:2]
from exp import *
import anthropic

parsed_tags = {s["query"]: set(s["parsed_tags"]) for s in raw["searches"]["all_formats"]}
qv = dict(zip([Q["q"] for Q in QUERIES], embed([Q["rw"] for Q in QUERIES], "voyage-4", "query")))

def rr(Q):
    return dict(zip(Q["pool"], rerank(Q["rw"], [by_key[k]["normalized_description"] for k in Q["pool"]], "rerank-2.5")))

def ntags(Q, k):
    return len(parsed_tags[Q["q"]] & set(by_key[k]["tags"]))

evaluate("M0  embed (today's meaning-only)", lambda Q: {k: cos(qv[Q["q"]], by_key[k]["vec"]) for k in Q["pool"]})
evaluate("T0  old: tag overlap first, then embed", lambda Q: {k: ntags(Q, k) + cos(qv[Q["q"]], by_key[k]["vec"]) for k in Q["pool"]})
evaluate("M1  rerank-2.5 alone", rr)
for w in (0.1, 0.2, 0.3):
    evaluate(f"T1  rerank + {w} x parsed-tag match", lambda Q, w=w: {k: v + w * min(ntags(Q, k), 1) for k, v in rr(Q).items()})

# --- LLM judge (listwise, graded) as an upper bound / final-stage reranker
client = anthropic.AsyncAnthropic(api_key=env["CLAUDE_API_KEY"], default_headers={"anthropic-workspace-id": env["CLAUDE_WORKSPACE_ID"]})
SYSTEM = (
    "You judge search results for a Pokémon TCG deckbuilder. The player typed a search describing what a card should do. "
    "For each card, grade how well the card's own effect does what the player asked:\n"
    "3 = a card the player is looking for: one of its effects does exactly this.\n"
    "2 = does it, but only partly or with a notable condition.\n"
    "1 = related but not it (e.g. same words, different target, zone, or player).\n"
    "0 = unrelated.\n"
    "Judge by the effect, not by shared words. Mind whose cards are affected (yours or the opponent's) and which zone (deck, hand, discard pile, Bench, Active)."
)
SCHEMA = {"type": "object", "properties": {"grades": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "integer"}, "grade": {"type": "integer", "enum": [0, 1, 2, 3]}}, "required": ["id", "grade"], "additionalProperties": False}}}, "required": ["grades"], "additionalProperties": False}

async def judge(model, Q, keys):
    key = ck("judge", model, Q["q"], keys, SYSTEM)
    if key in cache:
        return cache[key]
    listing = "\n".join(f"[{i}] {by_key[k]['canonical_card_text']}" for i, k in enumerate(keys))
    msg = await client.messages.create(
        model=model, max_tokens=16000, system=SYSTEM,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": f"Search: {Q['q']}\n\nCards:\n{listing}\n\nGrade every card."}],
    )
    text = next(b.text for b in msg.content if b.type == "text")
    g = {x["id"]: x["grade"] for x in json.loads(text)["grades"]}
    out = {k: g.get(i, 0) for i, k in enumerate(keys)}
    cache[key] = {"g": out, "usage": [msg.usage.input_tokens, msg.usage.output_tokens]}; save()
    return cache[key]

async def run_judge(model, topk):
    res = {}
    async def one(Q):
        r = rr(Q)
        keys = sorted(Q["pool"], key=lambda k: -r[k])[:topk]
        res[Q["q"]] = (await judge(model, Q, keys)), r
    await asyncio.gather(*[one(Q) for Q in QUERIES])
    return res

for model, topk in [("claude-haiku-5-5", 30)]:
    t = time.time()
    J = asyncio.run(run_judge(model, topk))
    tok = [sum(v[0]["usage"][i] for v in J.values()) for i in (0, 1)]
    print(f"   {model}: {tok[0]} in / {tok[1]} out tokens over {len(J)} queries, {time.time()-t:.0f}s wall (cached runs ~0)")
    # grade first, rerank score as tie-break; cards outside top-k keep their rerank score below everything judged
    def sc(Q, J=J):
        g, r = J[Q["q"]]
        return {k: (g[0]["g"][k] + r[k] if k in g[0]["g"] else r[k] - 1) for k in Q["pool"]} if False else {k: ((g["g"][k] + r[k]) if k in g["g"] else r[k] - 1) for k in Q["pool"]}
    evaluate(f"L1  rerank top{topk} -> {model} grade", sc, verbose=True)
    # tiers from grades: how many wanted cards graded >=2, how many wrong cards graded >=2
    tp = fp = fn = 0
    for Q in QUERIES:
        g = J[Q["q"]][0]["g"]
        hi = {k for k, v in g.items() if v >= 2}
        tp += len(hi & Q["pos"]); fn += len(Q["pos"] - hi); fp += len(hi - Q["pos"] - Q["ok"])
    print(f"   grade>=2 as the cutoff: precision {tp/(tp+fp):.2f} recall {tp/(tp+fn):.2f}")
