"""Calibrated linear power model (Fan et al., 2007): P(u) = P_idle + (P_busy - P_idle) * u.

Cloud energy is ESTIMATED from utilisation, never measured on the VM. Two per-inference metrics
(ADR 0001-A): e_active (idle baseline subtracted, as in the proposal) and e_occ (idle power charged
for the wall-clock time the serving resource is held). Low/high bounds use the calibration residual.
"""
from dataclasses import dataclass, asdict
import numpy as np

@dataclass
class PowerModel:
    p_idle: float = 60.0
    p_busy: float = 110.0
    resid_sd: float = 3.0           # W, from calibration residuals
    r2: float = float("nan")
    provenance: str = "demo"        # demo until fitted on wattmeter data

    def power(self, u):
        return self.p_idle + (self.p_busy - self.p_idle) * np.clip(u, 0.0, 1.0)

    def energy_samples(self, t, u):
        """Joules from utilisation samples (times in s, u in 0..1), rectangle rule."""
        t, u = np.asarray(t, float), np.asarray(u, float)
        dt = np.diff(t, append=t[-1] + (t[-1] - t[-2] if len(t) > 1 else 0))
        return float((self.power(u) * dt).sum())

    def per_inference(self, busy_s, wall_s, n):
        act = (self.p_busy - self.p_idle) * busy_s
        occ = self.p_idle * wall_s + act
        z = 1.96 * self.resid_sd * wall_s
        return {"e_active": act / n, "e_occ": occ / n, "e_low": max(0.0, occ - z) / n, "e_high": (occ + z) / n,
                "u_mean": busy_s / wall_s if wall_s else 0.0}

    def to_dict(self):
        return asdict(self)

def fit_power_model(util, watts):
    """Fit from wattmeter calibration: util 0..1 vs measured watts."""
    u, w = np.asarray(util, float), np.asarray(watts, float)
    slope, icpt = np.polyfit(u, w, 1)
    res = w - (icpt + slope * u)
    r2 = 1 - (res ** 2).sum() / ((w - w.mean()) ** 2).sum()
    return PowerModel(p_idle=float(icpt), p_busy=float(icpt + slope), resid_sd=float(res.std(ddof=2)), r2=float(r2), provenance="measured")
