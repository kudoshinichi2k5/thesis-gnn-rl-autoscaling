# Dataset dùng chung

**Giới hạn lineage D0/D1/R31:** D0 `raw/` có 32 run và aggregate Locust/Jaeger nhưng không có log HTTP operation start/end hay `in_flight.csv` từng run. D1 TRAIN/VALID/CONTROL có contract và provenance riêng; [R35 source map](../research/r35_env_targeted_gap_handoff/SOURCE_MAP.md) ghi 178 command D1, còn [bảng coverage](../research/r35_env_targeted_gap_handoff/COVERAGE.csv) chỉ trình bày UP+1/DOWN-1 cho 10 service. Collector lịch sử chỉ đọc Deployment, không ghi Pod termination. R31 raw evidence nằm trong [thư mục campaign](../research/r31_env_metrics_campaign/CAMPAIGN_STATUS.md) và giữ nguyên trạng thái FAILED. Xem [R34](../research/r34_observability_contract/MEASUREMENT_CONTRACT.md) trước khi dùng sampled Jaeger throughput như demand quan sát được.

Tài liệu này mô tả bộ dữ liệu D0 trong `dataset/raw/` và frozen split `dataset/splits.json` dùng cho các thí nghiệm forecast ban đầu. Các campaign D1/D3 có provenance và phân chia riêng; không giả định chúng dùng chung split D0. Xem [research](../research/README.md) và manifest của từng campaign.

```text
dataset/
├── raw/                         # bắt buộc Git track và push
│   ├── mmpp/run_01..run_08/
│   ├── nhpp/run_01..run_08/
│   ├── onoff/run_01..run_08/
│   └── pareto/run_01..run_08/
├── processed/                   # derived cache, bị ignore
│   ├── gatgru/
│   └── lstm/
├── splits.json                  # frozen mapping 24 train / 4 val / 4 test
├── DATASET.md
└── DATASET_GUIDE.md
```

`raw/` hiện có 448 file, khoảng 88,76 MiB; file lớn nhất khoảng 1,54 MiB. Không thêm `dataset/raw/` vào `.gitignore`.

`processed/` không phải dataset thứ hai. Đây là cache dẫn xuất theo pipeline/model, gồm `runs_raw.npz`, window cache, scaler baseline và các file tiện cho offline analysis. Thành viên RL online không cần toàn bộ cache này; RL offline có thể nhận cache qua release/storage riêng hoặc dựng lại từ raw data.

## Run ID namespace

Các split và artifact sử dụng run ID ổn định dạng:

```text
math-load-testing/<scenario>/run_XX
```

`math-load-testing` là namespace định danh, không phải đường dẫn thư mục. Preprocessing giữ nguyên namespace này để dataset fingerprint, split fingerprint và checkpoint contract nhất quán. Vị trí vật lý của raw run luôn là `dataset/raw/<scenario>/run_XX/`.

## Nguồn liên quan

- Sinh tải và thu raw telemetry: [`../load-testing/`](../load-testing/README.md).
- Notebook preprocessing/analysis: [`../notebooks/`](../notebooks/README.md).
- Feature và model contract: [`../configs/`](../configs/).
- Model output: [`../artifacts/`](../artifacts/README.md).

