import sys, io, contextlib
from collections import Counter
with contextlib.redirect_stdout(io.StringIO()):
    import run5
from run5 import J, QUERIES, UQ, by_key
real, wrong = Counter(), Counter(); w3 = []
for Q in QUERIES + UQ:
    g = J[Q["q"]][0]
    for k in Q["pool"]:
        v = g.get(k, "unseen")
        if k in Q["pos"]: real[v] += 1
        elif k not in Q["ok"]:
            wrong[v] += 1
            if v == 3: w3.append((Q["q"], by_key[k]["name"]))
print("real", dict(real)); print("wrong", dict(wrong)); print(w3)
