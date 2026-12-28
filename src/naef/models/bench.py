"""Latency check of full vs INT8 on the CPU you will actually serve from (ADR 0001-E).
INT8 is not guaranteed to be faster; this measures it, single-threaded for fair comparison."""
import argparse, json, time
import numpy as np
from . import onnxutil as ou

def bench(path, X, batches=(1, 8), warmup=30, iters=300):
    sess = ou.make_session(path); name = sess.get_inputs()[0].name; out = {}
    for b in batches:
        x = X[:b]
        for _ in range(warmup):
            sess.run(None, {name: x})
        ts = []
        for _ in range(iters):
            t = time.perf_counter(); sess.run(None, {name: x}); ts.append((time.perf_counter() - t) * 1000)
        out[f"batch{b}"] = {"median_ms_per_call": float(np.median(ts)), "p95_ms": float(np.percentile(ts, 95)),
                            "median_ms_per_inference": float(np.median(ts)) / b}
    return out

def compare(full, int8, X, **kw):
    r = {"full": bench(full, X, **kw), "int8": bench(int8, X, **kw)}
    for k in r["full"]:
        r.setdefault("int8_speedup", {})[k] = r["full"][k]["median_ms_per_call"] / r["int8"][k]["median_ms_per_call"]
    return r

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--full", required=True); ap.add_argument("--int8", required=True)
    ap.add_argument("--inputs", required=True, help=".npy file of example inputs")
    a = ap.parse_args(); print(json.dumps(compare(a.full, a.int8, np.load(a.inputs)), indent=2))
