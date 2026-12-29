"""W3: Hausa text classification (NaijaSenti, 3 classes) with a compact embedding-bag model.

Pure NumPy training (no deep-learning framework needed) -> ONNX fp32 -> dynamic INT8 (MatMul + Gather).
Data: github.com/hausanlp/NaijaSenti, data/annotated_tweets/hau/{train,dev,test}.tsv (CC BY 4.0 per its README;
the Hugging Face card says CC BY-NC-SA 4.0, so non-commercial use is assumed).
"""
import argparse, collections, csv, json, os, re, sys, time, urllib.request, zlib
import numpy as np
from . import onnxutil as ou

BASE = "https://raw.githubusercontent.com/hausanlp/NaijaSenti/main/data/annotated_tweets/hau/"
LABELS = {"negative": 0, "neutral": 1, "positive": 2}
L_UNI, L_BI, N_BUCKETS, DIM = 40, 40, 1 << 14, 32
SEQ = L_UNI + L_BI
TOKEN = re.compile(r"[\w']+|[^\w\s]")
URL, USER = re.compile(r"https?://\S+"), re.compile(r"@\w+")

def download(root):  # public alias used by scripts/fetch_datasets.py
    os.makedirs(root, exist_ok=True)
    for s in ("train", "dev", "test"):
        p = os.path.join(root, s + ".tsv")
        if not os.path.exists(p):
            urllib.request.urlretrieve(BASE + s + ".tsv", p)

