"""Fixed factors of the Network-Aware Energy-efficient Framework experiment (proposal Table 3.2, 3.3)."""
from enum import Enum

class Workload(str, Enum):
    W1 = "W1"  # crop disease image classification
    W2 = "W2"  # keyword spotting
    W3 = "W3"  # text classification

class Config(str, Enum):
    C1 = "C1"  # full model, batch 1 (default)
    C2 = "C2"  # INT8 model, batch 1
    C3 = "C3"  # full model, batch 8
    C4 = "C4"  # INT8 model, batch 8

CONFIG_SPEC = {
    Config.C1: {"variant": "full", "batch": 1},
    Config.C2: {"variant": "int8", "batch": 1},
    Config.C3: {"variant": "full", "batch": 8},
    Config.C4: {"variant": "int8", "batch": 8},
}

class Profile(str, Enum):
    P1 = "P1"  # good
    P2 = "P2"  # typical
    P3 = "P3"  # congested
    P4 = "P4"  # weak
    P5 = "P5"  # intermittent

class Strategy(str, Enum):
    """Four live strategies of Table 3.6 (oracle is offline). Open question Q-D1:
    the text also says the better Network-Aware Energy-efficient Framework version is used; default here keeps both."""
    DEFAULT_C1 = "default_c1"
    BEST_SINGLE = "best_single"
    NAEF_RULE = "naef_rule"
    NAEF_TREE = "naef_tree"
    # Oracle is computed from measured data offline, not run live.

REPLICATES = 30
DYNAMIC_REPEATS = 10
ACCURACY_DROP_LIMIT = 0.01      # INT8 vs full, absolute
DECISION_OVERHEAD_LIMIT = 0.05  # share of mean response time
SIGNIFICANCE = 0.05
