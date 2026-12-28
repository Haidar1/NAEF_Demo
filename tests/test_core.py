import math, numpy as np, pytest
from naef.energy import PowerModel, fit_power_model
from naef.cost import Pricing, cost_per_1000, sensitivity_grid, electricity_ngn_per_1000
from naef.netsim import NetState, Link, probe_estimate
from naef import adapt
from naef.analysis import holm, art_anova, friedman, rank_biserial
from naef.security import hash_password, verify_password, make_token, read_token

def test_power_model_fit_recovers_parameters():
    u = np.linspace(0, 1, 40); w = 55 + 70 * u + np.random.default_rng(0).normal(0, 1, 40)
    m = fit_power_model(u, w)
    assert abs(m.p_idle - 55) < 1.5 and abs(m.p_busy - 125) < 2 and m.r2 > .99 and m.provenance == "measured"

def test_energy_per_inference_and_bounds():
    m = PowerModel(60, 110, resid_sd=3); r = m.per_inference(busy_s=1.0, wall_s=10.0, n=10)
    assert r["e_active"] == pytest.approx(5.0) and r["e_occ"] == pytest.approx((600 + 50) / 10)
    assert r["e_low"] < r["e_occ"] < r["e_high"] and r["u_mean"] == pytest.approx(.1)
    assert m.energy_samples([0, 1, 2], [0, 1, 0]) == pytest.approx(60 + 110 + 60)

def test_cost_formula_and_sensitivity():
    p = Pricing(instance_usd_h=3.6, data_usd_gb=1.0, fx_ngn_per_usd=1000)
    c = cost_per_1000(wall_s=10, bytes_total=1e9, n=100, p=p)       # cloud 0.01 USD + data 1 USD per 100 inferences
    assert c["usd"] == pytest.approx(1000 * (0.01 + 1.0) / 100) and c["ngn"] == pytest.approx(c["usd"] * 1000)
    assert sensitivity_grid(p)["fx_x1.3"].fx_ngn_per_usd == pytest.approx(1300)
    assert electricity_ngn_per_1000(3600, 3.6e6 / 3600 * 100) == pytest.approx(1000 * 3600 / 3.6e6 * (3.6e6 / 3600 * 100))

def test_network_model_monotonic_and_outage():
    r = lambda s: np.random.default_rng(s)
    good, bad = NetState(40, 5, .2, 30, 15), NetState(350, 120, 6, .8, .5)
    tg = np.mean([Link(good, r(i)).transfer_ms(60000, 64)[0] for i in range(50)]); tb = np.mean([Link(bad, r(i)).transfer_ms(60000, 64)[0] for i in range(50)])
    assert tb > 5 * tg
    st = NetState(40, 5, .2, 30, 15, stall_s=10); assert Link(st, r(1)).transfer_ms(500, 64)[0] > 10_000
    est = probe_estimate(good, r(2)); assert 0.7 * good.rtt_ms < est.rtt_ms < 1.4 * good.rtt_ms

def test_hysteresis_and_feasibility_override():
    # Build a minimal NAEF whose predictions we control
    class Fake(adapt.NAEF):
        def __init__(s): super().__init__({w: {"full": .7, "int8": .7} for w in ("W1", "W2", "W3")}); s.table = {}
        def predict_all(s, wl, f): return s.table
    n = Fake(); P = lambda c, e, rt: {"e": e, "rt": rt, "cost": 1.0, "acc_ok": True}
    A = {"C1": P(1, 5, 100), "C2": P(1, 4, 100), "C3": P(1, 6, 100), "C4": P(1, 7, 100)}
    n.table = A; ctl = adapt.Controller(n, "W3", "energy"); st = NetState(50, 5, 1, 10, 5)
    assert ctl.step(st)["config"] == "C2"
    n.table = {**A, "C2": P(1, 9, 100)}                       # C1 becomes best: first flip is held
    d = ctl.step(st); assert d["config"] == "C2" and d["held"]
    d = ctl.step(st); assert d["config"] == "C1" and d["switched"]                  # second agreeing window switches
    n.table = {**n.table, "C1": P(1, 5, 5000)}                # current config now breaches the limit: immediate switch
    d = ctl.step(st); assert d["switched"] and d["config"] != "C1"

def test_holm_known_values():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])

def test_friedman_perfect_agreement_gives_w_one():
    M = np.tile([1., 2., 3., 4.], (12, 1)); assert friedman(M)[2] == pytest.approx(1.0)

def test_art_anova_detects_main_effect_and_null():
    rng = np.random.default_rng(1); A, B, y = [], [], []
    for a in range(3):
        for b in range(2):
            for _ in range(15): A.append(a); B.append(b); y.append(a * 3.0 + rng.normal())
    r = art_anova(y, A, B); assert r["A"][1] < 1e-10 and r["B"][1] > .01 and r["AB"][1] > .01

def test_rank_biserial_extremes():
    assert rank_biserial([2, 3, 4], [1, 1, 1]) == 1.0 and rank_biserial([1, 1, 1], [2, 3, 4]) == -1.0

def test_security_tokens_and_passwords():
    h = hash_password("correct horse battery"); assert verify_password("correct horse battery", h) and not verify_password("wrong", h)
    t = make_token(b"k", "u", "viewer"); assert read_token(b"k", t)["u"] == "u" and read_token(b"other", t) is None and read_token(b"k", t[:-2] + "00") is None
    assert read_token(b"k", make_token(b"k", "u", "viewer", ttl=-1)) is None
