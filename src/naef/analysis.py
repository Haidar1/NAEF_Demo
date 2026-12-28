"""Statistical analysis (proposal 3.1.7 and Table 3.5): Friedman + Wilcoxon with Holm, aligned rank transform ANOVA,
Kruskal-Wallis check, Kendall's W, rank-biserial effect sizes with bootstrap CIs, crossover interpolation, sensitivity."""
import json, math
import numpy as np
from scipy import stats as S
from .adapt import CONFIGS
from .cost import cost_per_1000, electricity_ngn_per_1000, sensitivity_grid, Pricing

PROFILES = ["P1", "P2", "P3", "P4", "P5"]; WL = ["W1", "W2", "W3"]

def holm(p):
    p = np.asarray(p, float); m = len(p); adj = np.empty(m); run = 0.0
    for r, i in enumerate(np.argsort(p)):
        run = max(run, (m - r) * p[i]); adj[i] = min(1.0, run)
    return adj.tolist()

def rank_biserial(a, b):
    d = np.asarray(a, float) - np.asarray(b, float); d = d[d != 0]
    if len(d) == 0: return 0.0
    r = S.rankdata(np.abs(d)); wp, wm = r[d > 0].sum(), r[d < 0].sum()
    return float((wp - wm) / (wp + wm))

def wilcoxon(a, b, alt="two-sided"):
    d = np.asarray(a, float) - np.asarray(b, float)
    if np.all(d == 0): return 1.0
    try: return float(S.wilcoxon(a, b, alternative=alt).pvalue)
    except ValueError: return 1.0

def boot_ci(fn, n, B=400, seed=0):
    rng = np.random.default_rng(seed); v = [fn(rng.integers(0, n, n)) for _ in range(B)]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]

def friedman(M):
    """M: (blocks, treatments). Returns chi2, p, Kendall's W."""
    n, k = M.shape; chi, p = S.friedmanchisquare(*[M[:, j] for j in range(k)])
    return float(chi), float(p), float(chi / (n * (k - 1)))

def art_anova(y, A, B):
    """Aligned rank transform two-factor ANOVA (balanced). Returns {effect: (F, p)}."""
    y, A, B = np.asarray(y, float), np.asarray(A), np.asarray(B)
    la, lb = sorted(set(A)), sorted(set(B)); a, b = len(la), len(lb); gm = y.mean()
    cell = {(i, j): y[(A == i) & (B == j)] for i in la for j in lb}; r = min(len(v) for v in cell.values())
    cm = {k: v.mean() for k, v in cell.items()}; rm = {i: y[A == i].mean() for i in la}; cl = {j: y[B == j].mean() for j in lb}
    out = {}
    for eff in ("A", "B", "AB"):
        al = np.array([y[t] - cm[(A[t], B[t])] + {"A": rm[A[t]] - gm, "B": cl[B[t]] - gm, "AB": cm[(A[t], B[t])] - rm[A[t]] - cl[B[t]] + gm}[eff] for t in range(len(y))])
        z = S.rankdata(al); zg = z.mean()
        zc = {k: z[(A == k[0]) & (B == k[1])].mean() for k in cell}; zr = {i: z[A == i].mean() for i in la}; zl = {j: z[B == j].mean() for j in lb}
        N = len(y); sse = sum(((z[(A == i) & (B == j)] - zc[(i, j)]) ** 2).sum() for i in la for j in lb); dfe = N - a * b
        ssa = b * r * sum((zr[i] - zg) ** 2 for i in la); ssb = a * r * sum((zl[j] - zg) ** 2 for j in lb)
        ssab = r * sum((zc[(i, j)] - zr[i] - zl[j] + zg) ** 2 for i in la for j in lb)
        ss, df = {"A": (ssa, a - 1), "B": (ssb, b - 1), "AB": (ssab, (a - 1) * (b - 1))}[eff]
        F = (ss / df) / (sse / dfe); out[eff] = (float(F), float(S.f.sf(F, df, dfe)))
    return out

