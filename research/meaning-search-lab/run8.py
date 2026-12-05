import sys, io, contextlib, re, math
with contextlib.redirect_stdout(io.StringIO()):
    import run5
from run5 import *
ALL = QUERIES + UQ
keys = list(by_key)

def ev(name, f, Qs=ALL, show=False):
    perf = 0; rp = []; aucs = []; out = []
    for Q in Qs:
        s = f(Q)
        pos = [s[k] for k in Q["pos"]]; neg = [s[k] for k in Q["pool"] if k not in Q["pos"] and k not in Q["ok"]]
        perf += min(pos) > max(neg)
        aucs.append(sum((p > n) + .5 * (p == n) for p in pos for n in neg) / len(pos) / len(neg))
        ranked = sorted([k for k in Q["pool"] if k not in Q["ok"]], key=lambda k: -s[k])
        rp.append(len(set(ranked[:len(Q["pos"])]) & Q["pos"]) / len(Q["pos"]))
        out.append((Q, s, ranked))
    n = len(Qs)
    print(f"{name:55s} perfect {perf:2d}/{n}  top-spots-real {sum(rp)/n:.0%}  AUC {sum(aucs)/n:.3f}")
    return out

# --- chunks from run1 (raw card wording per attack/ability)
def chunks_canon(c):
    out = []
    for l in [l for l in c["canonical_card_text"].split("\n")[1:] if l.strip()]:
        m = re.match(r"(Attack|Ability): ([^\[\-]+?)\s*(\[[^\]]*\])?\s*([\d\+×x\-�]*)\s*-\s*(.*)", l)
        out.append(m.group(5) if m else l)
    return [x for x in out if x.strip()] or [c["normalized_description"]]
def chunks_desc(c):
    return [s.strip() for s in re.split(r"(?<=\.)\s+", c["normalized_description"]) if s.strip()]

def chunk_vecs(fn):
    lst = [(k, t) for k in keys for t in fn(by_key[k])]
    vs = embed([t for _, t in lst], "voyage-4-large", "document")
    d = {}
    for (k, t), v in zip(lst, vs): d.setdefault(k, []).append((t, v))
    return d
CC = chunk_vecs(chunks_canon); CD = chunk_vecs(chunks_desc)
canon_vec = dict(zip(keys, embed([by_key[k]["canonical_card_text"] for k in keys], "voyage-4-large", "document")))
def best(Q, d, k): return max(d[k], key=lambda tv: cos(allqv[Q["q"]], tv[1]))

m0r = ev("M0  today: whole description", m0)
ev("    whole card wording (raw text)", lambda Q: {k: cos(allqv[Q["q"]], canon_vec[k]) for k in Q["pool"]})
mc = ev("M2  chunks of raw card wording, best chunk", lambda Q: {k: cos(allqv[Q["q"]], best(Q, CC, k)[1]) for k in Q["pool"]})
md = ev("M2d chunks of the description (one per sentence)", lambda Q: {k: cos(allqv[Q["q"]], best(Q, CD, k)[1]) for k in Q["pool"]})
ev("M2e whole description + best description chunk, averaged", lambda Q: {k: (cos(allqv[Q["q"]], by_key[k]["vec"]) + cos(allqv[Q["q"]], best(Q, CD, k)[1])) / 2 for k in Q["pool"]})
print("avg chunks per card: raw", sum(map(len, CC.values())) / len(CC), "desc", sum(map(len, CD.values())) / len(CD))

print("\n== where raw-card-wording chunks go wrong (top wrong card beats lowest real card)")
for Q, s, ranked in mc:
    neg = [k for k in Q["pool"] if k not in Q["pos"] and k not in Q["ok"]]
    w = max(neg, key=s.get); r = min(Q["pos"], key=s.get)
    if s[w] >= s[r]:
        print(f"  [{Q['q']}]  query vector text: {Q['rw']!r}")
        print(f"     WRONG {by_key[w]['name']} {s[w]:.2f}: {best(Q, CC, w)[0][:110]!r}")
        print(f"     REAL  {by_key[r]['name']} {s[r]:.2f}: {best(Q, CC, r)[0][:110]!r}")
