"""Settings from environment. Cloud/mobile-data actions default to OFF."""
import os
from dataclasses import dataclass

def _flag(name: str) -> bool:
    return os.environ.get(name, "false").strip().lower() in {"1", "true", "yes"}

@dataclass(frozen=True)
class Settings:
    master_seed: int
    db_url: str
    data_dir: str
    allow_cloud_runs: bool
    allow_mobile_data: bool

def load_settings() -> Settings:
    return Settings(
        master_seed=int(os.environ.get("NAEF_MASTER_SEED", "20261217")),
        db_url=os.environ.get("NAEF_DB_URL", ""),
        data_dir=os.environ.get("NAEF_DATA_DIR", "./data"),
        allow_cloud_runs=_flag("NAEF_ALLOW_CLOUD_RUNS"),
        allow_mobile_data=_flag("NAEF_ALLOW_MOBILE_DATA"),
    )
