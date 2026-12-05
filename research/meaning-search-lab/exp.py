"""Ranking experiments on the trial 3 database dump. Run with the worktree's venv python."""
import json, os, sys, hashlib, math, re, time
from pathlib import Path
import httpx

S = Path(__file__).parent
REPO = Path(sys.argv[1])
CACHE = S / "cache.json"
cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}

env = dict(l.strip().split("=", 1) for l in (REPO / ".env").read_text().splitlines() if "=" in l)
VKEY = env["VOYAGE_API_KEY"]

cards = json.loads((S / "cards.json").read_text(encoding="utf-8"))
for c in cards:
    c["vec"] = json.loads(c.pop("vector"))
by_key = {c["dedupe_key"]: c for c in cards}
attrs = json.loads((S / "attrs.json").read_text(encoding="utf-8"))
pid2key = json.loads((S / "pid2key.json").read_text(encoding="utf-8"))
rewritten = json.loads((S / "rewritten.json").read_text(encoding="utf-8"))
rewritten = {k.split(":v13")[0]: v for k, v in rewritten.items()}
parse = {}
raw = json.loads((REPO / "research/trial-3-run-raw.json").read_text(encoding="utf-8"))
for s in raw["searches"]["all_formats"]:
    parse[s["query"]] = s["filters"]
sample = json.loads((REPO / "research/trial-3-sample.json").read_text(encoding="utf-8"))


def ck(*parts):
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def save():
    CACHE.write_text(json.dumps(cache), encoding="utf-8")


def voyage(path, body):
    key = ck(path, body)
    if key not in cache:
        for attempt in range(5):
            r = httpx.post(f"https://api.voyageai.com/v1/{path}", headers={"Authorization": f"Bearer {VKEY}"}, json=body, timeout=120)
            if r.status_code == 429:
                time.sleep(20); continue
            r.raise_for_status(); break
        cache[key] = r.json(); save()
    return cache[key]


def embed(texts, model, input_type):
    out = []
    for i in range(0, len(texts), 128):
        d = voyage("embeddings", {"input": texts[i:i+128], "model": model, "input_type": input_type, "output_dimension": 1024})
        out += [x["embedding"] for x in d["data"]]
    return out


def rerank(query, docs, model="rerank-2.5"):
    d = voyage("rerank", {"query": query, "documents": docs, "model": model})
    scores = [0.0] * len(docs)
    for x in d["data"]:
        scores[x["index"]] = x["relevance_score"]
    return scores


def cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


def gated(filters):
    keys = []
    for k, a in attrs.items():
        if k not in by_key:
            continue
        if filters.get("category") and a["category"] != filters["category"]:
            continue
        if filters.get("trainer_type") and a["trainer_type"] != filters["trainer_type"]:
            continue
        if filters.get("types") and not set(filters["types"]) & set(a["types"] or []):
            continue
        keys.append(k)
    return keys


QUERIES = []
for q in sample["queries"]:
    if not q.get("want") or q["query"] not in rewritten or not rewritten[q["query"]]:
        continue
    pos = {pid2key[p] for p in q["want"]}
    ok = {pid2key[p] for p in q.get("ok", [])}
    pool = gated(parse.get(q["query"], {}))
    QUERIES.append(dict(q=q["query"], rw=rewritten[q["query"]], pos=pos & set(pool), ok=ok, pool=pool, tags=q.get("tags", [])))


def evaluate(name, scorer, verbose=False):
    """scorer(query_dict) -> {dedupe_key: score} (higher = better)."""
    seps, aucs, rprec, pooled = 0, [], [], []
    rows = []
    for Q in QUERIES:
        sc = scorer(Q)
        pos = [sc[k] for k in Q["pos"]]
        neg = [sc[k] for k in Q["pool"] if k not in Q["pos"] and k not in Q["ok"]]
        auc = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))
        aucs.append(auc)
        seps += min(pos) > max(neg)
        ranked = sorted([k for k in Q["pool"] if k not in Q["ok"]], key=lambda k: -sc[k])
        top = ranked[: len(Q["pos"])]
        rprec.append(len(set(top) & Q["pos"]) / len(Q["pos"]))
        pooled += [(s, 1) for s in pos] + [(s, 0) for s in neg]
        rows.append((Q["q"], auc, min(pos) > max(neg), [by_key[k]["name"] for k in ranked[:5]]))
    # best single global cutoff F1
    pooled.sort(key=lambda x: -x[0])
    P = sum(l for _, l in pooled); tp = fp = 0; best = (0, None)
    for s, l in pooled:
        tp += l; fp += 1 - l
        f1 = 2 * tp / (tp + fp + P)
        if f1 > best[0]:
            best = (f1, s)
    n = len(QUERIES)
    print(f"{name:52s} perfect {seps:2d}/{n}  R-prec {sum(rprec)/n:.2f}  AUC {sum(aucs)/n:.3f}  best-global-cutoff F1 {best[0]:.2f} @ {best[1]:.3f}")
    if verbose:
        for q, auc, ok, top in rows:
            print(f"   {'OK ' if ok else '   '}{auc:.2f}  {q[:45]:45s} {top}")
    return rows


if __name__ == "__main__":
    print(len(QUERIES), "queries")
