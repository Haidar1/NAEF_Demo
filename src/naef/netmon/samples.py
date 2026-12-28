"""Field sample record and CSV I/O (maps to table network_samples)."""
import csv
from dataclasses import dataclass, asdict, fields
from datetime import datetime, timezone
from typing import Optional

PEAK_START, PEAK_END = 19, 23   # local hours, proposal 3.1.2
NIGERIA_UTC_OFFSET = 1          # WAT, no daylight saving

def is_peak(dt_utc: datetime) -> bool:
    local_hour = (dt_utc.astimezone(timezone.utc).hour + NIGERIA_UTC_OFFSET) % 24
    return PEAK_START <= local_hour < PEAK_END

@dataclass
class Sample:
    city: str
    site_type: str
    operator: str
    connection_type: str            # 3G / 4G / other
    sampled_at: str                 # ISO-8601 UTC
    is_peak: bool
    rtt_ms: Optional[float]
    jitter_ms: Optional[float]
    loss_pct: Optional[float]
    down_mbps: Optional[float]
    up_mbps: Optional[float]
    outage: bool
    outage_s: Optional[float]
    bytes_used: int
    provenance: str = "measured"    # measured | demo

FIELDS = [f.name for f in fields(Sample)]

def write_csv(path, samples):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for s in samples:
            w.writerow(asdict(s))

def _f(x):
    return None if x in ("", None) else float(x)

def read_csv(path):
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out.append(Sample(
                city=r["city"], site_type=r["site_type"], operator=r["operator"],
                connection_type=r["connection_type"], sampled_at=r["sampled_at"],
                is_peak=r["is_peak"] == "True",
                rtt_ms=_f(r["rtt_ms"]), jitter_ms=_f(r["jitter_ms"]),
                loss_pct=_f(r["loss_pct"]), down_mbps=_f(r["down_mbps"]),
                up_mbps=_f(r["up_mbps"]), outage=r["outage"] == "True",
                outage_s=_f(r["outage_s"]), bytes_used=int(float(r["bytes_used"] or 0)),
                provenance=r.get("provenance", "measured")))
    return out
