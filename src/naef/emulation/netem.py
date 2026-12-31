"""Build tc netem/tbf/ifb commands that reproduce a profile (proposal 3.1.3).

The requester reaches the cloud over a real path, so the emulation adds only
what is missing: extra = target - baseline (ADR 0001-B). If the baseline is
already worse than the target, the profile is flagged infeasible.

Direction model: egress on the NIC shapes requester->server (uses up_mbps);
traffic redirected to ifb0 shapes server->requester (uses down_mbps).
RTT/jitter are split evenly across the two directions; loss is split so the
round trip matches the target. Fidelity checks verify the result empirically.
"""
import argparse, json, math, os, subprocess
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Baseline:
    rtt_ms: float = 0.0
    jitter_ms: float = 0.0
    loss_pct: float = 0.0
    down_mbps: float = 1e9
    up_mbps: float = 1e9

@dataclass
class Direction:
    delay_ms: float
    jitter_ms: float
    loss_pct: float
    rate_mbps: float | None
    burst_len: float

@dataclass
class Plan:
    profile_id: str
    egress: Direction
    ingress: Direction
    feasible: bool = True
    warnings: list = field(default_factory=list)

def plan(p, b: Baseline = Baseline()) -> Plan:
    """p: dict or object with rtt_ms, jitter_ms, loss_pct, down_mbps, up_mbps, burst_len, profile_id."""
    g = (lambda k: p[k]) if isinstance(p, dict) else (lambda k: getattr(p, k))
    warns, ok = [], True
    if g("rtt_ms") < b.rtt_ms:
        ok = False
        warns.append(f"baseline RTT {b.rtt_ms:.0f} ms exceeds target {g('rtt_ms'):.0f} ms")
    if g("down_mbps") > b.down_mbps or g("up_mbps") > b.up_mbps:
        ok = False
        warns.append("baseline throughput is below the target rate")
    extra_rtt = max(0.0, g("rtt_ms") - b.rtt_ms)
    extra_jit = math.sqrt(max(0.0, g("jitter_ms") ** 2 - b.jitter_ms ** 2))
    L, Lb = g("loss_pct") / 100, b.loss_pct / 100
    extra_loss = max(0.0, 1 - (1 - L) / (1 - Lb)) if L > Lb else 0.0
    q = (1 - math.sqrt(1 - extra_loss)) * 100          # per direction, percent
    def d(rate):
        r = rate if rate < 1e8 else None
        return Direction(extra_rtt / 2, extra_jit / 2, q, r, g("burst_len"))
    return Plan(g("profile_id"), d(g("up_mbps")), d(g("down_mbps")), ok, warns)

def netem_args(d: Direction) -> str:
    parts = [f"delay {d.delay_ms:.1f}ms" + (f" {d.jitter_ms:.1f}ms distribution normal" if d.jitter_ms > 0 else "")]
    if d.loss_pct > 0.001:
        r = 100.0 / d.burst_len                         # bad->good, percent
        pgb = min(100.0, r * (d.loss_pct / 100) / (1 - d.loss_pct / 100))   # good->bad, percent
        parts.append(f"loss gemodel {pgb:.4f}% {r:.2f}% 100% 0%")
    return " ".join(parts)

def tbf_args(d: Direction) -> str | None:
    if d.rate_mbps is None:
        return None
    kbit = max(8, int(d.rate_mbps * 1000))
    burst = max(3000, int(kbit * 1000 / 8 * 0.01))      # ~10 ms of traffic
    return f"rate {kbit}kbit burst {burst} latency 400ms"

def _root(dev, d):
    cmds = [f"tc qdisc replace dev {dev} root handle 1: netem {netem_args(d)}"]
    t = tbf_args(d)
    if t:
        cmds.append(f"tc qdisc replace dev {dev} parent 1:1 handle 10: tbf {t}")
    return cmds

def apply_commands(pl: Plan, iface="eth0", ifb="ifb0"):
    return (["modprobe ifb numifbs=1", f"ip link add {ifb} type ifb || true",
             f"ip link set dev {ifb} up"]
            + _root(iface, pl.egress)
            + [f"tc qdisc replace dev {iface} handle ffff: ingress",
               f"tc filter replace dev {iface} parent ffff: protocol ip prio 1 u32 match u32 0 0 "
               f"action mirred egress redirect dev {ifb}"]
            + _root(ifb, pl.ingress))

def teardown_commands(iface="eth0", ifb="ifb0"):
    return [f"tc qdisc del dev {iface} root || true", f"tc qdisc del dev {iface} ingress || true",
            f"tc qdisc del dev {ifb} root || true", f"ip link set dev {ifb} down || true"]

def outage_commands(pl: Plan, iface="eth0", ifb="ifb0"):
    """(down, up): total blackout then restore, both directions."""
    down = [f"tc qdisc change dev {iface} root handle 1: netem loss 100%",
            f"tc qdisc change dev {ifb} root handle 1: netem loss 100%"]
    up = [f"tc qdisc change dev {iface} root handle 1: netem {netem_args(pl.egress)}",
          f"tc qdisc change dev {ifb} root handle 1: netem {netem_args(pl.ingress)}"]
    return down, up

def run_commands(cmds, dry_run=True, runner=None):
    """Dry-run by default. Real execution needs root and is never implicit."""
    if dry_run:
        return list(cmds)
    if os.geteuid() != 0:
        raise PermissionError("tc requires root")
    run = runner or (lambda c: subprocess.run(c, shell=True, check=True))
    for c in cmds:
        run(c)
    return list(cmds)

def main():
    ap = argparse.ArgumentParser(description="Show or apply a Network-Aware Energy-efficient Framework network profile")
    ap.add_argument("--profiles", default="config/profiles.json")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--iface", default="eth0")
    ap.add_argument("--baseline-rtt", type=float, default=0.0)
    ap.add_argument("--baseline-mbps", type=float, default=1e9)
    ap.add_argument("--apply", action="store_true", help="really run tc (root)")
    a = ap.parse_args()
    prof = {p["profile_id"]: p for p in json.load(open(a.profiles))["profiles"]}[a.profile]
    pl = plan(prof, Baseline(rtt_ms=a.baseline_rtt, down_mbps=a.baseline_mbps, up_mbps=a.baseline_mbps))
    for w in pl.warnings:
        print("WARNING:", w)
    for c in run_commands(apply_commands(pl, a.iface), dry_run=not a.apply):
        print(c)

if __name__ == "__main__":
    main()
