import os, sys, pytest
ROOT = os.path.dirname(os.path.dirname(__file__)); sys.path.insert(0, os.path.join(ROOT, "scripts"))

@pytest.fixture(scope="session")
def assets():
    os.chdir(ROOT)
    try:
        from naef.bootstrap import ensure_models, ensure_profiles
        ensure_models("data/models", log=lambda *a: None); ensure_profiles()
    except Exception as e:
        pytest.skip(f"model/profile assets unavailable (need internet for W3 training): {e}")
    return "data/models"

@pytest.fixture(scope="session")
def tiny(assets, tmp_path_factory):
    """One small simulated experiment (3 replicates) shared by orchestrator, analysis and web tests."""
    from naef.store import DB
    from naef.orchestrator import Orchestrator, make_ctx
    db = DB(str(tmp_path_factory.mktemp("db") / "t.db")); db.set_setting("profiles_path", "config/profiles.json")
    ctx = make_ctx(assets, "config/profiles.json", "data/sample_field_samples.csv"); o = Orchestrator(db, ctx)
    eid = o.create("tiny", "simulated", replicates=3, n_infer=8); assert o.execute(eid) == "completed"
    return db, ctx, o, eid
