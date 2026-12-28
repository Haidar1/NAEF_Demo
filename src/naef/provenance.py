"""Provenance tags and environment capture for reproducibility."""
import platform, subprocess, sys
from enum import Enum
from importlib import metadata

class Provenance(str, Enum):
    MEASURED = "measured"      # directly observed (timings, wattmeter)
    ESTIMATED = "estimated"    # model-derived (cloud energy from utilisation)
    SIMULATED = "simulated"    # produced without the real testbed
    DEMO = "demo"              # illustrative data, never for results

def _git_hash() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, text=True
        ).strip()
    except Exception:
        return "unknown"

def capture_environment(packages=("numpy", "pandas", "scipy", "scikit-learn", "onnxruntime")):
    versions = {}
    for p in packages:
        try:
            versions[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            versions[p] = "not-installed"
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "git_commit": _git_hash(),
        "packages": versions,
    }
