import sys, runpy
# usage: show.py <checkout> <query prefix> <eff3 args...>
qp = sys.argv[2]; sys.argv = [sys.argv[0], sys.argv[1]] + sys.argv[3:]
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    ns = runpy.run_path("eff3.py", run_name="eff3")
R, ALL, by_key, G, gtext = ns["R"], ns["ALL"], ns["by_key"], ns["G"], ns["gtext"]
for Q in ALL:
    if not Q["q"].startswith(qp): continue
    g, base, j = R[Q["q"]][:3]
    print("Q:", Q["q"], "| tags", Q["tags"])
    print("real:", sorted(by_key[k]["name"] for k in Q["pos"]))
    print("exact", j["d"]["exact"], "partial", j["d"]["partial"])
    for k in sorted(Q["pool"], key=lambda k: -(g.get(k,0)+base[k]))[:25]:
        tag = "REAL" if k in Q["pos"] else "ok" if k in Q["ok"] else "  "
        print(f"{tag:4} {g.get(k,0)} {base[k]:.3f} {by_key[k]['name']}")
