"""Download datasets into data/raw and record their SHA-256 in data/raw/MANIFEST.json.
  python scripts/fetch_datasets.py w3      NaijaSenti Hausa (GitHub; tested)
  python scripts/fetch_datasets.py w2      Speech Commands v0.02 (about 2.3 GB; NOT tested in the build sandbox)
  python scripts/fetch_datasets.py w1      PlantVillage via Hugging Face (needs `pip install huggingface_hub`; NOT tested in the build sandbox)
Check each dataset's licence (NOTICE.md) before use."""
import hashlib, json, os, sys, tarfile, urllib.request
RAW = os.path.join("data", "raw")
URLS = {"w2": "https://download.tensorflow.org/data/speech_commands_v0.02.tar.gz"}

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def record(path):
    mf = os.path.join(RAW, "MANIFEST.json"); m = json.load(open(mf)) if os.path.exists(mf) else {}
    m[path] = sha(path); json.dump(m, open(mf, "w"), indent=1)

def w3():
    sys.path.insert(0, "src"); from naef.models import w3_text
    d = os.path.join(RAW, "naijasenti_hau"); w3_text.download(d)
    for s in ("train", "dev", "test"): record(os.path.join(d, s + ".tsv"))
    print("W3 data ready in", d)

def w2():
    os.makedirs(RAW, exist_ok=True); tgz = os.path.join(RAW, "speech_commands_v0.02.tar.gz")
    if not os.path.exists(tgz): print("downloading (about 2.3 GB)..."); urllib.request.urlretrieve(URLS["w2"], tgz)
    record(tgz); out = os.path.join(RAW, "speech_commands_v0.02")
    if not os.path.isdir(out):
        os.makedirs(out); tarfile.open(tgz).extractall(out)
    print("W2 data ready in", out, "-> python -m naef.models.w2_audio --root", out)

def w1():
    from huggingface_hub import snapshot_download
    p = snapshot_download(repo_id="mohanty/PlantVillage", repo_type="dataset", local_dir=os.path.join(RAW, "plantvillage"))
    print("W1 data in", p, "-> arrange as train/ and test/ ImageFolders, then python -m naef.models.w1_image --root ...")

if __name__ == "__main__":
    t = sys.argv[1] if len(sys.argv) > 1 else "w3"
    {"w1": w1, "w2": w2, "w3": w3}[t]() if t in ("w1", "w2", "w3") else sys.exit(__doc__)
