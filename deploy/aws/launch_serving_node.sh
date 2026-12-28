#!/usr/bin/env bash
# Launch the NAEF serving node in AWS Cape Town for a limited time, then it terminates itself (cost guard).
#   REQUESTER_IP=203.0.113.7 NAEF_ZIP_URL=https://.../naef_complete.zip bash launch_serving_node.sh
# Needs: aws CLI configured for your account. DRY_RUN=1 prints the commands only.
set -euo pipefail
REGION="${REGION:-af-south-1}"; TYPE="${INSTANCE_TYPE:-c5.xlarge}"; HOURS="${MAX_HOURS:-6}"
: "${REQUESTER_IP:?set REQUESTER_IP to the public IP of the Raspberry Pi (only this address may call the node)}"
: "${NAEF_ZIP_URL:?set NAEF_ZIP_URL to an https link to naef_complete.zip (e.g. a presigned S3 URL)}"
dry() { [ "${DRY_RUN:-}" = 1 ]; }
aws_() { if dry; then echo "+ aws $*" >&2; echo "dry-run-id"; else aws --region "$REGION" "$@"; fi }
TOKEN="$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)"

if ! dry; then
  OFFER="$(aws --region "$REGION" ec2 describe-instance-type-offerings --location-type region --filters "Name=instance-type,Values=$TYPE" --query 'InstanceTypeOfferings[0].InstanceType' --output text)"
  [ "$OFFER" = "$TYPE" ] || { echo "Instance type $TYPE is not offered in $REGION. Pick another x86 type (INSTANCE_TYPE=...)."; exit 1; }
fi
AMI="$(aws_ ssm get-parameter --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id --query Parameter.Value --output text)"
SG="$(aws_ ec2 create-security-group --group-name "naef-serving-$(date +%s)" --description "NAEF serving node" --query GroupId --output text)"
aws_ ec2 authorize-security-group-ingress --group-id "$SG" --protocol tcp --port 8100 --cidr "$REQUESTER_IP/32" >/dev/null
[ -z "${MY_IP:-}" ] || aws_ ec2 authorize-security-group-ingress --group-id "$SG" --protocol tcp --port 22 --cidr "$MY_IP/32" >/dev/null

UD="$(mktemp)"; cat >"$UD" <<UDATA
#!/bin/bash
set -e
shutdown -h +$((HOURS*60))        # cost guard: the instance powers off and terminates itself
apt-get update -y && apt-get install -y python3 python3-venv unzip curl
curl -fsSL "$NAEF_ZIP_URL" -o /tmp/naef.zip && unzip -q /tmp/naef.zip -d /opt && cd /opt/naef
python3 -m venv .venv && . .venv/bin/activate && pip install -e .
NAEF_SERVE_TOKEN=$TOKEN NAEF_SERVE_AUTOCREATE=1 nohup naef serve-model --host 0.0.0.0 --port 8100 >/var/log/naef-model.log 2>&1 &
UDATA
ID="$(aws_ ec2 run-instances --image-id "$AMI" --instance-type "$TYPE" --security-group-ids "$SG" --user-data "file://$UD" \
  --instance-initiated-shutdown-behavior terminate --metadata-options HttpTokens=required --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=30,DeleteOnTermination=true}' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=naef-serving}]' --query 'Instances[0].InstanceId' --output text)"
echo "Launched $ID ($TYPE in $REGION). It terminates itself after $HOURS h. Delete security group $SG afterwards."
echo "Serving token (put it in the Pi's .env as NAEF_SERVE_TOKEN): $TOKEN"
echo "Find the public IP:  aws --region $REGION ec2 describe-instances --instance-ids $ID --query 'Reservations[0].Instances[0].PublicIpAddress' --output text"
echo "Record the exact instance type and CPU model (lscpu) in the thesis; use the same CPU family for the wattmeter calibration server."
