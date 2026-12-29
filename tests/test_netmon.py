import json, pytest
from datetime import datetime, timezone
from naef.netmon.stats import percentile
from naef.netmon.samples import is_peak, write_csv, read_csv
from naef.netmon import probe
from naef.netmon.profiles import derive_profiles, order_ok, profiles_sql

PING = """5 packets transmitted, 5 received, 0% packet loss, time 4005ms
rtt min/avg/max/mdev = 10.100/12.300/15.000/1.900 ms"""
PING_LOSS = "5 packets transmitted, 0 received, 100% packet loss, time 4090ms"
IPERF = json.dumps({"end": {"sum_received": {"bits_per_second": 8.5e6}}})
MTR = json.dumps({"report": {"hubs": [{"Loss%": 0.0, "Avg": 5.0}, {"Loss%": 2.0, "Avg": 80.5}]}})

def test_percentile_matches_numpy_convention():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([1, 2, 3, 4, 5], 10) == pytest.approx(1.4)

def test_peak_window_uses_lagos_time():
    assert is_peak(datetime(2026, 11, 2, 19, 0, tzinfo=timezone.utc))      # 20:00 WAT
    assert not is_peak(datetime(2026, 11, 2, 22, 30, tzinfo=timezone.utc)) # 23:30 WAT

def test_parsers():
    assert probe.parse_ping(PING) == (12.3, 1.9, 0.0)
    assert probe.parse_ping(PING_LOSS) == (None, None, 100.0)
    assert probe.parse_iperf3_json(IPERF) == pytest.approx(8.5)
    assert probe.parse_iperf3_json("garbage") is None
    assert probe.parse_mtr_json(MTR) == (2.0, 80.5)

def _cfg():
    return probe.ProbeConfig("h", "i", "Kano", "dense-urban", "OpA", "4G", daily_cap_mb=25)

def _runner(cmd, timeout=0):
    return PING if cmd[0] == "ping" else IPERF

def test_probe_refuses_without_authorisation():
    with pytest.raises(PermissionError):
        probe.probe_once(_cfg(), False, probe.BudgetGuard(25), _runner)

def test_probe_sample_and_budget_cap():
    g, now = probe.BudgetGuard(25), datetime(2026, 11, 2, 20, tzinfo=timezone.utc)
    s = probe.probe_once(_cfg(), True, g, _runner, now)
    assert s.rtt_ms == 12.3 and s.down_mbps == pytest.approx(8.5) and s.is_peak and not s.outage
    probe.probe_once(_cfg(), True, g, _runner, now)           # 20 MB used
    with pytest.raises(RuntimeError):
        probe.probe_once(_cfg(), True, g, _runner, now)       # would exceed 25 MB
    probe.probe_once(_cfg(), True, g, _runner, datetime(2026, 11, 3, tzinfo=timezone.utc))  # new day

def test_outage_sample():
    r = lambda cmd, timeout=0: PING_LOSS
    s = probe.probe_once(_cfg(), True, probe.BudgetGuard(25), r)
    assert s.outage and s.down_mbps is None

def test_csv_roundtrip_and_profiles(tmp_path):
    import sys; sys.path.insert(0, "scripts")
    from make_sample_field_data import make
    rows = make(days=7)
    p = tmp_path / "s.csv"; write_csv(p, rows); back = read_csv(p)
    assert len(back) == len(rows) and back[0].provenance == "demo"
    ps = derive_profiles(back)
    assert [x.profile_id for x in ps] == ["P1", "P2", "P3", "P4", "P5"]
    assert order_ok(ps)
    assert ps[0].rtt_ms < ps[1].rtt_ms < ps[2].rtt_ms
    assert ps[3].down_mbps < ps[1].down_mbps and ps[3].loss_pct > ps[1].loss_pct
    assert ps[4].outage_per_hour > 0 and ps[4].rtt_ms == ps[3].rtt_ms
    sql = profiles_sql(ps, "demo")
    assert sql.count("UPDATE network_profiles") == 5 and "provenance='demo'" in sql
