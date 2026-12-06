import sys, io, contextlib, asyncio, json
with contextlib.redirect_stdout(io.StringIO()):
    import run2
from app.enrichment.taxonomy import TAG_DEFINITIONS
SYSTEM = ("You judge search results for a Pokémon TCG deckbuilder. The player typed a search describing what a card should do. "
    "You get a numbered list of card effects. For each, say exact (does exactly this), partial (does it, but only partly or with a notable condition) or no, with a one-sentence reason.\n"
    "Judge by the effect, not by shared words. Mind whose cards are affected and which zone.\n"
    "'Energy' on its own means any Energy card, Basic or Special. Only a search that says Basic Energy or Special Energy is limited to that kind.\n"
    "This app reads some searches by fixed rules. When a rule below covers the search, follow it over your own reading:\n- " + TAG_DEFINITIONS["energy-removal"])
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {"index": {"type": "integer"}, "verdict": {"type": "string", "enum": ["exact", "partial", "no"]}, "reason": {"type": "string"}}, "required": ["index", "verdict", "reason"], "additionalProperties": False}}}, "required": ["items"], "additionalProperties": False}
lines = ["Discard all Pokémon Tools and Special Energy from all of your opponent's Pokémon, and discard a Stadium in play.",
         "Attack: Hammer In [Colorless] 30 - Discard an Energy from your opponent's Active Pokémon."]
async def go():
    for eff in ("low", "low", "medium"):
        msg = await run2.client.messages.create(model="claude-haiku-5-5", max_tokens=3000, system=SYSTEM,
            output_config={"effort": eff, "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": "Search: discard energy from their active pokemon\n\nEffects:\n" + "\n".join(f"[{i}] {l}" for i, l in enumerate(lines))}])
        print(eff, json.loads(next(b.text for b in msg.content if b.type == "text"))["items"][0])
asyncio.run(go())
