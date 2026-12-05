import asyncio, json, sys
from pathlib import Path
REPO = Path(sys.argv[1]); S = Path(__file__).parent
sys.path.insert(0, str(REPO))
from app.clients.parse_client import HostedParseClient
from app.catalog.queries import get_sets
from app.db import make_engine, make_session_factory
env = dict(l.strip().split("=", 1) for l in (REPO / ".env").read_text().splitlines() if "=" in l)
async def main():
    engine = make_engine("postgresql+asyncpg://trial:trial@localhost:55433/trial")
    async with make_session_factory(engine)() as s:
        sets = await get_sets(s)
    await engine.dispose()
    client = HostedParseClient(env["OPENAI_API_KEY"])
    qs = json.loads((S / "untagged.json").read_text(encoding="utf-8"))
    res = await asyncio.gather(*[client.parse(q["query"], sets) for q in qs])
    out = {q["query"]: {"filters": r.filters, "rw": r.concept_rewritten, "tags": r.tags} for q, r in zip(qs, res)}
    (S / "untagged_parse.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in out.items(): print(k, "|", v)
asyncio.run(main())
