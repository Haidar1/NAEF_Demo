"""Shared ONNX Runtime helpers: evaluation, INT8 quantization, accuracy gate (proposal 3.1.4)."""
import hashlib, json, os
import numpy as np

ACCURACY_LIMIT = 0.01   # INT8 may lose at most 1 percentage point (absolute) vs full

def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()

def make_session(path, threads=1):
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads      # fixed so full and INT8 are compared fairly
    so.inter_op_num_threads = 1
    return ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])

def predict(sess, X, batch=64):
    name = sess.get_inputs()[0].name
    return np.concatenate([sess.run(None, {name: X[i:i + batch]})[0] for i in range(0, len(X), batch)])

def metrics(logits, y, n_classes):
    pred = logits.argmax(1)
    acc = float((pred == y).mean())
    f1s = []
    for c in range(n_classes):
        tp = ((pred == c) & (y == c)).sum(); fp = ((pred == c) & (y != c)).sum(); fn = ((pred != c) & (y == c)).sum()
        f1s.append(0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return {"accuracy": acc, "macro_f1": float(np.mean(f1s)), "n": int(len(y))}

def accuracy_gate(acc_full, acc_int8, limit=ACCURACY_LIMIT):
    drop = acc_full - acc_int8
    return {"drop": float(drop), "limit": limit, "passed": bool(drop <= limit + 1e-12)}

def quantize_dynamic_int8(fp32, int8, ops=("MatMul", "Gather")):
    from onnxruntime.quantization import quantize_dynamic, QuantType
    quantize_dynamic(fp32, int8, weight_type=QuantType.QInt8, op_types_to_quantize=list(ops))

def quantize_static_int8(fp32, int8, calib_batches, input_name):
    """Static QDQ INT8 for conv models. calib_batches: list of arrays shaped like the input."""
    from onnxruntime.quantization import (quantize_static, CalibrationDataReader, QuantFormat, QuantType)
    class Reader(CalibrationDataReader):
        def __init__(self): self.it = iter(calib_batches)
        def get_next(self):
            b = next(self.it, None)
            return None if b is None else {input_name: b}
    src = fp32
    try:
        from onnxruntime.quantization.shape_inference import quant_pre_process
        src = fp32 + ".pre.onnx"; quant_pre_process(fp32, src)
    except Exception:
        src = fp32
    quantize_static(src, int8, Reader(), quant_format=QuantFormat.QDQ, per_channel=True,
                    weight_type=QuantType.QInt8, activation_type=QuantType.QUInt8)

def size_mb(path):
    return os.path.getsize(path) / 1e6

def evaluate_pair(fp32, int8, X, y, n_classes):
    """Evaluate both variants on the same data with ONNX Runtime and apply the 1% gate."""
    mf = metrics(predict(make_session(fp32), X), y, n_classes)
    mq = metrics(predict(make_session(int8), X), y, n_classes)
    return {"full": mf, "int8": mq, "gate": accuracy_gate(mf["accuracy"], mq["accuracy"])}

def dump_json(obj, path):
    with open(path, "w") as f:
        json.dump(obj, f, indent=2)
