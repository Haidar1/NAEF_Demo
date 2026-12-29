# Administrator manual
- First user: `naef adduser <name> <password> administrator` (10+ characters). Further users: Admin page. Roles: viewer (read), researcher (experiments, analysis, calibration), administrator (everything, users, switches).
- Safety switches: `allow_cloud_runs` (Admin page) and `NAEF_ALLOW_MOBILE_DATA` (.env) are OFF by default. Testbed experiments need both plus researcher approval.
- Secrets: `NAEF_SECRET_KEY` (or auto `data/secret.key`, mode 0600), `NAEF_SERVE_TOKEN`. Never commit `.env`.
- Calibration: enter wattmeter pairs (utilisation 0-1, watts) in Admin -> fitted P_idle/P_busy replace the placeholder model for new experiments. Prices: `PUT /api/admin/pricing`.
- Backup: `naef backup` or the nightly `naef-backup.timer`; restore by copying a backup over `data/naef.db` with the API stopped. Audit log is append-only in practice (no API to edit).
- Account lockout: 5 failed logins lock an account for 15 minutes. Dependency check: `pip install pip-audit && pip-audit`.
