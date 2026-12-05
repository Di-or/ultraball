import sys, io, contextlib
R_ = sys.argv[1]
sys.argv = [sys.argv[0], R_, "30", "low", "tags"]
with contextlib.redirect_stdout(io.StringIO()):
    import eff2, run5
from eff2 import R, ALL, by_key
def report(name, scorer, grade):
    print(f"\n######## {name}")
    for Q in ALL:
        s = scorer(Q)
        wrong = [k for k in Q["pool"] if k not in Q["pos"] and k not in Q["ok"]]
        top_wrong = max(s[k] for k in wrong)
        if min(s[k] for k in Q["pos"]) > top_wrong: continue
        low_real = [k for k in Q["pos"] if s[k] <= top_wrong]
        above = sorted([k for k in wrong if s[k] >= min(s[r] for r in low_real)], key=lambda k: -s[k])
        print(f"- {Q['q']}")
        print("    real ranked too low:", [(by_key[k]['name'], grade(Q, k)) for k in low_real])
        print("    wrong ranked above:", [(by_key[k]['name'], grade(Q, k)) for k in above[:5]], "(+%d more)" % max(0, len(above) - 5) if len(above) > 5 else "")
report("EFFECT JUDGE (30 effects + tag matches)", eff2.sc, lambda Q, k: {3: "exact", 2: "partly", 1: "judged, not picked", 0: "not shown to judge"}[R[Q["q"]][0].get(k, 0)])
report("RERANKER + CARD JUDGE", run5.l2, lambda Q, k: run5.J[Q["q"]][0].get(k, "not shown to judge"))
