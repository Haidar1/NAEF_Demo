# Troubleshooting
- *"W3 model missing, needs internet"*: `naef init` trains W3 from GitHub; copy `data/models/w3` from another machine if offline.
- *401 after a while*: tokens last 8 h; sign in again. *429*: account locked 15 min after 5 bad passwords.
- *Testbed run refused*: needs approval, `allow_cloud_runs` on, and `NAEF_SERVE_TOKEN` matching.
- *Fidelity check fails*: baseline path worse than the target (profile infeasible from this region) or `ifb` not loaded (`lsmod | grep ifb`); IPv6 is not shaped.
- *Experiment stuck "running" after a crash*: start it again; running runs reset to scheduled. *Excluded runs*: see `exclusion_reason` in the runs table.
- *ONNX warnings about pre-processing*: harmless for the stand-in models.
