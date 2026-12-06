import sys, runpy, io, contextlib, itertools
# union of two cached runs: each card keeps the higher grade of the two. With slip cards moved to ok.
chk = sys.argv[1]; base_args = sys.argv[2:]
runs = {}
for s in ["", "seed1", "seed2", "seed3"]:
    sys.argv = ["eff3.py", chk] + base_args + ([s] if s else [])
    with contextlib.redirect_stdout(io.StringIO()):
        runs[s or "run0"] = runpy.run_path("eff3.py", run_name="eff3")
ns = runs["run0"]; by_key = ns["by_key"]
ALL = list({Q["q"]: Q for Q in ns["ALL"]}.values())  # the runs share one list, so the new searches repeat
MOVE = {"look at their hand and discard cards from it": ["Banette ex"], "take extra prize cards": ["Mega Gengar ex"],
        "prevent all damage done to my pokemon": ["Mega Diancie ex", "Full Metal Lab"]}
for Q in ALL:
    for k in list(Q["pool"]):
        if by_key[k]["name"] in MOVE.get(Q["q"], []): Q["pos"] = set(Q["pos"]) - {k}; Q["ok"] = set(Q["ok"]) | {k}
def fails(Q, g, base):
    s = {k: g.get(k, 0) + base[k] for k in Q["pool"]}
    return min(s[k] for k in Q["pos"]) <= max(v for k, v in s.items() if k not in Q["pos"] and k not in Q["ok"])
for a, b in itertools.combinations(runs, 2):
    bad = []
    for Q in ALL:
        ga, base = runs[a]["R"][Q["q"]][:2]; gb = runs[b]["R"][Q["q"]][0]
        g = {k: max(ga.get(k, 0), gb.get(k, 0)) for k in Q["pool"]}
        if fails(Q, g, base): bad.append(Q["q"])
    print(f"{a}+{b}: {len(ALL)-len(bad)}/{len(ALL)} {bad}")
