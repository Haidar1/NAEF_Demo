# ADR 0001: Interpretations and proposed changes (need supervisor confirmation)

## A. Energy attribution (proposed scope refinement)
**Problem.** With idle power subtracted and concurrency fixed, compute energy per
inference barely depends on the network, so H1 could be null by construction.
**Decision.** Report two metrics from the same raw utilisation samples:
- `E_active`: proposal-faithful, idle baseline subtracted.
- `E_occupancy`: includes idle power for the wall-clock window the serving
  resource is held for the run, divided by N inferences.
H1 and the crossover analysis use `E_occupancy` as primary; `E_active` is reported
alongside. Both are *estimated*, with low/high bounds.
**Status:** proposed; confirm with supervisor.

## B. Real-path baseline
Measure the real path (ping, iperf3) before each batch; apply netem so that
baseline + emulation = target (emulation >= 0). If baseline already exceeds a
target the profile is flagged infeasible for that region. Fallback: VM in a
closer region or local network.

## C. Batch size 8
Client sends 8 inputs in one request ("fixed batch of inputs", 3.1.1). Time spent
assembling the batch counts toward response time.

## D. Power model form
Use P = P_idle + (P_busy - P_idle) * u (Fan et al., 2007), not alpha*P_peak*u,
unless alpha is defined by the supervisor.

## E. Engine
ONNX Runtime for all configurations; check INT8 speed on the actual VM CPU first.

## F. Recorded risks
Cloud vCPU vs bare-metal calibration mismatch; 0.74 SD power figure is unpaired
while the design is paired (re-check in pilot); model training is both excluded
from scope and needed for W1-W3 (treat as preparation, not contribution).

## G. Stage 2 findings (open, need your decision)
1. **Outage frequency is under-observed.** A 30-minute probe sees an outage only if it overlaps the
   ~1 minute probe, so the observed rate underestimates true outages. Add a lightweight 1 Hz ping
   heartbeat during the campaign to log outages directly.
2. **P5 will rarely fire in short runs.** With the demo rate (0.04/hour) a 60-second run almost never
   contains an outage, so P5 would equal P4. Use a stated `rate_multiplier` for P5 (reported in the thesis)
   or drive P5 from replayed outage traces.
3. **Rules the proposal leaves open** are listed in `naef.netmon.profiles.ASSUMPTIONS` (P3 throughput/loss,
   P4 RTT/jitter). Confirm with your supervisor.
4. In the demo data P3 has higher RTT than P4 (P4 takes 3G RTT while P3 takes the peak 90th percentile).
   This follows the rules; the severity index still orders the profiles P1 < ... < P5.

## H. Stage 3 findings (measured in the build sandbox, single CPU)
1. **W3 compute is about 10 microseconds per call**, so INT8 gave no speedup (full/INT8 time ratio 0.89 at batch 1
   and 0.85 at batch 8; INT8 slightly slower). For W3, C2 will behave like C1 on compute, and energy per inference will be
   dominated by serving overhead (HTTP, serialisation) and by idle time, not by the model. Consequences:
   (a) H2 may not hold for quantisation on W3; (b) the serving-stack overhead must be measured and reported;
   (c) if the supervisor wants quantisation to matter for W3, use a heavier model (e.g. a distilled transformer).
2. The W3 model overfits after epoch 1 (dev 0.724 at epoch 1, about 0.69-0.70 later); the best-dev checkpoint is kept.
   Test accuracy is 70.1%. Report it as a compact baseline.
3. These timings are from a different CPU than your cloud VM. Re-run `naef.models.bench` on the VM
   before drawing any conclusion about INT8 (ADR E).

## I. v1.0 interpretations and deviations (all configurable, all need your confirmation)
1. **Storage:** SQLite for the operational store (PostgreSQL schema kept for production).
2. **Priority presets:** energy-focused = lowest predicted energy (ties within 1% broken by balanced S(m)); balanced (0.4/0.4/0.2), cost-aware (0.2/0.2/0.6) and latency-relaxed (0.8/0.1/0.1, limit x2) rank feasible configurations by S(m). The proposal says S(m) only breaks ties, which would make presets irrelevant.
3. **Response-time limits** (W1 3000 ms, W2 1500 ms, W3 1000 ms, on mean response time) and **inferences per run** (48) are placeholders; the proposal gives neither.
4. **Batch assembly:** 20 ms between inputs; earlier inputs wait for the batch (their response time includes it). **Serving overhead** 1.5 ms per request in simulated mode (measure it in testbed mode).
5. **Nominal payloads** in simulated mode: W1 60 KB, W2 32 KB, W3 0.5 KB per input.
6. **P5 outage multiplier** 60x in simulated mode (the observed rate is too low for short runs); report it if used.
7. **Best single configuration** is chosen per workload (a stronger baseline than one global choice).
8. **NAEF vs oracle accounting:** regret uses the paired fixed-run outcome of the configuration chosen (same inputs, seeds, link noise); the 450 NAEF runs are executed live and checked against that counterfactual. The tree is evaluated by paired replay.
9. **Dynamic validation:** four live strategies (C1, best single, NAEF rule, NAEF tree) share one counterfactual evaluation of all four configurations per window, so they are exactly paired; the oracle is the per-window best feasible.
10. **Statistics** are implemented in Python (scipy). The aligned rank transform is my implementation and has not been cross-checked against R `ARTool`; do that before submission.
11. **H4 test:** the Wilcoxon test on paired regret is the primary test; the mean difference with a bootstrap CI is reported beside it because the rank test ignores magnitude.

## J. Field measurements (v1.1)
1. Browser measurements are HTTP round trips, not ICMP ping/mtr/iperf3, and cannot observe packet loss (timeouts only). They are tagged `method=browser`; the Pi probe stays the reference. Using both needs your supervisor's agreement.
2. The coverage gate (200 samples, 40 peak, 40 off-peak, 2 operators, 2 site types, 7 days per city) is my proposal for the minimum to derive profiles; the proposal's full design is about 5,376 per city.
3. Outage frequency from a 1 Hz heartbeat during campaign sessions replaces the sample-based estimate (finding G.1); outages shorter than 3 seconds are not recorded.
4. Server time stamps every sample (the peak window is computed in WAT on the server, not trusted from the phone).
