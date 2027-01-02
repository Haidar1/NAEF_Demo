"""Network-Aware Energy-efficient Framework control plane: REST API with login, role-based access, audit log, and the single-page UI."""
import json, os, threading, time
from typing import Literal, Optional
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field
from ..store import DB
from ..security import hash_password, verify_password, secret_key, make_token, read_token
from ..orchestrator import Orchestrator, make_ctx
from ..netsim import NetState
from ..energy import fit_power_model, PowerModel
from ..cost import Pricing
from ..analysis import run_analysis, Data, WL, PROFILES
from ..validate import run_validation
from .. import report as rep
from .. import field as fld

RANK = {"viewer": 1, "researcher": 2, "administrator": 3}
STATIC = os.path.join(os.path.dirname(__file__), "static")

class Login(BaseModel): username: str = Field(max_length=64); password: str = Field(max_length=200)
class NewUser(BaseModel): username: str = Field(pattern=r"^[A-Za-z0-9_.-]{3,32}$"); password: str = Field(min_length=10, max_length=200); role: Literal["administrator", "researcher", "viewer"]
class UserPatch(BaseModel): role: Optional[Literal["administrator", "researcher", "viewer"]] = None; is_active: Optional[bool] = None; password: Optional[str] = Field(None, min_length=10, max_length=200)
class NewExp(BaseModel):
    name: str = Field(min_length=1, max_length=80); mode: Literal["simulated", "testbed"] = "simulated"
    replicates: int = Field(30, ge=3, le=60); n_infer: int = Field(48, ge=8, le=256); master_seed: int = Field(20261217, ge=0, le=2**31)
class Decide(BaseModel):
    workload: Literal["W1", "W2", "W3"]; rtt_ms: float = Field(gt=0, le=10000); jitter_ms: float = Field(ge=0, le=5000); loss_pct: float = Field(ge=0, le=100)
    down_mbps: float = Field(gt=0, le=10000); up_mbps: float = Field(gt=0, le=10000); priority: Literal["energy", "balanced", "cost", "latency_relaxed"] = "energy"
    limit_ms: Optional[float] = Field(None, gt=0, le=100000); method: Literal["rule", "tree"] = "rule"
class FSample(BaseModel):
    city: Literal["Kano", "Abuja", "Lagos"]; site_type: Literal["dense-urban", "peri-urban"]; operator: str = Field(pattern=r"^[A-Za-z0-9 _.-]{2,20}$")
    connection_type: Literal["3G", "4G", "other"] = "other"; rtt_ms: Optional[float] = Field(None, ge=0, le=20000); jitter_ms: Optional[float] = Field(None, ge=0, le=20000)
    loss_pct: Optional[float] = Field(None, ge=0, le=100); down_mbps: Optional[float] = Field(None, ge=0, le=5000); up_mbps: Optional[float] = Field(None, ge=0, le=5000)
    outage: bool = False; outage_s: Optional[float] = Field(None, ge=0, le=86400); bytes_used: int = Field(0, ge=0, le=100_000_000)
class FOutage(BaseModel): started_at: str = Field(max_length=40); duration_s: float = Field(ge=1, le=86400)
class FSession(BaseModel):
    city: Literal["Kano", "Abuja", "Lagos"]; site_type: Literal["dense-urban", "peri-urban"]; operator: str = Field(pattern=r"^[A-Za-z0-9 _.-]{2,20}$")
    started_at: str = Field(max_length=40); ended_at: str = Field(max_length=40); outages: list[FOutage] = Field(default_factory=list, max_length=500)
