# Testing and validation report (v1.0, build sandbox, single CPU)
Automated: **82 tests pass** (`pytest -q`, about 85 s): design counts and pairing (1,800/450/120, shared seeds, 20/10 split); SQL schema parsing; probe/ping/iperf/mtr parsing and the data-budget guard;
profile derivation and ordering; netem command generation, baseline subtraction, gemodel stationary loss; outage schedules; fidelity checker; model utilities (ONNX equals NumPy, INT8 smaller and close, static INT8, 1% gate);
energy fit and bounds; cost formula and sensitivity; network model; hysteresis and feasibility override; Holm, Friedman, ART, rank-biserial; passwords and tokens;
orchestrator (completion, provenance, retry, exclusion, graceful stop, pause/resume, approval gate); analysis and validation structure; serving node validation (422 on bad payloads) and the testbed code path on loopback;
web API (401/403/429, security headers, RBAC, audit, input validation, full experiment flow including analysis, report, decide, calibration).
Found and fixed by testing: serving node returned 500 on malformed tensors (now 422); testbed energy integration gave 0 for short runs (now mean-utilisation integration).

Full simulated experiment (30 replicates, 48 inferences/run): **2,370 runs completed in 95 s, 0 excluded**; statistics and validation 14 s. Provenance `simulated`.
Observed (simulated, not thesis results): profile effect on energy significant for all workloads (Friedman p < 1e-20, Kendall W 0.95); 14 of 27 degraded-profile comparisons support H2;
crossovers exist for W1 and W2 (C4 -> C2 as the network degrades, forced by the response-time limit) and not for W3 (C3 throughout); NAEF selection accuracy 75% (rule) and 45% (tree) on held-out replicates, mean regret 0.2% and 0.3%
versus 6.8% for the best single configuration and 123% for the default C1; the Wilcoxon test on paired regret is **not** significant (p_holm = 1) although the mean difference is -6.5 points [-10.7, -2.9], see ADR 0001-I.11; decision overhead 0.53% of response time (target < 5%).
Live HTTP check: sign-in enforced, `/api/decide` answered in about 3 ms, report served.

Not tested here (needs hardware): `tc` shaping and fidelity on a real link, field probe on mobile data, wattmeter calibration, real W1/W2 training, cloud VM behaviour, load/performance testing beyond the single-CPU sandbox,
ART cross-check against R, penetration testing. Security checks done: password hashing, signed expiring tokens, lockout, RBAC, input validation, security headers, no secrets in the repo.

v1.1 additions (9 tests): coverage gate blocks derivation until Kano, Abuja and Lagos all pass (Lagos dropped -> refused, restored -> derived as `measured`); demo samples never count; heartbeat outages set the P5 rate;
field tokens (invalid, expired), per-phone daily data budget (429), download cap, upload limit (413), input validation (unknown city, SQL-injection-style operator, missing fields), duplicate suppression, server-side peak flag;
checklist and auto-analysis after an experiment. Live check on a fresh install with `naef start`: first-run admin created, phone-style ping/download/submit over HTTP stored a Kano sample, derive correctly refused.
Not testable here: the phone page itself in a real mobile browser (its script parses and its protocol is covered by the API tests), `navigator.connection`, wake lock, background throttling, real carrier behaviour.

Deployment kit (5 tests): bash syntax of all scripts; Oracle setup dry run opens only SSH and installs the tunnel; AWS launcher dry run restricts port 8100 to one IP, never `0.0.0.0/0`, requires IMDSv2, terminates itself after MAX_HOURS, and refuses to run without REQUESTER_IP.
Not tested (needs real accounts): the scripts on a real Oracle or AWS VM, Cloudflare tunnel start-up, instance-type availability in af-south-1.

Packaging (8 tests): `.gitignore` blocks secrets and live state while models and demo database are committed; the shipped demo database has no users, tokens or audit rows and holds 2,370 completed runs;
datasets and licence notices present; no file near GitHub's 100 MB limit; first start loads the demo database (or an empty one with `--no-demo-db`); `naef export` writes open CSV/JSON; the CI workflow and publish script
(dry run private by default, public only on request); the publish script **refuses** to proceed when a `.env` file is staged.
