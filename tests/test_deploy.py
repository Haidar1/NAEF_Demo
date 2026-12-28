import os, subprocess, pytest
ROOT = os.path.dirname(os.path.dirname(__file__))

@pytest.mark.parametrize("script", ["deploy/oracle/setup.sh", "deploy/aws/launch_serving_node.sh", "scripts/install.sh"])
def test_scripts_have_valid_bash_syntax(script):
    assert subprocess.run(["bash", "-n", os.path.join(ROOT, script)]).returncode == 0

def test_oracle_setup_dry_run_changes_nothing_and_opens_only_ssh():
    r = subprocess.run(["bash", os.path.join(ROOT, "deploy/oracle/setup.sh"), "/nonexistent.zip", "--tunnel"], env={**os.environ, "DRY_RUN": "1"}, capture_output=True, text=True)
    assert r.returncode == 0 and "ufw allow OpenSSH" in r.stdout and "8000" not in r.stdout.split("ufw allow")[1].split("\n")[0]
    assert "cloudflared-linux-" in r.stdout and "shown once" in r.stdout and not os.path.exists("/opt/naef/.venv")

def test_aws_launch_is_locked_down_and_self_terminating():
    env = {**os.environ, "DRY_RUN": "1", "REQUESTER_IP": "203.0.113.7", "NAEF_ZIP_URL": "https://example.com/n.zip", "MAX_HOURS": "3"}
    r = subprocess.run(["bash", os.path.join(ROOT, "deploy/aws/launch_serving_node.sh")], env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "--cidr 203.0.113.7/32" in r.stderr and "0.0.0.0/0" not in r.stderr
    assert "instance-initiated-shutdown-behavior terminate" in r.stderr and "HttpTokens=required" in r.stderr and "terminates itself after 3 h" in r.stdout
    assert subprocess.run(["bash", os.path.join(ROOT, "deploy/aws/launch_serving_node.sh")], env={k: v for k, v in env.items() if k != "REQUESTER_IP"}, capture_output=True).returncode != 0

def test_devcontainer_is_valid_and_forwards_ui_port():
    import json
    d = json.load(open(os.path.join(ROOT, ".devcontainer/devcontainer.json")))
    assert 8000 in d["forwardPorts"] and "install.sh" in d["postCreateCommand"] and "naef start --public" in d["postAttachCommand"]
