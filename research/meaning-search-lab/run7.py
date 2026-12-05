import sys, io, contextlib, re, statistics as st
with contextlib.redirect_stdout(io.StringIO()):
    import run5
from run5 import *

ALL = QUERIES + UQ
def lab(Q, k): return "real" if k in Q["pos"] else ("ok" if k in Q["ok"] else "wrong")

rows = []  # (Q, key, grade, cos, cos_gap_to_best, rerank, meaning_rank, label)
for Q in ALL:
    g, r = J[Q["q"]]
    c = m0(Q)
    best = max(c.values())
    order = sorted(Q["pool"], key=lambda k: -c[k])
    for k, gr in g.items():
        rows.append((Q, k, gr, c[k], best - c[k], r[k], order.index(k) + 1, lab(Q, k)))

def q(xs):
    xs = sorted(xs)
    if not xs: return "-"
    return f"{xs[len(xs)//4]:.2f} / {st.median(xs):.2f} / {xs[3*len(xs)//4]:.2f}"

print("Cards the judge graded, by grade (25th pct / median / 75th pct)")
print(f"{'grade':6s} {'n':>4s}  {'meaning score':22s} {'gap to query best':22s} {'meaning rank':22s} {'reranker score':22s}")
for gr in (3, 2, 1, 0):
    R = [x for x in rows if x[2] == gr]
    print(f"{gr:<6d} {len(R):4d}  {q([x[3] for x in R]):22s} {q([x[4] for x in R]):22s} {q([x[6] for x in R]):22s} {q([x[5] for x in R]):22s}")

print("\nGrade 2 split by whether it is really a match")
for l in ("real", "ok", "wrong"):
    R = [x for x in rows if x[2] == 2 and x[7] == l]
    print(f"  grade 2 {l:5s} {len(R):3d}  meaning {q([x[3] for x in R])}  gap {q([x[4] for x in R])}  rank {q([x[6] for x in R])}")

print("\nWithin the same search: how often a grade-3 card beats a grade-2 card")
for name, idx in (("meaning", 3), ("reranker", 5)):
    win = tot = 0
    for Q in ALL:
        R = [x for x in rows if x[0] is Q]
        for a in R:
            if a[2] != 3: continue
            for b in R:
                if b[2] == 2:
                    tot += 1; win += a[idx] > b[idx]
    print(f"  {name:9s} grade 3 above grade 2: {win}/{tot} = {win/tot:.0%}")
    win = tot = 0
    for Q in ALL:
        R = [x for x in rows if x[0] is Q]
        for a in R:
            if a[2] != 2: continue
            for b in R:
                if b[2] <= 1:
                    tot += 1; win += a[idx] > b[idx]
    print(f"  {name:9s} grade 2 above grade 0-1: {win}/{tot} = {win/tot:.0%}")

print("\nPer search: meaning scores of grade 3 / grade 2 / best grade<=1")
for Q in ALL:
    R = [x for x in rows if x[0] is Q]
    g3 = sorted((round(x[3], 2) for x in R if x[2] == 3), reverse=True)
    g2 = sorted((round(x[3], 2) for x in R if x[2] == 2), reverse=True)
    lo = max((x[3] for x in R if x[2] <= 1), default=0)
    print(f"  {Q['q'][:44]:44s} 3:{g3[:6]} 2:{g2[:6]} best<=1: {lo:.2f}")
