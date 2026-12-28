-- Operational store for NAEF v1.0 (SQLite, single file: easy install, easy backup).
-- The richer PostgreSQL design in db/schema.sql remains the documented production/analysis schema.
-- Here run results, energy and cost are one wide row per run (results) instead of four tables.
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN('administrator','researcher','viewer')), is_active INTEGER NOT NULL DEFAULT 1,
  failed_logins INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, username TEXT, action TEXT NOT NULL, object TEXT, detail TEXT, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS system_logs(id INTEGER PRIMARY KEY, level TEXT, component TEXT, message TEXT, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS environment_snapshots(env_id INTEGER PRIMARY KEY, captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS network_profiles(profile_id TEXT PRIMARY KEY CHECK(profile_id IN('P1','P2','P3','P4','P5')), payload TEXT NOT NULL, provenance TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS power_models(id INTEGER PRIMARY KEY, payload TEXT NOT NULL, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS pricing(id INTEGER PRIMARY KEY, payload TEXT NOT NULL, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS experiments(experiment_id INTEGER PRIMARY KEY, name TEXT NOT NULL, mode TEXT NOT NULL CHECK(mode IN('simulated','testbed')),
  master_seed INTEGER NOT NULL, replicates INTEGER NOT NULL, n_infer INTEGER NOT NULL, params TEXT NOT NULL, env_id INTEGER REFERENCES environment_snapshots(env_id),
  status TEXT NOT NULL DEFAULT 'created', approved_by TEXT, approved_at TEXT, created_by TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, experiment_id INTEGER NOT NULL REFERENCES experiments(experiment_id), phase TEXT NOT NULL,
  workload TEXT NOT NULL, config TEXT NOT NULL, profile_id TEXT, replicate INTEGER NOT NULL, seed INTEGER NOT NULL, split TEXT, exec_order INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN('scheduled','running','completed','failed','excluded')), attempt INTEGER NOT NULL DEFAULT 0,
  exclusion_reason TEXT, chosen_config TEXT, provenance TEXT, started_at TEXT, finished_at TEXT, UNIQUE(experiment_id, exec_order));
CREATE INDEX IF NOT EXISTS runs_status ON runs(experiment_id, status);
CREATE TABLE IF NOT EXISTS results(run_id TEXT PRIMARY KEY REFERENCES runs(run_id), n_inf INTEGER, rt_mean_ms REAL, rt_median_ms REAL, rt_p95_ms REAL,
  accuracy REAL, bytes_up REAL, bytes_down REAL, wall_s REAL, busy_s REAL, u_mean REAL, e_active_j REAL, e_occ_j REAL, e_low_j REAL, e_high_j REAL,
  cost_usd_1000 REAL, cost_ngn_1000 REAL, decision_ms REAL, switches INTEGER, regret_ref REAL, extra TEXT);
CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY, run_id TEXT REFERENCES runs(run_id), win INTEGER, workload TEXT, priority TEXT, features TEXT,
  chosen TEXT, previous TEXT, switched INTEGER, held INTEGER, decision_ms REAL, predictions TEXT, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS prediction_models(id INTEGER PRIMARY KEY, experiment_id INTEGER, kind TEXT, workload TEXT, config TEXT, target TEXT, metrics TEXT, train_filter TEXT, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS validation(id INTEGER PRIMARY KEY, experiment_id INTEGER, scheme TEXT, strategy TEXT, workload TEXT, profile_id TEXT, replicate INTEGER,
  regret_rel REAL, correct INTEGER, overhead_pct REAL, extra TEXT);
CREATE TABLE IF NOT EXISTS analyses(id INTEGER PRIMARY KEY, experiment_id INTEGER, name TEXT, payload TEXT, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS field_samples(id INTEGER PRIMARY KEY, city TEXT NOT NULL CHECK(city IN('Kano','Abuja','Lagos')), site_type TEXT NOT NULL, operator TEXT NOT NULL,
  connection_type TEXT, sampled_at TEXT NOT NULL, is_peak INTEGER NOT NULL, rtt_ms REAL, jitter_ms REAL, loss_pct REAL, down_mbps REAL, up_mbps REAL,
  outage INTEGER NOT NULL DEFAULT 0, outage_s REAL, bytes_used INTEGER, method TEXT NOT NULL, provenance TEXT NOT NULL, token_id TEXT, device TEXT);
CREATE INDEX IF NOT EXISTS field_city ON field_samples(city, sampled_at);
CREATE TABLE IF NOT EXISTS field_sessions(id INTEGER PRIMARY KEY, city TEXT NOT NULL, site_type TEXT NOT NULL, operator TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT NOT NULL, token_id TEXT);
CREATE TABLE IF NOT EXISTS field_outages(id INTEGER PRIMARY KEY, session_id INTEGER REFERENCES field_sessions(id), city TEXT NOT NULL, site_type TEXT, operator TEXT, started_at TEXT, duration_s REAL NOT NULL, token_id TEXT);
CREATE TABLE IF NOT EXISTS field_usage(token_id TEXT NOT NULL, day TEXT NOT NULL, bytes INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(token_id, day));
