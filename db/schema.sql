-- NAEF PostgreSQL schema (Stage 1). Run: psql -U naef -d naef -f db/schema.sql
BEGIN;

CREATE TYPE provenance_t AS ENUM ('measured','estimated','simulated','demo');
CREATE TYPE role_t       AS ENUM ('administrator','researcher','viewer');
CREATE TYPE run_status_t AS ENUM ('scheduled','running','completed','failed','excluded','retried');
CREATE TYPE phase_t      AS ENUM ('pilot','fixed','naef','dynamic');
CREATE TYPE variant_t    AS ENUM ('full','int8');

-- ===== Users, audit, logs =====
CREATE TABLE users (
  user_id       BIGSERIAL PRIMARY KEY,
  username      TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role          role_t NOT NULL DEFAULT 'viewer',
  is_active     BOOLEAN NOT NULL DEFAULT TRUE,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE audit_log (
  audit_id   BIGSERIAL PRIMARY KEY,
  user_id    BIGINT REFERENCES users(user_id),
  action     TEXT NOT NULL,
  object     TEXT,
  detail     JSONB,
  at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE system_logs (
  log_id    BIGSERIAL PRIMARY KEY,
  level     TEXT NOT NULL CHECK (level IN ('DEBUG','INFO','WARNING','ERROR','CRITICAL')),
  component TEXT NOT NULL,
  message   TEXT NOT NULL,
  context   JSONB,
  at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ===== Datasets, models =====
CREATE TABLE datasets (
  dataset_id  SERIAL PRIMARY KEY,
  name        TEXT NOT NULL UNIQUE,
  workload    TEXT NOT NULL CHECK (workload IN ('W1','W2','W3')),
  source_url  TEXT,
  licence     TEXT,
  description TEXT
);
CREATE TABLE dataset_versions (
  dataset_version_id SERIAL PRIMARY KEY,
  dataset_id  INT NOT NULL REFERENCES datasets(dataset_id),
  version     TEXT NOT NULL,
  sha256      TEXT NOT NULL,
  n_samples   INT,
  prepared_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (dataset_id, version)
);
CREATE TABLE models (
  model_id   SERIAL PRIMARY KEY,
  name       TEXT NOT NULL UNIQUE,
  workload   TEXT NOT NULL CHECK (workload IN ('W1','W2','W3')),
  architecture TEXT NOT NULL
);
CREATE TABLE model_versions (
  model_version_id SERIAL PRIMARY KEY,
  model_id   INT NOT NULL REFERENCES models(model_id),
  variant    variant_t NOT NULL,
  dataset_version_id INT NOT NULL REFERENCES dataset_versions(dataset_version_id),
  engine     TEXT NOT NULL,           -- e.g. onnxruntime 1.x
  file_sha256 TEXT NOT NULL,
  accuracy   NUMERIC(6,5) CHECK (accuracy BETWEEN 0 AND 1),
  train_seed INT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (model_id, variant, file_sha256)
);

-- ===== Field measurements and profiles =====
CREATE TABLE network_samples (
  sample_id   BIGSERIAL PRIMARY KEY,
  city        TEXT NOT NULL CHECK (city IN ('Kano','Lagos','Abuja','Lab')),
  site_type   TEXT,                    -- dense-urban / peri-urban
  operator    TEXT,
  connection_type TEXT CHECK (connection_type IN ('3G','4G','other')),
  sampled_at  TIMESTAMPTZ NOT NULL,
  is_peak     BOOLEAN,                 -- 19:00-23:00 local
  rtt_ms      DOUBLE PRECISION,
  jitter_ms   DOUBLE PRECISION,
  loss_pct    DOUBLE PRECISION CHECK (loss_pct BETWEEN 0 AND 100),
  down_mbps   DOUBLE PRECISION,
  up_mbps     DOUBLE PRECISION,
  outage      BOOLEAN NOT NULL DEFAULT FALSE,
  outage_s    DOUBLE PRECISION,
  bytes_used  BIGINT,
  provenance  provenance_t NOT NULL DEFAULT 'measured'
);
CREATE INDEX ON network_samples (city, sampled_at);
CREATE TABLE network_profiles (
  profile_id  TEXT PRIMARY KEY CHECK (profile_id IN ('P1','P2','P3','P4','P5')),
  description TEXT NOT NULL,
  rtt_ms DOUBLE PRECISION, jitter_ms DOUBLE PRECISION, loss_pct DOUBLE PRECISION,
  down_mbps DOUBLE PRECISION, up_mbps DOUBLE PRECISION,
  loss_model  JSONB,                   -- bursty-loss parameters
  outage_model JSONB,                  -- frequency/duration distribution (P5)
  severity_index DOUBLE PRECISION,
  derived_from TEXT,                   -- query/rule used on network_samples
  provenance  provenance_t NOT NULL DEFAULT 'measured'
);
CREATE TABLE emulation_checks (
  check_id BIGSERIAL PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES network_profiles(profile_id),
  baseline_rtt_ms DOUBLE PRECISION, baseline_mbps DOUBLE PRECISION,
  observed_rtt_ms DOUBLE PRECISION, observed_mbps DOUBLE PRECISION,
  observed_loss_pct DOUBLE PRECISION,
  within_10pct BOOLEAN NOT NULL,
  at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ===== Environment, calibration, pricing =====
CREATE TABLE environment_snapshots (
  env_id BIGSERIAL PRIMARY KEY,
  captured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  git_commit TEXT, python TEXT, platform TEXT, packages JSONB,
  vm_spec JSONB, requester_spec JSONB
);
CREATE TABLE power_calibrations (
  calibration_id SERIAL PRIMARY KEY,
  p_idle_w DOUBLE PRECISION NOT NULL,
  p_busy_w DOUBLE PRECISION NOT NULL,
  fit_r2   DOUBLE PRECISION,
  residual_sd_w DOUBLE PRECISION,       -- drives low/high bounds
  server_spec JSONB,
  fitted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  provenance provenance_t NOT NULL DEFAULT 'measured'
);
CREATE TABLE calibration_samples (
  id BIGSERIAL PRIMARY KEY,
  calibration_id INT NOT NULL REFERENCES power_calibrations(calibration_id),
  at TIMESTAMPTZ NOT NULL, cpu_util DOUBLE PRECISION NOT NULL CHECK (cpu_util BETWEEN 0 AND 1),
  watts DOUBLE PRECISION NOT NULL
);
CREATE TABLE pricing_snapshots (
  pricing_id SERIAL PRIMARY KEY,
  instance_usd_per_hour NUMERIC(10,5) NOT NULL,
  data_usd_per_gb NUMERIC(10,5) NOT NULL,
  usd_ngn_rate NUMERIC(10,2) NOT NULL,
  electricity_ngn_per_kwh NUMERIC(10,2),
  electricity_source TEXT CHECK (electricity_source IN ('grid','generator')),
  effective_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  note TEXT
);

-- ===== Experiments and runs =====
CREATE TABLE experiments (
  experiment_id SERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  phase phase_t NOT NULL,
  master_seed BIGINT NOT NULL,
  manifest_sha256 TEXT NOT NULL,
  approved_by BIGINT REFERENCES users(user_id),
  approved_at TIMESTAMPTZ,              -- cloud runs need explicit approval
  env_id BIGINT REFERENCES environment_snapshots(env_id),
  calibration_id INT REFERENCES power_calibrations(calibration_id),
  pricing_id INT REFERENCES pricing_snapshots(pricing_id),
  created_by BIGINT REFERENCES users(user_id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE runs (
  run_id TEXT PRIMARY KEY,
  experiment_id INT NOT NULL REFERENCES experiments(experiment_id),
  phase phase_t NOT NULL,
  workload TEXT NOT NULL CHECK (workload IN ('W1','W2','W3')),
  config TEXT NOT NULL,                 -- C1..C4, NAEF, or dynamic strategy
  profile_id TEXT,                      -- NULL/'trace' for dynamic
  replicate INT NOT NULL,
  seed BIGINT NOT NULL,
  split TEXT,                           -- train/test/dynamic
  exec_order INT NOT NULL,
  model_version_id INT REFERENCES model_versions(model_version_id),
  status run_status_t NOT NULL DEFAULT 'scheduled',
  attempt INT NOT NULL DEFAULT 1,
  exclusion_reason TEXT,
  started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ,
  UNIQUE (experiment_id, exec_order)
);
CREATE INDEX ON runs (experiment_id, status);
CREATE INDEX ON runs (workload, config, profile_id);
CREATE TABLE run_events (
  event_id BIGSERIAL PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  at TIMESTAMPTZ NOT NULL DEFAULT now(),
  event TEXT NOT NULL, detail JSONB
);
CREATE TABLE inference_results (        -- one row per run (summary)
  run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
  n_inferences INT NOT NULL CHECK (n_inferences > 0),
  rt_mean_ms DOUBLE PRECISION, rt_median_ms DOUBLE PRECISION, rt_p95_ms DOUBLE PRECISION,
  accuracy NUMERIC(6,5) CHECK (accuracy BETWEEN 0 AND 1),
  bytes_up BIGINT, bytes_down BIGINT,
  wall_s DOUBLE PRECISION,
  provenance provenance_t NOT NULL DEFAULT 'measured'
);
CREATE TABLE response_times (           -- per request, for tail analysis
  id BIGSERIAL PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  seq INT NOT NULL, rt_ms DOUBLE PRECISION NOT NULL,
  UNIQUE (run_id, seq)
);
CREATE TABLE utilisation_samples (
  id BIGSERIAL PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  at TIMESTAMPTZ NOT NULL, cpu_util DOUBLE PRECISION NOT NULL CHECK (cpu_util BETWEEN 0 AND 1)
);
CREATE INDEX ON utilisation_samples (run_id, at);
CREATE TABLE energy_estimates (
  run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
  calibration_id INT NOT NULL REFERENCES power_calibrations(calibration_id),
  e_active_j_per_inf    DOUBLE PRECISION,   -- idle subtracted (proposal)
  e_occupancy_j_per_inf DOUBLE PRECISION,   -- includes idle during occupancy (ADR 0001-A)
  low_j_per_inf DOUBLE PRECISION, high_j_per_inf DOUBLE PRECISION,
  provenance provenance_t NOT NULL DEFAULT 'estimated'
);
CREATE TABLE costs (
  run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
  pricing_id INT NOT NULL REFERENCES pricing_snapshots(pricing_id),
  cost_usd_per_1000 NUMERIC(12,6), cost_ngn_per_1000 NUMERIC(14,4),
  c_cloud_usd NUMERIC(12,6), c_data_usd NUMERIC(12,6)
);

-- ===== Prediction, adaptive decisions, analysis =====
CREATE TABLE prediction_models (
  pm_id SERIAL PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('linear_regression','gradient_boosting','decision_tree')),
  target TEXT NOT NULL CHECK (target IN ('energy','response_time','cost','selection')),
  workload TEXT, config TEXT,
  train_filter TEXT,                    -- e.g. replicates 1-20; leave-out profile
  artefact_sha256 TEXT, metrics JSONB,
  fitted_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE adaptive_decisions (
  decision_id BIGSERIAL PRIMARY KEY,
  run_id TEXT REFERENCES runs(run_id),
  at TIMESTAMPTZ NOT NULL DEFAULT now(),
  workload TEXT NOT NULL,
  priority TEXT NOT NULL CHECK (priority IN ('energy','balanced','cost','latency_relaxed')),
  rt_limit_ms DOUBLE PRECISION, accuracy_floor NUMERIC(6,5),
  net_rtt_ms DOUBLE PRECISION, net_jitter_ms DOUBLE PRECISION,
  net_loss_pct DOUBLE PRECISION, net_mbps DOUBLE PRECISION, recent_failure BOOLEAN,
  chosen_config TEXT NOT NULL, previous_config TEXT, switched BOOLEAN NOT NULL,
  hysteresis_held BOOLEAN NOT NULL DEFAULT FALSE,
  pm_id INT REFERENCES prediction_models(pm_id),
  decision_ms DOUBLE PRECISION          -- overhead
);
CREATE TABLE predictions (
  prediction_id BIGSERIAL PRIMARY KEY,
  decision_id BIGINT NOT NULL REFERENCES adaptive_decisions(decision_id),
  config TEXT NOT NULL,
  pred_energy DOUBLE PRECISION, pred_rt_ms DOUBLE PRECISION, pred_cost DOUBLE PRECISION,
  feasible BOOLEAN NOT NULL, score DOUBLE PRECISION
);
CREATE TABLE validation_results (
  vr_id BIGSERIAL PRIMARY KEY,
  scheme TEXT NOT NULL CHECK (scheme IN ('held_out','leave_one_profile_out','dynamic')),
  strategy TEXT NOT NULL, workload TEXT, profile_id TEXT,
  energy_regret DOUBLE PRECISION, selection_correct BOOLEAN,
  decision_overhead_pct DOUBLE PRECISION
);
CREATE TABLE statistical_analyses (
  analysis_id BIGSERIAL PRIMARY KEY,
  experiment_id INT REFERENCES experiments(experiment_id),
  test TEXT NOT NULL, hypothesis TEXT, scope JSONB,
  statistic DOUBLE PRECISION, p_value DOUBLE PRECISION, p_holm DOUBLE PRECISION,
  effect_size DOUBLE PRECISION, ci_low DOUBLE PRECISION, ci_high DOUBLE PRECISION,
  software JSONB, at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Reproducibility guard: completed runs' raw results are append-only.
CREATE FUNCTION forbid_update() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'table % is append-only', TG_TABLE_NAME; END; $$ LANGUAGE plpgsql;
CREATE TRIGGER response_times_ro BEFORE UPDATE OR DELETE ON response_times
  FOR EACH ROW EXECUTE FUNCTION forbid_update();
CREATE TRIGGER audit_log_ro BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION forbid_update();

-- Seed the five profile labels (parameters filled in Stage 2 from field data).
INSERT INTO network_profiles (profile_id, description, provenance) VALUES
 ('P1','Good: stable broadband or strong 4G','demo'),
 ('P2','Typical: average mobile 4G','demo'),
 ('P3','Congested: high latency and jitter','demo'),
 ('P4','Weak: low bandwidth, notable loss','demo'),
 ('P5','Intermittent: periodic disconnection','demo');

COMMIT;
