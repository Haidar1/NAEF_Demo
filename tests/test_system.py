import json, threading, numpy as np, pytest
from fastapi.testclient import TestClient
from naef.store import DB
from naef.orchestrator import Orchestrator, make_ctx
from naef.analysis import run_analysis
from naef.validate import run_validation
from naef.design import full_design

def test_all_runs_completed_with_provenance(tiny):
    db, ctx, o, eid = tiny; p = o.progress(eid)
    assert p["completed"] == p["total"] == len(full_design(20261217, 3, 3)) and p["excluded"] == 0
    assert {r["provenance"] for r in db.q("SELECT DISTINCT provenance FROM runs")} == {"simulated"}
    assert db.one("SELECT COUNT(*) n FROM results WHERE e_occ_j<=0 OR rt_mean_ms<=0")["n"] == 0

def test_paired_seeds_and_energy_ordering(tiny):
    db, ctx, o, eid = tiny
    seeds = db.q("SELECT workload,profile_id,replicate,COUNT(DISTINCT seed) n FROM runs WHERE phase='fixed' GROUP BY 1,2,3"); assert all(s["n"] == 1 for s in seeds)
    e = lambda c: db.one("SELECT AVG(e_occ_j) v FROM runs JOIN results USING(run_id) WHERE phase='fixed' AND workload='W3' AND profile_id='P4' AND config=?", (c,))["v"]
    assert e("C3") < e("C1")                                # batching amortises idle energy on a weak network

def test_naef_decisions_recorded_and_applied(tiny):
    db, ctx, o, eid = tiny
    r = db.q("SELECT r.chosen_config,d.chosen,s.decision_ms FROM runs r JOIN decisions d USING(run_id) JOIN results s USING(run_id) WHERE r.phase='naef'")
    assert r and all(x["chosen_config"] == x["chosen"] for x in r) and all(x["decision_ms"] > 0 for x in r)

def test_retry_exclusion_and_resume(assets, tmp_path):
    db = DB(str(tmp_path / "r.db")); ctx = make_ctx(assets, "config/profiles.json"); o = Orchestrator(db, ctx); eid = o.create("r", replicates=3, n_infer=8)
    bad = db.one("SELECT run_id FROM runs WHERE phase='fixed' ORDER BY exec_order LIMIT 1")["run_id"]; calls = {}
    def hook(rid, attempt):
        calls[rid] = calls.get(rid, 0) + 1
        if rid == bad: raise RuntimeError("boom")
    ctx.fail_hook = hook
    assert o.execute(eid, max_seconds=1) == "paused"                                   # pause, then resume
    first = o.progress(eid)["completed"]; assert 0 < first < o.progress(eid)["total"]
    st = threading.Event(); st.set(); assert o.execute(eid, st) == "stopped"          # graceful stop leaves runs scheduled
    ctx.fail_hook = None if False else hook
    assert o.execute(eid) == "completed"
    row = db.one("SELECT status,attempt,exclusion_reason FROM runs WHERE run_id=?", (bad,))
    assert row["status"] == "excluded" and row["attempt"] == 3 and "boom" in row["exclusion_reason"] and calls[bad] == 3
    assert o.progress(eid)["excluded"] == 1

def test_transient_failure_is_retried(assets, tmp_path):
    db = DB(str(tmp_path / "f.db")); ctx = make_ctx(assets, "config/profiles.json"); o = Orchestrator(db, ctx); eid = o.create("f", replicates=3, n_infer=8)
    first = db.one("SELECT run_id FROM runs ORDER BY exec_order LIMIT 1")["run_id"]
    ctx.fail_hook = lambda rid, a: (_ for _ in ()).throw(RuntimeError("once")) if rid == first and a == 1 else None
    o.execute(eid, max_seconds=1); assert db.one("SELECT status,attempt FROM runs WHERE run_id=?", (first,)) == {"status": "completed", "attempt": 2}

def test_testbed_requires_approval_and_setting(assets, tmp_path):
    db = DB(str(tmp_path / "g.db")); ctx = make_ctx(assets, "config/profiles.json"); o = Orchestrator(db, ctx); eid = o.create("g", "testbed", replicates=3, n_infer=8)
    with pytest.raises(PermissionError): o.execute(eid)
    o.approve(eid, "alice")
    with pytest.raises(PermissionError): o.execute(eid)                                # still blocked: cloud runs disabled

def test_analysis_and_validation_structure(tiny):
    db, ctx, o, eid = tiny; st = run_analysis(db, eid, ctx.engine, B=20); va = run_validation(db, eid, ctx)
    assert len(st["cells"]) == 60 and {"H1", "H2", "H3", "ART", "sensitivity"} <= set(st)
    assert all(0 <= t["p_holm"] <= 1 for t in st["H1"]["tests"]) and va["overhead"]["met"]
    assert set(va["held_out"]) == {"default_c1", "best_single", "naef_rule", "naef_tree"} and va["dynamic"]["naef_rule"]["limit_breach_rate"] >= 0

def test_tree_close_to_rule(tiny):
    db, ctx, o, eid = tiny; assert all(t["fidelity"] > .6 for t in ctx.naef.trees.values())

