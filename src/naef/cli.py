"""naef command line. `naef demo` runs the whole pipeline in simulated mode with one command."""
import argparse, json, os, sys, time, threading

def _setup(a):
    from .bootstrap import ensure_models, ensure_profiles
    from .store import DB
    os.makedirs(a.home, exist_ok=True)
    live = os.path.join(a.home, "naef.db"); demo = os.path.join(os.path.dirname(__file__), "..", "..", "data", "demo", "naef_demo.db")
    if not os.path.exists(live) and os.path.exists(demo) and not getattr(a, "no_demo_db", False):
        import shutil; shutil.copy(demo, live); print("Loaded the demo database (one simulated experiment). Use --no-demo-db to start empty.")
    ensure_models(os.path.join(a.home, "models")); ensure_profiles(a.profiles, os.path.join(a.home, "sample_field_samples.csv"))
    db = DB(os.path.join(a.home, "naef.db")); db.set_setting("profiles_path", a.profiles); return db

def _ctx(a, db):
    from .orchestrator import make_ctx
    from .energy import PowerModel
    from .cost import Pricing
    c = make_ctx(os.path.join(a.home, "models"), a.profiles, os.path.join(a.home, "sample_field_samples.csv"))
    pw, pr = db.one("SELECT payload FROM power_models ORDER BY id DESC LIMIT 1"), db.one("SELECT payload FROM pricing ORDER BY id DESC LIMIT 1")
    if pw: c.power = PowerModel(**json.loads(pw["payload"]))
    if pr: c.pricing = Pricing(**json.loads(pr["payload"]))
    return c

def cmd_run(a):
    from .orchestrator import Orchestrator
    db = _setup(a); ctx = _ctx(a, db); o = Orchestrator(db, ctx)
    eid = a.experiment or o.create(a.name, a.mode, a.seed, a.replicates, a.n_infer, "cli")
    stop = threading.Event()
    import signal; signal.signal(signal.SIGTERM, lambda *_: stop.set()); signal.signal(signal.SIGINT, lambda *_: stop.set())   # graceful shutdown
    print(f"experiment {eid}: {o.execute(eid, stop, max_seconds=a.max_seconds)}", o.progress(eid)["by_phase"]); return eid

def cmd_analyze(a):
    from .analysis import run_analysis; from .validate import run_validation; from .orchestrator import Orchestrator
    from . import report
    db = _setup(a); ctx = _ctx(a, db); eid = a.experiment; Orchestrator(db, ctx).fit_naef(eid)
    st = run_analysis(db, eid, ctx.engine); va = run_validation(db, eid, ctx)
    db.x("DELETE FROM analyses WHERE experiment_id=?", (eid,))
    db.many("INSERT INTO analyses(experiment_id,name,payload) VALUES(?,?,?)", [(eid, "statistics", json.dumps(st, default=float)), (eid, "validation", json.dumps(va, default=float))])
    exp = db.one("SELECT * FROM experiments WHERE experiment_id=?", (eid,))
    warn = []
    if json.load(open(a.profiles)).get("provenance") != "measured": warn.append("DEMO field data")
    if any(ctx.engine.provenance(w) != "measured" for w in ("W1", "W2", "W3")): warn.append("DEMO stand-in models")
    warn += ["placeholder power model" if ctx.power.provenance != "measured" else "", "placeholder prices" if ctx.pricing.provenance != "measured" else ""]
    out = os.path.join(a.home, f"report_{eid}.html"); open(out, "w", encoding="utf-8").write(report.build(exp, st, va, [w for w in warn if w])); print("report:", out); return st, va

def cmd_demo(a):
    a.name, a.mode = "demo-simulated", "simulated"; t = time.time(); a.experiment = None; a.max_seconds = None
    eid = cmd_run(a); a.experiment = eid; st, va = cmd_analyze(a)
    print(f"\nDONE in {time.time()-t:.0f}s. H1={st['H1']['supported']} H2={st['H2']['n_supported']}/{st['H2']['n']} H3={st['H3']['supported']} overhead_ok={va['H4']['overhead_ok']}")
    print("Start the UI:  naef adduser admin <password> administrator  &&  naef serve-api"); return eid

