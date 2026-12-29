# NAEF Architecture (Stage 1)

Diagrams are Mermaid: they render on GitHub and in VS Code (Markdown Preview Mermaid Support).

## 1. System architecture and module map

```mermaid
flowchart LR
  subgraph REQ["Requester node (Raspberry Pi)"]
    PROBE["Network monitor and probe (M1,M2)"]
    EMU["Network emulation: tc netem/tbf/ifb (M3)"]
    CLIENT["Workload client and batcher (M4)"]
    MON["NAEF monitor (M12)"]
  end
  subgraph CLOUD["Cloud VM (serving node)"]
    SERVE["Serving engine, ONNX Runtime (M7)"]
    MODELS["Model store and INT8 variants (M5,M6)"]
    TEL["Telemetry: CPU utilisation (M8,M9)"]
    DEC["NAEF decision component (M11,M12)"]
  end
  subgraph CTRL["Control plane (analysis workstation)"]
    API["FastAPI and RBAC (M18)"]
    ORCH["Experiment orchestrator (M13)"]
    DB[("PostgreSQL (M14)")]
    STATS["Statistics and evaluation (M15,M16)"]
    UI["Web UI and reports (M17)"]
  end
  PROBE --> MON --> DEC
  DEC -->|chosen config| SERVE
  CLIENT -->|requests via emulated link| SERVE
  EMU -.shapes.-> CLIENT
  SERVE --> TEL
  MODELS --> SERVE
  ORCH --> CLIENT
  ORCH --> EMU
  CLIENT --> DB
  TEL --> DB
  DEC --> DB
  DB --> STATS --> UI
  API --> ORCH
  UI --> API
```

Module numbering follows the 18 modules in the master prompt: M1 monitoring, M2 profiling,
M3 emulation, M4 workloads, M5 models, M6 quantisation, M7 serving, M8 energy, M9 response time,
M10 cost, M11 prediction, M12 adaptive engine, M13 automation, M14 data, M15 statistics,
M16 evaluation, M17 reporting, M18 configuration and administration.

## 2. Data flow

```mermaid
flowchart TD
  F["Field samples: ping, mtr, iperf3"] --> NS[("network_samples")]
  NS --> RULES["Percentile rules (Table 3.3)"] --> NP[("network_profiles")]
  NP --> EMU["netem script and fidelity check"]
  MAN["Run manifest (design.py)"] --> RUNS[("runs")]
  RUNS --> EXEC["Run executor"]
  EMU --> EXEC
  EXEC --> RT[("response_times, inference_results")]
  EXEC --> US[("utilisation_samples")]
  US --> EN["Power model (calibrated)"] --> EE[("energy_estimates")]
  RT --> CO["Cost model"] --> CS[("costs")]
  EE --> FIT["Fit predictors (replicates 1-20)"]
  RT --> FIT
  FIT --> PM[("prediction_models")]
  PM --> NAEF["Selection rule and tree"] --> AD[("adaptive_decisions, predictions")]
  EE --> ST["Statistical analysis"]
  RT --> ST
  AD --> VAL[("validation_results")]
  ST --> SA[("statistical_analyses")]
  SA --> REP["Reports and charts"]
  VAL --> REP
```

## 3. Use cases

```mermaid
flowchart LR
  ADM(["Administrator"])
  RES(["Researcher"])
  SYS(["NAEF engine (automated)"])
  ADM --- U1["Manage users and roles"]
  ADM --- U2["Configure cloud, pricing, budget caps"]
  ADM --- U3["Monitor health, backups"]
  RES --- U4["Define and approve experiment"]
  RES --- U5["Manage datasets, models, profiles"]
  RES --- U6["Run, pause, resume experiments"]
  RES --- U7["Review statistics and generate reports"]
  SYS --- U8["Probe network and classify state"]
  SYS --- U9["Predict, select, apply configuration"]
  SYS --- U10["Log decisions and outcomes"]
```

