"""Executes one run. SIMULATED mode: real ONNX compute + virtual network + modelled power (provenance 'simulated').
TESTBED mode: real HTTP to the serving node, real (tc-emulated) link, server-side utilisation telemetry -> estimated energy."""
import base64, json, math, time
from dataclasses import dataclass, field
import numpy as np
from .adapt import NAEF, Controller, CONFIGS, BATCH, VARIANT, DEFAULT_LIMITS_MS
from .cost import Pricing, cost_per_1000
from .energy import PowerModel
from .netsim import NetState, Link, probe_estimate
from .serving.engine import Engine, PAYLOAD_BYTES, RESPONSE_BYTES

GAP_MS = 20.0           # inter-arrival gap while the client assembles a batch (ASSUMPTION, see ADR)
WINDOW_N = 16           # inferences per dynamic-scenario window
N_WINDOWS = 12

@dataclass
class Ctx:
    engine: Engine
    profiles: dict                       # id -> NetState
    power: PowerModel = field(default_factory=PowerModel)
    pricing: Pricing = field(default_factory=Pricing)
    n_infer: int = 48
    overhead_ms: float = 1.5             # serving-stack overhead per request (measure it in testbed mode)
    p5_multiplier: float = 60.0          # P5 outage rate multiplier (decision pending, ADR 0001-G)
    limits: dict = field(default_factory=lambda: dict(DEFAULT_LIMITS_MS))
    priority: str = "energy"
    naef: NAEF = None
    best_single: dict = field(default_factory=dict)
    trace_fn: callable = None
    fail_hook: callable = None
    mode: str = "simulated"
    http: object = None                  # testbed: object with post(path, json) -> dict
    apply_state: callable = None         # testbed: shape the link to a NetState (tc)
    verify_state: callable = None        # testbed: fidelity check (within 10%)
    _last_prof: str = None
    _win: dict = field(default_factory=dict)
    _ref: dict = field(default_factory=dict)

def _ref_preds(ctx, wl, seed, n, X):
    k = (wl, seed, n)
    if k not in ctx._ref:
        ctx._ref[k] = np.concatenate([ctx.engine.infer(wl, "full", X[i:i + 64])[0] for i in range(0, len(X), 64)]).argmax(1)
    return ctx._ref[k]

def run_config(ctx, wl, cfg, state, seed, n, link_seed=None):
    """One batch of n inferences under configuration cfg. Returns the measured/estimated record."""
    if ctx.mode == "testbed":
        return run_config_testbed(ctx, wl, cfg, state, seed, n)
    b, variant = BATCH[cfg], VARIANT[cfg]
    X, y = ctx.engine.inputs(wl, seed, n)
    ctx.engine.infer(wl, variant, X[:b])                            # warm-up run, discarded
    link = Link(state, np.random.default_rng([link_seed if link_seed is not None else seed, 17]), ctx.p5_multiplier)
    rts, preds, busy, wall, wire_total = [], [], 0.0, 0.0, 0.0
    for i in range(0, n, b):
        xb = X[i:i + b]; m = len(xb)
        out, comp = ctx.engine.infer(wl, variant, xb)
        net_ms, wire = link.transfer_ms(PAYLOAD_BYTES[wl] * m, RESPONSE_BYTES * m)
        svc_ms = comp * 1000 + ctx.overhead_ms
        waits = [(m - 1 - j) * GAP_MS for j in range(m)]            # earlier inputs wait for the batch to fill
        req_ms = net_ms + svc_ms
        rts.extend(w + req_ms for w in waits); preds.extend(out.argmax(1).tolist())
        span = waits[0] + req_ms; link.advance(span)
        busy += svc_ms / 1000; wall += span / 1000; wire_total += wire
    acc = float((np.array(preds) == y).mean()) if y is not None else float((np.array(preds) == _ref_preds(ctx, wl, seed, n, X)).mean())
    e = ctx.power.per_inference(busy, wall, n); c = cost_per_1000(wall, wire_total, n, ctx.pricing)
    rts = np.array(rts)
    return {"n_inf": n, "rt_mean_ms": float(rts.mean()), "rt_median_ms": float(np.median(rts)), "rt_p95_ms": float(np.percentile(rts, 95)),
            "accuracy": acc, "bytes_up": float(PAYLOAD_BYTES[wl] * n), "bytes_down": float(RESPONSE_BYTES * n), "wall_s": wall, "busy_s": busy,
            "u_mean": e["u_mean"], "e_active_j": e["e_active"], "e_occ_j": e["e_occ"], "e_low_j": e["e_low"], "e_high_j": e["e_high"],
            "cost_usd_1000": c["usd"], "cost_ngn_1000": c["ngn"]}

