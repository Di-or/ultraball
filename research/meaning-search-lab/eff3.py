import sys, io, contextlib, asyncio, time, re, json
ARGS = sys.argv[2:]
from collections import Counter
with contextlib.redirect_stdout(io.StringIO()):
    import run9
from run9 import *
from app.enrichment.taxonomy import TAG_DEFINITIONS
client = run2.client
K = int(ARGS[0]) if ARGS else 40
EFFORT = ARGS[1] if len(ARGS) > 1 else "low"
TAGU = "tags" in ARGS
DEDUPE = "dedupe" in ARGS
ENERGY = "energy" in ARGS; RULES2 = "rules2" in ARGS; FLOOR = "floor" in ARGS; FIXTAGS = "fixtags" in ARGS

# effect lines per card, each with its sentence vectors (consume CS in the same order chunks_sent built it)
LINES = {}   # key -> [(line_text, [vecs])]
for k in keys:
    c = by_key[k]; it = iter(CS[k]); out = []
    raw_lines = [l for l in c["canonical_card_text"].split("\n")[1:] if l.strip()]
    ch = chunks_canon(c)
    if len(ch) == len(raw_lines):
        for l, t in zip(raw_lines, ch):
            n = len([s for s in re.split(r"(?<=[.)])\s+", t) if len(s.strip()) > 3])
            vs = [next(it)[1] for _ in range(n)]
            if vs: out.append((l, vs))
    if not out: out = [(c["canonical_card_text"], [v for _, v in CS[k]])]
    LINES[k] = out

# label fix agreed with the user: Colress's Tenacity (finds a Stadium) is not "find a supporter"
for Q in ALL:
    if Q["q"] == "find a supporter from my deck":
        Q["pos"] = {k for k in Q["pos"] if by_key[k]["name"] != "Colress's Tenacity"}
if FIXTAGS:  # simulate the tagger applying "any card counts" to Brilliant Blender
    for k in keys:
        if by_key[k]["name"] == "Brilliant Blender":
            by_key[k]["tags"] = sorted(set(by_key[k]["tags"]) | {"pokemon-search", "energy-search", "trainer-search"})
PAT = re.compile(r"(Attack|Ability): ([^\[\-]+?)\s*(\[[^\]]*\])?\s*([\d\+×x\-]*)\s*-\s*(.*)")
G = {}        # group id -> {"text", "vs", "cards"}
CARD_G = {}   # card key -> [group ids]
for k in keys:
    name = by_key[k]["canonical_card_text"].split("\n")[0]
    for l, vs in LINES[k]:
        if DEDUPE:
            m = PAT.match(l)
            kind, eff, dmg = (m.group(1), m.group(5), m.group(4)) if m else ("Effect", l, "")
            gid = (kind, eff.replace(name, "this Pokémon"))
        else:
            gid, dmg = (k, l), ""
        g = G.setdefault(gid, {"vs": vs, "cards": set(), "dmg": set(), "raw": l})
        g["cards"].add(k)
        if dmg: g["dmg"].add(dmg)
        CARD_G.setdefault(k, []).append(gid)
def gtext(gid):
    g = G[gid]
    if not DEDUPE: return g["raw"]
    kind, eff = gid
    d = f" (damage {' / '.join(sorted(g['dmg']))})" if g["dmg"] else ""
    return f"{kind}{d}: {eff}"

SYSTEM = (
    "You judge search results for a Pokémon TCG deckbuilder. The player typed a search describing what a card should do. "
    "You get a numbered list of card effects (one attack, Ability or Trainer effect each). Decide how well each effect does what the player asked:\n"
    "exact = an effect the player is looking for: it does exactly this.\n"
    "partial = does it, but only partly or with a notable condition.\n"
    "Everything else (related but different target, zone or player; or unrelated) is left out.\n"
    "Judge by the effect, not by shared words. Mind whose cards are affected (yours or the opponent's) and which zone (deck, hand, discard pile, Bench, Active).\n"
    + ("'Energy' on its own means any Energy card, Basic or Special. Only a search that says Basic Energy or Special Energy is limited to that kind.\n" if ENERGY else "")
    + ("A rule can cover effects that don't look like the search at first glance; an effect a rule covers is exact.\n" if RULES2 else "")
    + "This app reads some searches by fixed rules. When a rule below covers the search, follow it over your own reading:\n{rules}"
)
SCHEMA = {"type": "object", "properties": {"exact": {"type": "array", "items": {"type": "integer"}}, "partial": {"type": "array", "items": {"type": "integer"}}}, "required": ["exact", "partial"], "additionalProperties": False}

