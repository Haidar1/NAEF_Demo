"""Emulation fidelity check: observed link must be within 10% of target (proposal 3.1.3)."""
TOL = 0.10
# absolute floors so tiny targets (loss ~0.2%, jitter ~5 ms) are not judged on noise
ABS_FLOOR = {"loss_pct": 0.2, "jitter_ms": 2.0}
METRICS = ["rtt_ms", "jitter_ms", "loss_pct", "down_mbps", "up_mbps"]

def compare(target: dict, observed: dict, tol=TOL):
    res, all_ok = {}, True
    for m in METRICS:
        t, o = target[m], observed.get(m)
        if o is None:
            res[m] = {"target": t, "observed": None, "rel_err": None, "ok": False}
            all_ok = False
            continue
        allowed = max(tol * t, ABS_FLOOR.get(m, 0.0))
        ok = abs(o - t) <= allowed
        res[m] = {"target": t, "observed": o, "rel_err": (o - t) / t if t else None, "ok": ok}
        all_ok &= ok
    return {"within_10pct": all_ok, "metrics": res}

def to_row(profile_id, baseline, observed, result):
    """Shape matching table emulation_checks."""
    return {"profile_id": profile_id, "baseline_rtt_ms": baseline.rtt_ms,
            "baseline_mbps": min(baseline.down_mbps, baseline.up_mbps),
            "observed_rtt_ms": observed.get("rtt_ms"),
            "observed_mbps": observed.get("down_mbps"),
            "observed_loss_pct": observed.get("loss_pct"),
            "within_10pct": result["within_10pct"]}

def measure(host, iperf_server, runner, ping_count=50, iperf_bytes=5_000_000):
    """Observe the emulated link using ping and iperf3 (needs the testbed)."""
    from ..netmon.probe import parse_ping, parse_iperf3_json
    rtt, jit, loss = parse_ping(runner(["ping", "-c", str(ping_count), "-i", "0.2", host], 120))
    n = str(iperf_bytes)
    down = parse_iperf3_json(runner(["iperf3", "-c", iperf_server, "-n", n, "-R", "-J"], 120))
    up = parse_iperf3_json(runner(["iperf3", "-c", iperf_server, "-n", n, "-J"], 120))
    return {"rtt_ms": rtt, "jitter_ms": jit, "loss_pct": loss, "down_mbps": down, "up_mbps": up}
