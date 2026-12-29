"""Generate a clearly labelled DEMO field dataset (provenance=demo).
Stand-in until the real Kano/Lagos/Abuja campaign exists. Not real measurements."""
import random, sys
from datetime import datetime, timedelta, timezone
from naef.netmon.samples import Sample, write_csv, is_peak

def make(seed=7, days=28):
    rng = random.Random(seed)
    city_3g = {"Kano": .35, "Lagos": .15, "Abuja": .10}
    start = datetime(2026, 11, 2, tzinfo=timezone.utc)
    rows = []
    for city, p3 in city_3g.items():
        for site in ("dense-urban", "peri-urban"):
            for op in ("OpA", "OpB"):
                for k in range(days * 48):
                    t = start + timedelta(minutes=30 * k)
                    peak = is_peak(t)
                    g3 = rng.random() < p3 * (1.4 if site == "peri-urban" else 1.0)
                    pk = 1.0
                    rtt = rng.lognormvariate(5.2 if g3 else 4.1, .35) * (1.8 if peak else 1.0)
                    mb_d = rng.lognormvariate(.9 if g3 else 2.9, .55) * (0.5 if peak else 1.0)
                    mb_u = mb_d * rng.uniform(.25, .5)
                    loss = max(0.0, rng.lognormvariate(.6 if g3 else -.8, .8)) * (1.8 if peak else 1.0)
                    jit = rtt * rng.uniform(.1, .35)
                    pout = .012 * (3 if peak else 1) * (2 if g3 else 1)
                    out = rng.random() < pout
                    rows.append(Sample(city, site, op, "3G" if g3 else "4G", t.isoformat(), peak,
                        None if out else rtt, None if out else jit, 100.0 if out else min(loss, 40.0),
                        None if out else mb_d, None if out else mb_u, out,
                        rng.lognormvariate(3.0, .6) if out else None, 0 if out else 10_000_000, "demo"))
    return rows

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/sample_field_samples.csv"
    r = make(); write_csv(out, r); print(f"wrote {len(r)} DEMO samples to {out}")
