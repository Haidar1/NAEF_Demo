---
title: NAEF Demo
sdk: docker
app_port: 7860
---

# NAEF: Network-Aware Energy-efficient Framework (v1.0)

One repository that implements the whole MSc proposal *Development of Network-Aware Adaptive Framework for Energy
Efficiency in Cloud Environment*: field probe, profile derivation, `tc netem` emulation, three AI workloads in full and
INT8 form, four serving configurations, the 2,250 + 120 run orchestrator, energy and cost models, the NAEF adaptive
engine (rule, distilled tree, hysteresis), statistics, validation, a REST API with login and roles, and a web UI.

## Install and run (Linux/macOS, Python 3.10+)
```bash
bash scripts/install.sh          # venv, dependencies, .env, database, models, profiles
naef start                       # prepares everything, prints a first-time admin password, opens the UI at http://127.0.0.1:8000
```
In the UI: **Home** shows a checklist of what is still demo and what is real, and one button, *Run everything*, that runs the whole simulated pipeline (about two minutes) and the analysis.
**Field data** shows measurement coverage for Kano, Abuja and Lagos and creates links for phones. Command-line equivalents: `naef demo`, `naef run`, `naef analyze`, `naef probe`, `naef derive --from-db`.
Docker: `docker compose up --build`. Services for the Pi and the VM: `deploy/systemd/`.

## What is real and what is not (read this first)
| Part | Status in this repository |
|---|---|
| W3 Hausa text model | **Real**: trained on NaijaSenti, 70.07% test accuracy, INT8 70.11% (gate passes) |
| W1 images, W2 audio models | **DEMO stand-ins** (random-weight CNNs). Real training scripts exist (`docs/stage3_models.md`) but need your machine and the datasets |
| Field network data and profiles | **DEMO** sample data. Real Kano, Abuja and Lagos measurements must be collected with the phone page or the Pi probe (`docs/FIELD_CAMPAIGN.md`); profiles cannot be marked measured until all three cities pass the coverage gate |
| Simulated mode | Real ONNX compute, **virtual network**, **modelled power**, **placeholder prices**. Provenance `simulated` |
| Testbed mode | Real HTTP to the serving node over a `tc`-shaped link, CPU telemetry, estimated energy. Needs a Pi, a VM, root, approval. Tested only on loopback |
| Cloud energy | Always **estimated** from a calibrated linear model, never measured on a VM |

Every result carries a provenance tag and the report shows a banner while demo inputs are in use.
No number produced in simulated mode is a thesis result.

## What is in the folder
`src/` application, `tests/`, `docs/`, `deploy/` (Oracle/AWS kit, systemd), `data/raw/naijasenti_hau/` (real Hausa dataset), `data/models/` (W3 real, W1/W2 demo), `data/sample_field_samples.csv` (synthetic),
`data/demo/naef_demo.db` (database with one simulated experiment; copied to `data/naef.db` on first start), `data/exports/` (that experiment as CSV/JSON), `config/profiles.json` (demo profiles), `NOTICE.md` (data licences).
Publish on GitHub: `docs/GITHUB.md`.

## Layout
`src/naef/` netmon (probe, profiles), emulation (netem, fidelity, outages), models (W1-W3, quantisation, gate), serving (node, engine, telemetry),
runner, orchestrator, adapt (NAEF), analysis, validate, report, web (API, UI), cli, testbed. `db/` schemas, `deploy/` services, `docs/` manuals, `tests/`.

## Documents
`docs/FIELD_CAMPAIGN.md`, `docs/DEPLOY_FREE_AFRICA.md`, `docs/GITHUB.md`, `docs/USER_MANUAL.md`, `ADMIN_MANUAL.md`, `API.md`, `DATABASE.md`, `EXPERIMENT_PROCEDURE.md`, `DEPLOYMENT.md`, `TROUBLESHOOTING.md`,
`TESTING_REPORT.md`, `architecture.md`, `SRS.md`, `adr/0001-interpretations.md` (every interpretation and deviation), `stage2_pi_checklist.md`, `stage3_models.md`.
