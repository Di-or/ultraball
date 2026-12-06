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
ALLOPP = "allopp" in ARGS; SUPER = "super" in ARGS; REASON = "reason" in ARGS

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
if "hawfix" in ARGS:  # Hawlucha's coin flip is in its Ability, not an attack
    for Q in ALL:
        if Q["q"] == "attacks that flip coins":
            Q["pos"] = {k for k in Q["pos"] if by_key[k]["name"] != "Mega Hawlucha ex"}
if FIXTAGS:  # simulate the tagger applying "any card counts" to Brilliant Blender
    for k in keys:
        if by_key[k]["name"] == "Brilliant Blender":
            by_key[k]["tags"] = sorted(set(by_key[k]["tags"]) | {"pokemon-search", "energy-search", "trainer-search"})
if "noevo" in ARGS:  # drop the "evolved from the deck = pokemon-search" two-tag rule
    for k in keys:
        if "evolution-accel" in by_key[k]["tags"] and "pokemon-search" in by_key[k]["tags"]:
            by_key[k]["tags"] = [t for t in by_key[k]["tags"] if t != "pokemon-search"]
            for Q in ALL:
                if "pokemon-search" in Q["tags"]:
                    Q["pos"].discard(k)
                    if "relok" in ARGS: Q["ok"] = set(Q["ok"]) | {k}
NEWQ = []
if "anytag" in ARGS:  # "any card" effects get their own tags instead of every kind-specific tag
    FAM = {"any-card-search": ("pokemon-search", "energy-search", "trainer-search"),
           "any-card-recovery": ("pokemon-recovery", "energy-recovery", "trainer-recovery")}
    TAG_DEFINITIONS = dict(TAG_DEFINITIONS)
    for fam in FAM.values():
        for t in fam: TAG_DEFINITIONS[t] = TAG_DEFINITIONS[t].replace(" An effect that can take any card counts.", "")
    TAG_DEFINITIONS["any-card-search"] = "Take any card you choose from your deck, not limited to one kind, wherever it goes next: hand, top of the deck, or the discard pile."
    TAG_DEFINITIONS["any-card-recovery"] = "Take any card you choose from your discard pile, not limited to one kind, wherever it goes next."
    ANYC = {"Pidgeot ex": "any-card-search", "Ciphermaniac's Codebreaking": "any-card-search",
            "Brilliant Blender": "any-card-search", "Oinkologne": "any-card-recovery"}
    for k in keys:
        new = ANYC.get(by_key[k]["name"])
        if not new: continue
        by_key[k]["tags"] = sorted((set(by_key[k]["tags"]) - set(FAM[new])) | {new})
        for Q in ALL:
            if Q["tags"] & set(FAM[new]) and k in Q["pos"]:
                Q["pos"].discard(k)
                if "anyok" in ARGS: Q["ok"] = set(Q["ok"]) | {k}   # acceptable either way rather than wrong
    n2k = {by_key[k]["name"]: k for k in keys}
    for q, rw, tag, want, ok in [
        ("search my deck for any card", "Search your deck for any card you choose.", "any-card-search",
         ["Pidgeot ex", "Ciphermaniac's Codebreaking"], ["Brilliant Blender"]),
        ("get any card back from my discard pile", "Put any card you choose from your discard pile into your hand.", "any-card-recovery",
         ["Oinkologne"], []),
    ]:
        Q = dict(q=q, group="anytag", rw=rw, tags={tag}, pool=list(keys), pos={n2k[n] for n in want}, ok={n2k[n] for n in ok})
        if "relok" in ARGS: Q["ok"] |= {k for k in keys if set(by_key[k]["tags"]) & set(FAM[tag]) and k not in Q["pos"]}
        ALL.append(Q); NEWQ.append(Q)
    allqv.update(zip([Q["q"] for Q in NEWQ], embed([Q["rw"] for Q in NEWQ], "voyage-4", "query")))
if "handwide" in ARGS:  # hand-disruption no longer covers only revealing the hand (wide wording, agreed with the owner)
    TAG_DEFINITIONS = dict(TAG_DEFINITIONS)
    TAG_DEFINITIONS["hand-disruption"] = ("Take cards out of the opponent's hand: discard them, put or shuffle them into their deck, "
        "put them onto their Bench, or swap them for other cards. Shuffling their whole hand away counts too. "
        "Only making them reveal it, with no cards taken from it, isn't hand disruption.")
    for k in keys:
        if by_key[k]["name"] == "Banette ex":  # its Poltergeist only reveals; retagged without hand-disruption
            by_key[k]["tags"] = [t for t in by_key[k]["tags"] if t != "hand-disruption"]
            for Q in ALL:
                if "hand-disruption" in Q["tags"] and k in Q["pos"]:
                    Q["pos"].discard(k); Q["ok"] = set(Q["ok"]) | {k}   # it does the "look" half: partly
