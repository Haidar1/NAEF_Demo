# Stage 3: datasets and models

## Status per workload
| Workload | Data | Model | Run here? | Result |
|---|---|---|---|---|
| W3 text | NaijaSenti Hausa (GitHub) | embedding-bag + hashed bigrams, NumPy training, ONNX | **Yes, real** | full 70.07% test accuracy (macro-F1 0.699); INT8 70.11%; drop -0.04 pp; gate PASS; 3.25 MB -> 0.81 MB |
| W2 audio | Speech Commands v0.02 | DS-CNN, PyTorch | No (host blocked, no torch) | code written, compiles; feature extractor tested |
| W1 image | PlantVillage | MobileNetV2 fine-tune, PyTorch | No (host blocked, no torch) | code written, compiles; static INT8 path tested on a tiny conv model |

## Run on your machine
```bash
pip install -e ".[dev,ml,train]"
# W3 (about 20 s on 1 CPU)
python -m naef.models.w3_text
# W2: download and extract speech_commands_v0.02.tar.gz first
python -m naef.models.w2_audio --root /path/to/speech_commands_v0.02 --epochs 15
# W1: ImageFolder with train/ and test/ (leaf-grouped split from mohanty/PlantVillage)
python -m naef.models.w1_image --root /path/to/plantvillage --epochs 3 --size 128
# benchmark full vs INT8 on the CPU you will serve from, then register
python -m naef.models.bench --full data/models/w3/w3_full.onnx --int8 data/models/w3/w3_int8.onnx --inputs data/models/w3/test_ids.npy
python -m naef.models.registry --meta data/models/w3/meta.json --out db/seed_models_w3.sql
```
Each run writes `meta.json` with file hashes, seed, data hashes, versions and accuracy; the registry turns it into SQL.

## Decisions and deviations
- **Gate:** INT8 may lose at most 1 percentage point (absolute) against full. The proposal does not say absolute or relative.
- **W1:** 128 px input (not 224) to keep CPU serving cheap; leaf-grouped splits to avoid leakage. PlantVillage photos are lab images, so accuracy will not transfer to field photos.
- **W2:** 10 keywords + "unknown"; no "silence" class.
- **W3:** a compact baseline, not state of the art (published Hausa results use large pretrained models). It is a serving workload; its accuracy only needs to be comparable across configurations.
- **Engine:** ONNX Runtime, 1 thread, same engine for both variants.