def run_config_testbed(ctx, wl, cfg, state, seed, n):
    """REAL path: HTTP to the serving node over the (tc-emulated) link. Energy = power model applied to the node's CPU
    utilisation samples (ESTIMATED, never measured on the VM)."""
    b, variant = BATCH[cfg], VARIANT[cfg]; X, y = ctx.engine.inputs(wl, seed, n); post = ctx.http.post
    def call(xb):
        t = time.perf_counter()
        r = post("/infer", {"workload": wl, "variant": variant, "dtype": str(xb.dtype), "shape": list(xb.shape), "data": base64.b64encode(np.ascontiguousarray(xb).tobytes()).decode()})
        return (time.perf_counter() - t) * 1000, r
    call(X[:b])                                                     # warm-up, discarded
    post("/telemetry/start", {}); t0 = time.perf_counter(); rts, preds, wire = [], [], 0.0
    for i in range(0, n, b):
        xb = X[i:i + b]; m = len(xb)
        if m > 1: time.sleep((m - 1) * GAP_MS / 1000)               # real batch-assembly wait
        ms, r = call(xb); out = np.frombuffer(base64.b64decode(r["logits"]), np.float32).reshape(r["shape"])
        rts.extend((m - 1 - j) * GAP_MS + ms for j in range(m)); preds.extend(out.argmax(1).tolist()); wire += xb.nbytes * 4 / 3 + len(r["logits"])
    wall = time.perf_counter() - t0; smp = post("/telemetry/stop", {})["samples"]
    ub = float(np.mean([x[1] for x in smp])) if smp else 0.0        # P is linear in u, so mean power = P(mean u)
    occ = float(ctx.power.power(ub)) * wall
    act = max(0.0, occ - ctx.power.p_idle * wall); z = 1.96 * ctx.power.resid_sd * wall
    acc = float((np.array(preds) == y).mean()) if y is not None else float((np.array(preds) == _ref_preds(ctx, wl, seed, n, X)).mean())
    c = cost_per_1000(wall, wire, n, ctx.pricing); rts = np.array(rts)
    return {"n_inf": n, "rt_mean_ms": float(rts.mean()), "rt_median_ms": float(np.median(rts)), "rt_p95_ms": float(np.percentile(rts, 95)), "accuracy": acc,
            "bytes_up": float(PAYLOAD_BYTES[wl] * n), "bytes_down": float(RESPONSE_BYTES * n), "wall_s": wall, "busy_s": ub * wall, "u_mean": ub, "e_active_j": act / n,
            "e_occ_j": occ / n, "e_low_j": max(0, occ - z) / n, "e_high_j": (occ + z) / n, "cost_usd_1000": c["usd"], "cost_ngn_1000": c["ngn"]}

class HttpClient:
    """Minimal JSON client for the serving node (httpx)."""
    def __init__(self, base, token="", client=None):
        import httpx
        self.c = client or httpx.Client(base_url=base, timeout=120, headers={"Authorization": f"Bearer {token}"} if token else {})
    def post(self, path, json):
        r = self.c.post(path, json=json); r.raise_for_status(); return r.json()

def est_features(state, seed):
    return probe_estimate(state, np.random.default_rng([seed, 99])).features()

def execute_run(ctx, row):
    """row: a runs-table dict. Returns (result dict, decisions list, chosen config)."""
    if ctx.fail_hook: ctx.fail_hook(row["run_id"], row["attempt"])
    wl, ph, seed = row["workload"], row["phase"], row["seed"]
    if ctx.mode == "testbed" and ph != "dynamic" and ctx.apply_state and row["profile_id"] != ctx._last_prof:
        ctx.apply_state(ctx.profiles[row["profile_id"]]);  ctx.verify_state and ctx.verify_state(ctx.profiles[row["profile_id"]]); ctx._last_prof = row["profile_id"]
    if ph == "dynamic":
        return run_dynamic(ctx, row)
    state = ctx.profiles[row["profile_id"]]; feats = est_features(state, seed); decisions, chosen = [], row["config"]
    extra = {"feats": feats}; dms = None
    if ph == "naef":
        est = NetState(*feats[:5], recent_failure=bool(feats[5]))
        d = ctx.naef.decide(wl, est, ctx.priority); chosen, dms = d["config"], d["decision_ms"]
        decisions.append({"win": 0, "chosen": chosen, "previous": None, "switched": 0, "held": 0, "decision_ms": dms, "features": feats,
                          "predictions": d["predictions"]})
        extra["feasible_pred"] = d["feasible"]
    r = run_config(ctx, wl, chosen, state, seed, ctx.n_infer)
    r.update({"decision_ms": dms, "switches": 0, "extra": json.dumps(extra)})
    return r, decisions, chosen

# ---------------- dynamic scenario ----------------
def window_eval(ctx, wl, rep, w, state, seed):
    k = (wl, rep, w)
    if k not in ctx._win:
        if ctx.mode == "testbed" and ctx.apply_state: ctx.apply_state(state)
        ctx._win[k] = {c: run_config(ctx, wl, c, state, seed + w * 101, WINDOW_N, link_seed=seed + w) for c in CONFIGS}
    return ctx._win[k]

