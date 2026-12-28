# User manual (researcher)
Sign in at the UI. Pages: **Overview** (warnings about demo inputs, experiments), **Network** (profiles P1-P5, derivation rules, field samples),
**Models** (accuracy and the 1% gate), **Experiments** (create, approve, start/resume, stop, progress), **Analytics** (energy, response time, cost per profile and
configuration; red outline = response-time limit exceeded), **Adaptive** (NAEF decisions, switches, hysteresis holds), **Statistics** (run analysis, H1-H4, open report),
**Decide** (ask NAEF which configuration to serve for a given network state), **Admin** (administrators only).

Typical session: create an experiment (30 replicates, 48 inferences per run) -> Start -> wait for completion -> Statistics -> Run analysis -> Open report.
Simulated mode needs no approval. Testbed mode needs: administrator enables cloud runs, researcher approves the experiment, serving node and Pi are ready.
Closing the browser does not stop a run; Stop is graceful and the run can be resumed.
