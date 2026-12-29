"""Glue for the real testbed: shape the link with tc, verify fidelity, talk to the serving node.
Run on the requester (Raspberry Pi) as root. Never started implicitly: needs an approved 'testbed' experiment."""
from .emulation.netem import Baseline, plan, apply_commands, teardown_commands, run_commands
from .emulation import fidelity
from .runner import HttpClient

class Testbed:
    def __init__(self, serve_url, token, iface, host, iperf_server, baseline: Baseline, dry_run=True, runner=None, client=None):
        self.http = HttpClient(serve_url, token, client); self.iface, self.host, self.iperf = iface, host, iperf_server
        self.baseline, self.dry, self.runner = baseline, dry_run, runner
    def _profile(self, s):
        return {"profile_id": "dyn", "rtt_ms": s.rtt_ms, "jitter_ms": s.jitter_ms, "loss_pct": s.loss_pct, "down_mbps": s.down_mbps, "up_mbps": s.up_mbps, "burst_len": s.burst_len}
    def apply_state(self, s):
        pl = plan(self._profile(s), self.baseline)
        if not pl.feasible: raise RuntimeError("profile infeasible from this region: " + "; ".join(pl.warnings))
        run_commands(teardown_commands(self.iface), self.dry); run_commands(apply_commands(pl, self.iface), self.dry)
    def verify_state(self, s):
        if self.dry: return
        t = {"rtt_ms": s.rtt_ms, "jitter_ms": s.jitter_ms, "loss_pct": s.loss_pct, "down_mbps": s.down_mbps, "up_mbps": s.up_mbps}
        res = fidelity.compare(t, fidelity.measure(self.host, self.iperf, self.runner))
        if not res["within_10pct"]: raise RuntimeError("emulation fidelity check failed: " + str({k: v for k, v in res["metrics"].items() if not v["ok"]}))
    def teardown(self): run_commands(teardown_commands(self.iface), self.dry)