class Data:
    """Completed fixed/naef/dynamic results of one experiment, indexed for analysis."""
    def __init__(self, db, eid):
        self.db, self.eid = db, eid
        self.exp = db.one("SELECT * FROM experiments WHERE experiment_id=?", (eid,)); self.params = json.loads(self.exp["params"])
        self.limits = self.params["limits"]; self.reps = self.exp["replicates"]; self.ntrain = round(self.reps * 2 / 3)
        rows = db.q("""SELECT r.workload w,r.config c,r.profile_id p,r.replicate k,r.phase,r.chosen_config,r.provenance prov,s.* FROM runs r JOIN results s USING(run_id)
                       WHERE r.experiment_id=? AND r.status='completed'""", (eid,))
        self.fx, self.nf, self.dy = {}, {}, []
        for r in rows:
            if r["phase"] == "fixed": self.fx.setdefault((r["w"], r["c"], r["p"]), {})[r["k"]] = r
            elif r["phase"] == "naef": self.nf.setdefault((r["w"], r["p"]), {})[r["k"]] = r
            else: self.dy.append(r)
        prof = json.load(open(db.setting("profiles_path", "config/profiles.json")))["profiles"]; self.sev = {p["profile_id"]: p["severity"] for p in prof}
        ks = [set(v) for v in self.fx.values()]; self.common = sorted(set.intersection(*ks)) if ks else []
    def arr(self, w, c, p, field, reps=None):
        reps = reps or self.common; d = self.fx[(w, c, p)]; return np.array([d[k][field] for k in reps], float)
    def test_reps(self): return [k for k in self.common if k > self.ntrain]
    def feasible(self, w, c, p, reps=None):
        reps = reps or self.common; d = self.fx[(w, c, p)]; return [d[k]["rt_mean_ms"] <= self.limits[w] for k in reps]

def sample_acc_ok(engine_acc, w, c):
    from .adapt import VARIANT
    return engine_acc[w][VARIANT[c]] >= engine_acc[w]["full"] - 0.01 - 1e-9

def oracle_cfg(D, acc, w, p, reps, field="e_occ_j"):
    """Best feasible configuration per replicate (measured)."""
    out = {}
    for k in reps:
        cand = [c for c in CONFIGS if D.fx[(w, c, p)][k]["rt_mean_ms"] <= D.limits[w] and sample_acc_ok(acc, w, c)] or [min(CONFIGS, key=lambda c: D.fx[(w, c, p)][k]["rt_mean_ms"])]
        out[k] = min(cand, key=lambda c: D.fx[(w, c, p)][k][field])
    return out

def crossover(D, acc, w, B=300, seed=0):
    ps = sorted(PROFILES, key=lambda p: D.sev[p]); sev = np.array([D.sev[p] for p in ps]); reps = D.common
    E = {c: np.array([D.arr(w, c, p, "e_occ_j") for p in ps]) for c in CONFIGS}; R = {c: np.array([D.arr(w, c, p, "rt_mean_ms") for p in ps]) for c in CONFIGS}
    def best(idx):
        out = []
        for j in range(len(ps)):
            feas = [c for c in CONFIGS if np.median(R[c][j][idx]) <= D.limits[w] and sample_acc_ok(acc, w, c)] or [min(CONFIGS, key=lambda c: np.median(R[c][j][idx]))]
            out.append(min(feas, key=lambda c: np.median(E[c][j][idx])))
        return out
    def points(idx):
        bs = best(idx); pts = []
        for j in range(len(ps) - 1):
            if bs[j] != bs[j + 1]:
                a, b = bs[j], bs[j + 1]; d = [np.median(E[a][t][idx]) - np.median(E[b][t][idx]) for t in (j, j + 1)]
                f = 0.5 if d[0] == d[1] else float(np.clip(-d[0] / (d[1] - d[0]), 0, 1))
                if d[0] * d[1] > 0:                      # energy curves do not cross: the change is forced by the response-time limit
                    r = [np.median(R[b][t][idx]) - D.limits[w] for t in (j, j + 1)]; f = float(np.clip(-r[0] / (r[1] - r[0]), 0, 1)) if r[0] != r[1] else .5
                pts.append({"from": a, "to": b, "between": [ps[j], ps[j + 1]], "severity": float(sev[j] + f * (sev[j + 1] - sev[j]))})
        return bs, pts
    idx0 = np.arange(len(reps)); bs, pts = points(idx0); rng = np.random.default_rng(seed); boots = []
    for _ in range(B):
        idx = rng.integers(0, len(reps), len(reps)); boots.append(points(idx)[1])
    for q in pts:
        v = [x["severity"] for bp in boots for x in bp if x["between"] == q["between"] and x["from"] == q["from"] and x["to"] == q["to"]]
        q["ci95"] = [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] if len(v) >= 10 else None; q["boot_share"] = len(v) / B
    return {"profiles": ps, "best": dict(zip(ps, bs)), "points": pts}