def cmd_adduser(a):
    from .security import hash_password
    db = _setup(a)
    if db.one("SELECT 1 x FROM users WHERE username=?", (a.username,)): print("exists"); sys.exit(1)
    if len(a.password) < 10: print("password must be at least 10 characters"); sys.exit(1)
    db.x("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)", (a.username, hash_password(a.password), a.role)); print("created", a.username)

def cmd_serve_api(a):
    import uvicorn; from .web.app import create_app
    _setup(a); uvicorn.run(create_app(a.home, os.path.join(a.home, "models"), a.profiles), host=a.host, port=a.port)

def cmd_serve_model(a):
    import uvicorn; from .serving.app import create_app
    uvicorn.run(create_app(os.path.join(a.home, "models")), host=a.host, port=a.port)

def cmd_init(a):
    _setup(a); print("Network-Aware Energy-efficient Framework initialised: database, models, profiles ready in", a.home)

def cmd_probe(a):
    """Field probe loop (Phase One). Refuses to run unless NAEF_ALLOW_MOBILE_DATA=true; honours a daily data cap."""
    from .netmon.probe import ProbeConfig, BudgetGuard, probe_once
    from .netmon.samples import write_csv, read_csv
    if os.environ.get("NAEF_ALLOW_MOBILE_DATA", "false").lower() not in ("1", "true", "yes"): print("Mobile data use is disabled. Set NAEF_ALLOW_MOBILE_DATA=true to start the campaign."); sys.exit(2)
    cfg = ProbeConfig(a.host, a.iperf_server, a.city, a.site, a.operator, a.conn, daily_cap_mb=a.daily_cap_mb); g = BudgetGuard(a.daily_cap_mb); out = []
    if os.path.exists(a.out): out = read_csv(a.out)
    stop = threading.Event()
    import signal; signal.signal(signal.SIGTERM, lambda *_: stop.set())
    while not stop.is_set():
        try: out.append(probe_once(cfg, True, g)); write_csv(a.out, out); print("sample", len(out))
        except RuntimeError as e: print(e)
        stop.wait(a.interval)

def cmd_start(a):
    """One command: prepare everything, create the first administrator if needed, start the UI."""
    import secrets, uvicorn
    from .security import hash_password; from .web.app import create_app
    db = _setup(a)
    if not db.one("SELECT 1 x FROM users"):
        pw = secrets.token_urlsafe(12); db.x("INSERT INTO users(username,password_hash,role) VALUES('admin',?,'administrator')", (hash_password(pw),))
        print(f"\nFirst start. Sign in as  admin  with password  {pw}  (shown once; change it in Admin).")
    host = "0.0.0.0" if a.public else "127.0.0.1"
    print(f"\nNAEF is starting:  http://{'<this-machine-ip>' if a.public else '127.0.0.1'}:{a.port}\nField phones open the link made on the 'Field data' page.")
    if a.public: print("WARNING: serving on all interfaces over plain HTTP. For real field use put it behind HTTPS (see docs/FIELD_CAMPAIGN.md).")
    uvicorn.run(create_app(a.home, os.path.join(a.home, "models"), a.profiles), host=host, port=a.port)

def cmd_derive(a):
    if a.from_db:
        from . import field; db = _setup(a)
        try: doc = field.derive_from_db(db, a.profiles, allow_demo=a.allow_demo)
        except ValueError as e: print("Refused:", e); sys.exit(1)
        print("derived from stored measurements:", doc["provenance"], doc["coverage"]); return
    from .netmon.profiles import main as m; sys.argv = ["profiles", "--samples", a.samples, "--out-json", a.profiles, "--out-sql", a.out_sql]; m()

