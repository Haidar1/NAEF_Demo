"""Field measurement campaign: tokens, data-cost budget, coverage gate for Kano / Abuja / Lagos, derivation of profiles from stored samples.
Browser measurements (HTTP round trips) differ from the proposal's ping/mtr/iperf3, so every sample records its `method` ('browser' or 'pi')."""
import csv, hashlib, io, json, secrets, time
from datetime import datetime, timezone, timedelta
from .netmon.samples import Sample, is_peak
from .netmon.profiles import derive_profiles, ASSUMPTIONS

CITIES = ("Kano", "Abuja", "Lagos")
DEFAULT_TARGETS = {"min_samples": 200, "min_peak": 40, "min_offpeak": 40, "min_operators": 2, "min_site_types": 2, "min_days": 7, "full_per_city": 5376, "daily_cap_mb": 400}
now_iso = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")

def targets(db): return {**DEFAULT_TARGETS, **db.setting("field_targets", {})}

# ---------- tokens and data budget ----------
def create_token(db, label, days=45):
    tok = secrets.token_urlsafe(18); lst = db.setting("field_tokens", [])
    lst.append({"id": hashlib.sha256(tok.encode()).hexdigest()[:10], "hash": hashlib.sha256(tok.encode()).hexdigest(), "label": label[:40], "expires": time.time() + days * 86400})
    db.set_setting("field_tokens", lst); return tok

def check_token(db, tok):
    h = hashlib.sha256((tok or "").encode()).hexdigest()
    for t in db.setting("field_tokens", []):
        if secrets.compare_digest(t["hash"], h) and t["expires"] > time.time(): return t["id"]
    return None

def use_bytes(db, tid, nbytes):
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d"); cap = targets(db)["daily_cap_mb"] * 1_000_000
    row = db.one("SELECT bytes FROM field_usage WHERE token_id=? AND day=?", (tid, day)); used = row["bytes"] if row else 0
    if used + nbytes > cap: raise PermissionError("daily data budget for this phone is used up")
    db.x("INSERT INTO field_usage(token_id,day,bytes) VALUES(?,?,?) ON CONFLICT(token_id,day) DO UPDATE SET bytes=field_usage.bytes+excluded.bytes", (tid, day, nbytes))
    return used + nbytes

# ---------- storing ----------
def add_sample(db, tid, d, method="browser", device=None, provenance="measured"):
    t = datetime.now(timezone.utc)
    dup = db.one("SELECT 1 x FROM field_samples WHERE token_id=? AND city=? AND site_type=? AND operator=? AND sampled_at>?", (tid, d["city"], d["site_type"], d["operator"], (t - timedelta(seconds=60)).isoformat()))
    if dup and tid: return False
    db.x("INSERT INTO field_samples(city,site_type,operator,connection_type,sampled_at,is_peak,rtt_ms,jitter_ms,loss_pct,down_mbps,up_mbps,outage,outage_s,bytes_used,method,provenance,token_id,device) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (d["city"], d["site_type"], d["operator"], d.get("connection_type"), t.isoformat(timespec="seconds"), int(is_peak(t)), d.get("rtt_ms"), d.get("jitter_ms"), d.get("loss_pct"), d.get("down_mbps"),
          d.get("up_mbps"), int(bool(d.get("outage"))), d.get("outage_s"), d.get("bytes_used", 0), method, provenance, tid, device)); return True

def add_session(db, tid, d):
    sid = db.x("INSERT INTO field_sessions(city,site_type,operator,started_at,ended_at,token_id) VALUES(?,?,?,?,?,?)", (d["city"], d["site_type"], d["operator"], d["started_at"], d["ended_at"], tid))
    db.many("INSERT INTO field_outages(session_id,city,site_type,operator,started_at,duration_s,token_id) VALUES(?,?,?,?,?,?,?)",
            [(sid, d["city"], d["site_type"], d["operator"], o["started_at"], o["duration_s"], tid) for o in d.get("outages", [])]); return sid

# ---------- coverage gate ----------
def coverage(db):
    T = targets(db); out = {}
    for c in CITIES:
        r = db.q("SELECT operator,site_type,is_peak,outage,connection_type,substr(sampled_at,1,10) AS day FROM field_samples WHERE city=? AND provenance!='demo'", (c,))
        n = len(r); peak = sum(x["is_peak"] for x in r); ops = sorted({x["operator"] for x in r}); sites = sorted({x["site_type"] for x in r}); days = len({x["day"] for x in r})
        demo = db.one("SELECT COUNT(*) n FROM field_samples WHERE city=? AND provenance='demo'", (c,))["n"]
        hrs = db.one("SELECT COALESCE(SUM((julianday(ended_at)-julianday(started_at))*24),0) h FROM field_sessions WHERE city=?", (c,))["h"]
        miss = []
        if n < T["min_samples"]: miss.append(f"{T['min_samples'] - n} more samples")
        if peak < T["min_peak"]: miss.append(f"{T['min_peak'] - peak} more samples in the 7 to 11 p.m. peak")
        if n - peak < T["min_offpeak"]: miss.append(f"{T['min_offpeak'] - (n - peak)} more off-peak samples")
        if len(ops) < T["min_operators"]: miss.append(f"{T['min_operators'] - len(ops)} more operator(s)")
        if len(sites) < T["min_site_types"]: miss.append("both dense-urban and peri-urban sites")
        if days < T["min_days"]: miss.append(f"{T['min_days'] - days} more distinct days")
        out[c] = {"samples": n, "peak": peak, "offpeak": n - peak, "operators": ops, "site_types": sites, "days": days, "outage_samples": sum(x["outage"] for x in r),
                  "share_3g": (sum(x["connection_type"] == "3G" for x in r) / n) if n else 0.0, "heartbeat_hours": round(hrs, 1), "demo_samples": demo,
                  "progress": min(1.0, n / T["full_per_city"]), "ready": not miss, "missing": miss}
    return {"cities": out, "all_ready": all(v["ready"] for v in out.values()), "targets": T}