def run_analysis(db, eid, engine, B=300):
    D = Data(db, eid); acc = {w: {"full": engine.model_accuracy(w, "full"), "int8": engine.model_accuracy(w, "int8")} for w in WL}
    out = {"experiment": eid, "n_common_replicates": len(D.common), "provenance": sorted({r["prov"] for v in D.fx.values() for r in v.values()}), "limits": D.limits}
    # per-cell summaries (median, IQR, bounds)
    cells = []
    for (w, c, p), d in sorted(D.fx.items()):
        e = D.arr(w, c, p, "e_occ_j"); a = D.arr(w, c, p, "e_active_j"); rt = D.arr(w, c, p, "rt_mean_ms")
        cells.append({"w": w, "c": c, "p": p, "e_occ": float(np.median(e)), "e_active": float(np.median(a)), "e_low": float(np.median(D.arr(w, c, p, "e_low_j"))),
                      "e_high": float(np.median(D.arr(w, c, p, "e_high_j"))), "rt_mean": float(np.median(rt)), "rt_p95": float(np.median(D.arr(w, c, p, "rt_p95_ms"))),
                      "usd": float(np.median(D.arr(w, c, p, "cost_usd_1000"))), "ngn": float(np.median(D.arr(w, c, p, "cost_ngn_1000"))),
                      "acc": float(np.median(D.arr(w, c, p, "accuracy"))), "feasible": bool(np.median(rt) <= D.limits[w])})
    out["cells"] = cells
    # RQ/H1: profile effect under C1 (Friedman, blocks = replicates) + ART + Kruskal-Wallis check
    h1 = []
    for w in WL:
        M = np.column_stack([D.arr(w, "C1", p, "e_occ_j") for p in PROFILES]); chi, p, W = friedman(M)
        n = len(D.common); ci = boot_ci(lambda i: friedman(M[i])[2], n, 150)
        kw = float(S.kruskal(*[M[:, j] for j in range(5)]).pvalue)
        h1.append({"w": w, "friedman_chi2": chi, "p": p, "kendall_w": W, "w_ci95": ci, "kruskal_p": kw})
    for h, q in zip(h1, holm([h["p"] for h in h1])): h["p_holm"] = q
    out["H1"] = {"tests": h1, "supported": any(h["p_holm"] < .05 for h in h1)}
    art = {}
    for w in WL:
        y, A, Bf = [], [], []
        for p in PROFILES:
            for c in CONFIGS:
                v = D.arr(w, c, p, "e_occ_j"); y += v.tolist(); A += [p] * len(v); Bf += [c] * len(v)
        art[w] = {k: {"F": v[0], "p": v[1]} for k, v in art_anova(y, A, Bf).items()}
    out["ART"] = art
    # Friedman across configs per cell + Wilcoxon post hoc with Holm
    fr, post = [], []
    for w in WL:
        for p in PROFILES:
            M = np.column_stack([D.arr(w, c, p, "e_occ_j") for c in CONFIGS]); chi, pv, W = friedman(M)
            fr.append({"w": w, "p": p, "chi2": chi, "p_value": pv, "kendall_w": W})
    for f, q in zip(fr, holm([f["p_value"] for f in fr])): f["p_holm"] = q
    pairs = [(a, b) for i, a in enumerate(CONFIGS) for b in CONFIGS[i + 1:]]
    for w in WL:
        for p in PROFILES:
            fam = []
            for a, b in pairs:
                x, y_ = D.arr(w, a, p, "e_occ_j"), D.arr(w, b, p, "e_occ_j"); fam.append({"w": w, "p": p, "a": a, "b": b, "p_value": wilcoxon(x, y_), "r_rb": rank_biserial(x, y_),
                    "median_diff": float(np.median(x - y_))})
            for f, q in zip(fam, holm([f["p_value"] for f in fam])): f["p_holm"] = q
            post += fam
    out["friedman_cells"], out["wilcoxon_pairs"] = fr, post
    # H2: degraded profiles, C2..C4 vs C1, one-sided, Holm over the family; feasibility reported
    h2 = []
    for w in WL:
        for p in ("P3", "P4", "P5"):
            for c in ("C2", "C3", "C4"):
                x, y_ = D.arr(w, c, p, "e_occ_j"), D.arr(w, "C1", p, "e_occ_j")
                h2.append({"w": w, "p": p, "c": c, "p_value": wilcoxon(x, y_, "less"), "median_saving": float(1 - np.median(x) / np.median(y_)),
                           "r_rb": rank_biserial(x, y_), "r_ci95": boot_ci(lambda i: rank_biserial(x[i], y_[i]), len(x), 150),
                           "within_limit": bool(np.median(D.arr(w, c, p, "rt_mean_ms")) <= D.limits[w]), "acc_ok": sample_acc_ok(acc, w, c)})
    for h, q in zip(h2, holm([h["p_value"] for h in h2])): h["p_holm"] = q; h["supported"] = bool(q < .05 and h["within_limit"] and h["acc_ok"] and h["median_saving"] > 0)
    out["H2"] = {"tests": h2, "n_supported": sum(h["supported"] for h in h2), "n": len(h2)}
    # H3 crossovers
    xo = {w: crossover(D, acc, w, B) for w in WL}
    out["H3"] = {"crossovers": xo, "supported": any(len({v for v in x["best"].values()}) > 1 for x in xo.values())}
    out["sensitivity"] = sensitivity(db, D, eid)
    return out

