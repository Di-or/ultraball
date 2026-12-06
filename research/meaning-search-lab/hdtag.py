import sys, json, asyncio, os
sys.path.insert(0, sys.argv[1])  # v6 checkout
from anthropic import AsyncAnthropic
import app.clients.enrichment_client as ec
from app.enrichment.taxonomy import TAG_DEFINITIONS
env = dict(l.strip().split("=", 1) for l in open(sys.argv[2], encoding="utf-8") if "=" in l and not l.startswith("#"))
OLD = TAG_DEFINITIONS["hand-disruption"]
NEW = "Shrink or shuffle away the opponent's hand. Only making them reveal it, with no cards taken from it, isn't hand disruption."
assert OLD in ec.SYSTEM_PROMPT and ec.SYSTEM_PROMPT.count(OLD) == 1
WIDE = "Take cards out of the opponent's hand: discard them, put or shuffle them into their deck, put them onto their Bench, or swap them for other cards. Shuffling their whole hand away counts too. Only making them reveal it, with no cards taken from it, isn't hand disruption."
prompts = {"old": ec.SYSTEM_PROMPT, "new": ec.SYSTEM_PROMPT.replace(OLD, NEW), "wide": ec.SYSTEM_PROMPT.replace(OLD, WIDE)}
cards = json.load(open(sys.argv[3], encoding="utf-8"))
runs = int(sys.argv[4]) if len(sys.argv) > 4 else 1
cache_f = "hdtag_cache.json"
cache = json.load(open(cache_f, encoding="utf-8")) if os.path.exists(cache_f) else {}
hdr = {"anthropic-workspace-id": env["CLAUDE_WORKSPACE_ID"]} if env.get("CLAUDE_WORKSPACE_ID") else None
client = AsyncAnthropic(api_key=env["CLAUDE_API_KEY"], default_headers=hdr)
sem = asyncio.Semaphore(6)
async def tag(v, c, r):
    key = f"{v}|{r}|{c['t']}"
    if key in cache: return
    async with sem:
        m = await client.messages.create(model=ec._ENRICHMENT_MODEL, max_tokens=ec._MAX_TOKENS, thinking={"type": "adaptive"},
            output_config={"effort": ec._ENRICHMENT_EFFORT, "format": {"type": "json_schema", "schema": ec.ENRICHMENT_JSON_SCHEMA}},
            system=[{"type": "text", "text": prompts[v], "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": c["t"]}])
    out = json.loads(next(b.text for b in m.content if b.type == "text"))
    cache[key] = {"tags": out["tags"], "why": out["rationale"], "usage": [m.usage.input_tokens, m.usage.output_tokens, m.usage.cache_read_input_tokens or 0]}
async def main():
    await asyncio.gather(*[tag(v, c, r) for v in prompts for c in cards for r in range(runs)])
asyncio.run(main())
json.dump(cache, open(cache_f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for c in cards:
    row = []
    for v in prompts:
        hs = ["HD" if "hand-disruption" in cache[f"{v}|{r}|{c['t']}"]["tags"] else "--" for r in range(runs)]
        row.append(f"{v}: {' '.join(hs)}")
    first = c["t"].split("\n")[1][:70] if "\n" in c["t"] else ""
    print(f"{c['n'][:24]:24} | {' | '.join(row)} | {first}")
