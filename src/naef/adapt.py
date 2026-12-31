"""Network-Aware Energy-efficient Framework: predict energy / response time / wall time per configuration from the network state and workload,
drop infeasible configurations, choose by priority, with hysteresis and a distilled decision tree.
The decision is applied to serving by the caller (runner / client); this module never just "displays" it."""
import math, time
import numpy as np
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import KFold
from sklearn.tree import DecisionTreeClassifier
from .constants import CONFIG_SPEC, Config
from .serving.engine import PAYLOAD_BYTES, RESPONSE_BYTES, WORKLOADS
from .cost import Pricing

CONFIGS = [c.value for c in Config]
BATCH = {c.value: CONFIG_SPEC[c]["batch"] for c in Config}
VARIANT = {c.value: CONFIG_SPEC[c]["variant"] for c in Config}
# Priority presets: weights (w_E, w_T, w_C). energy-focused = pure energy; latency-relaxed doubles the limit.
PRIORITIES = {"energy": (1.0, 0.0, 0.0), "balanced": (0.4, 0.4, 0.2), "cost": (0.2, 0.2, 0.6), "latency_relaxed": (0.8, 0.1, 0.1)}
DEFAULT_LIMITS_MS = {"W1": 3000.0, "W2": 1500.0, "W3": 1000.0}      # ASSUMPTION: the proposal does not give values
TARGETS = ("e_occ", "rt", "wall")

def _lin_feats(f):
    rtt, jit, loss, down, up = f[:5]
    return [math.log(max(rtt, 1)), math.log(jit + 1), math.log(loss + 0.1), -math.log(max(down, .05)), -math.log(max(up, .05))]

class Predictor:
    """Per (workload, config, target): linear model on log features vs gradient-boosted trees; best by CV RMSE."""
    def __init__(self, X, y, seed=0, kind=None):
        X, y = np.asarray(X, float), np.asarray(y, float)
        XL = np.array([_lin_feats(r) for r in X]); ly = np.log(np.maximum(y, 1e-9))
        def cv(kind):
            err = []
            for tr, te in KFold(4, shuffle=True, random_state=seed).split(X):
                p = self._fit(kind, X[tr], XL[tr], y[tr], ly[tr], seed)
                err.append(np.mean((self._pred(kind, p, X[te], XL[te]) - y[te]) ** 2))
            return float(np.sqrt(np.mean(err)))
        self.cv = {} if kind else {"lr": cv("lr"), "gbt": cv("gbt")}
        self.kind = kind or min(self.cv, key=self.cv.get)
        self.m = self._fit(self.kind, X, XL, y, ly, seed)

    @staticmethod
    def _fit(kind, X, XL, y, ly, seed):
        if kind == "lr": return LinearRegression().fit(XL, ly)
        return GradientBoostingRegressor(n_estimators=60, max_depth=2, learning_rate=.1, random_state=seed).fit(X, y)

    @staticmethod
    def _pred(kind, m, X, XL):
        return np.exp(m.predict(XL)) if kind == "lr" else m.predict(X)

    def predict(self, f):
        return float(self.predict_many([f])[0])

    def predict_many(self, F):
        F = np.asarray(F, float)
        return self._pred(self.kind, self.m, F, np.array([_lin_feats(r) for r in F]))

