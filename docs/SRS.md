# NAEF Software Requirements Specification (Stage 0)

Source tags: **[P]** stated in the proposal, **[I]** inferred from methodology,
**[R]** recommended addition.

## Functional requirements
| ID | Requirement | Src | Proposal ref | Stage |
|---|---|---|---|---|
| FR-01 | Log RTT, jitter, loss, throughput, outages, connection type per field sample | P | 3.1.2 | 2 |
| FR-02 | Derive P1-P5 from field data by the Table 3.3 percentile rules | P | 3.1.3 | 2 |
| FR-03 | Emulate profiles with tc netem (bursty loss), tbf, ifb, both directions; scripted P5 outages | P | 3.1.3 | 2 |
| FR-04 | Verify emulated link within 10% of target before each batch | P | 3.1.3 | 2 |
| FR-05 | Serve W1-W3 as full and INT8 variants on one engine | P | 3.1.4 | 3-4 |
| FR-06 | Reject INT8 variant if accuracy drop > 1% | P | 3.1.4 | 3 |
| FR-07 | Serve C1-C4 | P | 3.1.4 | 4 |
| FR-08 | Generate and execute 1,800 + 450 + 120 runs, randomised order, paired seeds, warm-up discard | P | 3.1.1, 3.1.6 | 0, 6 |
| FR-09 | Failure detection, predefined exclusion criteria, retry and resume | P/I | 3.1.9 | 6 |
| FR-10 | Record seeds, versions, hashes per run | P | 3.1.9 | 0, 6 |
| FR-11 | Estimate energy per inference with calibrated linear model, low/high bounds | P | 3.1.5 | 5 |
| FR-12 | Cost per 1,000 inferences in USD and NGN with stated rate | P | 3.1.5 | 5 |
| FR-13 | Sensitivity: tariff (grid/generator), data price, FX, instance price | P | 3.1.7 | 5, 7 |
| FR-14 | Friedman, Wilcoxon+Holm, ART-ANOVA, Kendall's W, rank-biserial, bootstrap CIs, crossover interpolation | P | 3.1.7 | 7 |
| FR-15 | Predict energy and response time (linear regression, gradient-boosted trees) | P | 3.1.8 | 8 |
| FR-16 | Selection rule, weighted tie-break S(m), four weight presets | P | 3.1.8 | 8 |
| FR-17 | Distilled decision tree; hysteresis | P | 3.1.8 | 8 |
| FR-18 | Apply the selection to real serving, not display only | P/R | 3.1.8 | 8 |
| FR-19 | Held-out, leave-one-profile-out, dynamic replay validation | P | 3.1.8 | 9 |
| FR-20 | Energy regret, selection accuracy, decision overhead (<5%) | P | 3.1.8 | 9 |
| FR-21 | Web UI: dashboards, experiment control, results, reports, admin | R | master prompt | 10 |
| FR-22 | Authentication, RBAC, audit log, input validation, secrets handling | R | master prompt | 10-11 |
| FR-23 | Backup and restore | R | master prompt | 11 |

## Non-functional requirements
- NFR-01 Reproducibility: any run re-creatable from manifest, seed, model and dataset hash, lockfile.
- NFR-02 Provenance: every datum tagged measured / estimated / simulated / demo.
- NFR-03 Cost safety: cloud runs and mobile data disabled by default, explicit researcher approval.
- NFR-04 Resilience: survive power loss and resume interrupted experiments.
- NFR-05 Overhead: NAEF decision time < 5% of mean response time.
- NFR-06 Maintainability: modular packages, typed interfaces, tests per stage.
- NFR-07 Simple install: one command, documented.

## Out of scope (per proposal 1.6)
Client-side energy, network equipment energy, deep RL, security performance as a
research claim, 5G behaviour, live production deployment.

## Open items
See `docs/adr/0001-interpretations.md` (decisions) and Q-D1, Q-T1 below.
- Q-D1: dynamic validation lists "four live strategies" yet says the better NAEF version is used. Default: C1, best single, NAEF rule, NAEF tree.
- Q-T1: Schedule started 5 Oct 2026; today is 17 Dec 2026.

## Traceability (v1.0)
FR-01 `netmon/probe.py` | FR-02 `netmon/profiles.py` | FR-03/04 `emulation/netem.py`, `fidelity.py`, `testbed.py` | FR-05..07 `models/`, `serving/` | FR-08..10 `design.py`, `orchestrator.py`, `runner.py` |
FR-11 `energy.py` | FR-12/13 `cost.py`, `analysis.sensitivity` | FR-14 `analysis.py` | FR-15..18 `adapt.py`, `runner.py` | FR-19/20 `validate.py` | FR-21 `web/` | FR-22 `web/app.py`, `security.py` | FR-23 `store.backup`, `deploy/`.
Deviations and open items: `docs/adr/0001-interpretations.md`. FR-01 field campaign and FR-11 wattmeter calibration need your hardware.

FR-01 (v1.1) also `field.py`, `web/static/field.html`, `/api/field/*`: token-protected phone measurements, data budget, coverage gate for Kano/Abuja/Lagos, derivation from stored samples.
