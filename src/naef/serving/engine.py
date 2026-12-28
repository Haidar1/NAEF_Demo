"""Model store + inference. Same engine, same weights for every configuration (proposal 3.1.4)."""
import os, time, json
import numpy as np
from ..models import onnxutil as ou

WORKLOADS = ("W1", "W2", "W3")
# nominal bytes on the wire per input (used in SIMULATED mode): JPEG leaf image, 1 s PCM16 audio, short text
PAYLOAD_BYTES = {"W1": 60_000, "W2": 32_000, "W3": 500}
RESPONSE_BYTES = 64

class Engine:
    def __init__(self, models_dir="data/models"):
        self.dir, self._s, self._meta = models_dir, {}, {}

    def path(self, wl, variant):
        return os.path.join(self.dir, wl.lower(), f"{wl.lower()}_{variant}.onnx")

    def session(self, wl, variant):
        k = (wl, variant)
        if k not in self._s:
            self._s[k] = ou.make_session(self.path(wl, variant))
        return self._s[k]

    def meta(self, wl):
        if wl not in self._meta:
            self._meta[wl] = json.load(open(os.path.join(self.dir, wl.lower(), "meta.json")))
        return self._meta[wl]

    def model_accuracy(self, wl, variant):
        return self.meta(wl)["test"][variant]["accuracy"]

    def provenance(self, wl):
        return self.meta(wl).get("provenance", "measured")

    def infer(self, wl, variant, x):
        s = self.session(wl, variant); name = s.get_inputs()[0].name
        t = time.perf_counter(); out = s.run(None, {name: x})[0]
        return out, time.perf_counter() - t

    def inputs(self, wl, seed, n):
        """n inputs for a run (seeded, identical across configurations) and labels or None."""
        rng = np.random.default_rng(seed)
        if wl == "W3":
            ids = np.load(os.path.join(self.dir, "w3", "test_ids.npy")); y = np.load(os.path.join(self.dir, "w3", "test_y.npy"))
            idx = rng.choice(len(ids), n, replace=False)
            return ids[idx], y[idx]
        shape = {"W1": (3, 96, 96), "W2": (1, 40, 49)}[wl]
        return rng.standard_normal((n, *shape)).astype(np.float32), None
