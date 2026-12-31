"""Network-Aware Energy-efficient Framework validation (proposal 3.1.8): held-out replicates, leave-one-profile-out, dynamic scenario.
Strategies: default C1, best single fixed, Network-Aware Energy-efficient Framework (selection rule), Network-Aware Energy-efficient Framework (decision tree), oracle (offline, from measured data).
Energy regret = extra energy per inference of the chosen configuration over the oracle in the same condition.
Outcomes of a chosen configuration are the PAIRED fixed-run measurements (same inputs, seeds and link noise)."""
import json
import numpy as np
from scipy import stats as S
from .adapt import NAEF, Controller, CONFIGS, VARIANT
from .analysis import Data, WL, PROFILES, oracle_cfg, sample_acc_ok, holm, wilcoxon, rank_biserial, friedman
from .netsim import NetState
from .runner import est_features

def _acc(engine):
    return {w: {"full": engine.model_accuracy(w, "full"), "int8": engine.model_accuracy(w, "int8")} for w in WL}

def _choose(naef, strategy, wl, est, best_single):
    if strategy == "default_c1": return "C1"
    if strategy == "best_single": return best_single[wl]
    if strategy == "naef_tree": return naef.decide_tree(wl, est, "energy")["config"]
    return naef.decide(wl, est, "energy")["config"]

def evaluate(D, naef, acc, profiles, best_single, reps, scheme, only_profile=None):
    """Rows of per-(workload, profile, replicate, strategy) regret, correctness and limit breaches."""
    out = []
    for w in WL:
        for p in (PROFILES if only_profile is None else [only_profile]):
            orc = oracle_cfg(D, acc, w, p, reps)
            for k in reps:
                seed = D.seeds[(w, p, k)]; f = est_features(profiles[p], seed); est = NetState(*f[:5], recent_failure=bool(f[5]))
                e_or = D.fx[(w, orc[k], p)][k]["e_occ_j"]
                for st in ("default_c1", "best_single", "naef_rule", "naef_tree"):
                    c = _choose(naef, st, w, est, best_single); r = D.fx[(w, c, p)][k]
                    out.append({"scheme": scheme, "strategy": st, "w": w, "p": p, "k": k, "chosen": c, "oracle": orc[k],
                                "regret_rel": (r["e_occ_j"] - e_or) / e_or, "regret_abs": r["e_occ_j"] - e_or, "correct": int(c == orc[k]),
                                "breach": int(r["rt_mean_ms"] > D.limits[w])})
    return out

def summarise(rows, strategies=("default_c1", "best_single", "naef_rule", "naef_tree")):
    s = {}
    for st in strategies:
        v = [r for r in rows if r["strategy"] == st]
        if v: s[st] = {"n": len(v), "mean_regret_rel": float(np.mean([r["regret_rel"] for r in v])), "median_regret_rel": float(np.median([r["regret_rel"] for r in v])),
                       "selection_accuracy": float(np.mean([r["correct"] for r in v])), "limit_breach_rate": float(np.mean([r["breach"] for r in v]))}
    return s

