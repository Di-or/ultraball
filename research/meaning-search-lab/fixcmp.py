import sys, io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    import run5
from run5 import l2, QUERIES, UQ, by_key
ALL = QUERIES + UQ
for Q in ALL:
    if Q["q"] == "find a supporter from my deck":
        Q["pos"] = {k for k in Q["pos"] if by_key[k]["name"] != "Colress's Tenacity"}
def perfect(Qs): return sum(min(l2(Q)[k] for k in Q["pos"]) > max(v for k, v in l2(Q).items() if k not in Q["pos"] and k not in Q["ok"]) for Q in Qs)
print("tagged", perfect(QUERIES), "untagged", perfect([Q for Q in UQ if Q["group"]=="untagged"]), "finer", perfect([Q for Q in UQ if Q["group"]=="finer"]))
