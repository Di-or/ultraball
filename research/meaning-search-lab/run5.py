import sys, asyncio, time, io, contextlib
sys.path.insert(0, sys.argv[1])  # repo checkout with app/ and .env
with contextlib.redirect_stdout(io.StringIO()):
    import run2
from exp import *
from app.enrichment.taxonomy import TAG_DEFINITIONS
with contextlib.redirect_stdout(io.StringIO()):
    import run4  # judge2 (cached for tagged queries)
for Q in QUERIES: Q['tags'] = set(run2.parsed_tags[Q['q']])

name2key = {}
for c in cards: name2key.setdefault(c["name"], c["dedupe_key"])
UP = json.loads((S / "untagged_parse.json").read_text(encoding="utf-8"))
UQ = []
for q in json.loads((S / "untagged.json").read_text(encoding="utf-8")):
    p = UP[q["query"]]
    pool = gated(p["filters"])
    UQ.append(dict(q=q["query"], group=q["group"], rw=p["rw"], tags=set(p["tags"]), pool=pool,
                   pos={name2key[n] for n in q["want"]} & set(pool), ok={name2key[n] for n in q["ok"]}))
for Q in UQ: run2.parsed_tags[Q["q"]] = Q["tags"]
uqv = dict(zip([Q["q"] for Q in UQ], embed([Q["rw"] for Q in UQ], "voyage-4", "query")))
allqv = {**run2.qv, **uqv}

def m0(Q): return {k: cos(allqv[Q["q"]], by_key[k]["vec"]) for k in Q["pool"]}
def m1(Q): return dict(zip(Q["pool"], rerank(Q["rw"], [by_key[k]["normalized_description"] for k in Q["pool"]], "rerank-2.5")))
def m1c(Q): return dict(zip(Q["pool"], rerank(Q["rw"], [by_key[k]["canonical_card_text"] for k in Q["pool"]], "rerank-2.5")))
def t1(Q): return {k: v + 0.3 * min(len(Q["tags"] & set(by_key[k]["tags"])), 1) for k, v in m1(Q).items()}
J = {}
async def judge_all(Qs):
    sem = asyncio.Semaphore(6)
    async def one(Q):
        r = m1(Q)
        keys = sorted(set(sorted(Q["pool"], key=lambda k: -r[k])[:30]) | {k for k in Q["pool"] if Q["tags"] & set(by_key[k]["tags"])}, key=lambda k: -r[k])
        async with sem:
            J[Q["q"]] = (await run4.judge2("claude-haiku-5-5", Q, keys, "medium"))["g"], r
    await asyncio.gather(*[one(Q) for Q in Qs])
asyncio.run(judge_all(QUERIES + UQ))
def l2(Q):
    g, r = J[Q["q"]]
    return {k: (g[k] + r[k]) if k in g else r[k] - 1 for k in Q["pool"]}

def labelled(Qs, f):
    out = []
    for Q in Qs:
        s = f(Q)
        out.append((Q, s, [s[k] for k in Q["pos"]], [s[k] for k in Q["pool"] if k not in Q["pos"] and k not in Q["ok"]]))
    return out

def best_cut(rows):
    pooled = sorted([(x, 1) for _, _, p, _ in rows for x in p] + [(x, 0) for _, _, _, n in rows for x in n], key=lambda t: -t[0])
    P = sum(l for _, l in pooled); tp = fp = 0; best = (0, None)
    for s, l in pooled:
        tp += l; fp += 1 - l
        f1 = 2 * tp / (tp + fp + P)
        if f1 > best[0]: best = (f1, s)
    return best[1]

def at_cut(rows, cut):
    tp = sum(x >= cut for _, _, p, _ in rows for x in p); P = sum(len(p) for _, _, p, _ in rows)
    fp = sum(x >= cut for _, _, _, n in rows for x in n)
    return tp, P, fp

print(f"{'method':38s} {'group':9s} perfect  cutoff(from tagged)  found  wrong-above-cutoff  median margin")
for name, f in [("M0 meaning-only (today)", m0), ("M1 rerank on description", m1), ("M1c rerank on card text", m1c), ("T1 rerank + tag bonus", t1), ("L2 rerank -> Haiku judge", l2)]:
    cut = best_cut(labelled(QUERIES, f))
    for grp in ("tagged", "untagged", "finer"):
        Qs = QUERIES if grp == "tagged" else [Q for Q in UQ if Q["group"] == grp]
        rows = labelled(Qs, f)
        perfect = sum(min(p) > max(n) for _, _, p, n in rows)
        tp, P, fp = at_cut(rows, cut)
        margins = sorted(min(p) - max(n) for _, _, p, n in rows)
        print(f"{name:38s} {grp:9s} {perfect:2d}/{len(rows):2d}   {cut:8.3f}           {tp:2d}/{P:2d}   {fp:3d}                {margins[len(margins)//2]:+.3f}")
    print()

# per-query detail for the untagged/finer sets
for name, f in [("M0", m0), ("M1", m1), ("T1", t1), ("L2", l2)]:
    print("==", name)
    for Q, s, p, n in labelled(UQ, f):
        ranked = sorted([k for k in Q["pool"] if k not in Q["ok"]], key=lambda k: -s[k])
        posr = sorted(ranked.index(k) + 1 for k in Q["pos"])
        topwrong = max((k for k in ranked if k not in Q["pos"]), key=s.get)
        print(f"   {'OK ' if min(p) > max(n) else '   '}{Q['q'][:48]:48s} real at ranks {posr}  lowest real {min(p):.2f} vs top wrong {max(n):.2f} ({by_key[topwrong]['name']})")

print("\n== Haiku grades (the tiers): real vs wrong, cards it saw")
from collections import Counter
for grp in ("tagged", "untagged", "finer"):
    Qs = QUERIES if grp == "tagged" else [Q for Q in UQ if Q["group"] == grp]
    real, wrong, okc = Counter(), Counter(), Counter()
    unseen = 0
    for Q in Qs:
        g = J[Q["q"]][0]
        for k in Q["pos"]:
            if k in g: real[g[k]] += 1
            else: unseen += 1
        for k in Q["pool"]:
            if k in g and k not in Q["pos"]:
                (okc if k in Q["ok"] else wrong)[g[k]] += 1
    print(f"   {grp:9s} real: 3={real[3]} 2={real[2]} 1={real[1]} 0={real[0]} not-shown-to-judge={unseen} | wrong: 3={wrong[3]} 2={wrong[2]} 1={wrong[1]} 0={wrong[0]} | acceptable: {dict(okc)}")
for Q in UQ + QUERIES:
    g = J[Q["q"]][0]
    bad = [(by_key[k]["name"], v) for k, v in g.items() if v >= 2 and k not in Q["pos"] and k not in Q["ok"]]
    miss = [(by_key[k]["name"], g.get(k)) for k in Q["pos"] if g.get(k, 0) < 2]
    if bad or miss: print("  ", Q["q"][:50], "| wrong graded>=2:", bad, "| real graded<2:", miss)
