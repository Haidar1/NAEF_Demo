import pytest
from naef.emulation.netem import (Baseline, plan, netem_args, apply_commands, teardown_commands,
                                  outage_commands, run_commands)
from naef.emulation.outages import outage_schedule, run_schedule
from naef.emulation import fidelity

P3 = dict(profile_id="P3", rtt_ms=300.0, jitter_ms=80.0, loss_pct=2.0, down_mbps=5.0, up_mbps=2.0, burst_len=3.0)

def test_baseline_is_subtracted():
    pl = plan(P3, Baseline(rtt_ms=120, down_mbps=50, up_mbps=50))
    assert pl.feasible and pl.egress.delay_ms == pytest.approx(90.0)  # (300-120)/2
    assert pl.egress.rate_mbps == 2.0 and pl.ingress.rate_mbps == 5.0

def test_no_baseline_means_full_delay_and_split_loss_matches_target():
    pl = plan(P3)
    assert pl.egress.delay_ms == 150.0
    rt_loss = 1 - (1 - pl.egress.loss_pct / 100) * (1 - pl.ingress.loss_pct / 100)
    assert rt_loss * 100 == pytest.approx(2.0, rel=1e-6)

def test_infeasible_when_baseline_worse_than_target():
    pl = plan(dict(P3, rtt_ms=60.0), Baseline(rtt_ms=120))
    assert not pl.feasible and pl.egress.delay_ms == 0
    assert not plan(P3, Baseline(down_mbps=1.0, up_mbps=1.0)).feasible

def test_command_content():
    cmds = apply_commands(plan(P3, Baseline(rtt_ms=100)))
    t = "\n".join(cmds)
    for token in ("netem delay", "gemodel", "tbf rate 2000kbit", "tbf rate 5000kbit",
                  "ifb0", "ingress", "mirred"):
        assert token in t
    assert any("del dev eth0 root" in c for c in teardown_commands())

def test_gemodel_stationary_loss_matches_target():
    d = plan(P3).egress
    arg = netem_args(d).split("gemodel ")[1].split()
    p, r = float(arg[0].rstrip("%")) / 100, float(arg[1].rstrip("%")) / 100
    assert p / (p + r) * 100 == pytest.approx(d.loss_pct, rel=1e-3)

def test_outage_commands_blackout_and_restore():
    down, up = outage_commands(plan(P3))
    assert all("loss 100%" in c for c in down) and all("delay" in c for c in up)

def test_run_is_dry_by_default():
    ran = []
    assert run_commands(["tc x"], runner=ran.append) == ["tc x"] and not ran

def test_outage_schedule_deterministic_and_non_overlapping():
    a = outage_schedule(6.0, [10, 20, 30], 3600, seed=1)
    assert a == outage_schedule(6.0, [10, 20, 30], 3600, seed=1) and len(a) > 0
    assert all(s2 >= s1 + d1 for (s1, d1), (s2, _) in zip(a, a[1:]))
    assert outage_schedule(0, [10], 3600, 1) == []

def test_run_schedule_sequence():
    log = []
    run_schedule([(5, 2), (10, 3)], lambda: log.append("down"), lambda: log.append("up"),
                 sleep=lambda s: log.append(s))
    assert log == [5, "down", 2, "up", 3, "down", 3, "up"]

TARGET = dict(rtt_ms=300, jitter_ms=80, loss_pct=2.0, down_mbps=5.0, up_mbps=2.0)

def test_fidelity_pass_and_fail():
    ok = dict(rtt_ms=310, jitter_ms=75, loss_pct=2.1, down_mbps=4.8, up_mbps=2.1)
    assert fidelity.compare(TARGET, ok)["within_10pct"]
    bad = dict(ok, rtt_ms=400)
    r = fidelity.compare(TARGET, bad)
    assert not r["within_10pct"] and not r["metrics"]["rtt_ms"]["ok"]
    assert not fidelity.compare(TARGET, dict(ok, down_mbps=None))["within_10pct"]

def test_fidelity_small_targets_use_absolute_floor():
    t = dict(TARGET, loss_pct=0.2, jitter_ms=5)
    o = dict(rtt_ms=300, jitter_ms=6.5, loss_pct=0.35, down_mbps=5, up_mbps=2)
    assert fidelity.compare(t, o)["within_10pct"]
