"""Run the real tagger on evolve-from-deck cards and Pokémon searchers under the v7 (v12)
`pokemon-search` wording and a tighter one, to see which keeps evolving out of pokemon-search.

    python evotag.py <taxonomy-v7 checkout> <.env path> <cards.json> [runs]

Never prints the key. Caches to evotag_cache.json.
"""
import sys, json, asyncio, os
sys.path.insert(0, sys.argv[1])
from anthropic import AsyncAnthropic
import app.clients.enrichment_client as ec
from app.enrichment.taxonomy import TAG_DEFINITIONS
env = dict(l.strip().split("=", 1) for l in open(sys.argv[2], encoding="utf-8") if "=" in l and not l.startswith("#"))
CUR = TAG_DEFINITIONS["pokemon-search"]
TIGHT = ("Take a Pokémon from your deck — search for it, or look at the top cards and take it — and put it into "
         "your hand or onto your Bench. Putting it onto one of your Pokémon to evolve it isn't `pokemon-search`; "
         "that's `evolution-accel`. An effect that can take any card is `any-card-search`.")
assert ec.SYSTEM_PROMPT.count(CUR) == 1
prompts = {"cur": ec.SYSTEM_PROMPT, "tight": ec.SYSTEM_PROMPT.replace(CUR, TIGHT)}
cards = json.load(open(sys.argv[3], encoding="utf-8"))
runs = int(sys.argv[4]) if len(sys.argv) > 4 else 1
cache_f = "evotag_cache.json"
cache = json.load(open(cache_f, encoding="utf-8")) if os.path.exists(cache_f) else {}
hdr = {"anthropic-workspace-id": env["CLAUDE_WORKSPACE_ID"]} if env.get("CLAUDE_WORKSPACE_ID") else None
client = AsyncAnthropic(api_key=env["CLAUDE_API_KEY"], default_headers=hdr)
sem = asyncio.Semaphore(6)


async def tag(v, c, r):
    key = f"{v}|{r}|{c['t']}"
    if key in cache:
        return
    async with sem:
        m = await client.messages.create(model=ec._ENRICHMENT_MODEL, max_tokens=ec._MAX_TOKENS, thinking={"type": "adaptive"},
            output_config={"effort": ec._ENRICHMENT_EFFORT, "format": {"type": "json_schema", "schema": ec.ENRICHMENT_JSON_SCHEMA}},
            system=[{"type": "text", "text": prompts[v], "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": c["t"]}])
    out = json.loads(next(b.text for b in m.content if b.type == "text"))
    cache[key] = {"tags": out["tags"], "why": out["rationale"],
                  "usage": [m.usage.input_tokens, m.usage.output_tokens, m.usage.cache_read_input_tokens or 0, m.usage.cache_creation_input_tokens or 0]}


async def main():
    # Warm each prompt's cache with one call before fanning out.
    for v in prompts:
        await tag(v, cards[0], 0)
    await asyncio.gather(*[tag(v, c, r) for v in prompts for c in cards for r in range(runs)])

try:
    asyncio.run(main())
finally:
    json.dump(cache, open(cache_f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for c in sorted(cards, key=lambda c: c["id"]):
    row = []
    for v in prompts:
        tags = [cache.get(f"{v}|{r}|{c['t']}", {}).get("tags", []) for r in range(runs)]
        row.append(f"{v}: " + " ".join(("PS" if "pokemon-search" in t else "--") + ("/EA" if "evolution-accel" in t else "") for t in tags))
    print(f"{c['id']:11} {c['n'][:26]:26} | {' | '.join(row)}")
u = [x["usage"] for x in cache.values()]
print("calls", len(u), "in", sum(x[0] for x in u), "out", sum(x[1] for x in u), "cache_read", sum(x[2] for x in u), "cache_write", sum(x[3] for x in u if len(x) > 3))
