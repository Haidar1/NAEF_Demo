"""Virtual-time network model for SIMULATED mode (no sleeping). Real runs use tc netem instead.
Models RTT+jitter, serialisation time, bursty loss with retransmission timeouts, and outages."""
import math
from dataclasses import dataclass, field
import numpy as np
from .emulation.outages import outage_schedule

MTU = 1460

@dataclass
class NetState:
    rtt_ms: float; jitter_ms: float; loss_pct: float; down_mbps: float; up_mbps: float
    burst_len: float = 3.0
    outage_per_hour: float = 0.0
    outage_durations_s: list = field(default_factory=list)
    recent_failure: bool = False
    stall_s: float = 0.0             # one-off blackout at the start of a window (trace outages)

    @staticmethod
    def from_profile(p):
        g = (lambda k, d=None: p.get(k, d)) if isinstance(p, dict) else (lambda k, d=None: getattr(p, k, d))
        return NetState(g("rtt_ms"), g("jitter_ms"), g("loss_pct"), g("down_mbps"), g("up_mbps"), g("burst_len", 3.0),
                        g("outage_per_hour", 0.0) or 0.0, list(g("outage_durations_s", []) or []))

    def features(self):
        return [self.rtt_ms, self.jitter_ms, self.loss_pct, self.down_mbps, self.up_mbps, float(self.recent_failure)]

def probe_estimate(state: NetState, rng, noise=0.08):
    """What the light periodic probe would report: the true state seen through measurement noise."""
    f = lambda v: float(v * math.exp(rng.normal(0, noise)))
    return NetState(f(state.rtt_ms), f(state.jitter_ms), max(0.0, f(state.loss_pct)), f(state.down_mbps), f(state.up_mbps),
                    state.burst_len, state.outage_per_hour, state.outage_durations_s, state.recent_failure, state.stall_s)

class Link:
    """One run's link. `clock_s` is virtual time; outages are scheduled on that clock."""
    def __init__(self, state: NetState, rng, rate_multiplier=1.0, horizon_s=3600.0):
        self.s, self.rng, self.clock_s, self._stall = state, rng, 0.0, state.stall_s * 1000
        seed = int(rng.integers(0, 2**31 - 1))
        self.outages = outage_schedule(state.outage_per_hour, state.outage_durations_s, horizon_s, seed, rate_multiplier)

    def transfer_ms(self, up_bytes, down_bytes):
        s, r = self.s, self.rng
        rtt = max(1.0, s.rtt_ms + s.jitter_ms * abs(r.standard_normal()))
        ser = up_bytes * 8 / (s.up_mbps * 1e3) + down_bytes * 8 / (s.down_mbps * 1e3)
        pkts = math.ceil((up_bytes + down_bytes) / MTU)
        events = r.binomial(pkts, min(1.0, s.loss_pct / 100.0 / s.burst_len)) if pkts else 0
        total = rtt + ser + events * max(200.0, 2 * rtt)
        wire = (up_bytes + down_bytes) * (1 + s.loss_pct / 100.0)
        total += self._stall; self._stall = 0.0
        t0 = self.clock_s * 1000
        for st, d in self.outages:                         # stall until the outage ends
            if st * 1000 <= t0 + total and (st + d) * 1000 > t0:
                total += max(0.0, (st + d) * 1000 - max(t0, st * 1000)); break
        return total, wire

    def advance(self, ms):
        self.clock_s += ms / 1000.0
