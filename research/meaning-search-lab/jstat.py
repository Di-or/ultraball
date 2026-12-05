import sys, io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    import run4
rec = {}
orig = run4.judge2
async def wrap(model, Q, keys, effort):
    r = await orig(model, Q, keys, effort)
    if effort == "medium": rec[Q["q"]] = r
    return r
run4.judge2 = wrap
with contextlib.redirect_stdout(io.StringIO()):
    import run5
vals = list(rec.values())
secs = sorted(v["secs"] for v in vals if "secs" in v)
u = [sum(v["usage"][i] for v in vals) for i in (0, 1)]
print(len(vals), "searches;", len(secs), "timed; latency median %.1fs p90 %.1fs max %.1fs" % (secs[len(secs)//2], secs[int(len(secs)*.9)], secs[-1]))
print("tokens in/out per search", u[0]//len(vals), u[1]//len(vals), "$%.5f/search" % ((u[0]*0.10+u[1]*0.50)/1e6/len(vals)))