def test_serving_node_and_testbed_path(assets, tiny):
    from naef.serving.app import create_app
    from naef.runner import HttpClient, run_config
    db, ctx, o, eid = tiny; tc = TestClient(create_app(assets)); assert tc.get("/health").json()["ok"]
    ctx.mode, ctx.http = "testbed", HttpClient("", client=tc)
    try:
        r = run_config(ctx, "W3", "C4", ctx.profiles["P2"], 5, 8)
    finally:
        ctx.mode = "simulated"
    assert r["n_inf"] == 8 and r["rt_mean_ms"] > 0 and r["e_occ_j"] > 0 and r["accuracy"] > .3 and r["e_low_j"] <= r["e_occ_j"] <= r["e_high_j"]
    assert tc.post("/infer", json={"workload": "W3", "variant": "full", "dtype": "int64", "shape": [100, 80], "data": ""}).status_code == 422
    assert tc.post("/infer", json={"workload": "W9", "variant": "full", "dtype": "int64", "shape": [1, 80], "data": ""}).status_code == 422

# ---------------- web API ----------------
@pytest.fixture()
def web(assets, tmp_path):
    from naef.web.app import create_app, ensure_admin
    app = create_app(str(tmp_path), assets, "config/profiles.json", "data/sample_field_samples.csv"); db = app.state.db
    ensure_admin(db, "admin", "adminpassword1"); c = TestClient(app)
    def login(u, p):
        r = c.post("/api/auth/login", json={"username": u, "password": p}); return {"Authorization": "Bearer " + r.json()["token"]} if r.status_code == 200 else None
    return c, db, login

def test_auth_required_and_headers(web):
    c, db, login = web
    assert c.get("/api/overview").status_code == 401 and c.get("/api/health").status_code == 200
    r = c.get("/"); assert "Network-Aware Energy-efficient Framework" in r.text and r.headers["x-frame-options"] == "DENY" and "default-src 'self'" in r.headers["content-security-policy"]

def test_rbac_and_audit(web):
    c, db, login = web; adm = login("admin", "adminpassword1")
    assert c.post("/api/admin/users", json={"username": "vera", "password": "viewerpass12", "role": "viewer"}, headers=adm).status_code == 200
    assert c.post("/api/admin/users", json={"username": "x", "password": "short", "role": "viewer"}, headers=adm).status_code == 422
    v = login("vera", "viewerpass12")
    assert c.get("/api/overview", headers=v).status_code == 200
    assert c.post("/api/experiments", json={"name": "n"}, headers=v).status_code == 403 and c.get("/api/admin/users", headers=v).status_code == 403
    assert c.patch("/api/admin/users/admin", json={"role": "viewer"}, headers=adm).status_code == 400
    assert any(a["action"] == "user.create" for a in c.get("/api/admin/audit", headers=adm).json())

def test_login_lockout(web):
    c, db, login = web
    for _ in range(5): assert login("admin", "wrongwrongwrong") is None
    assert c.post("/api/auth/login", json={"username": "admin", "password": "adminpassword1"}).status_code == 429

def test_testbed_start_blocked_until_enabled(web):
    c, db, login = web; adm = login("admin", "adminpassword1")
    eid = c.post("/api/experiments", json={"name": "t", "mode": "testbed", "replicates": 3, "n_infer": 8}, headers=adm).json()["experiment_id"]
    assert c.post(f"/api/experiments/{eid}/start", headers=adm).status_code == 403
    assert c.post("/api/experiments", json={"name": "bad", "replicates": 1}, headers=adm).status_code == 422

def test_api_experiment_flow_and_decide(web):
    import time
    c, db, login = web; adm = login("admin", "adminpassword1")
    eid = c.post("/api/experiments", json={"name": "api", "replicates": 3, "n_infer": 8}, headers=adm).json()["experiment_id"]
    assert c.post(f"/api/experiments/{eid}/start", headers=adm).status_code == 200
    for _ in range(300):
        if c.get(f"/api/experiments/{eid}/progress", headers=adm).json()["status"] == "completed": break
        time.sleep(1)
    else: pytest.fail("experiment did not finish")
    assert c.post(f"/api/experiments/{eid}/analyze", headers=adm).status_code == 200
    for _ in range(120):
        a = c.get(f"/api/experiments/{eid}/analysis", headers=adm).json()
        if a["statistics"]: break
        time.sleep(1)
    assert a["statistics"] and a["validation"] and "SIMULATED" in c.get(f"/api/report/{eid}", headers=adm).text
    d = c.post("/api/decide", json={"workload": "W3", "rtt_ms": 300, "jitter_ms": 80, "loss_pct": 3, "down_mbps": 1, "up_mbps": .5}, headers=adm).json()
    assert d["config"] in ("C1", "C2", "C3", "C4") and d["decision_ms"] > 0
    assert c.post("/api/decide", json={"workload": "W3", "rtt_ms": -1, "jitter_ms": 0, "loss_pct": 0, "down_mbps": 1, "up_mbps": 1}, headers=adm).status_code == 422
    assert len(c.get(f"/api/analytics/cells?experiment_id={eid}", headers=adm).json()) == 60
    assert c.post("/api/admin/calibration", json={"samples": [[0, 60], [.25, 72], [.5, 85], [.75, 97], [1, 110]]}, headers=adm).json()["p_idle"] == pytest.approx(60, abs=1)
