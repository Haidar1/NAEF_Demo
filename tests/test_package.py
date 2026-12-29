import json, os, shutil, sqlite3, subprocess, pytest
from naef.cli import main
ROOT = os.path.dirname(os.path.dirname(__file__))
P = lambda *a: os.path.join(ROOT, *a)

def test_gitignore_blocks_secrets_and_live_state():
    g = open(P(".gitignore")).read().split("\n")
    for pat in (".env", "data/secret.key", "data/naef.db", "data/backups/", "data/field_samples.csv", ".venv/"): assert pat in g, pat
    assert "data/models/" not in g and "data/demo/" not in g          # models and demo database ARE committed

def test_demo_database_is_clean_and_complete():
    c = sqlite3.connect(P("data/demo/naef_demo.db"))
    assert c.execute("select count(*) from users").fetchone()[0] == 0 and c.execute("select count(*) from audit_log").fetchone()[0] == 0
    assert c.execute("select count(*) from runs where status='completed'").fetchone()[0] == 2370 and c.execute("select count(*) from analyses").fetchone()[0] == 2
    assert "field_tokens" not in [r[0] for r in c.execute("select key from settings")] and not os.path.exists(P("data/secret.key"))

def test_datasets_and_notices_present():
    for s in ("train", "dev", "test") if os.path.isdir(P("data/raw/naijasenti_hau")) else ():  # dataset left out of the demo copy
        assert os.path.getsize(P("data/raw/naijasenti_hau", s + ".tsv")) > 100_000
    n = open(P("NOTICE.md")).read(); assert "NaijaSenti" in n and "CC BY-NC-SA" in n and "synthetic" in n and "Speech Commands" in n and "PlantVillage" in n

def test_no_file_near_github_limit():
    big = [(f, os.path.getsize(f)) for d, _, fs in os.walk(ROOT) for f in (os.path.join(d, x) for x in fs) if ".venv" not in f and ".git" + os.sep not in f and os.path.getsize(f) > 50_000_000]
    assert not big, big

@pytest.fixture()
def home(tmp_path):
    shutil.copytree(P("data/models"), tmp_path / "models"); shutil.copy(P("config/profiles.json"), tmp_path / "profiles.json"); return tmp_path

def test_first_start_loads_demo_db_unless_told_not_to(home, tmp_path_factory):
    main(["--home", str(home), "--profiles", str(home / "profiles.json"), "init"])
    assert sqlite3.connect(home / "naef.db").execute("select count(*) from runs").fetchone()[0] == 2370
    h2 = tmp_path_factory.mktemp("empty"); shutil.copytree(P("data/models"), h2 / "models"); shutil.copy(P("config/profiles.json"), h2 / "profiles.json")
    main(["--home", str(h2), "--profiles", str(h2 / "profiles.json"), "init", "--no-demo-db"])
    assert sqlite3.connect(h2 / "naef.db").execute("select count(*) from runs").fetchone()[0] == 0

def test_export_writes_open_text_files(home, tmp_path):
    out = tmp_path / "exp"; main(["--home", str(home), "--profiles", str(home / "profiles.json"), "init"]); main(["--home", str(home), "--profiles", str(home / "profiles.json"), "export", "--experiment", "1", "--out", str(out)])
    lines = (out / "runs_results.csv").read_text().splitlines(); assert len(lines) == 2371 and "provenance" in lines[0] and "simulated" in lines[1]
    assert json.load(open(out / "analysis_statistics.json"))["H1"] and "simulated" in (out / "README.md").read_text()

def test_workflow_and_publish_script():
    w = open(P(".github/workflows/tests.yml")).read(); assert "pytest -q" in w and "python-version" in w and "actions/checkout" in w
    assert subprocess.run(["bash", "-n", P("scripts/publish_to_github.sh")]).returncode == 0
    r = subprocess.run(["bash", P("scripts/publish_to_github.sh"), "my-naef"], env={**os.environ, "DRY_RUN": "1"}, capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and "gh repo create my-naef --private" in r.stdout and "--public" not in r.stdout
    assert "gh repo create my-naef --public" in subprocess.run(["bash", P("scripts/publish_to_github.sh"), "my-naef", "--public"], env={**os.environ, "DRY_RUN": "1"}, capture_output=True, text=True, cwd=ROOT).stdout

def test_publish_refuses_secrets(tmp_path):
    d = tmp_path / "r"; shutil.copytree(ROOT, d, ignore=shutil.ignore_patterns(".venv", ".git", "__pycache__", ".pytest_cache", "*.egg-info"))
    (d / ".env").write_text("X=1"); (d / ".gitignore").write_text("")          # simulate a missing ignore rule
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t"}
    subprocess.run("git init -q -b main", shell=True, cwd=d, check=True); bin_ = tmp_path / "bin"; bin_.mkdir(); (bin_ / "gh").write_text("#!/bin/sh\nexit 0\n"); (bin_ / "gh").chmod(0o755)
    r = subprocess.run(["bash", "scripts/publish_to_github.sh", "x"], cwd=d, env={**env, "PATH": f"{bin_}:{os.environ['PATH']}", "SKIP_TESTS": "1"}, capture_output=True, text=True)
    assert r.returncode != 0 and "Refusing to publish" in r.stdout and ".env" in r.stdout
