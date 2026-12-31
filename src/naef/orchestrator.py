"""Experiment orchestration: scheduling, randomised order, warm-up, failure detection, retry, exclusion, resume,
approval gate, phase sequencing (fixed -> fit Network-Aware Energy-efficient Framework -> Network-Aware Energy-efficient Framework -> dynamic)."""
import json, math, os, threading
from datetime import datetime, timezone
import numpy as np
from .design import full_design
from .provenance import capture_environment
from .adapt import NAEF, CONFIGS
from .runner import Ctx, execute_run, trace_from_samples, trace_markov
from .netsim import NetState
from .serving.engine import Engine

RESULT_COLS = ["n_inf", "rt_mean_ms", "rt_median_ms", "rt_p95_ms", "accuracy", "bytes_up", "bytes_down", "wall_s", "busy_s", "u_mean",
               "e_active_j", "e_occ_j", "e_low_j", "e_high_j", "cost_usd_1000", "cost_ngn_1000", "decision_ms", "switches", "regret_ref", "extra"]
now = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")

def load_profiles(path):
    d = json.load(open(path)); return {p["profile_id"]: NetState.from_profile(p) for p in d["profiles"]}, d

def make_ctx(models_dir="data/models", profiles_path="config/profiles.json", samples_path=None, **kw):
    prof, _ = load_profiles(profiles_path); eng = Engine(models_dir)
    ctx = Ctx(engine=eng, profiles=prof, **kw)
    if samples_path and os.path.exists(samples_path):
        from .netmon.samples import read_csv
        smp = read_csv(samples_path); ctx.trace_fn = lambda seed, n: trace_from_samples(smp, seed, n)
    else:
        ctx.trace_fn = lambda seed, n: trace_markov(prof, seed, n)
    return ctx

