"""W1: crop-disease image classification, MobileNetV2 fine-tune on PlantVillage.

NOT EXECUTED in the build sandbox (no dataset access, no PyTorch). Needs: pip install torch torchvision pillow.
Expects an ImageFolder layout --root/{train,test}/<class>/*.jpg, ideally the leaf-grouped split from the Hugging Face copy
(mohanty/PlantVillage) to avoid leakage between train and test. Input is pre-normalised NCHW float32 (--size, default 128).
"""
import argparse, json, os, time
import numpy as np
from . import onnxutil as ou

MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)

def load_folder(path, size, limit=None):
    from PIL import Image
    classes = sorted(d for d in os.listdir(path) if os.path.isdir(os.path.join(path, d))); X, y = [], []
    for ci, c in enumerate(classes):
        files = sorted(os.listdir(os.path.join(path, c)))[:limit]
        for fn in files:
            im = Image.open(os.path.join(path, c, fn)).convert("RGB").resize((size, size))
            X.append(((np.asarray(im, np.float32) / 255 - MEAN) / STD).transpose(2, 0, 1)); y.append(ci)
    return np.stack(X), np.array(y), classes

def run(root, out, seed=1, epochs=3, size=128, limit=None):
    import torch, torchvision
    torch.manual_seed(seed); np.random.seed(seed); os.makedirs(out, exist_ok=True)
    Xtr, ytr, classes = load_folder(os.path.join(root, "train"), size, limit)
    Xte, yte, _ = load_folder(os.path.join(root, "test"), size, limit)
    m = torchvision.models.mobilenet_v2(weights=torchvision.models.MobileNet_V2_Weights.IMAGENET1K_V1)
    m.classifier[1] = torch.nn.Linear(1280, len(classes)); opt = torch.optim.Adam(m.parameters(), 5e-4); t0 = time.time()
    for ep in range(epochs):
        m.train(); perm = np.random.permutation(len(Xtr))
        for i in range(0, len(perm), 32):
            idx = perm[i:i + 32]; opt.zero_grad()
            torch.nn.functional.cross_entropy(m(torch.from_numpy(Xtr[idx])), torch.from_numpy(ytr[idx])).backward(); opt.step()
        print(f"epoch {ep + 1} done")
    m.eval(); fp32, int8 = os.path.join(out, "w1_full.onnx"), os.path.join(out, "w1_int8.onnx"); ex = torch.from_numpy(Xte[:1])
    kw = dict(input_names=["input"], output_names=["logits"], dynamic_axes={"input": {0: "N"}, "logits": {0: "N"}}, opset_version=13)
    try: torch.onnx.export(m, ex, fp32, dynamo=False, **kw)
    except TypeError: torch.onnx.export(m, ex, fp32, **kw)
    ou.quantize_static_int8(fp32, int8, [Xtr[i:i + 8] for i in range(0, min(len(Xtr), 200), 8)], "input")
    ev = ou.evaluate_pair(fp32, int8, Xte, yte, len(classes))
    meta = {"workload": "W1", "seed": seed, "epochs": epochs, "size": size, "classes": classes, "test": ev,
            "train_seconds": round(time.time() - t0, 1),
            "files": {v: {"path": p, "sha256": ou.sha256_file(p), "mb": ou.size_mb(p)} for v, p in (("full", fp32), ("int8", int8))},
            "data_sha256": {s: "n/a" for s in ("train", "dev", "test")}, "provenance": "measured"}
    np.save(os.path.join(out, "test_x.npy"), Xte[:64]); ou.dump_json(meta, os.path.join(out, "meta.json")); return meta

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--root", required=True); ap.add_argument("--out", default="data/models/w1")
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--size", type=int, default=128); ap.add_argument("--limit", type=int)
    a = ap.parse_args(); print(json.dumps(run(a.root, a.out, a.seed, a.epochs, a.size, a.limit)["test"], indent=2))
