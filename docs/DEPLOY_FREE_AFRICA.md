# Free hosting in Africa: Oracle Johannesburg (control plane, field server) + AWS Cape Town credits (serving node)

Prices and free-tier rules change. Re-check the Oracle Free Tier page and the AWS Free Tier terms before you start; this guide was checked against them in December 2026.

## A. Control plane and field server on Oracle Always Free (Johannesburg)
1. Create an Oracle Cloud account. **Choose South Africa (Johannesburg) as the home region**: you cannot change it later, and Always Free compute only exists in the home region.
2. Create a VM (Ubuntu 24.04). Try the free Arm shape `VM.Standard.A1.Flex` first (2 OCPU, 12 GB is a safe size; Oracle reduced the free Arm allowance in August 2026). If you see "out of host capacity", retry later or use the free AMD micro VM (1/8 OCPU, 1 GB). The micro VM runs the API and phone collection, but the full simulation would be slow there: run it on your own PC and copy the database across.
3. In the VM's network security list open **only port 22 (SSH)**. The app is reached through a tunnel, so 8000 stays closed.
4. Copy the project to the VM and run the kit:
   ```bash
   scp naef_complete.zip ubuntu@<vm-ip>:~      # from your PC
   ssh ubuntu@<vm-ip>
   sudo apt-get install -y unzip && unzip -q naef_complete.zip -d ~/
   sudo bash ~/naef/deploy/oracle/setup.sh ~/naef_complete.zip --tunnel
   ```
   Add `DRY_RUN=1` before `bash` to preview every step without changing anything.
5. The script prints the admin password once. Get the public HTTPS address:
   `sudo journalctl -u cloudflared-quick --no-pager | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1`.
   A quick tunnel changes address when it restarts. For a stable address use a named Cloudflare tunnel with a domain you own, and give phones the new link.
6. Sign in, open **Field data**, create a link per phone (Kano, Abuja, Lagos). Phones now measure the path to Johannesburg.
7. Nightly backups run via `naef-backup.timer` into `/opt/naef/data/backups`. **Download a copy regularly** (`scp`): a free instance can be disabled or reclaimed, and your field data is irreplaceable.

## B. Serving node for the formal runs on AWS credits (Cape Town)
New AWS accounts get up to USD 200 in credits for six months (a card is required). The formal runs need a few hours of one VM.
```bash
# upload naef_complete.zip somewhere reachable by https (for example a presigned S3 URL), then:
REQUESTER_IP=<public IP of the Pi> NAEF_ZIP_URL=<https link to the zip> MAX_HOURS=6 bash deploy/aws/launch_serving_node.sh
```
It checks that the instance type exists in `af-south-1` (enable the region in the console first if it is opt-in), opens port 8100 **only to the Pi's IP**, generates a serving token, starts the node, and powers the VM off and terminates it after `MAX_HOURS`.
Before you launch: set an AWS Budget alert; check which instance types the Free plan allows (you may need the Paid plan, which still applies your credits). Use a dedicated x86 instance, not a burstable or Arm one, and note the exact type and CPU (`lscpu`).
Use the same CPU family for the lab server that you calibrate with the wattmeter; otherwise the power model does not transfer.

## C. Keep the regions consistent
Phones measure the path to the field server; the experiment emulates the path to the serving VM. Johannesburg and Cape Town are different paths. Either put both in one region, or state the difference in the thesis and measure the baseline on the real Pi-to-VM path (the emulator subtracts it).

## D. If you cannot get a free VM
Run `naef start --public` on a PC in Nigeria behind a Cloudflare Tunnel. Phones then measure the path to that PC, not to an African cloud region, so treat it as a trial only.

## E. Fastest way to get a test URL: GitHub Codespaces (no server to buy)
Free GitHub accounts include about 120 core-hours a month, which is about 60 hours on a 2-core machine; usage beyond that is blocked unless you add a payment method. Codespaces runs in GitHub's data centres, not in Africa, so use it to try the application, not to collect field data or run the experiment.
1. Create a GitHub repository and upload the unzipped contents of `naef_complete.zip` (the `.devcontainer` folder is included).
2. Press *Code -> Codespaces -> Create codespace*. It installs everything and starts `naef start --public`; the terminal prints the admin password once.
3. Open the *Ports* tab, find port 8000, and open the forwarded address (it looks like `https://<name>.app.github.dev`). The address is private to you by default. Right-click it and choose *Port Visibility -> Public* to let a phone use it.
4. Stop the codespace when you finish to save your free hours; delete it when you no longer need it.
