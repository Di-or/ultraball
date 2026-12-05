import re, sys
sys.argv = sys.argv[:2]
from exp import *

V = "-v" in sys.argv or True
# --- M0: today's meaning-only: voyage-4 query of concept_rewritten vs stored voyage-4-large description vectors
qv = dict(zip([Q["q"] for Q in QUERIES], embed([Q["rw"] for Q in QUERIES], "voyage-4", "query")))
qv_raw = dict(zip([Q["q"] for Q in QUERIES], embed([Q["q"] for Q in QUERIES], "voyage-4", "query")))
evaluate("M0  embed desc, query=rewritten (today)", lambda Q: {k: cos(qv[Q["q"]], by_key[k]["vec"]) for k in Q["pool"]})
evaluate("M0b embed desc, query=raw text", lambda Q: {k: cos(qv_raw[Q["q"]], by_key[k]["vec"]) for k in Q["pool"]})

# --- M0c: embed the canonical card text instead of the description
keys = list(by_key)
canon_vec = dict(zip(keys, embed([by_key[k]["canonical_card_text"] for k in keys], "voyage-4-large", "document")))
evaluate("M0c embed canonical text, query=rewritten", lambda Q: {k: cos(qv[Q["q"]], canon_vec[k]) for k in Q["pool"]})

# --- M2: per-effect chunks (each attack / ability / trainer effect line), max-sim
def chunks(c):
    lines = [l for l in c["canonical_card_text"].split("\n")[1:] if l.strip()]
    out = []
    for l in lines:
        m = re.match(r"(Attack|Ability): ([^\[\-]+?)\s*(\[[^\]]*\])?\s*([\d\+×x\-�]*)\s*-\s*(.*)", l)
        out.append(m.group(5) if m else l)
    return [x for x in out if x.strip()] or [c["normalized_description"]]
chunk_list = [(k, t) for k in keys for t in chunks(by_key[k])]
cv = embed([t for _, t in chunk_list], "voyage-4-large", "document")
chunk_vecs = {}
for (k, t), v in zip(chunk_list, cv):
    chunk_vecs.setdefault(k, []).append((t, v))
evaluate("M2  per-effect chunks max-sim, query=rewritten", lambda Q: {k: max(cos(qv[Q["q"]], v) for _, v in chunk_vecs[k]) for k in Q["pool"]})
evaluate("M2b per-effect chunks max-sim, query=raw", lambda Q: {k: max(cos(qv_raw[Q["q"]], v) for _, v in chunk_vecs[k]) for k in Q["pool"]})

# --- M1: Voyage rerank-2.5 cross-encoder over the whole pool
for model in ["rerank-2.5", "rerank-2.5-lite"]:
    for qf, qname in [("rw", "rewritten"), ("q", "raw")]:
        for doc, dname in [("canonical_card_text", "canonical"), ("normalized_description", "desc")]:
            def sc(Q, model=model, qf=qf, doc=doc):
                s = rerank(Q[qf], [by_key[k][doc] for k in Q["pool"]], model)
                return dict(zip(Q["pool"], s))
            evaluate(f"M1  {model} q={qname} doc={dname}", sc)

# rerank with instruction prefix
INSTR = "Instruct: Find Pokémon TCG cards whose effect does what the player asks. A card matches only if one of its own effects does exactly this; mentioning the same words is not enough. Pay attention to whose cards (yours or the opponent's) and which zone (deck, hand, discard pile, Bench).\nQuery: "
def sc(Q):
    s = rerank(INSTR + Q["q"] + " (" + Q["rw"] + ")", [by_key[k]["canonical_card_text"] for k in Q["pool"]], "rerank-2.5")
    return dict(zip(Q["pool"], s))
evaluate("M1i rerank-2.5 + instruction, raw+rewritten, canonical", sc, verbose=True)
