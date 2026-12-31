"""Experimental design generator (proposal 3.1.1, 3.1.6, 3.1.8).

Produces the 1,800 fixed-config runs, 450 Network-Aware Energy-efficient Framework runs and 120 dynamic runs.
Replicate k of a (workload, profile) cell shares one seed across all
configurations so configurations are paired within a replicate.
Execution order is randomised with a recorded seed.
"""
import argparse, csv, hashlib, random
from itertools import product
from .constants import (Workload, Config, Profile, Strategy,
                        REPLICATES, DYNAMIC_REPEATS)

def _seed(master: int, *parts) -> int:
    h = hashlib.sha256(("|".join(map(str, (master, *parts)))).encode()).hexdigest()
    return int(h[:8], 16)

def _run_id(kind: str, *parts) -> str:
    return kind + "-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]

def _split(k, reps): return "train" if k <= round(reps * 2 / 3) else "test"

def fixed_runs(master: int, reps: int = REPLICATES):
    rows = []
    for w, c, p, k in product(Workload, Config, Profile, range(1, reps + 1)):
        rows.append({
            "run_id": _run_id("F", w.value, c.value, p.value, k),
            "phase": "fixed", "workload": w.value, "config": c.value,
            "profile": p.value, "replicate": k,
            "seed": _seed(master, w.value, p.value, k),  # shared across configs
            "split": _split(k, reps),
        })
    return rows

def naef_runs(master: int, reps: int = REPLICATES):
    rows = []
    for w, p, k in product(Workload, Profile, range(1, reps + 1)):
        rows.append({
            "run_id": _run_id("N", w.value, p.value, k),
            "phase": "naef", "workload": w.value, "config": "Network-Aware Energy-efficient Framework",
            "profile": p.value, "replicate": k,
            "seed": _seed(master, w.value, p.value, k),
            "split": _split(k, reps),
        })
    return rows

def dynamic_runs(master: int, reps: int = DYNAMIC_REPEATS):
    rows = []
    for w, s, k in product(Workload, Strategy, range(1, reps + 1)):
        rows.append({"run_id": _run_id("D", w.value, s.value, k),
                     "phase": "dynamic", "workload": w.value,
                     "config": s.value, "profile": "trace",
                     "replicate": k, "seed": _seed(master, "dyn", w.value, k),
                     "split": "dynamic"})
    return rows

def full_design(master: int, replicates: int = REPLICATES, dyn: int = DYNAMIC_REPEATS):
    """All 2,370 runs, each phase in randomised execution order."""
    rng = random.Random(_seed(master, "order"))
    rows = []
    for gen, r in ((fixed_runs, replicates), (naef_runs, replicates), (dynamic_runs, dyn)):
        part = gen(master, r)
        rng.shuffle(part)
        rows.extend(part)
    for i, r in enumerate(rows, 1):
        r["order"] = i
    return rows

def main():
    ap = argparse.ArgumentParser(description="Generate the Network-Aware Energy-efficient Framework run manifest")
    ap.add_argument("--master-seed", type=int, default=20261217)
    ap.add_argument("--out", default="data/design.csv")
    a = ap.parse_args()
    rows = full_design(a.master_seed)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print(f"wrote {len(rows)} runs to {a.out}")

if __name__ == "__main__":
    main()
