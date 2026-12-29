"""W2: keyword spotting on Speech Commands v0.02 with a small DS-CNN.

NOT EXECUTED in the build sandbox (no dataset access, no PyTorch). `log_mel` is unit-tested; the training
path needs: pip install torch scipy. Dataset: download.tensorflow.org/data/speech_commands_v0.02.tar.gz
(extract; uses validation_list.txt / testing_list.txt). 10 target words + 'unknown'; no 'silence' class (documented deviation).
"""
import argparse, json, os, random, time
import numpy as np
from . import onnxutil as ou

WORDS = ["yes", "no", "up", "down", "left", "right", "on", "off", "stop", "go"]
CLASSES = WORDS + ["unknown"]
SR, N_FFT, HOP, N_MELS = 16000, 640, 320, 40       # 40 ms window, 20 ms hop -> 49 frames

def _mel_fb(n_mels=N_MELS, n_fft=N_FFT, sr=SR):
    hz2mel = lambda f: 2595 * np.log10(1 + f / 700.0); mel2hz = lambda m: 700 * (10 ** (m / 2595.0) - 1)
    pts = mel2hz(np.linspace(hz2mel(20), hz2mel(sr / 2), n_mels + 2))
    bins = np.floor((n_fft + 1) * pts / sr).astype(int); fb = np.zeros((n_mels, n_fft // 2 + 1), np.float32)
    for i in range(n_mels):
        l, c, r = bins[i], bins[i + 1], bins[i + 2]
        for k in range(l, c): fb[i, k] = (k - l) / max(c - l, 1)
        for k in range(c, r): fb[i, k] = (r - k) / max(r - c, 1)
    return fb

_FB = _mel_fb()

def log_mel(wav):
    """wav: float array, padded/trimmed to 1 s. Returns (1, 40, 49) float32."""
    w = np.zeros(SR, np.float32); w[:min(len(wav), SR)] = wav[:SR]
    n = 1 + (SR - N_FFT) // HOP; win = np.hanning(N_FFT).astype(np.float32)
    frames = np.stack([w[i * HOP:i * HOP + N_FFT] * win for i in range(n)])
    pw = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    return np.log(pw @ _FB.T + 1e-6).T[None].astype(np.float32)

def load_split(root, limit=None, seed=1):
    from scipy.io import wavfile
    rng = random.Random(seed)
    val = set(open(os.path.join(root, "validation_list.txt")).read().split())
    tst = set(open(os.path.join(root, "testing_list.txt")).read().split())
    sets = {"train": [], "val": [], "test": []}
    for d in sorted(os.listdir(root)):
        p = os.path.join(root, d)
        if not os.path.isdir(p) or d.startswith("_"): continue
        label = WORDS.index(d) if d in WORDS else 10
        files = sorted(os.listdir(p)); rng.shuffle(files)
        for fn in files[:limit] if limit else files:
            rel = f"{d}/{fn}"; s = "test" if rel in tst else "val" if rel in val else "train"
            if label == 10 and rng.random() > 0.12: continue          # subsample 'unknown' to balance
            sets[s].append((os.path.join(p, fn), label))
    out = {}
    for s, items in sets.items():
        X = np.stack([log_mel(wavfile.read(f)[1].astype(np.float32) / 32768.0) for f, _ in items])
        out[s] = (X, np.array([l for _, l in items]))
    return out

def make_model(n_classes=len(CLASSES), ch=64):
    import torch.nn as nn
    def dsb(): return nn.Sequential(nn.Conv2d(ch, ch, 3, padding=1, groups=ch, bias=False), nn.BatchNorm2d(ch), nn.ReLU(),
                                    nn.Conv2d(ch, ch, 1, bias=False), nn.BatchNorm2d(ch), nn.ReLU())
    return nn.Sequential(nn.Conv2d(1, ch, (10, 4), stride=(2, 2), padding=(5, 1), bias=False), nn.BatchNorm2d(ch), nn.ReLU(),
                         dsb(), dsb(), dsb(), dsb(), nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Linear(ch, n_classes))

def run(root, out, seed=1, epochs=15, limit=None):
    import torch
    torch.manual_seed(seed); np.random.seed(seed); os.makedirs(out, exist_ok=True)
    D = load_split(root, limit, seed); mu, sd = D["train"][0].mean(), D["train"][0].std()
    norm = lambda X: ((X - mu) / sd).astype(np.float32)
    Xtr, ytr, Xdv, ydv, Xte, yte = norm(D["train"][0]), D["train"][1], norm(D["val"][0]), D["val"][1], norm(D["test"][0]), D["test"][1]
    m = make_model(); opt = torch.optim.Adam(m.parameters(), 3e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs); lossf = torch.nn.CrossEntropyLoss(); best = (0, None); t0 = time.time()
    for ep in range(epochs):
        m.train(); perm = np.random.permutation(len(Xtr))
        for i in range(0, len(perm), 128):
            idx = perm[i:i + 128]; opt.zero_grad()
            lossf(m(torch.from_numpy(Xtr[idx])), torch.from_numpy(ytr[idx])).backward(); opt.step()
        sched.step(); m.eval()
        with torch.no_grad(): acc = float((m(torch.from_numpy(Xdv)).argmax(1).numpy() == ydv).mean())
        print(f"epoch {ep + 1} val accuracy {acc:.4f}")
        if acc > best[0]: best = (acc, {k: v.clone() for k, v in m.state_dict().items()})
    m.load_state_dict(best[1]); m.eval()
    fp32, int8 = os.path.join(out, "w2_full.onnx"), os.path.join(out, "w2_int8.onnx")
    ex = torch.from_numpy(Xte[:1])
    try: torch.onnx.export(m, ex, fp32, input_names=["input"], output_names=["logits"], dynamic_axes={"input": {0: "N"}, "logits": {0: "N"}}, opset_version=13, dynamo=False)
    except TypeError: torch.onnx.export(m, ex, fp32, input_names=["input"], output_names=["logits"], dynamic_axes={"input": {0: "N"}, "logits": {0: "N"}}, opset_version=13)
    ou.quantize_static_int8(fp32, int8, [Xtr[i:i + 8] for i in range(0, 200, 8)], "input")
    ev = ou.evaluate_pair(fp32, int8, Xte, yte, len(CLASSES))
    meta = {"workload": "W2", "seed": seed, "epochs": epochs, "train_seconds": round(time.time() - t0, 1), "test": ev,
            "files": {v: {"path": p, "sha256": ou.sha256_file(p), "mb": ou.size_mb(p)} for v, p in (("full", fp32), ("int8", int8))},
            "norm": {"mean": float(mu), "std": float(sd)}, "data_sha256": {s: "n/a" for s in ("train", "dev", "test")}, "provenance": "measured"}
    np.save(os.path.join(out, "test_x.npy"), Xte[:256]); ou.dump_json(meta, os.path.join(out, "meta.json")); return meta

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--root", required=True); ap.add_argument("--out", default="data/models/w2")
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--epochs", type=int, default=15); ap.add_argument("--limit", type=int)
    a = ap.parse_args(); m = run(a.root, a.out, a.seed, a.epochs, a.limit); print(json.dumps(m["test"], indent=2))
