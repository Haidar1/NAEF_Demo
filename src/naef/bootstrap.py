"""One-time preparation: models, demo field data, profiles, database. Safe to run repeatedly."""
import os, subprocess, sys

def ensure_models(models_dir="data/models", log=print):
    from .serving.standin import make_standin
    if not os.path.exists(os.path.join(models_dir, "w3", "w3_full.onnx")):
        log("training W3 (Hausa text) from NaijaSenti ... needs internet access to GitHub")
        from .models import w3_text
        w3_text.run("data/raw/naijasenti_hau", os.path.join(models_dir, "w3"), log=lambda *a: None)
    for w in ("W1", "W2"):
        if not os.path.exists(os.path.join(models_dir, w.lower(), "meta.json")):
            log(f"building DEMO stand-in model for {w} (replace with real model: see docs/stage3_models.md)")
            make_standin(models_dir, w)

def ensure_profiles(profiles="config/profiles.json", samples="data/sample_field_samples.csv", log=print):
    if os.path.exists(profiles): return
    from .netmon.profiles import derive_profiles, ASSUMPTIONS
    from .netmon.samples import read_csv, write_csv
    import json
    from dataclasses import asdict
    if not os.path.exists(samples):
        log("no field data found: generating DEMO field samples (replace with the real campaign)")
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
        from make_sample_field_data import make
        os.makedirs(os.path.dirname(samples) or ".", exist_ok=True); write_csv(samples, make())
    rows = read_csv(samples); prov = "measured" if all(r.provenance == "measured" for r in rows) else "demo"
    os.makedirs(os.path.dirname(profiles) or ".", exist_ok=True)
    json.dump({"provenance": prov, "assumptions": ASSUMPTIONS, "profiles": [asdict(p) for p in derive_profiles(rows)]}, open(profiles, "w"), indent=2)