def run_dynamic(ctx, row):
    wl, strat, rep, seed = row["workload"], row["config"], row["replicate"], row["seed"]
    trace = ctx.trace_fn(seed, N_WINDOWS); lim = ctx.limits[wl]
    ctrl = None
    if strat in ("naef_rule", "naef_tree"):
        ctrl = Controller(ctx.naef, wl, ctx.priority, "tree" if strat == "naef_tree" else "rule")
    tot = {"e": 0.0, "rt": [], "wall": 0.0, "busy": 0.0, "usd": 0.0, "ngn": 0.0, "acc": 0.0, "br": 0, "up": 0.0, "dn": 0.0, "oracle": 0.0, "dms": []}
    chosen_seq, decisions = [], []
    for w, st in enumerate(trace):
        ev = window_eval(ctx, wl, rep, w, st, seed)
        if strat == "default_c1": c, dd = "C1", None
        elif strat == "best_single": c, dd = ctx.best_single[wl], None
        else:
            est = NetState(*est_features(st, seed + w)[:5], recent_failure=st.recent_failure)
            dd = ctrl.step(est); c = dd["config"]; tot["dms"].append(dd["decision_ms"])
            decisions.append({"win": w, "chosen": c, "previous": dd["previous"], "switched": int(dd["switched"]), "held": int(dd["held"]),
                              "decision_ms": dd["decision_ms"], "features": est.features(), "predictions": dd["predictions"]})
        r = ev[c]; n = r["n_inf"]; tot["e"] += r["e_occ_j"] * n; tot["wall"] += r["wall_s"]; tot["busy"] += r["busy_s"]
        tot["usd"] += r["cost_usd_1000"] * n; tot["ngn"] += r["cost_ngn_1000"] * n; tot["acc"] += r["accuracy"] * n
        tot["rt"].append(r["rt_mean_ms"]); tot["br"] += int(r["rt_mean_ms"] > lim); chosen_seq.append(c)
        tot["up"] += r["bytes_up"]; tot["dn"] += r["bytes_down"]
        feas = [x for x in CONFIGS if ev[x]["rt_mean_ms"] <= lim and ctx.naef._acc_ok(wl, x)] or [min(CONFIGS, key=lambda x: ev[x]["rt_mean_ms"])]
        tot["oracle"] += min(ev[x]["e_occ_j"] for x in feas) * n
    N = len(trace) * WINDOW_N; rts = np.array(tot["rt"])
    res = {"n_inf": N, "rt_mean_ms": float(rts.mean()), "rt_median_ms": float(np.median(rts)), "rt_p95_ms": float(np.percentile(rts, 95)),
           "accuracy": tot["acc"] / N, "bytes_up": tot["up"], "bytes_down": tot["dn"], "wall_s": tot["wall"], "busy_s": tot["busy"],
           "u_mean": tot["busy"] / tot["wall"], "e_active_j": None, "e_occ_j": tot["e"] / N, "e_low_j": None, "e_high_j": None,
           "cost_usd_1000": tot["usd"] / N, "cost_ngn_1000": tot["ngn"] / N,
           "decision_ms": float(np.mean(tot["dms"])) if tot["dms"] else None, "switches": ctrl.switches if ctrl else 0,
           "regret_ref": tot["oracle"] / N, "extra": json.dumps({"breaches": tot["br"], "windows": len(trace), "seq": chosen_seq})}
    return res, decisions, ",".join(chosen_seq)

# ---------------- traces ----------------
def trace_from_samples(samples, seed, n=N_WINDOWS):
    """Replay a contiguous slice of a field series (proposal 3.1.8). Outage samples become a blackout window."""
    rng = np.random.default_rng(seed); series = {}
    for s in samples: series.setdefault((s.city, s.site_type, s.operator), []).append(s)
    key = sorted(series)[int(rng.integers(len(series)))]; ser = series[key]; i = int(rng.integers(0, len(ser) - n)); out = []
    last_ok = next((x for x in ser[i:] if not x.outage), ser[i])
    for s in ser[i:i + n]:
        if s.outage:
            out.append(NetState(last_ok.rtt_ms or 300, last_ok.jitter_ms or 80, 6.0, max(.5, (last_ok.down_mbps or 1) * .5), max(.2, (last_ok.up_mbps or .5) * .5),
                                recent_failure=True, stall_s=s.outage_s or 15.0))
        else:
            last_ok = s
            out.append(NetState(s.rtt_ms, s.jitter_ms, s.loss_pct, max(.3, s.down_mbps), max(.15, s.up_mbps)))
    return out

def trace_markov(profiles, seed, n=N_WINDOWS):
    """Fallback trace: random walk over P1..P5 with dwell times."""
    rng = np.random.default_rng(seed); ids = sorted(profiles); cur = 1; out = []
    while len(out) < n:
        for _ in range(int(rng.integers(2, 5))):
            out.append(profiles[ids[cur]])
        cur = int(np.clip(cur + rng.choice([-1, 1, 2]), 0, len(ids) - 1))
    return out[:n]