Permissions: administrators manage users, secrets and spending limits; researchers approve and run
experiments but cannot alter users; viewers read results. Cloud runs and mobile-data use need an
`approved_by` researcher and the `.env` switches.

## 4. Components and interfaces

```mermaid
flowchart TB
  subgraph naef["Python package naef"]
    design["design: manifests"]
    netmon["netmon: probes, profiles"]
    emulation["emulation: tc scripts, fidelity"]
    models["models: prep, INT8, accuracy gate"]
    serving["serving: C1-C4 engine"]
    energy["energy: power model, bounds"]
    cost["cost: pricing, FX"]
    predict["predict: LR, GBT, tree"]
    adapt["adapt: rule, hysteresis, overhead"]
    orch["orchestrator: schedule, retry, resume"]
    stats["stats: Friedman, Wilcoxon, ART, bootstrap"]
    web["web: API, auth, UI"]
    store["store: DB access, provenance"]
  end
  orch --> emulation
  orch --> serving
  orch --> store
  serving --> energy
  energy --> cost
  predict --> adapt
  adapt --> serving
  stats --> store
  web --> orch
  web --> stats
```

Rules: only `store` talks to PostgreSQL; only `emulation` calls `tc`; `adapt` never reads
oracle data at run time.

## 5. Deployment

```mermaid
flowchart LR
  subgraph LAB["Laboratory / office"]
    PI["Raspberry Pi 5: probe, client, tc (systemd)"]
    WS["Workstation: Docker Compose (db, api, ui)"]
    CAL["Calibration server and wattmeter"]
  end
  subgraph REGION["Cloud region"]
    VM["VM: serving engine and decision component (systemd)"]
  end
  PI <-->|"real internet path plus netem"| VM
  PI --> WS
  VM --> WS
  CAL --> WS
```

Auto-start (systemd/Compose): database, API, UI, probe agent, serving engine.
Never auto-started: experiment runs, cloud provisioning, field sampling over mobile data.

## 6. Experiment workflow

```mermaid
flowchart TD
  A["Researcher approves experiment"] --> B["Capture environment snapshot"]
  B --> C["Measure real-path baseline"]
  C --> D["Apply profile, verify within 10%"]
  D -->|fail| D2["Retry or flag run"]
  D2 --> D
  D --> E["Warm-up run (discarded)"]
  E --> F["Run fixed batch under config"]
  F --> G["Log RT, utilisation, bytes, accuracy"]
  G -->|failed| H["Retry up to limit, then exclude with reason"]
  G --> I["Estimate energy and cost"]
  I --> J["Cool-down and reset"]
  J --> K{"More runs?"}
  K -->|yes| C
  K -->|no| L["Analysis and report"]
```

## 7. Database ER (key tables; full DDL in `db/schema.sql`)

```mermaid
erDiagram
  users ||--o{ experiments : creates
  experiments ||--o{ runs : contains
  runs ||--o| inference_results : has
  runs ||--o| energy_estimates : has
  runs ||--o| costs : has
  runs ||--o{ response_times : has
  runs ||--o{ utilisation_samples : has
  runs ||--o{ adaptive_decisions : makes
  adaptive_decisions ||--o{ predictions : lists
  network_profiles ||--o{ emulation_checks : verified_by
  datasets ||--o{ dataset_versions : has
  dataset_versions ||--o{ model_versions : trains
  models ||--o{ model_versions : has
  model_versions ||--o{ runs : serves
  power_calibrations ||--o{ energy_estimates : used_by
  pricing_snapshots ||--o{ costs : used_by
  prediction_models ||--o{ adaptive_decisions : used_by
```

## Database notes
- Provenance enum (`measured`, `estimated`, `simulated`, `demo`) on measurement tables.
- `energy_estimates` keeps both `e_active` and `e_occupancy` (ADR 0001-A) with low/high bounds.
- `response_times` and `audit_log` are append-only (trigger).
- `experiments.approved_by/approved_at` gate cloud runs.
- Backup: nightly `pg_dump` plus Parquet export (Stage 11).
