import json, os, shutil, time, pytest
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
from naef import field
from naef.netmon.samples import write_csv
from naef.web.app import create_app, ensure_admin

@pytest.fixture()
def app(assets, tmp_path):
    prof = str(tmp_path / "profiles.json"); shutil.copy("config/profiles.json", prof)
    a = create_app(str(tmp_path), assets, prof, "data/sample_field_samples.csv"); ensure_admin(a.state.db, "admin", "adminpassword1"); c = TestClient(a)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "adminpassword1"}).json()["token"]
    return c, a.state.db, {"Authorization": "Bearer " + tok}, prof

def _real_csv(tmp_path, days=10, prov_demo=False):
    import sys; sys.path.insert(0, "scripts"); from make_sample_field_data import make
    rows = make(days=days); [setattr(r, "provenance", "measured") for r in rows]; p = str(tmp_path / "real.csv"); write_csv(p, rows); return open(p).read()

def test_empty_coverage_blocks_derivation(app):
    c, db, H, prof = app
    cov = c.get("/api/field/coverage", headers=H).json(); assert not cov["all_ready"] and all(not v["ready"] for v in cov["cities"].values()) and set(cov["cities"]) == {"Kano", "Abuja", "Lagos"}
    r = c.post("/api/field/derive", headers=H); assert r.status_code == 409 and "Kano" in r.json()["detail"] and "Lagos" in r.json()["detail"]
    assert json.load(open(prof))["provenance"] == "demo"

def test_demo_samples_never_count(app, tmp_path):
    c, db, H, prof = app
    n, bad = field.import_csv_text(db, _real_csv(tmp_path, 10), "pi", provenance="demo"); assert n > 5000 and bad == 0
    cov = field.coverage(db); assert not cov["all_ready"] and cov["cities"]["Kano"]["samples"] == 0 and cov["cities"]["Kano"]["demo_samples"] > 1000
    with pytest.raises(ValueError): field.derive_from_db(db, prof)
    assert field.derive_from_db(db, prof, allow_demo=True)["provenance"] == "demo"

def test_three_cities_required_then_derive(app, tmp_path):
    c, db, H, prof = app; text = _real_csv(tmp_path, 10)
    only = "\n".join(l for l in text.splitlines() if l.startswith("city") or not (l.startswith("Lagos")))      # drop Lagos
    n, bad = field.import_csv_text(db, only, "pi"); cov = field.coverage(db)
    assert cov["cities"]["Kano"]["ready"] and cov["cities"]["Abuja"]["ready"] and not cov["cities"]["Lagos"]["ready"] and not cov["all_ready"]
    assert c.post("/api/field/derive", headers=H).status_code == 409
    field.import_csv_text(db, "\n".join(l for l in text.splitlines() if l.startswith("city") or l.startswith("Lagos")), "pi")
    assert field.coverage(db)["all_ready"]
    r = c.post("/api/field/derive", headers=H); assert r.status_code == 200 and r.json()["provenance"] == "measured" and set(r.json()["coverage"]) == {"Kano", "Abuja", "Lagos"}
    d = json.load(open(prof)); assert d["provenance"] == "measured" and [p["profile_id"] for p in d["profiles"]] == ["P1", "P2", "P3", "P4", "P5"]
    assert c.get("/api/field/export", headers=H).text.count("\n") > 5000
    assert any(x["key"] == "field" and x["state"] == "done" for x in c.get("/api/checklist", headers=H).json()["items"])

def test_heartbeat_outages_set_p5_rate(app, tmp_path):
    c, db, H, prof = app; field.import_csv_text(db, _real_csv(tmp_path, 10), "pi"); t0 = datetime.now(timezone.utc) - timedelta(hours=100)
    db.x("INSERT INTO field_sessions(city,site_type,operator,started_at,ended_at) VALUES('Kano','dense-urban','MTN',?,?)", (t0.isoformat(), (t0 + timedelta(hours=100)).isoformat()))
    for i in range(5): db.x("INSERT INTO field_outages(city,duration_s) VALUES('Kano',?)", (10.0 + i,))
    p5 = field.derive_from_db(db, prof)["profiles"][4]; assert p5["outage_per_hour"] == pytest.approx(0.05, rel=.02) and len(p5["outage_durations_s"]) == 5

