# Stage 2: what must be checked on the real Raspberry Pi

The sandbox cannot run `tc`, so the logic is unit-tested but the commands are not yet proven on hardware.
Run these on the Pi (Raspberry Pi OS / Debian, root needed for steps 3-6):

1. `sudo apt install iperf3 mtr-tiny iproute2` and confirm `tc -V` works.
2. Preview without changing anything:
   `PYTHONPATH=src python -m naef.emulation.netem --profile P3 --baseline-rtt <measured> --baseline-mbps <measured>`
3. Measure the real-path baseline to the cloud VM first (ping 50 packets, iperf3 both directions).
4. Apply for real: add `--apply` (as root). Confirm `tc qdisc show dev eth0` and `dev ifb0` list netem and tbf.
5. Observe the link with `naef.emulation.fidelity.measure(...)` and check `compare()` passes (within 10%).
   If it fails on jitter or loss, adjust the per-direction split in `netem.plan()` and record the change.
6. Tear down: run the commands from `teardown_commands()`.
7. Confirm `ifb` loads: `lsmod | grep ifb`. IPv6 traffic is not redirected (filter is IPv4 only); disable IPv6 on the test path.

Field probe: set `NAEF_ALLOW_MOBILE_DATA=true` only on the measurement node. Each sample costs about 10 MB, so
48 samples/day/site is about 0.5 GB/day; set the daily cap in `ProbeConfig`.
