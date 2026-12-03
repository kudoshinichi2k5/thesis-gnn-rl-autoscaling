# Actual project layout for R31

Two filesystem roots were inventoried independently. This is a location map, not a claim that Kaggle source lives in the repository.

## Repository: D:\School\HK7\thesis-gnn-rl-autoscaling

```text
D:\School\HK7\thesis-gnn-rl-autoscaling
├── notebooks\rl/
├── modeling-common/
├── configs\gatgru/
├── load-testing/
├── E24_PHYSICAL_PREFLIGHT_RESULTS\SOURCE/
├── research\r30_physical_qualification/
├── research\ppo105d_v2/
├── dataset/
├── artifacts/
├── k8s-manifests\online-boutique/
├── cluster-setup/
├── monitoring-stack/
├── terraform-openstack/
├── research\r31_env_training_handoff/
```

| Repository path | Exists | Function |
|---|---|---|
| `D:\School\HK7\thesis-gnn-rl-autoscaling\notebooks\rl` | YES | repository PPO notebooks and earlier source; E74-E77 Kaggle originals are in Downloads |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\modeling-common` | YES | environment components, queue, QoS, lifecycle, observation, reward and GAT-GRU interfaces |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\configs\gatgru` | YES | graph and feature contracts |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\load-testing` | YES | native arrival models, Locust driver, collectors and workload measurement contract |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\E24_PHYSICAL_PREFLIGHT_RESULTS\SOURCE` | YES | E24 measurement and Kubernetes campaign primitives |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\research\r30_physical_qualification` | YES | Q0.25 evidence, full-Pod accounting and R31 local contract revision |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\research\ppo105d_v2` | YES | legacy PPO105D auxiliary sources and scientific gates |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\dataset` | YES | raw and split data; inventory only, not repackaged |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\artifacts` | YES | checkpoints, results and archived handoffs; inventory only |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\k8s-manifests\online-boutique` | YES | Helm application deployment templates and resource values |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\cluster-setup` | YES | K3s/Istio setup scripts and generated node IP file |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\monitoring-stack` | YES | Prometheus and Grafana deployment configuration |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\terraform-openstack` | YES | OpenStack infrastructure source; state and secrets excluded |
| `D:\School\HK7\thesis-gnn-rl-autoscaling\research\r31_env_training_handoff` | YES | this handoff builder |

## Downloads: C:\Users\pc\Downloads

```text
C:\Users\pc\Downloads
├── E74_OVERNIGHT_GAE_MATCHED_MULTISEED_COMPACT.ipynb
├── E75_SERVICE_AWARE_RELATIONAL_PRESSURE_COMPACT.ipynb
├── E75_D1_STOCHASTIC_EVAL_{COMPACT,ONLY}.ipynb
├── E76_LATE_MINIBATCH_FRESH_PPO_COMPACT.ipynb
├── E77_MATCHED_UPDATE_FRESH_PPO_COMPACT.ipynb
├── results (65).zip  [E74 worker and results]
├── results (66).zip  [E75 training source and results]
├── results (67).zip  [E75 stochastic diagnostic]
├── results (68).zip  [E76 training source and results]
├── results (69).zip  [NOT_FOUND: no E77 result ZIP found]
├── KLTN_MASTER_R30.md
├── R30_Q025_EXECUTION_EVIDENCE.zip
└── R31_ENV_TRAINING_HANDOFF.zip
```

Downloads also contains earlier numbered `results (1)` through `(64)` ZIPs and many earlier PPO notebooks. They are historical archives, not copied into this handoff.

## Source location and custody

| Study | Notebook path | Result archive | Extracted source in this handoff |
|---|---|---|---|
| E74 | `C:\Users\pc\Downloads\E74_OVERNIGHT_GAE_MATCHED_MULTISEED_COMPACT.ipynb` | `results (65).zip` | `downloads_result_source/results_65/worker.py` |
| E75 relational | `C:\Users\pc\Downloads\E75_SERVICE_AWARE_RELATIONAL_PRESSURE_COMPACT.ipynb` | `results (66).zip` | `downloads_result_source/results_66/executed_notebook_cells.py` |
| E75 stochastic evaluation | `C:\Users\pc\Downloads\E75_D1_STOCHASTIC_EVAL_COMPACT.ipynb` | `results (67).zip` | `selected diagnostic contracts; notebook contains embedded policy weights and is inventoried` |
| E76 | `C:\Users\pc\Downloads\E76_LATE_MINIBATCH_FRESH_PPO_COMPACT.ipynb` | `results (68).zip` | `downloads_result_source/results_68/executed_notebook_cells.py` |
| E77 | `C:\Users\pc\Downloads\E77_MATCHED_UPDATE_FRESH_PPO_COMPACT.ipynb` | `NOT_FOUND in Downloads/repo root` | `downloads_result_source/E77_extracted_notebook_code_cells.py.txt` |

All source copied from Downloads retains its original byte hash in `FILE_SHA256.json`. `ZIP_RESULT_SOURCE_MAP.json` gives the exact archive member. E77 extracted code is a text review copy of notebook cells, not an independently executed result.

## Missing and intentionally omitted

- E77 result ZIP: **NOT_FOUND** after checking `results (69).zip` and `E77*RESULT*.zip` in both Downloads and repository root. No source/result was synthesized.
- Required Kaggle `d1_train_only_v6_replay`: **NOT_FOUND locally** in Downloads and `research/kaggle_packages`; the existing v5 package is not substituted.
- Raw datasets, model binaries, nested results archives and sealed TEST payloads are not included. Their paths and hashes where inspected are in `ARTIFACT_INVENTORY.json` and `EXTERNAL_LARGE_ARTIFACT_INVENTORY.json`.
- Q0.25 remains SAFETY_CENSORED / NO-GO; the original R30 evidence ZIP is inventoried, not copied.