class NAEF:
    def __init__(self, accuracy, pricing=None, limits=None, hysteresis_k=2):
        """accuracy: {workload: {variant: model accuracy}}"""
        self.acc, self.pricing = accuracy, pricing or Pricing()
        self.limits, self.k = limits or dict(DEFAULT_LIMITS_MS), hysteresis_k
        self.models, self.trees, self.report = {}, {}, {}

    # ---------- fitting ----------
    def fit(self, rows, seed=0, kinds=None):
        """rows: dicts with workload, config, feats(6), e_occ (J/inf), rt (ms), wall (s/inf)."""
        by = {}
        for r in rows:
            by.setdefault((r["workload"], r["config"]), []).append(r)
        for (w, c), rs in by.items():
            X = [r["feats"] for r in rs]
            for t in TARGETS:
                p = Predictor(X, [r[t] for r in rs], seed, (kinds or {}).get(f"{w}/{c}/{t}")); self.models[(w, c, t)] = p
                self.report[f"{w}/{c}/{t}"] = {"chosen": p.kind, "cv_rmse": p.cv, "n": len(rs)}
        return self

    # ---------- prediction and selection ----------
    def predict_all(self, wl, f):
        out = {}
        for c in CONFIGS:
            e, rt, wall = (self.models[(wl, c, t)].predict(f) for t in TARGETS)
            wire = (PAYLOAD_BYTES[wl] + RESPONSE_BYTES) * (1 + f[2] / 100.0)
            cost = 1000 * (wall / 3600 * self.pricing.instance_usd_h + wire / 1e9 * self.pricing.data_usd_gb)
            out[c] = {"e": e, "rt": rt, "cost": cost, "acc_ok": self._acc_ok(wl, c)}
        return out

    def _acc_ok(self, wl, c):
        a = self.acc[wl]; return a[VARIANT[c]] >= a["full"] - 0.01 - 1e-9

    def choose_many(self, F, wl, priority="energy"):
        """Vectorised selection for many network states (used to distil the tree); same rule as choose()."""
        F = np.asarray(F, float); n = len(F); lim = self.limits[wl] * (2.0 if priority == "latency_relaxed" else 1.0)
        E, RT, C = np.empty((n, 4)), np.empty((n, 4)), np.empty((n, 4)); ok = np.array([self._acc_ok(wl, c) for c in CONFIGS])
        wire = (PAYLOAD_BYTES[wl] + RESPONSE_BYTES) * (1 + F[:, 2] / 100.0)
        for j, c in enumerate(CONFIGS):
            E[:, j], RT[:, j], wall = (self.models[(wl, c, t)].predict_many(F) for t in TARGETS)
            C[:, j] = 1000 * (wall / 3600 * self.pricing.instance_usd_h + wire / 1e9 * self.pricing.data_usd_gb)
        feas = (RT <= lim) & ok[None, :]; wE, wT, wC = PRIORITIES[priority]
        out = np.empty(n, int)
        for i in range(n):
            f = np.where(feas[i])[0]
            if len(f) == 0: out[i] = int(RT[i].argmin()); continue
            mx = [max(A[i, f].max(), 1e-12) for A in (E, RT, C)]
            sc = lambda j, w=(wE, wT, wC): w[0] * E[i, j] / mx[0] + w[1] * RT[i, j] / mx[1] + w[2] * C[i, j] / mx[2]
            if priority == "energy":
                best = E[i, f].min(); f = [j for j in f if E[i, j] <= best * 1.01]; sc = lambda j: .4 * E[i, j] / mx[0] + .4 * RT[i, j] / mx[1] + .2 * C[i, j] / mx[2]
            out[i] = min(f, key=sc)
        return out

    def choose(self, preds, wl, priority="energy", limit=None):
        lim = (limit or self.limits[wl]) * (2.0 if priority == "latency_relaxed" else 1.0)
        feas = [c for c in CONFIGS if preds[c]["rt"] <= lim and preds[c]["acc_ok"]]
        if not feas:
            return min(CONFIGS, key=lambda c: preds[c]["rt"]), False
        wE, wT, wC = PRIORITIES[priority]
        mx = {k: max(preds[c][k] for c in feas) or 1.0 for k in ("e", "rt", "cost")}
        score = lambda c: wE * preds[c]["e"] / mx["e"] + wT * preds[c]["rt"] / mx["rt"] + wC * preds[c]["cost"] / mx["cost"]
        if priority == "energy":                       # lowest energy; ties (within 1%) broken by S(m) with balanced weights
            best = min(preds[c]["e"] for c in feas); tied = [c for c in feas if preds[c]["e"] <= best * 1.01]
            return min(tied, key=lambda c: (.4 * preds[c]["e"] / mx["e"] + .4 * preds[c]["rt"] / mx["rt"] + .2 * preds[c]["cost"] / mx["cost"])), True
        return min(feas, key=score), True

    def decide(self, wl, state, priority="energy", limit=None):
        t0 = time.perf_counter(); f = state.features() if hasattr(state, "features") else list(state)
        preds = self.predict_all(wl, f); c, ok = self.choose(preds, wl, priority, limit)
        return {"config": c, "feasible": ok, "predictions": preds, "decision_ms": (time.perf_counter() - t0) * 1000, "method": "rule"}

    # ---------- distilled decision tree ----------
    def distil_tree(self, wl, priority="energy", n=3000, seed=0, depth=4):
        rng = np.random.default_rng(seed)
        X = np.column_stack([np.exp(rng.uniform(math.log(20), math.log(600), n)), np.exp(rng.uniform(math.log(3), math.log(200), n)),
                             np.exp(rng.uniform(math.log(.1), math.log(10), n)), np.exp(rng.uniform(math.log(.4), math.log(40), n)),
                             np.exp(rng.uniform(math.log(.2), math.log(20), n)), (rng.random(n) < .1).astype(float)])
        y = self.choose_many(X, wl, priority)
        t = DecisionTreeClassifier(max_depth=depth, random_state=seed).fit(X, y); tr = t.tree_
        self.trees[(wl, priority)] = {"feature": tr.feature.tolist(), "thr": tr.threshold.tolist(), "left": tr.children_left.tolist(),
                                       "right": tr.children_right.tolist(), "cls": [int(t.classes_[v.argmax()]) for v in tr.value[:, 0, :]],
                                       "fidelity": float(t.score(X, y)), "nodes": int(tr.node_count)}
        return self.trees[(wl, priority)]

    def decide_tree(self, wl, state, priority="energy"):
        t0 = time.perf_counter(); T = self.trees[(wl, priority)]; f = state.features(); n = 0
        while T["left"][n] != -1:
            n = T["left"][n] if f[T["feature"][n]] <= T["thr"][n] else T["right"][n]
        return {"config": CONFIGS[T["cls"][n]], "decision_ms": (time.perf_counter() - t0) * 1000, "method": "tree"}