if "partly" in ARGS:  # cards that half-do a search: acceptable either way rather than real matches
    PARTLY = {"take extra prize cards": ["Mega Gengar ex"],   # makes the opponent take fewer Prizes
              "prevent all damage done to my pokemon": ["Mega Diancie ex", "Full Metal Lab"]}   # 30 less damage
    for Q in ALL:
        for k in list(Q["pool"]):
            if by_key[k]["name"] in PARTLY.get(Q["q"], []):
                Q["pos"] = set(Q["pos"]) - {k}; Q["ok"] = set(Q["ok"]) | {k}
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
    + ("An effect on all of the opponent's Pokémon includes their Active Pokémon and their Benched Pokémon.\n" if ALLOPP else "")
    + ("An effect that can take any card (for example 'search your deck for a card' or 'put cards from your discard pile into your hand') also counts for a search for one kind of card, such as a Pokémon, Energy or Supporter.\n" if "anycard" in ARGS else "")
    + ("An effect that does what was asked and more (more targets, more kinds of cards, or extra effects on top) still does it.\n" if SUPER else "")
    + ("A rule can cover effects that don't look like the search at first glance; an effect a rule covers is exact.\n" if RULES2 else "")
    + "This app reads some searches by fixed rules. When a rule below covers the search, follow it over your own reading:\n{rules}"
)
SCHEMA = {"type": "object", "properties": {"exact": {"type": "array", "items": {"type": "integer"}}, "partial": {"type": "array", "items": {"type": "integer"}}}, "required": ["exact", "partial"], "additionalProperties": False}

RSCHEMA = {"type": "object", "properties": {"effects": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "why": {"type": "string"}, "grade": {"type": "string", "enum": ["exact", "partial", "no"]}},
    "required": ["i", "why", "grade"], "additionalProperties": False}}}, "required": ["effects"], "additionalProperties": False}
RTEXT = ("\nGo through the effects in order. For each effect that touches what the search is about (skip clearly unrelated ones), "
         "say in a few words what it does compared with the search, then grade it exact, partial or no.")

async def judge(Q, lines):
    system = SYSTEM.format(rules="\n".join(f"- {TAG_DEFINITIONS[t]}" for t in sorted(Q["tags"])) or "- (none)") + (RTEXT if REASON else "")
    key = ck("effjudge", EFFORT, Q["q"], lines, system, *[a for a in ARGS if a.startswith("seed")])
    if key not in cache:
        listing = "\n".join(f"[{i}] {l}" for i, l in enumerate(lines))
        t = time.time()
        msg = await client.messages.create(model="claude-haiku-5-5", max_tokens=8000, system=system,
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": RSCHEMA if REASON else SCHEMA}},
            messages=[{"role": "user", "content": f"Search: {Q['q']}\n\nEffects:\n{listing}"}])
        d = json.loads(next(b.text for b in msg.content if b.type == "text"))
        if REASON:
            d = {"exact": [e["i"] for e in d["effects"] if e["grade"] == "exact"],
                 "partial": [e["i"] for e in d["effects"] if e["grade"] == "partial"], "why": d["effects"]}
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
groups = {"tagged": QUERIES, "untagged": [Q for Q in UQ if Q["group"] == "untagged"], "finer": [Q for Q in UQ if Q["group"] == "finer"], "anytag": NEWQ}
tot = 0
for gname, Qs in groups.items():
    p = sum(min(sc(Q)[k] for k in Q["pos"]) > max(v for k, v in sc(Q).items() if k not in Q["pos"] and k not in Q["ok"]) for Q in Qs)
    tot += p; print(f"{gname}: perfect {p}/{len(Qs)}")
print("total", tot, "/", 39 + len(NEWQ), "  K =", K, "energy", ENERGY, "rules2", RULES2, "floor", FLOOR, "fixtags", FIXTAGS, "allopp", ALLOPP, "super", SUPER, "| avg lines judged %.1f, avg cards covered %.1f" % (sum(r[3] for r in R.values())/len(R), sum(r[4] for r in R.values())/len(R)))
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
    sQ = sc(Q); fail = min(sQ[k] for k in Q["pos"]) <= max(v for k, v in sQ.items() if k not in Q["pos"] and k not in Q["ok"])
    if bad3 or bad2 or miss: print("FAIL" if fail else "    ", Q["q"][:48], "| WRONG@3:", bad3, "| wrong@2:", bad2, "| real<2:", miss)
