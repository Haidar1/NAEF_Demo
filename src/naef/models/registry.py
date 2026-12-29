"""Turn a model meta.json into SQL for datasets / dataset_versions / models / model_versions."""
import argparse, hashlib, json

DATASETS = {
    "W1": ("PlantVillage", "https://www.tensorflow.org/datasets/catalog/plant_village", "see source; confirm before use", "W1"),
    "W2": ("SpeechCommands-v0.02", "https://arxiv.org/abs/1804.03209", "CC BY 4.0 (confirm)", "W2"),
    "W3": ("NaijaSenti-Hausa", "https://github.com/hausanlp/NaijaSenti", "CC BY 4.0 (GitHub README) / CC BY-NC-SA 4.0 (HF card); assume non-commercial", "W3"),
}
N_SAMPLES = {"W3": 22152}   # 14172 + 2677 + 5303, verified from the downloaded splits
ARCH = {"W1": "MobileNetV2 (fine-tuned)", "W2": "DS-CNN", "W3": "Embedding-bag (hashed bigrams) + linear"}

def q(s):
    return "'" + str(s).replace("'", "''") + "'"

def meta_to_sql(meta):
    w = meta["workload"]; name, url, lic, _ = DATASETS[w]
    dv = hashlib.sha256("".join(sorted(meta["data_sha256"].values())).encode()).hexdigest()
    mname = f"{w.lower()}-{ARCH[w].split()[0].lower()}"
    L = ["BEGIN;",
         f"INSERT INTO datasets(name,workload,source_url,licence) VALUES ({q(name)},{q(w)},{q(url)},{q(lic)}) ON CONFLICT (name) DO NOTHING;",
         f"INSERT INTO dataset_versions(dataset_id,version,sha256,n_samples) SELECT dataset_id,{q(dv[:12])},{q(dv)},{N_SAMPLES.get(w,'NULL')} FROM datasets WHERE name={q(name)} ON CONFLICT (dataset_id,version) DO NOTHING;",
         f"INSERT INTO models(name,workload,architecture) VALUES ({q(mname)},{q(w)},{q(ARCH[w])}) ON CONFLICT (name) DO NOTHING;"]
    for variant in ("full", "int8"):
        f, acc = meta["files"][variant], meta["test"][variant]["accuracy"]
        L.append("INSERT INTO model_versions(model_id,variant,dataset_version_id,engine,file_sha256,accuracy,train_seed) "
                 f"SELECT m.model_id,{q(variant)},v.dataset_version_id,'onnxruntime',{q(f['sha256'])},{acc:.5f},{meta['seed']} "
                 f"FROM models m, dataset_versions v JOIN datasets d USING(dataset_id) WHERE m.name={q(mname)} AND d.name={q(name)} AND v.version={q(dv[:12])} "
                 "ON CONFLICT (model_id,variant,file_sha256) DO NOTHING;")
    L.append("COMMIT;")
    return "\n".join(L) + "\n"

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--meta", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(); open(a.out, "w").write(meta_to_sql(json.load(open(a.meta))))
