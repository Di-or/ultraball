import sys, io, contextlib, re
with contextlib.redirect_stdout(io.StringIO()):
    import run10
from run10 import *
def chunks_clean(c):
    out = []
    for t in chunks_canon(c):
        t = re.sub(r"\([^)]*\)", "", t)  # drop reminder text in brackets
        out += [s.strip() for s in re.split(r"(?<=[.])\s+", t) if len(s.strip()) > 3]
    return out or [c["normalized_description"]]
CX = chunk_vecs(chunks_clean)
f = lambda Q: {k: mx(allqv[Q["q"]], CX, k) for k in Q["pool"]}
cells = []
for g, Qs in groups.items():
    rows = labelled(Qs, f); cells.append(f"{sum(min(p) > max(n) for _, _, p, n in rows)}/{len(rows)}")
print("sentence chunks, reminder text removed:", cells)
