import numpy as np, pytest
pytest.importorskip("onnx"); pytest.importorskip("onnxruntime")
from naef.models import onnxutil as ou, w3_text as w3, w2_audio as w2, registry

def test_gate_is_absolute_one_point():
    assert ou.accuracy_gate(0.90, 0.895)["passed"]
    assert ou.accuracy_gate(0.90, 0.890)["passed"]       # exactly 1.0 pp is allowed
    assert not ou.accuracy_gate(0.90, 0.889)["passed"]
    assert ou.accuracy_gate(0.90, 0.91)["passed"]        # an improvement passes

def test_metrics():
    logits = np.eye(3)[[0, 1, 2, 2]]; y = np.array([0, 1, 2, 0])
    m = ou.metrics(logits, y, 3)
    assert m["accuracy"] == 0.75 and 0 < m["macro_f1"] < 1

def test_tokenizer_and_encoding_are_deterministic():
    assert w3.tokens("@user Ina son https://x.co/a ƙasar nan 😭") == ["ina", "son", "ƙasar", "nan", "😭"]
    vocab = {"ina": 2, "son": 3}
    a = w3.encode(["Ina son"], vocab); b = w3.encode(["Ina son"], vocab)
    assert (a == b).all() and a.shape == (1, w3.SEQ)
    assert a[0, 0] == 2 and a[0, 1] == 3 and a[0, w3.L_UNI] >= len(vocab) + 2   # bigram bucket after vocab rows
    assert (w3.encode(["unknownword"], vocab)[0, 0] == 1)

def _tiny(tmp_path):
    rng = np.random.default_rng(0); n_rows = 50 + w3.N_BUCKETS
    E = rng.standard_normal((n_rows, w3.DIM)).astype(np.float32); E[0] = 0
    W = rng.standard_normal((w3.DIM, 3)).astype(np.float32); b = rng.standard_normal(3).astype(np.float32)
    p = str(tmp_path / "m.onnx"); w3.build_onnx(E, W, b, p)
    ids = rng.integers(0, 50, (20, w3.SEQ)).astype(np.int64); ids[:, 60:] = 0
    return E, W, b, p, ids

def test_onnx_matches_numpy_forward(tmp_path):
    E, W, b, p, ids = _tiny(tmp_path)
    ref = w3.forward(E, W, b, ids)[2]
    out = ou.predict(ou.make_session(p), ids)
    assert np.allclose(ref, out, atol=1e-4)

def test_int8_close_and_smaller(tmp_path):
    E, W, b, p, ids = _tiny(tmp_path); q = str(tmp_path / "q.onnx")
    ou.quantize_dynamic_int8(p, q)
    assert ou.size_mb(q) < ou.size_mb(p) / 2
    a, c = ou.predict(ou.make_session(p), ids), ou.predict(ou.make_session(q), ids)
    assert (a.argmax(1) == c.argmax(1)).mean() >= 0.9

def test_log_mel_shape_and_tone_ordering():
    t = np.arange(w2.SR) / w2.SR
    lo, hi = w2.log_mel(np.sin(2 * np.pi * 400 * t)), w2.log_mel(np.sin(2 * np.pi * 3000 * t))
    assert lo.shape == (1, w2.N_MELS, 49) and np.isfinite(lo).all()
    assert lo[0].mean(1).argmax() < hi[0].mean(1).argmax()
    assert w2.log_mel(np.zeros(100)).shape == (1, 40, 49)      # short clips are padded

def test_registry_sql_parses():
    pglast = pytest.importorskip("pglast")
    meta = {"workload": "W3", "seed": 1, "data_sha256": {"train": "a", "dev": "b", "test": "c"},
            "files": {"full": {"sha256": "f" * 64}, "int8": {"sha256": "e" * 64}},
            "test": {"full": {"accuracy": 0.70}, "int8": {"accuracy": 0.699}}}
    sql = registry.meta_to_sql(meta)
    assert sql.count("INSERT INTO model_versions") == 2 and len(pglast.parse_sql(sql)) >= 7

def test_static_int8_path_on_tiny_conv_model(tmp_path):
    """Exercises quantize_static_int8, the path W1/W2 use (no PyTorch needed)."""
    import onnx
    from onnx import helper as H, TensorProto as T, numpy_helper as N
    rng = np.random.default_rng(1)
    inits = [N.from_array(rng.standard_normal((4, 1, 3, 3)).astype(np.float32), "cw"),
             N.from_array(rng.standard_normal((4,)).astype(np.float32), "cb"),
             N.from_array(rng.standard_normal((4, 3)).astype(np.float32), "fw")]
    nodes = [H.make_node("Conv", ["input", "cw", "cb"], ["c"], pads=[1, 1, 1, 1]), H.make_node("Relu", ["c"], ["r"]),
             H.make_node("GlobalAveragePool", ["r"], ["g"]), H.make_node("Flatten", ["g"], ["f"]),
             H.make_node("MatMul", ["f", "fw"], ["logits"])]
    g = H.make_graph(nodes, "t", [H.make_tensor_value_info("input", T.FLOAT, ["N", 1, 8, 8])],
                     [H.make_tensor_value_info("logits", T.FLOAT, ["N", 3])], inits)
    m = H.make_model(g, opset_imports=[H.make_opsetid("", 13)]); m.ir_version = 8
    fp, q = str(tmp_path / "c.onnx"), str(tmp_path / "cq.onnx"); onnx.save(m, fp)
    X = rng.standard_normal((64, 1, 8, 8)).astype(np.float32)
    ou.quantize_static_int8(fp, q, [X[i:i + 8] for i in range(0, 32, 8)], "input")
    a, c = ou.predict(ou.make_session(fp), X), ou.predict(ou.make_session(q), X)
    assert a.shape == c.shape and (a.argmax(1) == c.argmax(1)).mean() >= 0.8
    assert np.corrcoef(a.ravel(), c.ravel())[0, 1] > 0.95