class Controller:
    """Applies decisions with hysteresis: a switch needs `k` consecutive agreeing windows, unless the current
    configuration would breach the response-time limit or accuracy floor (then switch at once)."""
    def __init__(self, naef, wl, priority="energy", method="rule", limit=None):
        self.n, self.wl, self.p, self.method, self.limit = naef, wl, priority, method, limit
        self.cur, self.cand, self.cnt, self.switches = None, None, 0, 0

    def step(self, state):
        if self.method == "tree":
            d = self.n.decide_tree(self.wl, state, self.p); preds = None; feasible_cur = True
        else:
            d = self.n.decide(self.wl, state, self.p, self.limit); preds = d["predictions"]; feasible_cur = True
        want, prev, held = d["config"], self.cur, False
        if self.cur is None:
            self.cur = want
        elif want != self.cur:
            if preds is not None:
                lim = (self.limit or self.n.limits[self.wl]) * (2.0 if self.p == "latency_relaxed" else 1.0)
                feasible_cur = preds[self.cur]["rt"] <= lim and preds[self.cur]["acc_ok"]
            self.cnt = self.cnt + 1 if want == self.cand else 1; self.cand = want
            if not feasible_cur or self.cnt >= self.n.k:
                self.cur, self.cnt = want, 0
            else:
                held = True
        else:
            self.cand, self.cnt = None, 0
        switched = prev is not None and self.cur != prev
        self.switches += int(switched)
        return {"config": self.cur, "wanted": want, "previous": prev, "switched": switched, "held": held,
                "decision_ms": d["decision_ms"], "predictions": preds}