class Orchestrator:
    def __init__(self, db, ctx):
        self.db, self.ctx = db, ctx

    # ---- lifecycle ----
    def create(self, name, mode="simulated", master_seed=20261217, replicates=30, n_infer=48, user="system", params=None):
        env = self.db.x("INSERT INTO environment_snapshots(payload) VALUES(?)", (json.dumps(capture_environment()),))
        params = dict(params or {}, power=self.ctx.power.to_dict(), pricing=self.ctx.pricing.to_dict(), limits=self.ctx.limits,
                      overhead_ms=self.ctx.overhead_ms, p5_multiplier=self.ctx.p5_multiplier, priority=self.ctx.priority)
        eid = self.db.x("INSERT INTO experiments(name,mode,master_seed,replicates,n_infer,params,env_id,created_by) VALUES(?,?,?,?,?,?,?,?)",
                        (name, mode, master_seed, replicates, n_infer, json.dumps(params), env, user))
        dyn = min(10, replicates)
        rows = [(r["run_id"] + f"@{eid}", eid, r["phase"], r["workload"], r["config"], None if r["profile"] == "trace" else r["profile"],
                 r["replicate"], r["seed"], r["split"], r["order"]) for r in full_design(master_seed, replicates, dyn)]
        self.db.many("INSERT INTO runs(run_id,experiment_id,phase,workload,config,profile_id,replicate,seed,split,exec_order) VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        self.db.audit(user, "experiment.create", str(eid), {"name": name, "mode": mode, "runs": len(rows)})
        return eid

    def approve(self, eid, user):
        self.db.x("UPDATE experiments SET approved_by=?, approved_at=? WHERE experiment_id=?", (user, now(), eid))
        self.db.audit(user, "experiment.approve", str(eid))

    def progress(self, eid):
        rows = self.db.q("SELECT phase,status,COUNT(*) n FROM runs WHERE experiment_id=? GROUP BY phase,status", (eid,))
        out = {"total": 0, "completed": 0, "excluded": 0, "by_phase": {}}
        for r in rows:
            out["total"] += r["n"]; out["by_phase"].setdefault(r["phase"], {})[r["status"]] = r["n"]
            if r["status"] in ("completed", "excluded"): out[r["status"]] += r["n"]
        e = self.db.one("SELECT status FROM experiments WHERE experiment_id=?", (eid,)); out["status"] = e["status"] if e else None
        return out

    # ---- NAEF fitting from stored data ----
    def fit_naef(self, eid, log=None):
        exp = self.db.one("SELECT * FROM experiments WHERE experiment_id=?", (eid,)); ntrain = round(exp["replicates"] * 2 / 3)
        rows = self.db.q("""SELECT r.workload,r.config,r.profile_id,r.replicate,s.n_inf,s.e_occ_j,s.rt_mean_ms,s.wall_s,s.extra FROM runs r JOIN results s USING(run_id)
                            WHERE r.experiment_id=? AND r.phase='fixed' AND r.status='completed' AND r.replicate<=?""", (eid, ntrain))
        if not rows: raise RuntimeError("no completed fixed runs to fit Network-Aware Energy-efficient Framework on")
        data = [{"workload": r["workload"], "config": r["config"], "feats": json.loads(r["extra"])["feats"], "e_occ": r["e_occ_j"],
                 "rt": r["rt_mean_ms"], "wall": r["wall_s"] / r["n_inf"]} for r in rows]
        acc = {w: {"full": self.ctx.engine.model_accuracy(w, "full"), "int8": self.ctx.engine.model_accuracy(w, "int8")} for w in ("W1", "W2", "W3")}
        naef = NAEF(acc, self.ctx.pricing, self.ctx.limits).fit(data)
        for w in ("W1", "W2", "W3"): naef.distil_tree(w, self.ctx.priority)
        self.ctx.naef = naef; self.ctx.best_single = self._best_single(rows)
        self.db.x("DELETE FROM prediction_models WHERE experiment_id=?", (eid,))
        self.db.many("INSERT INTO prediction_models(experiment_id,kind,workload,config,target,metrics,train_filter) VALUES(?,?,?,?,?,?,?)",
                     [(eid, v["chosen"], k.split("/")[0], k.split("/")[1], k.split("/")[2], json.dumps(v), f"replicates<= {ntrain}") for k, v in naef.report.items()])
        return naef

    def _best_single(self, rows):
        out = {}
        for w in ("W1", "W2", "W3"):
            cell = {}
            for r in rows:
                if r["workload"] == w: cell.setdefault((r["config"], r["profile_id"]), []).append(r)
            best, bv = "C1", math.inf
            for c in CONFIGS:
                es = [np.median([x["e_occ_j"] for x in v]) for (cc, p), v in cell.items() if cc == c and np.mean([x["rt_mean_ms"] for x in v]) <= self.ctx.limits[w]]
                if len(es) >= 3 and np.mean(es) < bv: best, bv = c, float(np.mean(es))
            out[w] = best
        return out

    # ---- execution ----
    def execute(self, eid, stop: threading.Event = None, max_attempts=3, max_seconds=None):
        import time as _t; t_end = _t.time() + max_seconds if max_seconds else None
        exp = self.db.one("SELECT * FROM experiments WHERE experiment_id=?", (eid,))
        if exp["mode"] == "testbed":
            if not exp["approved_at"]: raise PermissionError("testbed experiments need explicit researcher approval")
            if not self.db.setting("allow_cloud_runs", False): raise PermissionError("cloud runs are disabled in settings")
        self.db.x("UPDATE runs SET status='scheduled' WHERE experiment_id=? AND status='running'", (eid,))   # crash recovery
        self.db.x("UPDATE experiments SET status='running' WHERE experiment_id=?", (eid,)); self.db.log("INFO", "orchestrator", f"experiment {eid} started/resumed")
        self.ctx.n_infer = exp["n_infer"]
        for phase in ("fixed", "naef", "dynamic"):
            if phase != "fixed" and self.ctx.naef is None:
                self.fit_naef(eid)
            while True:
                if t_end and _t.time() > t_end:
                    self.db.x("UPDATE experiments SET status='paused' WHERE experiment_id=?", (eid,)); return "paused"
                if stop is not None and stop.is_set():
                    self.db.x("UPDATE experiments SET status='stopped' WHERE experiment_id=?", (eid,)); self.db.log("INFO", "orchestrator", "stopped by request"); return "stopped"
                row = self.db.one("SELECT * FROM runs WHERE experiment_id=? AND phase=? AND status='scheduled' ORDER BY exec_order LIMIT 1", (eid, phase))
                if not row: break
                if phase == "naef" and self.ctx.naef is None: self.fit_naef(eid)
                self._run_one(row, exp, max_attempts)
            if phase == "fixed": self.fit_naef(eid)
        self.db.x("UPDATE experiments SET status='completed' WHERE experiment_id=?", (eid,)); self.db.log("INFO", "orchestrator", f"experiment {eid} completed")
        return "completed"

    def _run_one(self, row, exp, max_attempts):
        while True:
            attempt = row["attempt"] + 1
            self.db.x("UPDATE runs SET status='running', attempt=?, started_at=? WHERE run_id=?", (attempt, now(), row["run_id"])); row["attempt"] = attempt
            try:
                res, decs, chosen = execute_run(self.ctx, dict(row, attempt=attempt))
                for k in ("rt_mean_ms", "e_occ_j", "wall_s"):
                    if res[k] is None or not math.isfinite(res[k]) or res[k] <= 0: raise ValueError(f"invalid result: {k}={res[k]}")
                prov = "simulated" if exp["mode"] == "simulated" else "estimated"
                if any(self.ctx.engine.provenance(w) == "demo" for w in (row["workload"],)): prov = "simulated"
                self.db.x("INSERT OR REPLACE INTO results(run_id," + ",".join(RESULT_COLS) + ") VALUES(?," + ",".join("?" * len(RESULT_COLS)) + ")",
                          (row["run_id"], *[res.get(c) for c in RESULT_COLS]))
                if decs:
                    self.db.many("INSERT INTO decisions(run_id,win,workload,priority,features,chosen,previous,switched,held,decision_ms,predictions) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                 [(row["run_id"], d["win"], row["workload"], self.ctx.priority, json.dumps(d["features"]), d["chosen"], d["previous"], d["switched"], d["held"],
                                   d["decision_ms"], json.dumps(d["predictions"], default=float)) for d in decs])
                self.db.x("UPDATE runs SET status='completed', chosen_config=?, provenance=?, finished_at=? WHERE run_id=?", (chosen, prov, now(), row["run_id"]))
                return
            except Exception as ex:
                self.db.log("WARNING", "orchestrator", f"run {row['run_id']} attempt {attempt} failed: {ex}")
                if attempt >= max_attempts:
                    self.db.x("UPDATE runs SET status='excluded', exclusion_reason=?, finished_at=? WHERE run_id=?", (f"failed {attempt} attempts: {ex}"[:300], now(), row["run_id"])); return
