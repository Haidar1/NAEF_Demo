# Field campaign: Kano, Abuja and Lagos

**This repository contains no real measurements.** The sample data shipped for the demo is synthetic and marked `demo`; it never counts toward the coverage gate.
Real data has to be collected by people on the ground. The tools below make that simple and make it impossible to label profiles "measured" before all three cities are covered.

## Two ways to collect
1. **Phones (simplest).** In the UI open *Field data*, press *Create link*, send the link to a person in each city. They open it on their phone, choose city, site type and operator, turn Wi-Fi off, and press
   *Start campaign mode* (measures every 30 minutes and watches for outages once a second). Needs the phone in the foreground, screen on, charging. About 40 MB/day for the watch plus 1.5 MB per measurement; each phone has a daily cap (default 400 MB).
2. **Raspberry Pi probe (reference method, proposal 3.1.2).** `naef probe --host H --iperf-server H --city Kano --operator MTN` (ping, iperf3; needs `NAEF_ALLOW_MOBILE_DATA=true`), then import the CSV on the *Field data* page.
   The Pi is the reference for packet loss. Browser pages cannot measure packet loss: they report the share of requests that time out, which understates it. Every sample stores its `method`, so the two can be compared or separated.

## What "enough" means (editable in settings `field_targets`)
Per city: 200 real samples, 40 in the 7 to 11 p.m. peak, 40 off-peak, 2 operators, both dense-urban and peri-urban sites, 7 distinct days. This is the **minimum to derive profiles**. The proposal's full design
(30-minute samples for four weeks, 2 sites x 2 operators) is 5,376 per city; the page shows progress toward it. Until every city passes, *Derive profiles* is refused and the checklist stays in DEMO mode.

## Staying within budget and ethics
Server-side daily data cap per phone; tokens expire in 45 days; no personal data or content is collected (only timings, speeds, city, site type, operator, user-agent prefix). Get ethics clearance or a documented exemption first.
Use HTTPS for the server (a reverse proxy or Cloudflare Tunnel): the token is in the link, so plain HTTP over a mobile network can be intercepted. `naef start --public` prints a warning for this reason.

## After the campaign
*Derive profiles* (or `naef derive --from-db`) writes `config/profiles.json` with provenance `measured` and records coverage and method mix. Outage frequency then comes from the heartbeat sessions (events per observed hour), fixing the under-count of 30-minute probes.
Compare the pooled results with the NCC report as a plausibility check (proposal 3.1.2).