def cmd_export(a):
    """Open, text-based copies of one experiment (CSV and JSON) for the thesis appendix and for GitHub."""
    import csv; db = _setup(a); os.makedirs(a.out, exist_ok=True); e = a.experiment
    def dump(name, sql, args=()):
        rows = db.q(sql, args)
        if rows:
            with open(os.path.join(a.out, name), "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
        return len(rows)
    n = dump("runs_results.csv", "SELECT r.run_id,r.phase,r.workload,r.config,r.profile_id,r.replicate,r.seed,r.split,r.exec_order,r.status,r.attempt,r.chosen_config,r.provenance,s.* FROM runs r LEFT JOIN results s USING(run_id) WHERE r.experiment_id=? ORDER BY r.exec_order", (e,))
    dump("validation.csv", "SELECT scheme,strategy,workload,profile_id,replicate,regret_rel,correct,extra FROM validation WHERE experiment_id=?", (e,))
    dump("decisions.csv", "SELECT d.* FROM decisions d JOIN runs r USING(run_id) WHERE r.experiment_id=?", (e,))
    for r in db.q("SELECT name,payload FROM analyses WHERE experiment_id=?", (e,)): open(os.path.join(a.out, f"analysis_{r['name']}.json"), "w").write(json.dumps(json.loads(r["payload"]), indent=1))
    x = db.one("SELECT name,mode,master_seed,replicates,n_infer,params FROM experiments WHERE experiment_id=?", (e,)); open(os.path.join(a.out, "experiment.json"), "w").write(json.dumps(x, indent=1))
    open(os.path.join(a.out, "README.md"), "w").write("# Exported experiment\nrun-level results (runs_results.csv), decisions, validation rows, statistical analyses (JSON) and experiment parameters.\nCheck the `provenance` column: `simulated` rows are NOT thesis results.\n")
    print(f"exported {n} runs to {a.out}")

def cmd_backup(a):
    db = _setup(a); d = os.path.join(a.home, "backups"); os.makedirs(d, exist_ok=True); p = os.path.join(d, f"naef-{int(time.time())}.db"); db.backup(p); print(p)

def main(argv=None):
    ap = argparse.ArgumentParser(prog="naef"); ap.add_argument("--home", default=os.environ.get("NAEF_HOME", "data")); ap.add_argument("--profiles", default="config/profiles.json")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n, fn in (("run", cmd_run), ("demo", cmd_demo)):
        p = sub.add_parser(n); p.set_defaults(fn=fn); p.add_argument("--name", default="experiment"); p.add_argument("--mode", default="simulated", choices=["simulated", "testbed"])
        p.add_argument("--seed", type=int, default=20261217); p.add_argument("--replicates", type=int, default=30); p.add_argument("--n-infer", type=int, default=48)
        p.add_argument("--experiment", type=int); p.add_argument("--max-seconds", type=int)
    p = sub.add_parser("analyze"); p.set_defaults(fn=cmd_analyze); p.add_argument("--experiment", type=int, required=True)
    p = sub.add_parser("adduser"); p.set_defaults(fn=cmd_adduser); p.add_argument("username"); p.add_argument("password"); p.add_argument("role", choices=["administrator", "researcher", "viewer"])
    for n, fn in (("serve-api", cmd_serve_api), ("serve-model", cmd_serve_model)):
        p = sub.add_parser(n); p.set_defaults(fn=fn); p.add_argument("--host", default="127.0.0.1"); p.add_argument("--port", type=int, default=8000 if n == "serve-api" else 8100)
    p = sub.add_parser("backup"); p.set_defaults(fn=cmd_backup)
    p = sub.add_parser("init"); p.set_defaults(fn=cmd_init); p.add_argument("--no-demo-db", action="store_true")
    p = sub.add_parser("export"); p.set_defaults(fn=cmd_export); p.add_argument("--experiment", type=int, required=True); p.add_argument("--out", default="data/exports")
    p = sub.add_parser("probe"); p.set_defaults(fn=cmd_probe)
    for k, d in (("host", None), ("iperf-server", None), ("city", None), ("operator", None)): p.add_argument("--" + k, required=True)
    p.add_argument("--site", default="dense-urban"); p.add_argument("--conn", default="4G", choices=["3G", "4G", "other"]); p.add_argument("--out", default="data/field_samples.csv")
    p.add_argument("--interval", type=int, default=1800); p.add_argument("--daily-cap-mb", type=int, default=3000)
    p = sub.add_parser("derive"); p.set_defaults(fn=cmd_derive); p.add_argument("--samples"); p.add_argument("--out-sql", default="db/seed_profiles.sql"); p.add_argument("--from-db", action="store_true", help="use samples stored by the field campaign (refuses until Kano, Abuja and Lagos are covered)"); p.add_argument("--allow-demo", action="store_true")
    p = sub.add_parser("start"); p.set_defaults(fn=cmd_start); p.add_argument("--port", type=int, default=8000); p.add_argument("--public", action="store_true", help="listen on all interfaces (for phones)")
    a = ap.parse_args(argv); a.fn(a)

if __name__ == "__main__":
    main()
