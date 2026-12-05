import sys, io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    import run5
from run5 import *
def t0(Q): return {k: len(Q["tags"] & set(by_key[k]["tags"])) + cos(allqv[Q["q"]], by_key[k]["vec"]) for k in Q["pool"]}
for name, f in [("old (tags+meaning)", t0), ("meaning-only", m0), ("rerank", m1), ("rerank+judge", l2)]:
    for grp in ("untagged", "finer"):
        rows = labelled([Q for Q in UQ if Q["group"] == grp], f)
        print(name, grp, sum(min(p) > max(n) for _, _, p, n in rows), "/", len(rows))
for Q in UQ:
    s = t0(Q); r = sorted([k for k in Q["pool"] if k not in Q["ok"]], key=lambda k: -s[k])
    print(Q["q"][:45], "| tags", Q["tags"] or "-", "| old top3:", [by_key[k]["name"] for k in r[:3]], "| real at", sorted(r.index(k)+1 for k in Q["pos"]))