def test_token_lifecycle_and_endpoints(app):
    c, db, H, prof = app
    assert c.get("/api/field/ping").status_code == 401 and c.get("/api/field/ping", headers={"X-Field-Token": "nope"}).status_code == 401
    tok = c.post("/api/field/tokens", json={"label": "Kano MTN"}, headers=H).json()["token"]; F = {"X-Field-Token": tok}
    assert c.get("/api/field/ping", headers=F).status_code == 200 and len(c.get("/api/field/down?bytes=100000", headers=F).content) == 100000
    assert len(c.get("/api/field/down?bytes=99999999", headers=F).content) == 2_000_000                      # capped
    assert c.post("/api/field/up", content=b"x" * 50000, headers=F).json()["bytes"] == 50000
    assert c.post("/api/field/up", content=b"x" * 1_200_000, headers=F).status_code == 413
    lst = db.setting("field_tokens"); lst[0]["expires"] = time.time() - 1; db.set_setting("field_tokens", lst); assert c.get("/api/field/ping", headers=F).status_code == 401

def test_daily_data_budget_enforced(app):
    c, db, H, prof = app; db.set_setting("field_targets", {"daily_cap_mb": 1}); F = {"X-Field-Token": c.post("/api/field/tokens", json={"label": "p"}, headers=H).json()["token"]}
    assert c.get("/api/field/down?bytes=900000", headers=F).status_code == 200
    r = c.get("/api/field/down?bytes=900000", headers=F); assert r.status_code == 429 and "budget" in r.json()["detail"]

def test_submit_validation_and_duplicates(app):
    c, db, H, prof = app; F = {"X-Field-Token": c.post("/api/field/tokens", json={"label": "p"}, headers=H).json()["token"]}
    ok = {"city": "Lagos", "site_type": "dense-urban", "operator": "MTN", "connection_type": "4G", "rtt_ms": 80, "jitter_ms": 12, "loss_pct": 1, "down_mbps": 9, "up_mbps": 3, "bytes_used": 1500000}
    assert c.post("/api/field/submit", json=ok, headers=F).json()["stored"] is True and c.post("/api/field/submit", json=ok, headers=F).json()["stored"] is False   # duplicate within 60 s
    assert c.post("/api/field/submit", json=dict(ok, city="Ibadan"), headers=F).status_code == 422
    assert c.post("/api/field/submit", json=dict(ok, operator="x'; DROP TABLE users;--"), headers=F).status_code == 422
    assert c.post("/api/field/submit", json=dict(ok, rtt_ms=None), headers=F).status_code == 422
    assert c.post("/api/field/submit", json={"city": "Kano", "site_type": "peri-urban", "operator": "Glo", "outage": True, "loss_pct": 100}, headers=F).status_code == 200
    row = db.one("SELECT is_peak,method,provenance FROM field_samples WHERE city='Lagos'"); assert row["method"] == "browser" and row["provenance"] == "measured" and row["is_peak"] in (0, 1)
    s = {"city": "Kano", "site_type": "dense-urban", "operator": "MTN", "started_at": "2026-12-01T10:00:00+00:00", "ended_at": "2026-12-01T12:00:00+00:00", "outages": [{"started_at": "2026-12-01T11:00:00+00:00", "duration_s": 42}]}
    assert c.post("/api/field/session", json=s, headers=F).status_code == 200 and db.one("SELECT COUNT(*) n FROM field_outages")["n"] == 1

def test_pages_and_auth(app):
    c, db, H, prof = app
    assert "Network-Aware Energy-efficient Framework field measurement" in c.get("/field").text and "X-Field-Token" in c.get("/field").text
    assert c.get("/api/field/coverage").status_code == 401 and c.get("/api/checklist").status_code == 401
    ck = c.get("/api/checklist", headers=H).json(); assert not ck["thesis_ready"] and "DEMO" in ck["headline"] and len(ck["items"]) == 7

def test_auto_analyze_after_experiment(app):
    c, db, H, prof = app
    eid = c.post("/api/experiments", json={"name": "auto", "replicates": 3, "n_infer": 8}, headers=H).json()["experiment_id"]
    assert c.post(f"/api/experiments/{eid}/start?auto_analyze=true", headers=H).status_code == 200
    for _ in range(300):
        a = c.get(f"/api/experiments/{eid}/analysis", headers=H).json()
        if a["statistics"] and a["validation"]: break
        time.sleep(1)
    else: pytest.fail("auto analysis did not finish")
    assert any(x["key"] == "analysis" and x["state"] == "done" for x in c.get("/api/checklist", headers=H).json()["items"])
