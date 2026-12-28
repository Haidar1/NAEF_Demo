"""Field probe: ping, iperf3 and mtr, with a mobile-data budget guard.

Runs on the requester node. It refuses to run unless mobile data use is
explicitly allowed (NAEF_ALLOW_MOBILE_DATA=true) and the daily cap is not hit.
All command execution goes through an injectable `runner` so tests need no network.
"""
import json, re, subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from .samples import Sample, is_peak

def default_runner(cmd, timeout=60):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.stdout

def parse_ping(text):
    """Return (rtt_avg_ms, jitter_ms, loss_pct). rtt/jitter None if no replies."""
    loss = re.search(r"([\d.]+)% packet loss", text)
    rtt = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+) ms", text)
    loss_pct = float(loss.group(1)) if loss else 100.0
    if not rtt:
        return None, None, loss_pct
    return float(rtt.group(2)), float(rtt.group(4)), loss_pct

def parse_iperf3_json(text):
    """Return received throughput in Mbit/s, or None on failure."""
    try:
        d = json.loads(text)
        return d["end"]["sum_received"]["bits_per_second"] / 1e6
    except (ValueError, KeyError, TypeError):
        return None

def parse_mtr_json(text):
    """Return (final_hop_loss_pct, final_hop_avg_ms) or (None, None)."""
    try:
        hubs = json.loads(text)["report"]["hubs"]
        last = hubs[-1]
        return float(last["Loss%"]), float(last["Avg"])
    except (ValueError, KeyError, IndexError, TypeError):
        return None, None

class BudgetGuard:
    def __init__(self, daily_cap_mb):
        self.cap = daily_cap_mb * 1_000_000
        self.day = None
        self.used = 0
    def _roll(self, now):
        if self.day != now.date():
            self.day, self.used = now.date(), 0
    def can_spend(self, nbytes, now):
        self._roll(now)
        return self.used + nbytes <= self.cap
    def spend(self, nbytes, now):
        self._roll(now)
        self.used += nbytes

@dataclass
class ProbeConfig:
    host: str
    iperf_server: str
    city: str
    site_type: str
    operator: str
    connection_type: str
    ping_count: int = 20
    iperf_bytes: int = 5_000_000   # per direction
    daily_cap_mb: int = 3000

def probe_once(cfg, allow_mobile_data, guard, runner=default_runner, now=None):
    """One sample. Raises PermissionError if mobile data use is not authorised."""
    if not allow_mobile_data:
        raise PermissionError("Mobile data use is disabled. Set NAEF_ALLOW_MOBILE_DATA=true.")
    now = now or datetime.now(timezone.utc)
    cost = 2 * cfg.iperf_bytes + cfg.ping_count * 128
    if not guard.can_spend(cost, now):
        raise RuntimeError("Daily mobile-data cap reached; sample skipped.")
    ping = runner(["ping", "-c", str(cfg.ping_count), "-i", "0.2", cfg.host], 60)
    rtt, jit, loss = parse_ping(ping)
    outage = loss >= 100.0
    down = up = None
    if not outage:
        n = str(cfg.iperf_bytes)
        down = parse_iperf3_json(runner(["iperf3", "-c", cfg.iperf_server, "-n", n, "-R", "-J"], 90))
        up = parse_iperf3_json(runner(["iperf3", "-c", cfg.iperf_server, "-n", n, "-J"], 90))
    guard.spend(cost if not outage else cfg.ping_count * 128, now)
    return Sample(city=cfg.city, site_type=cfg.site_type, operator=cfg.operator,
                  connection_type=cfg.connection_type, sampled_at=now.isoformat(),
                  is_peak=is_peak(now), rtt_ms=rtt, jitter_ms=jit, loss_pct=loss,
                  down_mbps=down, up_mbps=up, outage=outage,
                  outage_s=None, bytes_used=cost, provenance="measured")
