# Dataset and model register

| Workload | Resource | Source | Status | Notes |
|---|---|---|---|---|
| W1 | PlantVillage | TFDS `plant_village` (54,303 images, 38 classes, ~828 MiB download); Hugging Face `mohanty/PlantVillage` (leaf-grouped 80/20 splits); Mendeley `https://data.mendeley.com/datasets/tywbtsjrjv/1` | verified in search (Stage analysis) | Licence not yet confirmed. Lab-condition images. |
| W1 | MobileNetV2 | ImageNet-pretrained weights, fine-tune locally | to verify | Same provenance for full and INT8. |
| W2 | Speech Commands v0.02 | `download.tensorflow.org/data/speech_commands_v0.02.tar.gz`; Warden 2018 arXiv:1804.03209 | NOT verified live | Size, count, licence from memory; verify in Stage 3. |
| W2 | DS-CNN KWS | ARM ML-KWS-for-MCU (GitHub) | NOT verified | Check licence, maintenance. |
| W3 | NaijaSenti (Hausa, Pidgin) | HF `HausaNLP/NaijaSenti-Twitter`; GitHub `hausanlp/NaijaSenti` (`data/annotated_tweets/hau/{train,dev,test}.tsv`) | downloaded and used in Stage 3 (Hausa: 14,172 / 2,677 / 5,303; balanced 3 classes) | Hausa train 14,172; Pidgin 5,121; labels pos/neg/neutral. Licence conflict: HF CC BY-NC-SA 4.0 vs GitHub CC BY 4.0; assume stricter. |
| W3 | AfriSenti | `github.com/afrisenti-semeval/afrisent-semeval-2023` | verified in search | Fallback superset. |