# ---------- derivation ----------
def load_samples(db, include_demo=False):
    rows = db.q("SELECT * FROM field_samples" + ("" if include_demo else " WHERE provenance!='demo'"))
    return [Sample(r["city"], r["site_type"], r["operator"], r["connection_type"] or "4G", r["sampled_at"], bool(r["is_peak"]), r["rtt_ms"], r["jitter_ms"], r["loss_pct"], r["down_mbps"], r["up_mbps"],
                   bool(r["outage"]), r["outage_s"], r["bytes_used"] or 0, r["provenance"]) for r in rows]

def derive_from_db(db, profiles_path, allow_demo=False):
    cov = coverage(db)
    if not allow_demo and not cov["all_ready"]:
        raise ValueError("Not enough measurements in: " + "; ".join(f"{c}: {', '.join(v['missing'])}" for c, v in cov["cities"].items() if not v["ready"]))
    smp = load_samples(db, include_demo=allow_demo)
    if not smp: raise ValueError("no samples")
    ps = derive_profiles(smp); p5 = ps[4]
    hrs = db.one("SELECT COALESCE(SUM((julianday(ended_at)-julianday(started_at))*24),0) h FROM field_sessions")["h"]; ev = db.q("SELECT duration_s FROM field_outages")
    note = "outage rate from samples (30-minute probes under-count outages)"
    if hrs >= 1 and ev:
        p5.outage_per_hour = len(ev) / hrs; p5.outage_durations_s = sorted(x["duration_s"] for x in ev); note = f"outage rate from {len(ev)} heartbeat events over {hrs:.0f} session hours"
        from .netmon.profiles import severity
        p5.severity = severity(p5.rtt_ms, p5.down_mbps, p5.loss_pct, p5.outage_per_hour, p5.outage_durations_s)
    from dataclasses import asdict
    prov = "measured" if all(s.provenance == "measured" for s in smp) else "demo"
    doc = {"provenance": prov, "assumptions": ASSUMPTIONS + [note], "coverage": {c: {k: v[k] for k in ("samples", "peak", "operators", "days")} for c, v in cov["cities"].items()},
           "methods": {m["method"]: m["n"] for m in db.q("SELECT method, COUNT(*) n FROM field_samples WHERE provenance!='demo' GROUP BY method")}, "profiles": [asdict(p) for p in ps]}
    json.dump(doc, open(profiles_path, "w"), indent=2)
    for p in ps: db.x("INSERT INTO network_profiles(profile_id,payload,provenance) VALUES(?,?,?) ON CONFLICT(profile_id) DO UPDATE SET payload=excluded.payload, provenance=excluded.provenance", (p.profile_id, json.dumps(asdict(p)), prov))
    return doc

# ---------- import / export ----------
def import_csv_text(db, text, method="pi", provenance="measured"):
    n = bad = 0
    for r in csv.DictReader(io.StringIO(text)):
        try:
            if r["city"] not in CITIES: raise ValueError
            f = lambda k: float(r[k]) if r.get(k) not in (None, "") else None
            t = datetime.fromisoformat(r["sampled_at"])
            db.x("INSERT INTO field_samples(city,site_type,operator,connection_type,sampled_at,is_peak,rtt_ms,jitter_ms,loss_pct,down_mbps,up_mbps,outage,outage_s,bytes_used,method,provenance) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (r["city"], r.get("site_type") or "dense-urban", r.get("operator") or "unknown", r.get("connection_type") or "4G", r["sampled_at"], int(is_peak(t if t.tzinfo else t.replace(tzinfo=timezone.utc))),
                  f("rtt_ms"), f("jitter_ms"), f("loss_pct"), f("down_mbps"), f("up_mbps"), int(r.get("outage") in ("True", "1", "true")), f("outage_s"), int(float(r.get("bytes_used") or 0)), method, "demo" if (r.get("provenance") or "").strip().lower() in ("demo","simulated","synthetic") else provenance)); n += 1
        except Exception: bad += 1
    return n, bad

def export_csv(db):
    rows = db.q("SELECT city,site_type,operator,connection_type,sampled_at,is_peak,rtt_ms,jitter_ms,loss_pct,down_mbps,up_mbps,outage,outage_s,bytes_used,method,provenance FROM field_samples ORDER BY sampled_at")
    buf = io.StringIO(); w = csv.DictWriter(buf, fieldnames=list(rows[0]) if rows else ["city"]); w.writeheader(); w.writerows(rows); return buf.getvalue()
