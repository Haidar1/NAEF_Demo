# Database
Operational store: SQLite (`data/naef.db`, WAL), schema `db/schema_sqlite.sql`: users, audit_log, system_logs, settings, environment_snapshots, network_profiles, power_models, pricing,
experiments, runs (status, attempts, exclusion reason, seed, split, order), results (timing, accuracy, bytes, energy with bounds, cost, decision overhead), decisions, prediction_models,
validation, analyses. Reproducibility: each experiment stores master seed, parameters (power model, prices, limits) and an environment snapshot (Python, packages, git commit);
run ids are deterministic. The fuller PostgreSQL design (`db/schema.sql`, 27 tables) is kept for a production/analysis deployment; v1.0 chose SQLite for zero-install and single-file backup
(ADR 0001-I). Results and energy/cost are one wide row per run here instead of separate tables.
