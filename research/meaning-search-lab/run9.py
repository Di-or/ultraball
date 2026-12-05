import sys, io, contextlib, re, math, asyncio
with contextlib.redirect_stdout(io.StringIO()):
    import run8
from run8 import *
import run2
client = run2.client

# sentence-level chunks of raw card wording (split "Then,", "If you do," etc. into their own pieces too)
def chunks_sent(c):
    out = []
    for t in chunks_canon(c):
        out += [s.strip() for s in re.split(r"(?<=[.)])\s+", t) if len(s.strip()) > 3]
    return out or [c["normalized_description"]]
CS = chunk_vecs(chunks_sent)
CA = {k: CC[k] + CS[k] for k in keys}
mx = lambda qv, d, k: max(cos(qv, v) for _, v in d[k])
ev("M2  chunks raw wording (per attack/ability)", lambda Q: {k: mx(allqv[Q["q"]], CC, k) for k in Q["pool"]})
ev("M2s chunks raw wording, per sentence", lambda Q: {k: mx(allqv[Q["q"]], CS, k) for k in Q["pool"]})
ev("M2a chunks raw wording, both sizes", lambda Q: {k: mx(allqv[Q["q"]], CA, k) for k in Q["pool"]})

# bigger query model
lqv = dict(zip([Q["q"] for Q in ALL], embed([Q["rw"] for Q in ALL], "voyage-4-large", "query")))
ev("    same, query embedded with voyage-4-large", lambda Q: {k: mx(lqv[Q["q"]], CC, k) for k in Q["pool"]})

# keyword match (BM25) on card wording, fused with chunks by rank
docs = {k: re.findall(r"[a-z]+", by_key[k]["canonical_card_text"].lower().split("\n", 1)[-1]) for k in keys}
N = len(docs); avg = sum(map(len, docs.values())) / N
df = {}
for d in docs.values():
    for w in set(d): df[w] = df.get(w, 0) + 1
STOP = set("a an the of to from your my their it its this that and or for in on with any all i me them they cards card pokemon pokémon".split())
def bm25(Q):
    qw = [w for w in re.findall(r"[a-z]+", (Q["q"] + " " + Q["rw"]).lower()) if w not in STOP]
    out = {}
    for k in Q["pool"]:
        d = docs[k]; s = 0
        for w in set(qw):
            f = d.count(w)
            if f: s += math.log(1 + (N - df[w] + .5) / (df[w] + .5)) * f * 2.2 / (f + 1.2 * (.25 + .75 * len(d) / avg))
        out[k] = s
    return out
def rrf(*scs):
    def f(Q):
        tot = {k: 0 for k in Q["pool"]}
        for sc in scs:
            s = sc(Q)
            for i, k in enumerate(sorted(Q["pool"], key=lambda k: -s[k])): tot[k] += 1 / (60 + i)
        return tot
    return f
chunk = lambda Q: {k: mx(allqv[Q["q"]], CC, k) for k in Q["pool"]}
ev("    keywords alone (BM25)", bm25)
ev("    chunks + keywords fused", rrf(chunk, bm25))

# LLM-written helpers: (a) a pretend card text for the search, (b) near-miss effects to push away
SCH = {"type": "object", "properties": {"card_text": {"type": "string"}, "near_misses": {"type": "array", "items": {"type": "string"}}}, "required": ["card_text", "near_misses"], "additionalProperties": False}
SYS = ("You help a Pokémon TCG card search. Given a player's search, write (1) card_text: one sentence of official-style card text for an effect that is exactly what they want, and "
       "(2) near_misses: 3 to 5 sentences of official-style card text for effects that sound similar but are NOT what they want (wrong player, wrong zone, opposite direction, or a different effect sharing the same words).")
async def helper(Q):
    key = ck("helper", Q["q"], SYS)
    if key not in cache:
        m = await client.messages.create(model="claude-haiku-5-5", max_tokens=4000, system=SYS,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCH}},
            messages=[{"role": "user", "content": f"Search: {Q['q']}"}])
        cache[key] = json.loads(next(b.text for b in m.content if b.type == "text")); save()
    return cache[key]
async def allh():
    sem = asyncio.Semaphore(8)
    async def one(Q):
        async with sem: return Q["q"], await helper(Q)
    return dict(await asyncio.gather(*[one(Q) for Q in ALL]))
H = asyncio.run(allh())
hv = dict(zip([Q["q"] for Q in ALL], embed([H[Q["q"]]["card_text"] for Q in ALL], "voyage-4-large", "document")))
ev("H   pretend card text as the query (doc-to-doc)", lambda Q: {k: mx(hv[Q["q"]], CC, k) for k in Q["pool"]})
ev("H2  pretend card text + rewritten query, best of both", lambda Q: {k: max(mx(hv[Q["q"]], CC, k), mx(allqv[Q["q"]], CC, k)) for k in Q["pool"]})
nm = [(Q["q"], t) for Q in ALL for t in H[Q["q"]]["near_misses"]]
nmv = {}
for (q, t), v in zip(nm, embed([t for _, t in nm], "voyage-4-large", "document")): nmv.setdefault(q, []).append(v)
def push(lam, base):
    def f(Q):
        b = base(Q)
        return {k: b[k] - lam * max(max(cos(a, v) for _, v in CC[k]) for a in nmv[Q["q"]]) for k in Q["pool"]}
    return f
for lam in (0.3, 0.5, 0.7):
    ev(f"N   chunks, minus {lam} x closeness to near-misses", push(lam, chunk))
for lam in (0.3, 0.5):
    ev(f"N2  H2, minus {lam} x closeness to near-misses", push(lam, lambda Q: {k: max(mx(hv[Q["q"]], CC, k), mx(allqv[Q["q"]], CC, k)) for k in Q["pool"]}))
for q in ["mill their deck", "switch my active pokemon", "get energy back from the discard pile"]:
    print("  e.g.", q, "->", H[q]["card_text"], "| near misses:", H[q]["near_misses"][:3])