async def judge(Q, lines):
    system = SYSTEM.format(rules="\n".join(f"- {TAG_DEFINITIONS[t]}" for t in sorted(Q["tags"])) or "- (none)")
    key = ck("effjudge", EFFORT, Q["q"], lines, system)
    if key not in cache:
        listing = "\n".join(f"[{i}] {l}" for i, l in enumerate(lines))
        t = time.time()
        msg = await client.messages.create(model="claude-haiku-5-5", max_tokens=4000, system=system,
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": f"Search: {Q['q']}\n\nEffects:\n{listing}"}])
        d = json.loads(next(b.text for b in msg.content if b.type == "text"))
        cache[key] = {"d": d, "usage": [msg.usage.input_tokens, msg.usage.output_tokens], "secs": time.time() - t}; save()
    return cache[key]

R = {}
async def main():
    sem = asyncio.Semaphore(4)
    async def one(Q):
        qv = allqv[Q["q"]]
        pool = set(Q["pool"])
        gids = {gid for k in pool for gid in CARD_G.get(k, [])}
        scored = sorted(((max(cos(qv, v) for v in G[gid]["vs"]), gid) for gid in gids), key=lambda x: -x[0])
        top = scored[:K]
        if TAGU:
            covered = {k for _, gid in top for k in G[gid]["cards"]}
            for s_, gid in scored[K:]:
                new = {k for k in G[gid]["cards"] & pool if k not in covered and Q["tags"] & set(by_key[k]["tags"])}
                if new: covered |= new; top.append((s_, gid))
        async with sem:
            j = await judge(Q, [gtext(gid) for _, gid in top])
        g = {}
        for i, (s, gid) in enumerate(top):
            gr = 3 if i in j["d"]["exact"] else 2 if i in j["d"]["partial"] else 1
            for k in G[gid]["cards"] & pool:
                g[k] = max(g.get(k, 0), gr)
        if FLOOR:
            for k in pool:
                if Q["tags"] & set(by_key[k]["tags"]): g[k] = max(g.get(k, 0), 2)
        base = {k: max(max(cos(qv, v) for v in G[gid]["vs"]) for gid in CARD_G[k]) for k in Q["pool"]}
        R[Q["q"]] = (g, base, j, len(top), len({k for _, gid in top for k in G[gid]["cards"] & pool}))
    await asyncio.gather(*[one(Q) for Q in ALL])
asyncio.run(main())

def sc(Q):
    g, base = R[Q["q"]][:2]
    return {k: g.get(k, 0) + base[k] for k in Q["pool"]}
groups = {"tagged": QUERIES, "untagged": [Q for Q in UQ if Q["group"] == "untagged"], "finer": [Q for Q in UQ if Q["group"] == "finer"]}
tot = 0
for gname, Qs in groups.items():
    p = sum(min(sc(Q)[k] for k in Q["pos"]) > max(v for k, v in sc(Q).items() if k not in Q["pos"] and k not in Q["ok"]) for Q in Qs)
    tot += p; print(f"{gname}: perfect {p}/{len(Qs)}")
print("total", tot, "/ 39   K =", K, "energy", ENERGY, "rules2", RULES2, "floor", FLOOR, "fixtags", FIXTAGS, "| avg lines judged %.1f, avg cards covered %.1f" % (sum(r[3] for r in R.values())/len(R), sum(r[4] for r in R.values())/len(R)))
real, wrong, okc = Counter(), Counter(), Counter()
for Q in ALL:
    g = R[Q["q"]][0]
    for k in Q["pool"]:
        v = g.get(k, 0)
        (real if k in Q["pos"] else okc if k in Q["ok"] else wrong)[v] += 1
print("real  :", dict(real)); print("wrong :", dict(wrong)); print("ok    :", dict(okc))
secs = sorted(r[2]["secs"] for r in R.values()); u = [sum(r[2]["usage"][i] for r in R.values()) for i in (0, 1)]
print(f"latency median {secs[len(secs)//2]:.1f}s  p90 {secs[int(len(secs)*.9)]:.1f}s max {secs[-1]:.1f}s; tokens in/out per search {u[0]//len(R)}/{u[1]//len(R)}; ${(u[0]*0.10+u[1]*0.50)/1e6/len(R):.5f} per search")
for Q in ALL:
    g = R[Q["q"]][0]
    bad3 = [by_key[k]["name"] for k, v in g.items() if v == 3 and k not in Q["pos"] and k not in Q["ok"]]
    bad2 = [by_key[k]["name"] for k, v in g.items() if v == 2 and k not in Q["pos"] and k not in Q["ok"]]
    miss = [(by_key[k]["name"], g.get(k, 0)) for k in Q["pos"] if g.get(k, 0) < 2]
    if bad3 or bad2 or miss: print("  ", Q["q"][:48], "| WRONG@3:", bad3, "| wrong@2:", bad2, "| real<2:", miss)
