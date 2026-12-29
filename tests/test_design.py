from collections import Counter
from naef.design import fixed_runs, naef_runs, dynamic_runs, full_design

M = 20261217

def test_counts_match_proposal():
    assert len(fixed_runs(M)) == 1800
    assert len(naef_runs(M)) == 450
    assert len(dynamic_runs(M)) == 120
    assert len(full_design(M)) == 2370

def test_balanced_cells():
    c = Counter((r["workload"], r["config"], r["profile"]) for r in fixed_runs(M))
    assert len(c) == 60 and set(c.values()) == {30}

def test_pairing_shares_seed_across_configs():
    by = {}
    for r in fixed_runs(M):
        by.setdefault((r["workload"], r["profile"], r["replicate"]), set()).add(r["seed"])
    assert all(len(v) == 1 for v in by.values())

def test_heldout_split():
    s = Counter(r["split"] for r in fixed_runs(M))
    assert s == {"train": 1200, "test": 600}

def test_unique_ids_and_reproducible_order():
    a, b = full_design(M), full_design(M)
    assert [r["run_id"] for r in a] == [r["run_id"] for r in b]
    assert len({r["run_id"] for r in a}) == len(a)
    assert [r["run_id"] for r in full_design(M + 1)] != [r["run_id"] for r in a]

def test_dynamic_is_3x4x10():
    c = Counter((r["workload"], r["config"]) for r in dynamic_runs(M))
    assert len(c) == 12 and set(c.values()) == {10}