class FState(BaseModel): rtt_ms: float = Field(gt=0, le=20000); jitter_ms: float = Field(ge=0, le=20000); loss_pct: float = Field(ge=0, le=100); down_mbps: float = Field(gt=0, le=5000); up_mbps: float = Field(gt=0, le=5000)
class FToken(BaseModel): label: str = Field(min_length=1, max_length=40)
class FImport(BaseModel): csv: str = Field(max_length=5_000_000)
class Calib(BaseModel): samples: list[tuple[float, float]] = Field(min_length=5, max_length=100000)
class PricingIn(BaseModel):
    instance_usd_h: float = Field(gt=0); data_usd_gb: float = Field(ge=0); fx_ngn_per_usd: float = Field(gt=0); tariff_grid_ngn_kwh: float = Field(ge=0); tariff_gen_ngn_kwh: float = Field(ge=0)

def create_app(home="data", models_dir=None, profiles_path="config/profiles.json", samples_path=None):
    os.makedirs(home, exist_ok=True)
    db = DB(os.path.join(home, "naef.db")); key = secret_key(os.path.join(home, "secret.key"))
    models_dir = models_dir or os.path.join(home, "models"); db.set_setting("profiles_path", profiles_path)
    samples_path = samples_path or os.path.join(home, "sample_field_samples.csv")
    S = {"ctx": None, "thread": None, "stop": None, "running": None, "busy": {}}
    app = FastAPI(title="Network-Aware Energy-efficient Framework", version="1.0.0")

    def ctx():
        if S["ctx"] is None:
            c = make_ctx(models_dir, profiles_path, samples_path)
            pw, pr = db.one("SELECT payload FROM power_models ORDER BY id DESC LIMIT 1"), db.one("SELECT payload FROM pricing ORDER BY id DESC LIMIT 1")
            if pw: c.power = PowerModel(**json.loads(pw["payload"]))
            if pr: c.pricing = Pricing(**json.loads(pr["payload"]))
            S["ctx"] = c
        return S["ctx"]

    @app.middleware("http")
    async def headers(req: Request, call_next):
        r = await call_next(req)
        r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                          "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'"})
        return r

    def user(req: Request):
        a = req.headers.get("authorization", ""); t = read_token(key, a[7:]) if a.startswith("Bearer ") else None
        if not t:
            if not a and os.environ.get("NAEF_OPEN") == "1": return {"name": "guest", "role": "researcher"}  # demo mode: no sign-in
            raise HTTPException(401, "not authenticated")
        u = db.one("SELECT is_active,role FROM users WHERE username=?", (t["u"],))
        if not u or not u["is_active"]: raise HTTPException(401, "account disabled")
        return {"name": t["u"], "role": u["role"]}
    def need(role):
        def dep(u=Depends(user)):
            if RANK[u["role"]] < RANK[role]: raise HTTPException(403, f"{role} role required")
            return u
        return dep

    @app.get("/", response_class=HTMLResponse)
    def index(): return open(os.path.join(STATIC, "index.html"), encoding="utf-8").read()
    @app.get("/api/health")
    def health(): return {"ok": True, "time": time.time()}

    # ---- auth ----
    @app.post("/api/auth/login")
    def login(b: Login):
        u = db.one("SELECT * FROM users WHERE username=?", (b.username,))
        if u and u["locked_until"] > time.time(): raise HTTPException(429, "account temporarily locked")
        if not u or not u["is_active"] or not verify_password(b.password, u["password_hash"]):
            if u:
                n = u["failed_logins"] + 1; db.x("UPDATE users SET failed_logins=?, locked_until=? WHERE user_id=?", (n, time.time() + 900 if n >= 5 else 0, u["user_id"]))
            db.audit(b.username, "login.failed"); raise HTTPException(401, "invalid credentials")
        db.x("UPDATE users SET failed_logins=0, locked_until=0 WHERE user_id=?", (u["user_id"],)); db.audit(b.username, "login.ok")
        return {"token": make_token(key, u["username"], u["role"]), "role": u["role"], "user": u["username"]}
    @app.get("/api/me")
    def me(u=Depends(user)): return u

    # ---- overview, network, models ----
    @app.get("/api/overview")
    def overview(u=Depends(user)):
        c = ctx(); warn = []
        prof = json.load(open(profiles_path)); 
        if prof.get("provenance") != "measured": warn.append("network profiles derived from DEMO field data")
        for w in WL:
            if c.engine.provenance(w) != "measured": warn.append(f"{w} model is a DEMO stand-in")
        if c.power.provenance != "measured": warn.append("power model is a placeholder (no wattmeter calibration)")
        if c.pricing.provenance != "measured": warn.append("cloud prices and FX are placeholders")
        return {"experiments": db.q("SELECT experiment_id,name,mode,status,replicates,created_at FROM experiments ORDER BY experiment_id DESC LIMIT 20"),
                "runs_completed": db.one("SELECT COUNT(*) n FROM runs WHERE status='completed'")["n"], "running": S["running"], "warnings": warn,
                "allow_cloud_runs": db.setting("allow_cloud_runs", False)}
    @app.get("/api/network/profiles")
    def profiles(u=Depends(user)):
        d = json.load(open(profiles_path)); return {"provenance": d["provenance"], "assumptions": d.get("assumptions", []), "profiles": d["profiles"]}
    @app.get("/api/network/samples")
    def samples(u=Depends(user)):
        if not os.path.exists(samples_path): return {"n": 0}
        from ..netmon.samples import read_csv
        r = read_csv(samples_path); by = {}
        for s in r: by.setdefault(s.city, [0, 0, 0]); by[s.city][0] += 1; by[s.city][1] += int(s.outage); by[s.city][2] += int(s.connection_type == "3G")
        return {"n": len(r), "provenance": r[0].provenance, "by_city": {k: {"samples": v[0], "outages": v[1], "share_3g": v[2] / v[0]} for k, v in by.items()}}
    @app.get("/api/models")
    def models(u=Depends(user)):
        out = []
        for w in WL:
            m = ctx().engine.meta(w); a = m["test"]
            out.append({"workload": w, "provenance": m.get("provenance", "measured"), "full_acc": a["full"]["accuracy"], "int8_acc": a["int8"]["accuracy"],
                        "drop_pp": 100 * (a["full"]["accuracy"] - a["int8"]["accuracy"]), "gate_pass": a["full"]["accuracy"] - a["int8"]["accuracy"] <= 0.01 + 1e-9,
                        "files": {k: {"mb": v["mb"], "sha256": v["sha256"][:12]} for k, v in m["files"].items()}})
        return out

    # ---- experiments ----
    @app.post("/api/experiments")
    def new_exp(b: NewExp, u=Depends(need("researcher"))):
        eid = Orchestrator(db, ctx()).create(b.name, b.mode, b.master_seed, b.replicates, b.n_infer, u["name"]); return {"experiment_id": eid}
    @app.post("/api/experiments/{eid}/approve")
    def approve(eid: int, u=Depends(need("researcher"))):
        Orchestrator(db, ctx()).approve(eid, u["name"]); return {"ok": True}
    def run_analysis_job(eid):
        S["busy"][eid] = True
        try:
            c = ctx(); st = run_analysis(db, eid, c.engine); va = run_validation(db, eid, c)
            db.x("DELETE FROM analyses WHERE experiment_id=?", (eid,))
            db.many("INSERT INTO analyses(experiment_id,name,payload) VALUES(?,?,?)", [(eid, "statistics", json.dumps(st, default=float)), (eid, "validation", json.dumps(va, default=float))])
        except Exception as ex: db.log("ERROR", "analysis", str(ex))
        finally: S["busy"][eid] = False

    def start_job(eid, auto_analyze=False):
        S["stop"] = threading.Event(); S["running"] = eid; o = Orchestrator(db, ctx())
        def work():
            try:
                if o.execute(eid, S["stop"]) == "completed" and auto_analyze: S["running"] = None; run_analysis_job(eid)
            except Exception as ex: db.log("ERROR", "orchestrator", str(ex)); db.x("UPDATE experiments SET status='failed' WHERE experiment_id=?", (eid,))
            finally: S["running"] = None
        S["thread"] = threading.Thread(target=work, daemon=True); S["thread"].start()

    @app.post("/api/experiments/{eid}/start")
    def start(eid: int, auto_analyze: bool = False, u=Depends(need("researcher"))):
        if S["thread"] and S["thread"].is_alive(): raise HTTPException(409, "another experiment is running")
        e = db.one("SELECT mode,approved_at FROM experiments WHERE experiment_id=?", (eid,))
        if not e: raise HTTPException(404, "no such experiment")
        if e["mode"] == "testbed" and (not e["approved_at"] or not db.setting("allow_cloud_runs", False)):
            raise HTTPException(403, "testbed runs need explicit approval and 'allow_cloud_runs' enabled by an administrator")
        start_job(eid, auto_analyze); db.audit(u["name"], "experiment.start", str(eid)); return {"started": eid}
    @app.post("/api/experiments/{eid}/stop")
    def stop(eid: int, u=Depends(need("researcher"))):
        if S["stop"]: S["stop"].set()
        db.audit(u["name"], "experiment.stop", str(eid)); return {"ok": True}
    @app.get("/api/experiments/{eid}/progress")
    def progress(eid: int, u=Depends(user)): return Orchestrator(db, ctx()).progress(eid)

    # ---- analytics ----
    @app.get("/api/analytics/cells")
    def cells(experiment_id: int, u=Depends(user)):
        D = Data(db, experiment_id); import numpy as np; out = []
        for (w, c, p), d in sorted(D.fx.items()):
            g = lambda f: float(np.median([r[f] for r in d.values()]))
            out.append({"w": w, "c": c, "p": p, "e_occ": g("e_occ_j"), "e_active": g("e_active_j"), "rt": g("rt_mean_ms"), "usd": g("cost_usd_1000"), "ngn": g("cost_ngn_1000"), "acc": g("accuracy"), "limit": D.limits[w]})
        return out
    @app.get("/api/decisions")
    def decisions(experiment_id: int, limit: int = 100, u=Depends(user)):
        rows = db.q("""SELECT d.win,d.workload,d.chosen,d.previous,d.switched,d.held,ROUND(d.decision_ms,3) decision_ms,r.phase,r.config strategy,r.profile_id FROM decisions d JOIN runs r USING(run_id)
                       WHERE r.experiment_id=? ORDER BY d.id DESC LIMIT ?""", (experiment_id, min(limit, 500)))
        sw = db.q("SELECT r.config strategy, ROUND(AVG(s.switches),2) switches FROM runs r JOIN results s USING(run_id) WHERE r.experiment_id=? AND r.phase='dynamic' GROUP BY 1", (experiment_id,))
        return {"recent": rows, "dynamic_switches": sw}
    @app.post("/api/experiments/{eid}/analyze")
    def analyze(eid: int, u=Depends(need("researcher"))):
        if S["busy"].get(eid): raise HTTPException(409, "analysis already running")
        def work(): run_analysis_job(eid)
        threading.Thread(target=work, daemon=True).start(); db.audit(u["name"], "analysis.start", str(eid)); return {"started": True}
    @app.get("/api/experiments/{eid}/analysis")
    def analysis(eid: int, u=Depends(user)):
        rows = {r["name"]: json.loads(r["payload"]) for r in db.q("SELECT name,payload FROM analyses WHERE experiment_id=?", (eid,))}
        return {"busy": bool(S["busy"].get(eid)), "statistics": rows.get("statistics"), "validation": rows.get("validation")}
    @app.get("/api/report/{eid}", response_class=HTMLResponse)
    def report(eid: int, u=Depends(user)):
        exp = db.one("SELECT * FROM experiments WHERE experiment_id=?", (eid,)); a = analysis(eid, u)
        if not exp or not a["statistics"]: raise HTTPException(404, "run the analysis first")
        return rep.build(exp, a["statistics"], a["validation"], overview(u)["warnings"])

    # ---- the framework as a service ----
    def naef_ready():
        c = ctx()
        if c.naef is None:
            last = db.one("SELECT experiment_id FROM experiments WHERE status='completed' ORDER BY experiment_id DESC LIMIT 1")
            if not last: raise HTTPException(409, "no completed experiment to fit Network-Aware Energy-efficient Framework from: run the autopilot on the Home page first")
            Orchestrator(db, c).fit_naef(last["experiment_id"])
        return c

    @app.post("/api/decide")
    def decide(b: Decide, u=Depends(need("viewer"))):
        c = naef_ready()
        s = NetState(b.rtt_ms, b.jitter_ms, b.loss_pct, b.down_mbps, b.up_mbps)
        if b.method == "tree": d = c.naef.decide_tree(b.workload, s, b.priority if (b.workload, b.priority) in c.naef.trees else "energy")
        else: d = c.naef.decide(b.workload, s, b.priority, b.limit_ms)
        return json.loads(json.dumps(d, default=float))


    # ---- field campaign: Kano, Abuja, Lagos ----
    def ftoken(req: Request):
        tid = fld.check_token(db, req.headers.get("x-field-token", ""))
        if not tid: raise HTTPException(401, "invalid or expired field token")
        return tid
    def spend(tid, n):
        try: return fld.use_bytes(db, tid, n)
        except PermissionError as e: raise HTTPException(429, str(e))
    @app.get("/field", response_class=HTMLResponse)
    def field_page(): return open(os.path.join(STATIC, "field.html"), encoding="utf-8").read()
    @app.get("/api/field/ping")
    def fping(tid=Depends(ftoken)): spend(tid, 500); return {"ok": True}
    @app.get("/api/field/down")
    def fdown(bytes: int = 500_000, tid=Depends(ftoken)):
        n = max(1000, min(bytes, 2_000_000)); spend(tid, n); return Response(os.urandom(n), media_type="application/octet-stream")
    @app.post("/api/field/up")
    async def fup(request: Request, tid=Depends(ftoken)):
        if int(request.headers.get("content-length", "0")) > 1_000_000: raise HTTPException(413, "too large")
        body = await request.body()
        if len(body) > 1_000_000: raise HTTPException(413, "too large")
        spend(tid, len(body)); return {"bytes": len(body)}
    @app.post("/api/field/submit")
    def fsubmit(b: FSample, request: Request, tid=Depends(ftoken)):
        if not b.outage and (b.rtt_ms is None or b.down_mbps is None or b.up_mbps is None): raise HTTPException(422, "a normal sample needs rtt, down and up")
        return {"stored": fld.add_sample(db, tid, b.model_dump(), "browser", request.headers.get("user-agent", "")[:60])}
    @app.post("/api/field/session")
    def fsession(b: FSession, tid=Depends(ftoken)): return {"session": fld.add_session(db, tid, b.model_dump())}
    @app.post("/api/field/decide")
    def fdecide(b: FState, tid=Depends(ftoken)):
        c = naef_ready(); s = NetState(b.rtt_ms, b.jitter_ms, b.loss_pct, b.down_mbps, b.up_mbps)
        return {w: c.naef.decide(w, s, "energy")["config"] for w in WL}
    @app.get("/api/field/coverage")
    def fcoverage(u=Depends(user)): return fld.coverage(db)
    @app.post("/api/field/tokens")
    def ftokens(b: FToken, u=Depends(need("researcher"))):
        t = fld.create_token(db, b.label); db.audit(u["name"], "field.token.create", b.label); return {"token": t, "path": "/field#" + t, "note": "shown once; expires in 45 days; daily budget applies"}
    @app.post("/api/field/derive")
    def fderive(u=Depends(need("researcher"))):
        try: doc = fld.derive_from_db(db, profiles_path)
        except ValueError as e: raise HTTPException(409, str(e))
        S["ctx"] = None; db.audit(u["name"], "field.derive", None, doc["coverage"]); return {"provenance": doc["provenance"], "coverage": doc["coverage"], "methods": doc["methods"]}
    @app.post("/api/field/import")
    def fimport(b: FImport, u=Depends(need("researcher"))):
        n, bad = fld.import_csv_text(db, b.csv, "pi"); db.audit(u["name"], "field.import", None, {"stored": n, "rejected": bad}); return {"stored": n, "rejected": bad}
    @app.get("/api/field/export")
    def fexport(u=Depends(user)): return Response(fld.export_csv(db), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=field_samples.csv"})

    # ---- guided checklist and autopilot ----
    @app.get("/api/checklist")
    def checklist(u=Depends(user)):
        c = ctx(); cov = fld.coverage(db); prof = json.load(open(profiles_path)); last = db.one("SELECT * FROM experiments ORDER BY experiment_id DESC LIMIT 1")
        an = db.one("SELECT 1 x FROM analyses WHERE experiment_id=?", (last["experiment_id"],)) if last else None
        items = [
            {"key": "field", "title": "Field measurements in Kano, Abuja and Lagos", "state": "done" if cov["all_ready"] else "todo", "go": "field",
             "detail": "; ".join(f"{k}: {v['samples']} real samples" + ("" if v["ready"] else f" (needs {', '.join(v['missing'][:2])})") for k, v in cov["cities"].items())},
            {"key": "profiles", "title": "Network profiles come from those measurements", "state": "done" if prof.get("provenance") == "measured" else "warn", "go": "field",
             "detail": "Profiles derived from measured data." if prof.get("provenance") == "measured" else "Using DEMO profiles. They are replaced when you press Derive profiles on the Field data page."},
            {"key": "models", "title": "Real models for all three workloads", "state": "done" if all(c.engine.provenance(w) == "measured" for w in WL) else "warn", "go": "home",
             "detail": "W3 is real; " + ", ".join(w for w in WL if c.engine.provenance(w) != "measured") + " are demo stand-ins (train them: docs/stage3_models.md)." if any(c.engine.provenance(w) != "measured" for w in WL) else "All real."},
            {"key": "power", "title": "Power model calibrated with a wattmeter", "state": "done" if c.power.provenance == "measured" else "warn", "go": "admin", "detail": "Placeholder 60/110 W until you enter wattmeter readings (Admin)." if c.power.provenance != "measured" else "Calibrated."},
            {"key": "prices", "title": "Cloud prices and exchange rate entered", "state": "done" if c.pricing.provenance == "measured" else "warn", "go": "admin", "detail": "Placeholder prices." if c.pricing.provenance != "measured" else "Entered."},
            {"key": "experiment", "title": "Experiment run", "state": "done" if last and last["status"] == "completed" else "todo", "go": "experiments", "detail": f"#{last['experiment_id']} {last['mode']} is {last['status']}" if last else "None yet. Press Run everything."},
            {"key": "analysis", "title": "Statistics, validation and report", "state": "done" if an else "todo", "go": "results", "detail": "Ready." if an else "Runs automatically after Run everything."}]
        ready = all(i["state"] == "done" for i in items[:5])
        return {"items": items, "thesis_ready": ready, "headline": "Inputs are measured: results can be used." if ready else "DEMO mode: results are illustrative until the warnings above are cleared.", "running": S["running"]}
    @app.post("/api/autopilot")
    def autopilot(u=Depends(need("researcher"))):
        if S["thread"] and S["thread"].is_alive(): raise HTTPException(409, "an experiment is already running")
        eid = Orchestrator(db, ctx()).create("autopilot", "simulated", 20261217, 30, 48, u["name"]); start_job(eid, True); db.audit(u["name"], "autopilot", str(eid)); return {"experiment_id": eid}

    # ---- administration ----
    @app.get("/api/admin/users")
    def users(u=Depends(need("administrator"))): return db.q("SELECT user_id,username,role,is_active,created_at FROM users")
    @app.post("/api/admin/users")
    def add_user(b: NewUser, u=Depends(need("administrator"))):
        if db.one("SELECT 1 x FROM users WHERE username=?", (b.username,)): raise HTTPException(409, "username exists")
        db.x("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)", (b.username, hash_password(b.password), b.role)); db.audit(u["name"], "user.create", b.username, {"role": b.role}); return {"ok": True}
    @app.patch("/api/admin/users/{name}")
    def patch_user(name: str, b: UserPatch, u=Depends(need("administrator"))):
        if name == u["name"] and (b.is_active is False or (b.role and b.role != "administrator")): raise HTTPException(400, "cannot demote or disable yourself")
        if b.role: db.x("UPDATE users SET role=? WHERE username=?", (b.role, name))
        if b.is_active is not None: db.x("UPDATE users SET is_active=? WHERE username=?", (int(b.is_active), name))
        if b.password: db.x("UPDATE users SET password_hash=?, failed_logins=0, locked_until=0 WHERE username=?", (hash_password(b.password), name))
        db.audit(u["name"], "user.update", name, {k: v for k, v in b.model_dump().items() if v is not None and k != "password"}); return {"ok": True}
    @app.get("/api/admin/audit")
    def audit(limit: int = 200, u=Depends(need("administrator"))): return db.q("SELECT username,action,object,detail,at FROM audit_log ORDER BY id DESC LIMIT ?", (min(limit, 1000),))
    @app.get("/api/admin/logs")
    def logs(limit: int = 200, u=Depends(need("administrator"))): return db.q("SELECT level,component,message,at FROM system_logs ORDER BY id DESC LIMIT ?", (min(limit, 1000),))
    @app.put("/api/admin/settings/allow_cloud_runs")
    def allow(v: bool, u=Depends(need("administrator"))):
        db.set_setting("allow_cloud_runs", v); db.audit(u["name"], "settings.allow_cloud_runs", str(v)); return {"allow_cloud_runs": v}
    @app.post("/api/admin/calibration")
    def calib(b: Calib, u=Depends(need("researcher"))):
        pm = fit_power_model([x[0] for x in b.samples], [x[1] for x in b.samples])
        if not (0 < pm.p_idle < pm.p_busy): raise HTTPException(422, "calibration does not give 0 < P_idle < P_busy")
        db.x("INSERT INTO power_models(payload) VALUES(?)", (json.dumps(pm.to_dict()),)); S["ctx"] = None; db.audit(u["name"], "calibration.update", None, pm.to_dict()); return pm.to_dict()
    @app.put("/api/admin/pricing")
    def pricing(b: PricingIn, u=Depends(need("administrator"))):
        p = Pricing(**b.model_dump(), provenance="measured"); db.x("INSERT INTO pricing(payload) VALUES(?)", (json.dumps(p.to_dict()),)); S["ctx"] = None; db.audit(u["name"], "pricing.update", None, p.to_dict()); return p.to_dict()
    @app.post("/api/admin/backup")
    def backup(u=Depends(need("administrator"))):
        d = os.path.join(home, "backups"); os.makedirs(d, exist_ok=True); p = os.path.join(d, f"naef-{int(time.time())}.db"); db.backup(p); db.audit(u["name"], "backup", p); return {"path": p}
    app.state.db = db
    return app

def ensure_admin(db, username, password):
    if not db.one("SELECT 1 x FROM users WHERE username=?", (username,)):
        db.x("INSERT INTO users(username,password_hash,role) VALUES(?,?,'administrator')", (username, hash_password(password)))
