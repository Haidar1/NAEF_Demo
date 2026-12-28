# API (all under /api, JSON, `Authorization: Bearer <token>`; interactive docs at /docs)
Auth: `POST /auth/login`, `GET /me`. Read (any role): `/overview`, `/network/profiles`, `/network/samples`, `/models`, `/analytics/cells?experiment_id=`, `/decisions?experiment_id=`,
`/experiments/{id}/progress`, `/experiments/{id}/analysis`, `/report/{id}` (HTML), `POST /decide`. Researcher: `POST /experiments`, `/experiments/{id}/approve|start|stop|analyze`, `POST /admin/calibration`.
Administrator: `/admin/users` (GET, POST, PATCH), `/admin/audit`, `/admin/logs`, `PUT /admin/settings/allow_cloud_runs?v=`, `PUT /admin/pricing`, `POST /admin/backup`.
Serving node (port 8100): `GET /health`, `POST /infer` (base64 tensor, validated shape/dtype, batch 1-64), `POST /telemetry/start|stop`; bearer token `NAEF_SERVE_TOKEN`.
Errors: 401 not signed in, 403 role, 409 conflict, 422 validation, 429 locked.
