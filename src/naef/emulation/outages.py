"""Scripted link interruptions for P5."""
import random, time

def outage_schedule(rate_per_hour, durations_s, horizon_s, seed, rate_multiplier=1.0):
    """List of (start_s, duration_s). Poisson arrivals, durations resampled from observed events.
    rate_multiplier > 1 compresses time for short runs; it must be reported if used."""
    rate = rate_per_hour * rate_multiplier
    if rate <= 0 or not durations_s:
        return []
    rng, t, out = random.Random(seed), 0.0, []
    while True:
        t += rng.expovariate(rate / 3600.0)
        if t >= horizon_s:
            return out
        d = rng.choice(durations_s)
        out.append((round(t, 2), d))
        t += d

def run_schedule(schedule, down, up, sleep=time.sleep):
    """Execute outages in order. `down`/`up` are callables; `sleep` is injectable."""
    now = 0.0
    for start, dur in schedule:
        sleep(max(0.0, start - now))
        down()
        sleep(dur)
        up()
        now = start + dur
