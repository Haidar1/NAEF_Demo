# Deployment
Control plane (workstation or small VPS): `bash scripts/install.sh`, copy `deploy/systemd/naef-api.service` and the backup timer to `/etc/systemd/system`, set `.env`, `systemctl enable --now naef-api`.
Put it behind HTTPS (reverse proxy or Cloudflare Tunnel); the app binds to 127.0.0.1. Serving node (cloud VM, nearest practical region, e.g. a South African region or a Lagos provider): install, `naef-model.service`, open port 8100 only to the requester, set `NAEF_SERVE_TOKEN`.
Requester (Raspberry Pi): install, `naef-probe.service` (edit host/city/operator; stays inert until `NAEF_ALLOW_MOBILE_DATA=true`), run testbed experiments as root only for `tc` (see `docs/stage2_pi_checklist.md`).
Services that start automatically: API, serving node, backup timer. Never automatic: experiments, cloud provisioning, mobile-data probing.