def sensitivity(db, D, eid):
    base = Pricing(**D.params["pricing"]); res = []
    rows = db.q("SELECT r.workload w,r.config c,r.profile_id p,s.wall_s,s.bytes_up+s.bytes_down b,s.n_inf n,s.e_occ_j FROM runs r JOIN results s USING(run_id) WHERE r.experiment_id=? AND r.phase='fixed' AND r.status='completed'", (eid,))
    for name, pr in sensitivity_grid(base).items():
        best = {}
        for r in rows:
            cost = cost_per_1000(r["wall_s"], r["b"], r["n"], pr)["usd"]; best.setdefault((r["w"], r["p"], r["c"]), []).append(cost)
        pick = {}
        for (w, p, c), v in best.items():
            if D.fx[(w, c, p)] and np.median(D.arr(w, c, p, "rt_mean_ms")) <= D.limits[w]:
                if (w, p) not in pick or np.median(v) < pick[(w, p)][1]: pick[(w, p)] = (c, float(np.median(v)))
        res.append({"scenario": name, "cheapest": {f"{w}/{p}": v[0] for (w, p), v in sorted(pick.items())}, "median_usd_1000": float(np.median([v[1] for v in pick.values()]))})
    el = {}
    for src, t in (("grid", base.tariff_grid_ngn_kwh), ("generator", base.tariff_gen_ngn_kwh)):
        v = [electricity_ngn_per_1000(c["e_occ"], t) for c in [{"e_occ": float(np.median(D.arr(w, "C1", p, "e_occ_j")))} for w in WL for p in PROFILES]]
        el[src] = {"tariff_ngn_kwh": t, "median_ngn_per_1000_C1": float(np.median(v))}
    return {"pricing_scenarios": res, "electricity": el}