def paired_test(rows, a, b):
    """Wilcoxon one-sided: regret of a < regret of b, paired by (w, p, k)."""
    ka = {(r["w"], r["p"], r["k"]): r["regret_rel"] for r in rows if r["strategy"] == a}; kb = {(r["w"], r["p"], r["k"]): r["regret_rel"] for r in rows if r["strategy"] == b}
    keys = sorted(set(ka) & set(kb)); x, y = np.array([ka[k] for k in keys]), np.array([kb[k] for k in keys])
    d = x - y; rng = np.random.default_rng(0); bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(1000)]
    return {"a": a, "b": b, "n": len(keys), "p_value": wilcoxon(x, y, "less"), "r_rb": rank_biserial(x, y), "median_diff": float(np.median(d)),
            "mean_diff": float(d.mean()), "mean_diff_ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]}

def run_validation(db, eid, ctx):
    D = Data(db, eid); acc = _acc(ctx.engine)
    D.seeds = {(r["workload"], r["profile_id"], r["replicate"]): r["seed"] for r in db.q("SELECT workload,profile_id,replicate,seed FROM runs WHERE experiment_id=? AND phase='fixed'", (eid,))}
    naef = ctx.naef or None
    if naef is None:
        from .orchestrator import Orchestrator; naef = Orchestrator(db, ctx).fit_naef(eid)
    res = {"experiment": eid, "train_replicates": D.ntrain, "test_replicates": D.test_reps()}
    held = evaluate(D, naef, acc, ctx.profiles, ctx.best_single, D.test_reps(), "held_out"); res["held_out"] = summarise(held)
    # leave-one-profile-out: refit on four profiles (same model kinds), test on the unseen one
    kinds = {k: v["chosen"] for k, v in naef.report.items()}; lopo = []
    rows = db.q("""SELECT r.workload,r.config,r.profile_id,r.replicate,s.e_occ_j,s.rt_mean_ms,s.wall_s,s.n_inf,s.extra FROM runs r JOIN results s USING(run_id)
                   WHERE r.experiment_id=? AND r.phase='fixed' AND r.status='completed' AND r.replicate<=?""", (eid, D.ntrain))
    for held_p in PROFILES:
        data = [{"workload": r["workload"], "config": r["config"], "feats": json.loads(r["extra"])["feats"], "e_occ": r["e_occ_j"], "rt": r["rt_mean_ms"],
                 "wall": r["wall_s"] / r["n_inf"]} for r in rows if r["profile_id"] != held_p]
        m = NAEF(acc, ctx.pricing, ctx.limits).fit(data, kinds=kinds)
        for w in WL: m.distil_tree(w, "energy")
        lopo += evaluate(D, m, acc, ctx.profiles, ctx.best_single, D.test_reps(), "leave_one_profile_out", held_p)
    res["leave_one_profile_out"] = summarise(lopo)
    res["lopo_by_profile"] = {p: summarise([r for r in lopo if r["p"] == p]) for p in PROFILES}
    # decision overhead from the NAEF phase runs
    ov = db.q("""SELECT s.decision_ms d, s.rt_mean_ms rt FROM runs r JOIN results s USING(run_id) WHERE r.experiment_id=? AND r.phase='naef' AND r.status='completed' AND s.decision_ms IS NOT NULL""", (eid,))
    pct = [100 * x["d"] / x["rt"] for x in ov]
    res["overhead"] = {"mean_pct_of_rt": float(np.mean(pct)), "max_pct_of_rt": float(np.max(pct)), "mean_decision_ms": float(np.mean([x["d"] for x in ov])), "target_pct": 5.0, "met": bool(np.mean(pct) < 5.0)}
    # NAEF live runs vs the paired counterfactual (consistency of the executed NAEF phase)
    cons = [r for r in D.nf.values()]
    diffs = []
    for (w, p), d in D.nf.items():
        for k, r in d.items():
            if k in D.fx[(w, r["chosen_config"], p)]: diffs.append(r["e_occ_j"] / D.fx[(w, r["chosen_config"], p)][k]["e_occ_j"] - 1)
    res["naef_live_vs_paired_energy"] = {"median_rel_diff": float(np.median(diffs)) if diffs else None, "n": len(diffs)}
    # dynamic scenario
    dy = {}
    for r in D.dy: dy.setdefault((r["w"], r["k"]), {})[r["c"]] = r
    drows = []
    for (w, k), d in dy.items():
        for st, r in d.items():
            o = r["regret_ref"]; ex = json.loads(r["extra"])
            drows.append({"scheme": "dynamic", "strategy": st, "w": w, "p": "trace", "k": k, "regret_rel": (r["e_occ_j"] - o) / o, "correct": 0,
                          "breach": ex["breaches"] / ex["windows"], "switches": r["switches"], "dms": r["decision_ms"], "rt": r["rt_mean_ms"]})
    res["dynamic"] = summarise(drows); res["dynamic_switches"] = {st: float(np.mean([r["switches"] for r in drows if r["strategy"] == st])) for st in res["dynamic"]}
    # hypothesis H4 tests (Holm over the family)
    t = [dict(scheme="held_out", **paired_test(held, "naef_rule", "best_single")), dict(scheme="held_out", **paired_test(held, "naef_tree", "best_single")),
         dict(scheme="leave_one_profile_out", **paired_test(lopo, "naef_rule", "best_single")), dict(scheme="dynamic", **paired_test(drows, "naef_rule", "best_single")),
         dict(scheme="dynamic", **paired_test(drows, "naef_tree", "best_single"))]
    for x, q in zip(t, holm([x["p_value"] for x in t])): x["p_holm"] = q
    if len(dy):
        ks = sorted({k for (w, k) in dy}); 
        M = np.array([[np.mean([r["regret_rel"] for r in drows if r["strategy"] == st and r["k"] == k]) for st in ("default_c1", "best_single", "naef_rule", "naef_tree")] for k in ks])
        if len(M) >= 2: chi, p, W = friedman(M); res["dynamic_friedman"] = {"chi2": chi, "p": p, "kendall_w": W}
    res["H4_tests"] = t
    res["H4"] = {"regret_lower_than_best_single": bool(any(x["scheme"] == "held_out" and x["a"] == "naef_rule" and x["p_holm"] < .05 for x in t)),
                 "overhead_ok": res["overhead"]["met"]}
    db.many("INSERT INTO validation(experiment_id,scheme,strategy,workload,profile_id,replicate,regret_rel,correct,overhead_pct,extra) VALUES(?,?,?,?,?,?,?,?,?,?)",
            [(eid, r["scheme"], r["strategy"], r["w"], r["p"], r["k"], r["regret_rel"], r["correct"], None, json.dumps({k: r[k] for k in ("breach", "chosen", "oracle") if k in r})) for r in held + lopo + drows])
    return res
