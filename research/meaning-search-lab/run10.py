import sys, io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    import run9
from run9 import *
from run5 import labelled, best_cut, at_cut, m1, l2
sent = lambda Q: {k: mx(allqv[Q["q"]], CS, k) for k in Q["pool"]}
both = lambda Q: {k: mx(allqv[Q["q"]], CA, k) for k in Q["pool"]}
groups = {"tagged": QUERIES, "untagged": [Q for Q in UQ if Q["group"] == "untagged"], "finer": [Q for Q in UQ if Q["group"] == "finer"]}
print(f"{'method':40s} {'tagged':>8s} {'untagged':>9s} {'finer':>6s}   cutoff set on tagged, applied to untagged+finer: found / wrong above")
for name, f in [("today: whole description", m0), ("sentence chunks", sent), ("sentence + attack chunks", both), ("chunks fused with rerank", rrf(sent, m1)), ("reranker", m1), ("reranker + judge", l2)]:
    cells = []
    for g, Qs in groups.items():
        rows = labelled(Qs, f); cells.append(f"{sum(min(p) > max(n) for _, _, p, n in rows)}/{len(rows)}")
    cut = best_cut(labelled(QUERIES, f))
    tp, P, fp = at_cut(labelled(UQ, f), cut)
    print(f"{name:40s} {cells[0]:>8s} {cells[1]:>9s} {cells[2]:>6s}   {tp}/{P} found, {fp} wrong")

print("\nWhere sentence chunks still fail:")
for Q, s, ranked in ev("sent", sent, show=True):
    neg = [k for k in Q["pool"] if k not in Q["pos"] and k not in Q["ok"]]
    w = max(neg, key=s.get); r = min(Q["pos"], key=s.get)
    if s[w] >= s[r]:
        bw = max(CS[w], key=lambda tv: cos(allqv[Q["q"]], tv[1]))[0]; br = max(CS[r], key=lambda tv: cos(allqv[Q["q"]], tv[1]))[0]
        print(f"  [{Q['q'][:50]}] WRONG {by_key[w]['name']} {s[w]:.2f} {bw[:70]!r} > REAL {by_key[r]['name']} {s[r]:.2f} {br[:70]!r}")
import statistics as st
print("\nsentences per card:", st.mean(len(v) for v in CS.values()))
