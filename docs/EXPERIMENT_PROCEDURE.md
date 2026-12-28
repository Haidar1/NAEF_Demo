# Experimental procedure
1. Field campaign (`naef probe` on the Pi, 4 weeks, 3 cities, 2 operators; add a 1 Hz heartbeat to capture outages). 2. `naef derive --samples data/field_samples.csv` -> profiles.
3. Train/export W1, W2, W3 (`docs/stage3_models.md`); check the 1% gate; benchmark on the VM (`naef.models.bench`). 4. Wattmeter calibration of the lab server -> Admin page. Enter real prices and FX.
5. Pilot (3-5 replicates): check emulation fidelity, variance, replicate count, fix queue policy and the response-time limits. 6. Testbed experiment: administrator enables cloud runs; researcher approves; run.
Order is randomised, warm-up discarded, each profile verified within 10% before its runs, failed runs retried twice then excluded with a reason. 7. Phases: 1,800 fixed -> fit NAEF on replicates 1-20 -> 450 NAEF -> 120 dynamic.
8. Analyse, validate, report. Keep `data/naef.db`, the report and the git commit as the reproducibility package.