def read_split(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    return [r["tweet"] for r in rows], np.array([LABELS[r["label"]] for r in rows])

def tokens(text):
    return TOKEN.findall(USER.sub(" ", URL.sub(" ", text.lower())))

def build_vocab(texts, min_freq=2, max_size=20000):
    c = collections.Counter(t for x in texts for t in tokens(x))
    words = [w for w, n in c.most_common(max_size) if n >= min_freq]
    return {w: i + 2 for i, w in enumerate(words)}        # 0 = pad, 1 = unknown

def encode(texts, vocab):
    V = len(vocab) + 2
    out = np.zeros((len(texts), SEQ), dtype=np.int64)
    for i, t in enumerate(texts):
        tk = tokens(t)[:L_UNI]
        for j, w in enumerate(tk):
            out[i, j] = vocab.get(w, 1)
        for j in range(min(len(tk) - 1, L_BI)):
            h = zlib.crc32((tk[j] + " " + tk[j + 1]).encode()) % N_BUCKETS     # deterministic hash
            out[i, L_UNI + j] = V + h
    return out

def forward(E, W, b, ids):
    cnt = np.maximum((ids > 0).sum(1), 1)[:, None].astype(np.float32)
    h = E[ids].sum(1) / cnt
    return h, cnt, h @ W + b

def train(Xtr, ytr, Xdv, ydv, n_rows, seed, epochs=14, lr=0.02, bs=64, l2=1e-6, log=print):
    rng = np.random.default_rng(seed)
    E = (rng.standard_normal((n_rows, DIM)) * 0.05).astype(np.float32); E[0] = 0
    W = (rng.standard_normal((DIM, 3)) * 0.1).astype(np.float32); b = np.zeros(3, np.float32)
    P = [E, W, b]; m = [np.zeros_like(p) for p in P]; v = [np.zeros_like(p) for p in P]; t = 0
    best = (-1, None)
    for ep in range(epochs):
        order = rng.permutation(len(Xtr))
        for i in range(0, len(order), bs):
            idx = order[i:i + bs]; ids, y = Xtr[idx], ytr[idx]
            h, cnt, z = forward(E, W, b, ids)
            p = np.exp(z - z.max(1, keepdims=True)); p /= p.sum(1, keepdims=True)
            p[np.arange(len(y)), y] -= 1; dz = p / len(y)
            dh = (dz @ W.T) / cnt
            gE = np.zeros_like(E)
            np.add.at(gE, ids.ravel(), np.repeat(dh, ids.shape[1], axis=0))
            gE[0] = 0
            grads = [gE + l2 * E, h.T @ dz + l2 * W, dz.sum(0)]
            t += 1
            for k, g in enumerate(grads):
                m[k] = 0.9 * m[k] + 0.1 * g; v[k] = 0.999 * v[k] + 0.001 * g * g
                P[k] -= (lr * (m[k] / (1 - 0.9 ** t)) / (np.sqrt(v[k] / (1 - 0.999 ** t)) + 1e-8)).astype(np.float32)
            E[0] = 0
        acc = float((forward(E, W, b, Xdv)[2].argmax(1) == ydv).mean())
        log(f"  epoch {ep + 1:2d} dev accuracy {acc:.4f}")
        if acc > best[0]:
            best = (acc, [E.copy(), W.copy(), b.copy()])
    return best[1], best[0]

def build_onnx(E, W, b, path):
    import onnx
    from onnx import helper as H, TensorProto as T, numpy_helper as N
    inits = [N.from_array(E, "E"), N.from_array(W, "W"), N.from_array(b, "b"),
             N.from_array(np.array(0, np.int64), "zero"), N.from_array(np.array([1], np.int64), "ax1"),
             N.from_array(np.array([2], np.int64), "ax2"), N.from_array(np.array(1.0, np.float32), "one")]
    nodes = [H.make_node("Gather", ["E", "input_ids"], ["emb"], axis=0),
             H.make_node("ReduceSum", ["emb", "ax1"], ["sum"], keepdims=0),
             H.make_node("Greater", ["input_ids", "zero"], ["nz"]),
             H.make_node("Cast", ["nz"], ["nzf"], to=T.FLOAT),
             H.make_node("ReduceSum", ["nzf", "ax1"], ["cnt0"], keepdims=1),
             H.make_node("Max", ["cnt0", "one"], ["cnt"]),
             H.make_node("Div", ["sum", "cnt"], ["h"]),
             H.make_node("MatMul", ["h", "W"], ["mm"]),
             H.make_node("Add", ["mm", "b"], ["logits"])]
    g = H.make_graph(nodes, "w3_text",
                     [H.make_tensor_value_info("input_ids", T.INT64, ["N", SEQ])],
                     [H.make_tensor_value_info("logits", T.FLOAT, ["N", 3])], inits)
    mdl = H.make_model(g, opset_imports=[H.make_opsetid("", 13)]); mdl.ir_version = 8
    onnx.checker.check_model(mdl); onnx.save(mdl, path)

def run(data, out, seed=1, epochs=14, log=print):
    os.makedirs(out, exist_ok=True); download(data)
    (ttr, ytr), (tdv, ydv), (tte, yte) = (read_split(os.path.join(data, s + ".tsv")) for s in ("train", "dev", "test"))
    vocab = build_vocab(ttr); n_rows = len(vocab) + 2 + N_BUCKETS
    Xtr, Xdv, Xte = (encode(t, vocab) for t in (ttr, tdv, tte))
    log(f"train {len(ytr)} dev {len(ydv)} test {len(yte)} vocab {len(vocab)} rows {n_rows}")
    t0 = time.time(); (E, W, b), dev_acc = train(Xtr, ytr, Xdv, ydv, n_rows, seed, epochs, log=log)
    fp32, int8 = os.path.join(out, "w3_full.onnx"), os.path.join(out, "w3_int8.onnx")
    build_onnx(E, W, b, fp32); ou.quantize_dynamic_int8(fp32, int8)
    ev = ou.evaluate_pair(fp32, int8, Xte, yte, 3)
    ref = float((forward(E, W, b, Xte)[2].argmax(1) == yte).mean())
    meta = {"workload": "W3", "dataset": "NaijaSenti-Hausa", "seed": seed, "epochs": epochs,
            "train_seconds": round(time.time() - t0, 1), "dev_accuracy": dev_acc,
            "numpy_test_accuracy": ref, "test": ev,
            "files": {"full": {"path": fp32, "sha256": ou.sha256_file(fp32), "mb": ou.size_mb(fp32)},
                      "int8": {"path": int8, "sha256": ou.sha256_file(int8), "mb": ou.size_mb(int8)}},
            "data_sha256": {s: ou.sha256_file(os.path.join(data, s + ".tsv")) for s in ("train", "dev", "test")},
            "provenance": "measured"}
    json.dump(vocab, open(os.path.join(out, "vocab.json"), "w"), ensure_ascii=False)
    np.save(os.path.join(out, "test_ids.npy"), Xte[:512]); np.save(os.path.join(out, "test_y.npy"), yte[:512])
    ou.dump_json(meta, os.path.join(out, "meta.json"))
    return meta

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw/naijasenti_hau"); ap.add_argument("--out", default="data/models/w3")
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--epochs", type=int, default=14)
    a = ap.parse_args(); m = run(a.data, a.out, a.seed, a.epochs)
    t = m["test"]
    print(f"TEST full acc {t['full']['accuracy']:.4f} (F1 {t['full']['macro_f1']:.4f}) | int8 acc {t['int8']['accuracy']:.4f} "
          f"| drop {t['gate']['drop']*100:.2f} pp | gate {'PASS' if t['gate']['passed'] else 'FAIL'}")
    print(f"size full {m['files']['full']['mb']:.2f} MB, int8 {m['files']['int8']['mb']:.2f} MB; numpy-vs-ONNX acc {m['numpy_test_accuracy']:.4f}/{t['full']['accuracy']:.4f}")
