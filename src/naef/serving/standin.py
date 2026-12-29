"""DEMO stand-in models for W1/W2 (random-weight CNNs), used until the real PlantVillage and Speech
Commands models exist. Labelled provenance=demo: their accuracy is only agreement with the full model."""
import os
import numpy as np, onnx
from onnx import helper as H, TensorProto as T, numpy_helper as N
from ..models import onnxutil as ou

SPEC = {"W1": ((3, 96, 96), 38, (32, 64), (1, 2)), "W2": ((1, 40, 49), 11, (32, 64), (1, 1))}

def build(wl, path, seed=0):
    (c, h, w), ncls, (c1, c2), (s1, s2) = SPEC[wl]; rng = np.random.default_rng(seed)
    he = lambda *s: (rng.standard_normal(s) * np.sqrt(2.0 / np.prod(s[1:]))).astype(np.float32)
    inits = [N.from_array(he(c1, c, 3, 3), "w1"), N.from_array(np.zeros(c1, np.float32), "b1"),
             N.from_array(he(c2, c1, 3, 3), "w2"), N.from_array(np.zeros(c2, np.float32), "b2"),
             N.from_array((rng.standard_normal((c2, ncls)) * 1.5).astype(np.float32), "fw")]
    nodes = [H.make_node("Conv", ["input", "w1", "b1"], ["c1"], pads=[1] * 4, strides=[s1, s1]), H.make_node("Relu", ["c1"], ["r1"]),
             H.make_node("Conv", ["r1", "w2", "b2"], ["c2"], pads=[1] * 4, strides=[s2, s2]), H.make_node("Relu", ["c2"], ["r2"]),
             H.make_node("GlobalAveragePool", ["r2"], ["g"]), H.make_node("Flatten", ["g"], ["f"]),
             H.make_node("MatMul", ["f", "fw"], ["logits"])]
    g = H.make_graph(nodes, wl, [H.make_tensor_value_info("input", T.FLOAT, ["N", c, h, w])],
                     [H.make_tensor_value_info("logits", T.FLOAT, ["N", ncls])], inits)
    m = H.make_model(g, opset_imports=[H.make_opsetid("", 13)]); m.ir_version = 8; onnx.save(m, path)

def make_standin(models_dir, wl, seed=0):
    d = os.path.join(models_dir, wl.lower()); os.makedirs(d, exist_ok=True)
    full, int8 = (os.path.join(d, f"{wl.lower()}_{v}.onnx") for v in ("full", "int8"))
    build(wl, full, seed); rng = np.random.default_rng(seed + 1); shape = SPEC[wl][0]
    X = rng.standard_normal((512, *shape)).astype(np.float32)
    ou.quantize_static_int8(full, int8, [X[i:i + 8] for i in range(0, 64, 8)], "input")
    pf, pq = ou.predict(ou.make_session(full), X), ou.predict(ou.make_session(int8), X)
    agree = float((pf.argmax(1) == pq.argmax(1)).mean())
    meta = {"workload": wl, "provenance": "demo", "note": "random-weight stand-in; accuracy = agreement with full model",
            "test": {"full": {"accuracy": 1.0}, "int8": {"accuracy": agree}}, "seed": seed,
            "files": {v: {"path": p, "sha256": ou.sha256_file(p), "mb": ou.size_mb(p)} for v, p in (("full", full), ("int8", int8))}}
    ou.dump_json(meta, os.path.join(d, "meta.json")); return meta
