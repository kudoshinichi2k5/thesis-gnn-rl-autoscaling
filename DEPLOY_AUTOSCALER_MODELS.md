# Triển khai autoscaler GAT-GRU + PPO lên cụm K3s

Tài liệu hướng dẫn triển khai controller autoscaler lên cụm K3s chạy Online Boutique để **thu dữ liệu đối chứng** giữa HPA và hai nhánh PPO E89 trên cùng trace (mục 10), rồi **gỡ sạch** về đúng trạng thái trước khi triển khai (mục 11).

Mô hình triển khai: **PPO E89** (MaskablePPO, seed 2027, 491.520 bước, `notebooks/rl/KLTN_R57_2_E89_SINGLE_MODEL_SEED2027_KAGGLE.ipynb`), hai nhánh dùng chung một controller:

| Nhánh | Mode | Checkpoint | Quyết định dựa trên |
|---|---|---|---|
| `e89-gatgru` | `gatgru-ppo` | `artifacts/rl/e89/ppo_e89_gat_gru_seed2027_step491520.zip` | Số đo hiện tại, lịch sử 3 phút và dự báo **GAT-GRU fine-tune** (khởi tạo từ v05 seed 4) +30 s/+60 s |
| `e89-reactive` | `reactive-ppo` | `artifacts/rl/e89/ppo_e89_reactive_seed2027_step491520.zip` | Số đo hiện tại và lịch sử 3 phút; **không dự báo** (40 slot dự báo = 0, GAT-GRU không được gọi) |

PPO E80 không còn dùng (checkpoint, notebook và phiên `evaluation/results/session-v1-20261210/` được giữ lại để đối chiếu).

> **Trạng thái.** Test offline (Bước 4.1) đạt trên máy Windows của nhóm với cả hai nhánh; phải đạt lại trên máy build trước khi build image. Giới hạn khi chạy trên cụm: mục 0.3. Notebook E89 tự kết luận `deployable=False`.

**Vòng đời:**

```text
snapshot (2) → cài (3–8, controller 0 replica) → đối chứng HPA, E89 GAT-GRU, E89 reactive trên cùng trace (10) → gỡ sạch về snapshot (11)
```

Không có bước chạy thử `shadow`: controller chỉ chạy trong phiên đối chứng, do `set-context.sh gatgru|reactive` bật lên. Lỗi gói model, self-test hoặc mode/nhánh làm pod không Ready và `set-context.sh` dừng **trước khi phát tải**.

## Nguyên tắc

1. **HPA mặc định tắt.** HPA chỉ được bật trong **phiên HPA của đối chứng** (mục 10) để làm mốc so sánh, và được tắt lại khi đối chứng kết thúc.
2. **Không dùng HPA làm dự phòng.** Khi autoscaler chạy, không có HPA nào hoạt động; thiếu dữ liệu thì controller giữ nguyên replica (mục 0.4). Controller không có quyền tạo HPA (RBAC); script không tự bật HPA khi lỗi.
3. **Gỡ sạch được.** Snapshot được chụp trước mọi thay đổi và **giữ trên `node-app` cho tới hết Bước 11** (kèm bản dự phòng trên máy build). Khi gỡ, cụm được đưa về đúng snapshot (HPA, số replica) và đối chiếu lại (mục 11).
4. **Repo chỉ nằm trên máy build.** Các node không `git clone`/`git pull`; chỉ nhận những thư mục cần thiết. Kết quả sinh ra trên node được chuyển về repo.
5. **Không sửa `cluster-setup/`** (thuộc thành viên khác). Mọi thứ mới nằm trong [`autoscaler/`](autoscaler/), [`evaluation/`](evaluation/) và namespace `autoscaler`.
6. **Quyền:** chỉ SSH vào từng node. Mọi lệnh `kubectl` chạy trên `node-app` qua `sudo k3s kubectl`.

## Máy và vai trò

Mọi máy đều là **Ubuntu 22.04** (`python3` mặc định là 3.10). Nhãn ở đầu mỗi khối lệnh cho biết nơi chạy:

| Nhãn | Máy | Vai trò | Python |
|---|---|---|---|
| `[build]` | Máy build (Ubuntu Server, có Docker, chứa repo) | Tạo model, test offline, build image, chép `evaluation/` lên loadgen, chạy notebook đánh giá đối chứng | **3.12** trong `.venv` (Bước 1.1) |
| `[app]` | `node-app` (control-plane K3s) | Chạy `kubectl`, chứa image và pod controller | `python3` 3.10 có sẵn (chỉ dùng thư viện chuẩn); controller chạy 3.12 **trong image** |
| `[loadgen]` | `node-loadgen` | Phát tải bằng Locust, ghi từng request, xuất số pod | `python3` 3.10 kèm gói `python3-venv` |
| `[obs]` | `node-observability` | Prometheus, Jaeger | không dùng |

Không cài Python 3.12 lên các node.

### Chép file lên node và chuyển kết quả về repo

| Node | Nhận từ máy build | Kết quả sinh ra trên node | Đích trong repo |
|---|---|---|---|
| `node-app` | `autoscaler/scripts/` → `~/autoscaler-scripts/` (Bước 1.3) | `~/snapshots/pre-autoscaler-<thời_điểm>/` | `snapshots/` (chỉ chuyển **sau Bước 11**) |
| | `bundle/` → `~/autoscaler-bundle/` (Bước 5, 9) | `~/evaluation-evidence/<tag>/<bộ_điều_khiển>/` | `evaluation/results/<tag>/evidence/` |
| | `k8s-manifests/hpa/hpa-online-boutique.yaml` (đổi `maxReplicas` thành 15) → `~/evaluation-hpa-baseline.yaml` (Bước 10.1) | | |
| `node-loadgen` | `~/load-testing/node-ips.env` có sẵn từ lúc thu dataset (`FRONTEND_URL`, `NODE_OBSERVABILITY_FIXED_IP`) | | |
| | `evaluation/` → `~/evaluation/` (Bước 10.1) | `~/evaluation-results/<tag>/<bộ_điều_khiển>/` | `evaluation/results/<tag>/` |
| | `autoscaler/scripts/` → `~/autoscaler-scripts/` (Bước 1.3, cho `preflight.sh`) | `~/evaluation-logs/` (log mỗi phiên), `~/evaluation-venv/` (venv Locust) | không cần |
| `node-observability` | không cần | | |

Quy tắc:

- **Chép lại một thư mục:** xóa thư mục đích trên node trước rồi mới `scp -r`. Nếu thư mục đích đã tồn tại, `scp -r` chép lồng vào trong (ví dụ `~/autoscaler-scripts/scripts/`) và node vẫn chạy bản cũ.
- **Chép script từ máy build Linux, không chép từ máy Windows** (lỗi CRLF, mục 12). Repo có `.gitattributes` buộc `*.sh` và `Dockerfile` dùng LF.
- **Chuyển kết quả về repo** bằng `rsync --remove-source-files`, sau đó xóa thư mục rỗng trên node (Bước 10.4).
- **Snapshot ở lại `node-app`** cho tới hết Bước 11, vì các bước khôi phục đọc snapshot trên node. Trước đó chỉ sao chép về máy build để dự phòng; nếu bản trên node mất, chép bản dự phòng về lại `~/snapshots/`.
- **Giữ `bundle/` trên máy build** cho tới hết Bước 11: file `.tar` của image dùng để import lại nếu containerd trên `node-app` mất image (mục 12).
- **Mỗi lần đối chứng có một `<tag>` riêng** (ví dụ `session-v2-<ngày>`). Chỉ chuyển kết quả của một tag khi cả ba phiên đã chạy xong.

## Tổng quan quy trình

| Bước | Nơi chạy | Thay đổi cụm | Nội dung |
|---|---|---|---|
| [0](#0-phạm-vi-giới-hạn-replica-và-đối-chiếu-với-huấn-luyện) | | Không | Phạm vi, giới hạn replica, đối chiếu huấn luyện ↔ triển khai |
| [1](#1-chuẩn-bị) | build, app, loadgen | Không | Chuẩn bị máy build, chép script lên node, kiểm tra |
| [2](#2-snapshot-cụm) | app | Không | Chụp trạng thái ban đầu (HPA tắt) |
| [3](#3-chuẩn-bị-gói-model) | build | Không | Xác định file model đưa lên cụm, đóng gói GAT-GRU và PPO E89 (hai nhánh) |
| [4](#4-test-offline-build-image-và-đóng-gói) | build | Không | Test offline, build image, đóng gói |
| [5](#5-chuyển-bundle-lên-node-app-và-import-image) | build, app | Có (image) | Chép bundle, import image vào containerd |
| [6](#6-tạo-namespace-rbac-cấu-hình) | app | Có | Namespace, RBAC, ConfigMap, PVC |
| [7](#7-nạp-model-vào-pvc) | app | Có | Nạp model vào PVC |
| [8](#8-cài-deployment-controller-0-replica) | app | Có (Deployment 0 replica, chưa có pod) | Cài Deployment controller, chưa chạy |
| [9](#9-thay-phiên-bản-ppo) | build, app | Có | Thay phiên bản PPO |
| [10](#10-đối-chứng-hpa-e89-gat-gru-và-e89-reactive-trên-cùng-trace) | app, loadgen, build | **Có: bật/tắt HPA, bật controller, đổi replica** | Phiên HPA, E89 GAT-GRU, E89 reactive trên cùng trace (sinh tải, lưu kết quả trên loadgen); chuyển kết quả về máy build; notebook đánh giá |
| [11](#11-gỡ-sạch) | app, build | Có (gỡ) | Về đúng snapshot, gỡ autoscaler, đối chiếu |
| [12](#12-lỗi-thường-gặp) | | | Lỗi thường gặp |

Mỗi bước có **Kiểm tra trước**. Nếu kiểm tra FAIL thì sửa rồi mới chạy lệnh.

## 0. Phạm vi, giới hạn replica và đối chiếu với huấn luyện

### 0.1 Phạm vi và giới hạn replica

| Mục | Giá trị |
|---|---|
| Service được scale (10) | `frontend, cartservice, checkoutservice, currencyservice, productcatalogservice, recommendationservice, adservice, emailservice, paymentservice, shippingservice` |
| Cố định | `redis-cart` (Redis đơn; thêm replica sẽ tách dữ liệu giỏ hàng) |
| Replica mỗi service | 1 đến 15 (cùng khoảng với HPA baseline) |
| Chế độ controller | `gatgru-ppo` (nhánh GAT-GRU: dự báo, quyết định, scale) · `reactive-ppo` (nhánh reactive: quyết định không dự báo, scale) · `shadow` (chỉ ghi log; giá trị mặc định an toàn của ConfigMap, không dùng trong quy trình) |

### 0.2 Đối chiếu huấn luyện ↔ triển khai

Controller phải đưa vào mô hình đúng loại dữ liệu mà mô hình đã học. Mỗi thành phần dưới đây có một cơ chế bảo đảm khớp; lệch thì pod không khởi động, hoặc test offline (Bước 4.1) FAIL.

| Thành phần | Lúc huấn luyện | Trên cụm | Cơ chế bảo đảm khớp |
|---|---|---|---|
| Telemetry → feature GAT-GRU | Dataset D0: `load-testing/collect_metrics.py` → `forecast_data.build_run_arrays` (bin 10 s, CPU `rate` 40 s, `rps_in` = số span server Jaeger, bỏ 6 bước warm-up, ffill nhân quả) | `monitor.py`, `features.py` gọi **chính** các hàm đó, đi qua cùng định dạng CSV; chỉ dùng bin đã kết thúc ít nhất 20 s | Test 4.1: feature online khớp tuyệt đối `runs_raw.npz` |
| Lấy mẫu Jaeger | 10 % (`load-testing/README.md`); `rps_in` là số span **đã lấy mẫu** | Phải giữ 10 % | Không tự kiểm: báo người phụ trách cụm nếu đổi sampling |
| GAT-GRU | `final_gatgru_finetuned.pt`, scaler D0 nằm trong checkpoint | Cùng file, nạp `strict=True` qua `gatgru_inference.py` | `SHA256SUMS`, self-test `reference_output.npz` (Bước 3.2) |
| Observation 226 chiều | Cell `reference_functions.py` của notebook E89: 105 slot (60 theo service, 5 toàn cục, 40 dự báo +30 s/+60 s) biến đổi `sign·log1p(\|x\|/obs_scale_105)`, 120 slot lịch sử CPU/RPS (6 khối 30 s), 1 slot `log1p(p95_client/1623,16 ms)`. 40 slot dự báo theo nhánh: **GAT-GRU** trừ khối lịch sử 30 s mới nhất (`forecast_innovation.encode`, có thể âm); **reactive** bằng 0 (`matched_observation.observation_226`) | `env.py` `ObservationBuilder` cài lại đúng các hàm đó, chọn cách điền theo `forecast_representation` của hợp đồng | Test 4.1 chạy nguyên văn ba cell notebook và so từng phần tử cho cả hai nhánh; `validate_contract` kiểm số chiều, thang, thứ tự service, cấu trúc lịch sử, nhánh |
| Mặt nạ action | `build_action_mask` với `POD_BUDGET = None` (không có trần tổng): DOWN/UP chỉ khi `desired = ready = physical` và hết cooldown; DOWN cần replica > 1 | Như notebook, không có trần tổng; thêm UP cần replica < 15 | Test 4.1 so mặt nạ với notebook |
| Trạng thái replica | `desired`, `ready`, `physical` của simulator | `spec.replicas`, `status.readyReplicas`, `status.replicas` (không nhỏ hơn ready) | |
| CPU request | 0,15 core (emailservice 0,10; redis-cart 0,07); observation chia CPU cho request | Đọc từ container ứng dụng của Deployment | Khác hợp đồng thì `hold` (mục 0.4) |
| Policy | MaskablePPO, lớp `ServiceSharedMaskablePolicy` (giống hệt E80), đánh giá `deterministic=True`. Checkpoint lưu bằng Python 3.13, torch 2.11 | `structured_actor.py` chép nguyên văn từ notebook (trong image); không gian quan sát/action dựng lại từ hợp đồng của nhánh, chỉ nạp trọng số (strict); `predict(deterministic=True)` | Self-test `reference_policy.npz` (Bước 3.3); `package_ppo.py` kiểm checkpoint đúng nhánh |
| Action | `Discrete(21)`: 0 = HOLD, `1+2j` = DOWN, `2+2j` = UP service j theo `scaled_services` của hợp đồng; mỗi quyết định đổi tối đa một service ±1 | Giải mã theo hợp đồng, PATCH `deployments/scale` | Test 4.1 |
| Chu kỳ | Quyết định 30 s (`CONTROL_SECONDS`), cooldown 90 s mỗi service | `decision_period_sec` của ConfigMap phải bằng hợp đồng; cooldown lấy từ hợp đồng, khôi phục từ Decision Log khi pod khởi động lại | Controller từ chối khởi động nếu lệch |
| Trạng thái đầu | Mỗi episode có 180 s lịch sử trước quyết định đầu; một chế độ khởi đầu là mọi service 1 replica | `set-context.sh` đưa mọi service về 1 replica rồi chờ 200 s trước khi phát tải | |
| Phiên bản GAT-GRU trong PPO | Nhánh GAT-GRU: `gatgru_model_version = gatgru_d1_finetuned_v05_seed4`; notebook E89 nạp GAT-GRU có sha256 `7ea7cab1…`, **trùng** file `artifacts/gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt` | `model_version` của gói GAT-GRU (nhánh reactive không kiểm, không dùng) | Controller từ chối khởi động nếu lệch |
| Mode ↔ nhánh | | `gatgru-ppo` cần gói nhánh GAT-GRU, `reactive-ppo` cần gói nhánh reactive | Controller từ chối khởi động nếu lệch |

Hợp đồng nằm trong [`observation_contract.json`](autoscaler/rl/observation_contract.json): phần chung (`contract_id: ppo_e89_obs226_discrete21`) và mục `arms` cho hai nhánh (`ppo_e89_gatgru_obs226_discrete21`, `ppo_e89_reactive_obs226_discrete21`). Thang `obs_scale_105`, `deadline_ms` (1623,16 ms) và CPU request lấy từ `reduced_calibration.json`/`resource_config_snapshot.json` mà notebook E89 yêu cầu (sha256 `4e627cee…`, `0efd6d08…`), trùng từng byte với bản nhúng trong notebook E80.

### 0.3 Khác biệt còn lại giữa huấn luyện và cụm

Các khác biệt sau không loại bỏ được bằng code của controller. Chạy E89 trên cụm vì vậy là **kiểm tra chuyển giao mô phỏng → cụm** và chứng minh đường ống điều khiển, không phải xác nhận chính sách đã sẵn sàng vận hành; notebook E89 tự kết luận `scientific_go=False`, `deployable=False`, `automatic_promotion=False`.

- **Nguồn telemetry:** E89 (cả hai nhánh) học hoàn toàn trong mô phỏng E78; feature là cảm biến mô phỏng (hàm `sensors` hiệu chỉnh từ D1 TRAIN), không phải Prometheus/Jaeger thật. Test 4.1 chứng minh cùng phép biến đổi, không chứng minh cùng phân phối dữ liệu.
- **p95 phía client:** mô phỏng dùng trung bình 3 bin 10 s của proxy p95; cụm dùng `histogram_quantile(0.95)` Istio tại sidecar frontend (`reporter="destination"`), cửa sổ 30 s.
- **Độ trễ quan sát:** trong mô phỏng, bin mới nhất kết thúc đúng lúc quyết định. Trên cụm, bin mới nhất kết thúc 20–30 s trước lúc quyết định (`ingest_lag_sec` 20 s, chờ span Jaeger), nên slot dự báo +30 s/+60 s ứng với khoảng +0–10 s/+30–40 s tính từ lúc quyết định. Span đến trễ hơn 20 s không được đếm online, trong khi dataset thu Jaeger sau khi run kết thúc.
- **Trần replica:** E89 huấn luyện không có trần (`POD_BUDGET = None`, `SIM_MAX_PER_SERVICE = None`). Khi triển khai chỉ thêm trần 15 mỗi service, nên E89 chưa gặp trạng thái bị chặn này. Mô phỏng cũng không có giới hạn sức chứa của cụm: trên cụm, nếu hết chỗ thì pod mới `Pending`, service đó có `ready < desired` nên mặt nạ khóa cả UP lẫn DOWN của service đó cho tới khi pod Ready.
- **Chất lượng dự báo (nhánh GAT-GRU):** GAT-GRU được fine-tune trên chính 11 run D1 TRAIN dùng để hiệu chỉnh và đánh giá development của E89, nên dự báo trong lúc huấn luyện chính xác hơn trên cụm. Nhánh reactive không chịu ảnh hưởng này, nên chênh lệch giữa hai nhánh trên cụm còn gồm cả phần sai số dự báo online.
- **Ngưỡng SLO:** hàm thưởng E89 dùng 500 ms; đối chứng trên cụm (mục 10) cũng dùng SLO p95 = 500 ms, nhưng đo phía client (Locust) chứ không phải proxy p95 của mô phỏng.
- **Bằng chứng huấn luyện nhánh reactive:** notebook E89 trong repo khóa chỉ chạy nhánh predictive; notebook và `status.json` của lần huấn luyện nhánh reactive chưa có trong repo. `package_ppo.py` kiểm gián tiếp: seed 2027, 491.520 bước, cận dưới không gian quan sát, và mô-men Adam ở 40 cột dự báo bằng 0 tuyệt đối (đầu vào luôn 0 khi huấn luyện). Chưa chứng minh được cùng reward/siêu tham số ngoài các giá trị này.

### 0.4 Khi nào controller giữ nguyên replica (`hold`)

Action 0, PPO không được gọi, khi: lỗi Monitor/Analyze; mất Prometheus; mất Jaeger 3 chu kỳ liên tiếp; không có p95 Istio của frontend; chưa đủ cửa sổ 18 bước; chưa có dự báo (chỉ nhánh GAT-GRU); CPU request của container ứng dụng khác hợp đồng. Hai nhánh dùng chung các lý do này, nên điều kiện giữ nguyên replica như nhau. Ngoài các trường hợp này, mọi thay đổi replica do PPO quyết định trong phạm vi mặt nạ. Lỗi gói model, hợp đồng hoặc self-test làm pod khởi động thất bại.

### 0.5 Các file

```text
autoscaler/
├── Dockerfile                       # build từ thư mục gốc repo
├── requirements-controller.txt      # thư viện của image
├── controller/                      # vòng lặp MAPE-K: monitor, features, analyze, env, plan, execute, telemetry, main
├── tests/test_controller_offline.py # test không cần cụm (Bước 4.1)
├── deploy/                          # namespace, rbac, configmap-policy, pvc, deployment (.yaml)
├── rl/                              # observation_contract.json (hợp đồng E89: phần chung + 2 nhánh), structured_actor.py (lớp policy)
└── scripts/
    ├── package_gatgru.py, package_ppo.py  # [build] đóng gói GAT-GRU fine-tune và PPO E89 hai nhánh (Bước 3)
    ├── preflight.sh                 # [build|app|loadgen] kiểm tra trạng thái, chỉ đọc
    ├── snapshot.sh                  # [app] chụp trạng thái ban đầu
    ├── set-context.sh               # [app] chuyển ngữ cảnh: hpa | gatgru | reactive | off | restore
    ├── collect-evidence.sh          # [app] thu bằng chứng controller đã chạy và đã scale
    └── teardown.sh, verify-clean.sh # [app] gỡ, đối chiếu với snapshot

evaluation/                          # đối chứng HPA, E89 GAT-GRU, E89 reactive (mục 10), tách khỏi load-testing/
├── session-v1.json                  # cấu hình phiên: pha, seed, SLO 500 ms, cửa sổ 30 s
├── arrival_models.py, scenarios/    # bản sao mô hình NHPP, MMPP từ load-testing/
├── session_trace.py                 # dựng trace gộp P0 → NHPP → MMPP → P4
├── locustfile.py                    # [loadgen] driver luồng mở, ghi từng request
├── export_instances.py              # [loadgen] số pod Ready/desired theo thời gian (Prometheus)
├── run-session.sh                   # [loadgen] chạy một phiên: kiểm tra trạng thái cụm, phát trace, xuất số pod (Bước 10.2)
├── evaluate.ipynb                   # [build] tính chỉ số + vẽ timeline.png (Bước 10.5)
└── test_evaluation.py               # [build] test offline (Bước 10.1)
```

## 1. Chuẩn bị

### 1.1 `[build]` Chuẩn bị máy build (một lần)

**Kiểm tra trước:** `df -h /` còn trống **ít nhất 8 GB**: venv khoảng 2 GB, image Docker khoảng 1,5 GB, file `.tar` của image khoảng 1,5 GB, cộng cache khi build. Nếu thiếu, xem dòng "hết dung lượng" ở mục 12.

```bash
sudo apt-get update && sudo apt-get install -y git rsync software-properties-common
# Python 3.12: runtime đã kiểm chứng trong handoff_manifest.json, cùng bản với image controller.
# Ubuntu 22.04 chỉ có 3.10 nên cài 3.12 từ PPA deadsnakes (cài song song, không thay python3 của hệ thống).
sudo add-apt-repository -y ppa:deadsnakes/ppa && sudo apt-get update
sudo apt-get install -y python3.12 python3.12-venv python3.12-dev
sudo usermod -aG docker "$USER"            # rồi đăng xuất/đăng nhập lại SSH

git clone <URL repo> thesis-gnn-rl-autoscaling && cd thesis-gnn-rl-autoscaling
git checkout <nhánh có autoscaler/, artifacts/gatgru/v05_selected_features_final và artifacts/gatgru/d1_finetuned_candidate>

rm -rf .venv                               # xóa venv hỏng nếu lần tạo trước bị lỗi
python3.12 -m venv .venv && source .venv/bin/activate
python --version                           # kỳ vọng Python 3.12.x
python -m pip install --upgrade pip

# torch bản CPU TRƯỚC: nếu để pip tự chọn, Linux nhận bản CUDA kèm vài GB thư viện NVIDIA (máy không có GPU)
pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.14.1
pip install --no-cache-dir numpy==2.5.4 pandas==3.0.6
pip install --no-cache-dir -r modeling-common/requirements-ml.txt prometheus-client requests \
    gymnasium==1.2.0 stable-baselines3==2.9.2 sb3-contrib==2.9.2
python -c "import torch, numpy, pandas, sb3_contrib; print(torch.__version__, numpy.__version__, pandas.__version__, sb3_contrib.__version__)"
# kỳ vọng: 2.14.1+cpu 2.5.4 3.0.6 2.9.2
```

- Các phiên bản trên giống hệt image controller ([`requirements-controller.txt`](autoscaler/requirements-controller.txt)): torch, numpy, pandas khớp `handoff_manifest.json`; stable-baselines3/sb3-contrib 2.9.2 là bản huấn luyện E89. Vì vậy test offline và đóng gói trên máy build phản ánh đúng hành vi trong pod.
- Nếu `add-apt-repository` không kết nối được Launchpad (mạng lab chặn), dùng `uv`: `curl -LsSf https://astral.sh/uv/install.sh | sh`, rồi `uv venv --python 3.12 .venv` và cài thư viện bằng `uv pip install ...`.

### 1.2 `[build]` Kiểm tra máy build

```bash
bash autoscaler/scripts/preflight.sh build
```

Kỳ vọng: không có `[FAIL]` (có `python3.12`, `.venv` là 3.12 và có sb3-contrib, Docker chạy không cần `sudo`, có checkpoint GAT-GRU, hai checkpoint E89, notebook E89, `structured_actor.py` và SSH key).

### 1.3 `[build]` Kiểm tra SSH và chép script lên các node

```bash
KEY=~/.ssh/kltn_autoscaling
ssh -i $KEY <user>@<FIP_node-app> hostname            # kỳ vọng in tên node
for h in <user>@<FIP_node-app> <user>@<FIP_node-loadgen>; do
  ssh -i $KEY "$h" 'rm -rf ~/autoscaler-scripts'     # tránh scp chép lồng vào thư mục cũ
  scp -i $KEY -r autoscaler/scripts "$h":~/autoscaler-scripts
done
```

`<user>` là user mặc định của image Ubuntu, `<FIP_...>` là Floating IP của node (hỏi người đã chạy `cluster-setup/` nếu chưa biết). Chỉ thư mục `autoscaler/scripts/` được chép lên node.

### 1.4 `[obs]` Lấy IP nội bộ của node-observability

```bash
hostname -I          # ví dụ 10.42.0.x -> dùng làm <OBS_IP>
```

### 1.5 `[app]` và `[loadgen]` Kiểm tra các node

```bash
OBS_IP=<OBS_IP> bash ~/autoscaler-scripts/preflight.sh node-app      # [app]
bash ~/autoscaler-scripts/preflight.sh loadgen                       # [loadgen]
```

Kỳ vọng: không có `[FAIL]`.

- `node-app`: `sudo` không mật khẩu, 3 node `Ready`, 11/11 Deployment sẵn sàng, không pod `Pending`, **HPA đang tắt**, metrics-server, StorageClass `local-path`, nhãn/taint của `node-app`, containerd, ổ đĩa, Prometheus/Jaeger, **histogram Istio của frontend trong Prometheus**, `python3`, `rsync`.
- `loadgen`: `~/load-testing/node-ips.env`, frontend, Prometheus, Jaeger, series `kube_deployment_status_replicas_ready` (WARN nếu thiếu: đối chứng đếm instance bằng `replicas_available`), `python3-venv` (khi chưa có `~/evaluation-venv`), `rsync`.

Nếu preflight báo **HPA đang bật**: cụm không ở trạng thái mặc định. Hỏi người phụ trách cụm trước khi đi tiếp; không tự xóa HPA (nếu do đối chứng dừng giữa chừng, chạy Bước 10.3). Nếu FAIL ở `sudo`: nhờ người phụ trách cụm chạy các lệnh `[app]`.

## 2. Snapshot cụm

Làm **trước mọi thay đổi**. Snapshot ghi lại trạng thái ban đầu (HPA, số replica, danh sách đối tượng) để khôi phục và đối chiếu ở Bước 11.

```bash
# [app]
bash ~/autoscaler-scripts/snapshot.sh            # dòng cuối in <SNAP_DIR>, ghi lại
ls <SNAP_DIR>                                    # kỳ vọng có hpa.restore.json, replicas.txt, namespaces.txt, ...
```

Kỳ vọng `HPA đang có: 0`. Dòng `No resources found` (nếu có) đến từ lệnh liệt kê PV/PVC khi cụm chưa có PV/PVC nào, không phải lỗi.

```bash
# [build]  SAO CHÉP (không chuyển) snapshot về máy build để dự phòng; bản trên node-app giữ tới hết Bước 11
mkdir -p snapshots
scp -i $KEY -r <user>@<FIP_node-app>:<SNAP_DIR> snapshots/
```

## 3. Chuẩn bị gói model

`[build]`, thư mục gốc repo, venv đã kích hoạt. **Kiểm tra trước:** `preflight.sh build` đạt; giới hạn replica ở mục 0.1 đã đúng.

### 3.1 Các file được đưa lên cụm

Chỉ những file dưới đây được nạp vào PVC `models` và được controller đọc khi chạy. Mọi file khác của quá trình huấn luyện ở lại repo. Fixture `reference_*` của cả hai gói được tính trên máy build: self-test trong pod chứng minh pod cho **cùng kết quả với máy build**, không chứng minh khớp môi trường huấn luyện Kaggle.

**GAT-GRU: bản fine-tune khởi tạo từ v05 seed 4** (`models/gatgru/d1ft-v05s4/` → `/models/gatgru/d1ft-v05s4/` trong pod, `model_version = gatgru_d1_finetuned_v05_seed4`):

| File | Lấy từ | Nguồn gốc | Controller dùng để |
|---|---|---|---|
| `final_gatgru_finetuned.pt` | `artifacts/gatgru/d1_finetuned_candidate/` | Khởi tạo từ `gatgru_selected_model_seed_4.pt` (v05), fine-tune trên 11 run D1 TRAIN (lr 5.35e-5, 14 epoch, Huber, giữ scaler D0). Cùng kiến trúc, feature, target, 11 service, window 18, horizon 6 như v05 | Dự báo `rps_in`, `cpu_cores` t+1..t+6 cho 11 service |
| `reference_input.npz` | `artifacts/gatgru/v05_selected_features_final/` | Một cửa sổ đầu vào mẫu | Đầu vào tự kiểm tra |
| `reference_output.npz` | Sinh ở Bước 3.2 | Dự báo của bản fine-tune trên cửa sổ mẫu | Tự kiểm tra khi khởi động; lệch thì pod không khởi động |
| `graph_metadata.json` | `configs/gatgru/`, sửa ở Bước 3.2 | Thứ tự 15 cạnh; `model_version` đổi thành `gatgru_d1_finetuned_v05_seed4` | Dựng tensor cạnh đúng thứ tự; đối chiếu `model_version` với hợp đồng PPO nhánh GAT-GRU |

Nhánh reactive vẫn nạp gói này (cùng ConfigMap), nhưng chỉ để lấy danh sách feature, cạnh và độ dài cửa sổ; không gọi dự báo.
| `SHA256SUMS` | Sinh ở Bước 3.2 | | Kiểm toàn vẹn các file trên khi khởi động |

**PPO E89, hai gói** (`models/ppo/<nhánh>/` → `/models/ppo/<nhánh>/` trong pod):

| Gói | `ppo_version` | `policy.zip` lấy từ (giữ nguyên byte; seed 2027, 491.520 bước) |
|---|---|---|
| `models/ppo/e89-gatgru/` | `e89_gatgru_seed2027_step491520` | `artifacts/rl/e89/ppo_e89_gat_gru_seed2027_step491520.zip` |
| `models/ppo/e89-reactive/` | `e89_reactive_seed2027_step491520` | `artifacts/rl/e89/ppo_e89_reactive_seed2027_step491520.zip` |

Mỗi gói có cùng 5 file:

| File | Nguồn gốc | Controller dùng để |
|---|---|---|
| `policy.zip` | Checkpoint của nhánh (bảng trên) | Chọn action có mặt nạ |
| `observation_contract.json` | Phần chung + `arms[<nhánh>]` của `autoscaler/rl/observation_contract.json` | Dựng observation theo nhánh, mặt nạ; kiểm phiên bản GAT-GRU (nhánh GAT-GRU), mode và chu kỳ quyết định |
| `training_meta.json` | Sinh ở Bước 3.3 | Nguồn gốc: nhánh, sha256 checkpoint, seed, số bước, notebook, kết quả kiểm nhánh, cờ trạng thái của notebook |
| `reference_policy.npz` | Sinh ở Bước 3.3 | 64 observation + mặt nạ mẫu với action và xác suất: self-test khi khởi động |
| `SHA256SUMS` | Sinh ở Bước 3.3 | Kiểm toàn vẹn khi khởi động |

Lớp policy (`structured_actor.py`) nằm trong image, không nằm trên PVC.

**Không đưa lên cụm:** 5 checkpoint v05 (seed 4 chỉ dùng để kiểm nguồn gốc ở Bước 3.2; seed 0 chỉ dùng cho test đầu-cuối ở Bước 4.1), `reference_output.npz` của v05, `gatgru_selected_history_*.csv`, các file `*_metrics_*`, thư mục `tuning/`, `handoff_manifest.json`, `feature_contract_v01.json`, `gatgru_selected_predictions_test.npz` (chỉ test offline dùng).

Metadata của `final_gatgru_finetuned.pt`: các trường `val_mae_scaled`, `histories`, `epochs_trained`, `train_seconds`, `test_accessed` được chép từ v05, không mô tả lần fine-tune. Thông tin fine-tune nằm trong `meta.training` (11 run D1, 14 epoch, `frozen_d0_checkpoint_sha256` = sha256 của v05 seed 4).

### 3.2 Đóng gói GAT-GRU

```bash
python autoscaler/scripts/package_gatgru.py      # ghi models/gatgru/d1ft-v05s4/
ls models/gatgru/d1ft-v05s4    # kỳ vọng đúng 5 file: final_gatgru_finetuned.pt, graph_metadata.json,
                               # reference_input.npz, reference_output.npz, SHA256SUMS
```

Script dừng với lỗi (không ghi gói) nếu:
- checkpoint không nạp được `strict=True`, hoặc sai service, feature, target, window hay horizon;
- `meta.training.frozen_d0_checkpoint_sha256` khác sha256 của `gatgru_selected_model_seed_4.pt` trong repo, tức không phải bản khởi tạo từ v05 seed 4;
- dự báo trên cửa sổ mẫu không hữu hạn, hoặc trùng hệt dự báo của seed 4 (chưa được fine-tune).

### 3.3 Đóng gói PPO E89 (hai nhánh)

```bash
python autoscaler/scripts/package_ppo.py         # ghi models/ppo/e89-gatgru/ và models/ppo/e89-reactive/
ls models/ppo/e89-gatgru models/ppo/e89-reactive # mỗi thư mục đúng 5 file: observation_contract.json, policy.zip,
                                                 # reference_policy.npz, SHA256SUMS, training_meta.json
rm -rf models/ppo/e80                            # gói E80 cũ (nếu có) không còn dùng
```

Mỗi nhánh in một dòng `kiểm nhánh`: `e89-gatgru` có 41 slot âm và mô-men Adam ở cột dự báo khác 0; `e89-reactive` có 1 slot âm và mô-men đúng bằng `0.0`.

Script dừng với lỗi (không ghi gói) nếu:
- hợp đồng không hợp lệ, hoặc `num_timesteps`/`seed` trong checkpoint (đọc JSON `data` của zip, không unpickle) khác 491.520/2027;
- checkpoint không đúng nhánh: cận dưới không gian quan sát lưu trong checkpoint khác nhánh (nhánh GAT-GRU cho phép 40 slot dự báo âm), hoặc mô-men Adam ở các cột đầu vào của slot dự báo khác 0 với nhánh reactive / bằng 0 với nhánh GAT-GRU (chép nhầm file giữa hai nhánh);
- MaskablePPO không nạp được trọng số vào `ServiceSharedMaskablePolicy` 226 → 21;
- trên 64 observation mẫu, policy chọn action bị mặt nạ chặn hoặc xác suất không hợp lệ.

Sau khi ghi, script nạp lại gói đúng như controller và chạy self-test.

## 4. Test offline, build image và đóng gói

`[build]`, thư mục gốc repo, venv đã kích hoạt.

### 4.1 Test offline (bắt buộc trước khi build, không cần cụm)

```bash
python autoscaler/tests/test_controller_offline.py
```

Kỳ vọng: `ĐẠT 26 kiểm tra.` không có `[SKIP]`. Đây là bước kiểm chứng các cơ chế ở mục 0.2. Test phát lại các run trong dataset như thể đang chạy online và kiểm tra:

- **Monitor:** bộ đệm Jaeger, cửa sổ 24 bước; truy vấn p95 Istio (không có series, 0 request, thiếu histogram, lỗi truy vấn).
- **Feature online khớp tuyệt đối** với feature lúc huấn luyện (`dataset/processed/gatgru/runs_raw.npz`).
- **Đầu-cuối GAT-GRU:** từ CSV qua feature online và checkpoint v05 seed 0, kết quả **khớp dự báo test đã lưu** (`gatgru_selected_predictions_test.npz`). Chỉ v05 có dự báo test đã lưu; bản fine-tune dùng cùng kiến trúc, feature, scaler và code suy luận.
- **Gói GAT-GRU:** đóng gói như Bước 3.2 vào thư mục tạm, kiểm nguồn gốc seed 4, checksum, self-test, `model_version` khớp hợp đồng nhánh GAT-GRU.
- **Hợp đồng E89, hai nhánh:** chạy nguyên văn các cell `reference_functions.py`, `forecast_innovation.py` (`encode`) và `matched_observation.py` (`observation_226`) của notebook E89 (với GAT-GRU fine-tune làm `FROZEN_PREDICTOR`) trên 12 cửa sổ thật × trạng thái Deployment ngẫu nhiên; observation 226 chiều của cả hai nhánh và mặt nạ của controller phải khớp từng phần tử.
- **Mặt nạ và biên:** chặn khi đang scale, còn cooldown, chạm 1/15; không có trần tổng; giải mã action; `check_bounds`.
- **Vòng lặp với PPO giả:** `gatgru-ppo` thực thi đúng một ±1 mỗi quyết định và tôn trọng cooldown 90 s; `reactive-ppo` không gọi GAT-GRU, 40 slot dự báo bằng 0, Decision Log không có dự báo; mode không khớp nhánh thì từ chối khởi động; `shadow` không PATCH; các trường hợp `hold` ở mục 0.4; cooldown khôi phục từ Decision Log khi khởi động lại.
- **PPO E89 thật, hai nhánh:** checkpoint của nhánh này bị từ chối khi đóng gói cho nhánh kia; đóng gói như Bước 3.3 vào thư mục tạm, self-test, action luôn được mặt nạ cho phép, vòng lặp `gatgru-ppo` và `reactive-ppo` trên một run dataset.

**`runs_raw.npz` không có trong Git** (`dataset/.gitignore` bỏ qua `/processed/`). Chép đúng file đã dùng khi huấn luyện từ máy huấn luyện sang cùng đường dẫn trên máy build:

```bash
# chạy trên máy huấn luyện, từ thư mục gốc repo
ssh <user>@<máy_build> 'mkdir -p ~/thesis-gnn-rl-autoscaling/dataset/processed/gatgru'
scp dataset/processed/gatgru/runs_raw.npz <user>@<máy_build>:~/thesis-gnn-rl-autoscaling/dataset/processed/gatgru/
```

Nếu không còn file gốc, tạo lại trên máy build: `jupyter nbconvert --to notebook --execute notebooks/gatgru/preprocess_gatgru.ipynb --output-dir /tmp/nbrun`.

### 4.2 Build image và đóng gói

```bash
docker build -t gnn-rl-autoscaler:0.1.0 -f autoscaler/Dockerfile .
docker run --rm --entrypoint python gnn-rl-autoscaler:0.1.0 -c "import controller.main, gatgru_inference, collect_metrics, sb3_contrib, structured_actor; print('import OK')"
rm -rf bundle && mkdir bundle
docker save -o bundle/gnn-rl-autoscaler.tar gnn-rl-autoscaler:0.1.0
cp -r autoscaler/deploy bundle/deploy && cp -r models bundle/models
ls -lh bundle/gnn-rl-autoscaler.tar              # so với dung lượng trống của node-app
```

## 5. Chuyển bundle lên node-app và import image

**Kiểm tra trước:** `[app]` `df -h /` còn trống lớn hơn file `.tar` cộng khoảng 2 GB.

```bash
# [build]  chỉ chép bundle/ (image, manifest, model), không chép repo
ssh -i $KEY <user>@<FIP_node-app> 'rm -rf ~/autoscaler-bundle'
scp -i $KEY -r bundle <user>@<FIP_node-app>:~/autoscaler-bundle
```
```bash
# [app]
cd ~/autoscaler-bundle
sudo k3s ctr images import gnn-rl-autoscaler.tar
sudo k3s ctr images ls | grep gnn-rl-autoscaler        # kỳ vọng thấy image
rm gnn-rl-autoscaler.tar
```

Pod controller không pull image từ registry: `deployment.yaml` đặt `imagePullPolicy: Never` và ghim pod vào `node-app`, nên kubelet dùng image vừa import vào containerd.

## 6. Tạo namespace, RBAC, cấu hình

**Kiểm tra trước (`[app]`):** `sudo k3s kubectl get ns autoscaler` báo `NotFound`.

```bash
# [app]
k() { sudo k3s kubectl "$@"; }
cd ~/autoscaler-bundle/deploy
OBS_IP=<IP nội bộ của node-observability, lấy ở Bước 1.4>
sed -i "s/<OBS_IP>/$OBS_IP/g" configmap-policy.yaml
grep -nE "9090|16686|max_replicas|decision_period_sec|client_p95_window|ppo_dir|mode:" configmap-policy.yaml   # IP đã thay, 15, 30, 30s, /models/ppo/e89-gatgru, mode shadow

k apply -f namespace.yaml -f rbac.yaml -f configmap-policy.yaml -f pvc.yaml
SA=system:serviceaccount:autoscaler:gnn-rl-autoscaler
k auth can-i patch deployments --subresource=scale -n online-boutique --as=$SA   # kỳ vọng yes
k auth can-i get deployments                        -n online-boutique --as=$SA   # kỳ vọng yes
k auth can-i patch deployments                      -n online-boutique --as=$SA   # kỳ vọng no (chỉ sửa replica qua scale)
k auth can-i delete deployments                     -n online-boutique --as=$SA   # kỳ vọng no
k auth can-i create hpa                             -n online-boutique --as=$SA   # kỳ vọng no
k -n autoscaler get pvc                                            # Pending là bình thường (WaitForFirstConsumer)
```

Subresource phải hỏi bằng cờ `--subresource=scale`. Viết `deployments/scale` sẽ được hiểu là "Deployment có tên `scale`" và luôn trả về `no`. Hai PVC ở trạng thái `Pending` cho tới khi có pod đầu tiên dùng chúng: `models` ở Bước 7, `decision-log` khi controller chạy lần đầu (phiên đối chứng đầu tiên dùng controller, Bước 10.2).

`mode: "shadow"` trong ConfigMap chỉ là giá trị an toàn nếu ai đó bật controller bằng tay; `set-context.sh gatgru|reactive` luôn ghi đè `mode` và gói PPO trước mỗi phiên.

## 7. Nạp model vào PVC

**Kiểm tra trước:** `[app]` `k -n autoscaler get pvc` có `models` và `decision-log`.

```bash
# [app]
k() { sudo k3s kubectl "$@"; }
k -n autoscaler apply -f - <<'EOF'
apiVersion: v1
kind: Pod
metadata: { name: model-loader, labels: { part-of: gnn-rl-autoscaler } }
spec:
  nodeSelector: { node-role: control-plane }
  tolerations: [{ key: dedicated, operator: Equal, value: control-plane, effect: NoSchedule }]
  containers:
    - { name: l, image: busybox, command: ["sleep","3600"], volumeMounts: [{ name: m, mountPath: /models }] }
  volumes: [{ name: m, persistentVolumeClaim: { claimName: models } }]
EOF
k -n autoscaler wait --for=condition=Ready pod/model-loader --timeout=120s
k -n autoscaler exec model-loader -- mkdir -p /models/gatgru /models/ppo
k -n autoscaler exec model-loader -- rm -rf /models/gatgru/v05 /models/gatgru/d1ft-v05s4 /models/ppo/v00-dummy /models/ppo/e80 \
  /models/ppo/e89-gatgru /models/ppo/e89-reactive                  # bỏ bản cũ nếu đã nạp trước đó (E80 không còn dùng)
k -n autoscaler cp ~/autoscaler-bundle/models/gatgru/d1ft-v05s4  model-loader:/models/gatgru/d1ft-v05s4
k -n autoscaler cp ~/autoscaler-bundle/models/ppo/e89-gatgru     model-loader:/models/ppo/e89-gatgru
k -n autoscaler cp ~/autoscaler-bundle/models/ppo/e89-reactive   model-loader:/models/ppo/e89-reactive
k -n autoscaler exec model-loader -- ls /models/gatgru/d1ft-v05s4 /models/ppo/e89-gatgru /models/ppo/e89-reactive
k -n autoscaler delete pod model-loader
```

Không cần kiểm checksum thủ công: controller kiểm khi khởi động (lần đầu trong `set-context.sh gatgru|reactive`, Bước 10.2).

Pod `busybox` kéo image từ Docker Hub qua Internet của `node-app`. Nếu `ImagePullBackOff`, chuẩn bị sẵn `busybox` bằng cách `docker save`/`ctr images import` như Bước 5.

## 8. Cài Deployment controller (0 replica)

**Kiểm tra trước (`[app]`):** image đã import (Bước 5), model đã nạp (Bước 7), HPA vẫn tắt.

```bash
# [app]
k() { sudo k3s kubectl "$@"; }
k apply -f ~/autoscaler-bundle/deploy/deployment.yaml
k -n autoscaler get deploy gnn-rl-autoscaler          # kỳ vọng READY 0/0: đã cài, chưa có pod
k -n autoscaler get pods -l app=gnn-rl-autoscaler     # kỳ vọng No resources found
```

`deployment.yaml` đặt `replicas: 0`. Không có bước chạy thử `shadow`: controller chỉ chạy khi `set-context.sh gatgru` hoặc `set-context.sh reactive` (Bước 10.2) ghi mode và gói PPO của nhánh vào ConfigMap rồi bật lên 1 replica. Lúc đó pod kiểm checksum, self-test GAT-GRU và PPO, mode khớp nhánh; sai thì pod không Ready, `set-context.sh` in log và dừng trước khi phát tải. Khi pod Ready, `set-context.sh` in các dòng log, ví dụ:

- `GAT-GRU: checksum 4 file OK`, `self-test OK`;
- `PPO: e89_gatgru_seed2027_step491520 (contract ppo_e89_gatgru_obs226_discrete21, nhánh e89-gatgru), checksum 4 file, self-test OK (64 mẫu, ...)`;
- nhánh reactive: `PPO: e89_reactive_seed2027_step491520 (contract ppo_e89_reactive_obs226_discrete21, nhánh e89-reactive) ...` và `Nhánh reactive: GAT-GRU chỉ dùng cho lược đồ feature và cửa sổ, KHÔNG dự báo`.

Trong phiên, mỗi 30 s controller ghi một dòng `quyết định [<mode>/<gatgru-ppo|reactive-ppo>] HOLD|UP <service>|DOWN <service>`; dòng `[.../hold] ... — <lý do>` xử lý theo mục 12. Decision Log (`/decision-log/decisions-YYYYMMDD.jsonl`) ghi nhánh (`arm`, `contract_id`), observation 226 chiều, mặt nạ, xác suất 21 action, và dự báo +30 s/+60 s (chỉ nhánh GAT-GRU). Dừng nhanh: `k -n autoscaler scale deploy/gnn-rl-autoscaler --replicas=0`.

## 9. Thay phiên bản PPO

Khi có checkpoint mới **cùng lớp policy và cùng cách dựng observation** của một nhánh: sửa mục `arms[<nhánh>]` (`source_checkpoint`, `ppo_version`) và `training` trong [`observation_contract.json`](autoscaler/rl/observation_contract.json), đóng gói lại nhánh đó (`python autoscaler/scripts/package_ppo.py --arm <nhánh>`), chạy lại test offline. Nếu đổi lớp policy, hợp đồng observation/action, hoặc thêm nhánh mới thì phải sửa `structured_actor.py`, `env.py`, `set-context.sh` theo notebook huấn luyện và build lại image.

```bash
# [build]  ví dụ thay gói nhánh reactive
ssh -i $KEY <user>@<FIP_node-app> 'rm -rf ~/autoscaler-bundle/models/ppo/e89-reactive'
scp -i $KEY -r models/ppo/e89-reactive <user>@<FIP_node-app>:~/autoscaler-bundle/models/ppo/e89-reactive
```
```bash
# [app]  tạo lại pod model-loader như Bước 7, rồi:
k -n autoscaler exec model-loader -- rm -rf /models/ppo/e89-reactive
k -n autoscaler cp ~/autoscaler-bundle/models/ppo/e89-reactive model-loader:/models/ppo/e89-reactive
k -n autoscaler delete pod model-loader
```

Gói mới được nạp ở lần `set-context.sh` kế tiếp. Chạy lại cả ba phiên của mục 10 với `<tag>` mới.

## 10. Đối chứng HPA, E89 GAT-GRU và E89 reactive trên cùng trace

**Mục tiêu:** so sánh ba bộ điều khiển trên **cùng một trace tải**: HPA, E89 GAT-GRU-PPO (GAT-GRU fine-tune dự báo, PPO E89 quyết định) và E89 reactive (PPO E89 quyết định chỉ từ trạng thái hiện tại, không có dự báo). Hai phép so sánh:

- `gatgru` với `hpa`: autoscaler MAPE-K có dự báo so với baseline;
- `reactive` với `gatgru`: phần đóng góp của dự báo GAT-GRU, khi hai nhánh cùng kiến trúc PPO, cùng simulator, cùng seed và số bước huấn luyện (mục 0.2).

Cách làm theo GRAF (IEEE/ACM ToN 2024) và Agarwal et al. (IEEE TSC 2024): mỗi bộ điều khiển chạy một phiên liên tục, so sánh chuỗi thời gian instance và độ trễ. Mã sinh tải và tính chỉ số nằm trong [`evaluation/`](evaluation/), tách khỏi `load-testing/` (bộ sinh tải dựng dataset). Chi tiết thiết kế: [`evaluation/README.md`](evaluation/README.md).

**Trace của phiên** ([`session-v1.json`](evaluation/session-v1.json)), dựng tất định nên ba phiên nhận đúng cùng một trace:

| Pha | Thời gian | Tải | Đo |
|---|---|---|---|
| P0 | 0–10 phút | Poisson 1,5 session/s (khoảng 9 request/s) | Không (warm-up) |
| NHPP | 10–25 phút | `nhpp`, seed 2016: khoảng 13 → 8 → đỉnh 76 → 13 request/s | Có |
| MMPP | 25–40 phút | `mmpp`, seed 2030: Normal/Idle → High 90 request/s (254–360 s của pha) → Idle | Có |
| P4 | 40–50 phút | Poisson 1,5 session/s | Có |

**Ba phiên, thứ tự cố định `hpa` → `gatgru` → `reactive`, chạy liền nhau trong cùng một ngày:**

- `hpa`: HPA baseline như khi thu dataset (CPU 70% của container ứng dụng, 1..15 replica, scale down sau 5 phút); controller dừng.
- `gatgru`: controller `mode: gatgru-ppo` với gói `/models/ppo/e89-gatgru`, không có HPA. Diễn giải theo mục 0.3.
- `reactive`: controller `mode: reactive-ppo` với gói `/models/ppo/e89-reactive`, không có HPA. GAT-GRU vẫn được nạp để lấy lược đồ feature và kiểm tra cửa sổ, nhưng **không dự báo**: 40 ô dự báo của observation bằng 0 như lúc huấn luyện.

Controller so `mode` với gói PPO đang nạp (gói `e89-gatgru` cần dự báo, gói `e89-reactive` không) và dừng ngay nếu lệch, nên không thể chạy nhầm nhánh mà không thấy lỗi.

Trước P0 của **mỗi** phiên, `set-context.sh` dừng controller, xóa HPA, đưa mọi service về 1 replica, rồi bật đúng một bộ điều khiển (controller được chờ 200 s để có 180 s lịch sử, mục 0.2). Ba phiên vì vậy xuất phát từ cùng trạng thái.

**Cửa sổ đánh giá:** một cửa sổ duy nhất, từ cuối P0 tới hết phiên (600–3.000 s); không đánh giá riêng từng pha.

**Ai làm gì:** sinh tải và lưu kết quả trên **node-loadgen**; đổi bộ điều khiển và thu bằng chứng trên **node-app** (loadgen không có `kubectl`); **máy build** chép `evaluation/` lên loadgen trước khi chạy, nhận kết quả về sau khi chạy, rồi chạy notebook đánh giá. Các lệnh của Bước 10.2 gõ tay lần lượt trên từng node, không có script điều phối và không cần SSH giữa các node.

**Vòng đời của HPA:**

| Thời điểm | HPA | Do ai thực hiện |
|---|---|---|
| Trước khi chạy | Tắt (đúng snapshot) | |
| Phiên `hpa` | Bật từ `~/evaluation-hpa-baseline.yaml` sau khi mọi service về 1 replica | `set-context.sh hpa` |
| Phiên `gatgru` | Tắt; chỉ controller (nhánh GAT-GRU) điều khiển | `set-context.sh gatgru` |
| Phiên `reactive` | Tắt; chỉ controller (nhánh reactive) điều khiển | `set-context.sh reactive` |
| Kết thúc thành công | Tắt lại; số replica về như snapshot | Người vận hành chạy `set-context.sh restore` (cuối Bước 10.2) |
| Lỗi hoặc bị ngắt | **Không tự khôi phục, không tự bật HPA.** Cụm giữ nguyên ngữ cảnh đang chạy để kiểm tra lỗi; nếu lỗi xảy ra trong phiên `hpa` thì HPA vẫn đang bật | Người vận hành chạy `set-context.sh restore` (Bước 10.3) |

**Kiểm tra trước:**

- Controller đã cài ở 0 replica (Bước 8), cả hai gói PPO `e89-gatgru` và `e89-reactive` đã nạp vào PVC (Bước 7). Không có bước chạy thử `shadow`: lỗi nạp model, self-test hay mode lệch gói làm `set-context.sh` dừng trước khi phát tải.
- **Người phụ trách cụm đồng ý**: đối chứng bật/tắt HPA và đổi replica của ứng dụng đang chạy, khoảng 3 giờ (ba phiên, mỗi phiên khoảng 55 phút kể cả chuẩn bị).
- `[loadgen]` `preflight.sh loadgen` đạt; `[app]` `preflight.sh node-app` đạt (HPA đang tắt).

### 10.1 Chuẩn bị (một lần)

```bash
# [build]  test offline của evaluation/ (trace và cách tính chỉ số trên dữ liệu giả có đáp án)
python evaluation/test_evaluation.py                              # kỳ vọng: ĐẠT
python evaluation/session_trace.py evaluation/session-v1.json     # in 4 pha, tổng 3000 s, cửa sổ (600, 3000)

# [build]  chép evaluation/ lên loadgen (không chép kết quả cũ, cache, test)
ssh -i $KEY <user>@<FIP_node-loadgen> 'rm -rf ~/evaluation'
rsync -a --exclude 'results/' --exclude '__pycache__/' --exclude 'test_*.py' --exclude '*.ipynb' \
  -e "ssh -i $KEY" evaluation/ <user>@<FIP_node-loadgen>:~/evaluation/

# [build]  HPA baseline như khi thu dataset (CPU 70%, 1..15): file trong repo ghi maxReplicas 10, đổi thành 15
sed 's/^\( *maxReplicas:\) *[0-9]\+/\1 15/' k8s-manifests/hpa/hpa-online-boutique.yaml \
  | ssh -i $KEY <user>@<FIP_node-app> 'cat > ~/evaluation-hpa-baseline.yaml'
```
```bash
# [app]  kiểm tra HPA baseline
grep -c 'kind: HorizontalPodAutoscaler' ~/evaluation-hpa-baseline.yaml     # kỳ vọng 10
grep 'maxReplicas' ~/evaluation-hpa-baseline.yaml | sort | uniq -c        # kỳ vọng 10 dòng "maxReplicas: 15"
grep 'averageUtilization' ~/evaluation-hpa-baseline.yaml | sort | uniq -c # kỳ vọng 10 dòng "averageUtilization: 70"
```

Nếu đã sửa `autoscaler/scripts/` sau Bước 1.3, chép lại lên `node-app` như Bước 1.3.

### 10.2 Chạy ba phiên (`hpa` → `gatgru` → `reactive`)

Chọn **một** tên phiên dùng chung cho cả ba bộ điều khiển, ví dụ `session-v2-20261211` (không dùng lại `session-v1-20261210`: đó là kết quả E80 đã lưu trữ), rồi làm lần lượt:

**Phiên 1: HPA**

```bash
# [app]  dừng controller, xóa HPA, mọi service về 1 replica, bật HPA baseline (khoảng 2 phút)
bash ~/autoscaler-scripts/set-context.sh hpa --yes --hpa-manifest ~/evaluation-hpa-baseline.yaml   # chờ in "== xong: ngữ cảnh hpa =="
```
```bash
# [loadgen]  chạy NGAY sau khi set-context in "xong"
bash ~/evaluation/run-session.sh hpa session-v2-20261211
tail -f ~/evaluation-logs/session-v2-20261211-hpa.log      # Ctrl+C chỉ dừng xem log, không dừng phiên
cat ~/evaluation-logs/session-v2-20261211-hpa.rc           # có file và bằng 0 = phiên xong, thành công (khoảng 51 phút)
```
```bash
# [app]  sau khi phiên 1 xong: thu bằng chứng (ai đặt spec.replicas: kube-controller-manager)
bash ~/autoscaler-scripts/collect-evidence.sh ~/evaluation-evidence/session-v2-20261211/hpa --since 3900
```

**Phiên 2: E89 GAT-GRU-PPO**

```bash
# [app]  dừng controller, xóa HPA, mọi service về 1 replica, ghi mode gatgru-ppo + gói e89-gatgru, bật controller, chờ 200 s
bash ~/autoscaler-scripts/set-context.sh gatgru --yes      # chờ in "== xong: ngữ cảnh gatgru =="
# log in ra phải có "PPO: e89_gatgru_seed2027_step491520 (... nhánh e89-gatgru)"
```
```bash
# [loadgen]
bash ~/evaluation/run-session.sh gatgru session-v2-20261211
tail -f ~/evaluation-logs/session-v2-20261211-gatgru.log
cat ~/evaluation-logs/session-v2-20261211-gatgru.rc        # 0 = xong
```
```bash
# [app]  thu bằng chứng (spec.replicas do gnn-rl-autoscaler đặt)
bash ~/autoscaler-scripts/collect-evidence.sh ~/evaluation-evidence/session-v2-20261211/gatgru --since 3900
```

**Phiên 3: E89 reactive**

```bash
# [app]  như phiên 2 nhưng mode reactive-ppo + gói e89-reactive
bash ~/autoscaler-scripts/set-context.sh reactive --yes    # chờ in "== xong: ngữ cảnh reactive =="
# log in ra phải có "nhánh e89-reactive" và "Nhánh reactive: ... KHÔNG dự báo"
```
```bash
# [loadgen]
bash ~/evaluation/run-session.sh reactive session-v2-20261211
tail -f ~/evaluation-logs/session-v2-20261211-reactive.log
cat ~/evaluation-logs/session-v2-20261211-reactive.rc      # 0 = xong
```
```bash
# [app]  thu bằng chứng, rồi đưa cụm về snapshot (controller 0 replica, HPA tắt)
bash ~/autoscaler-scripts/collect-evidence.sh ~/evaluation-evidence/session-v2-20261211/reactive --since 3900
bash ~/autoscaler-scripts/set-context.sh restore --yes --snap <SNAP_DIR>
sudo k3s kubectl -n online-boutique get hpa               # kỳ vọng: No resources found
```

`collect-evidence.sh` của phiên `gatgru`/`reactive` ghi thêm `decision-summary.txt`: số quyết định theo `mode`, `arm`, `contract_id`, `policy_used`, số PATCH và số bản ghi có dự báo trong khoảng `--since`. Kiểm tra ngay trên `node-app`: phiên `gatgru` chỉ có `arm` `e89-gatgru` và hầu hết bản ghi có dự báo; phiên `reactive` chỉ có `e89-reactive` và 0 bản ghi có dự báo.

`run-session.sh` trên loadgen:

1. Kiểm tra ngay trên terminal: `node-ips.env`, venv Locust (`~/evaluation-venv`, tự tạo ở lần đầu), frontend, Prometheus, in tóm tắt trace, và **trạng thái đầu phiên** đọc từ kube-state-metrics: phiên `hpa` cần 10 service đều 1 replica và controller 0 pod; phiên `gatgru`/`reactive` cần controller 1 pod (service khác 1 replica chỉ được in ra, vì controller có thể đã quyết định trong 200 s chờ). Sai thì dừng và nhắc chạy `set-context.sh`; chưa phát tải. Script **không** kiểm được số HPA (kube-state-metrics của cụm không có quyền đọc HPA) và nhánh của controller: nhánh được kiểm qua log của `set-context.sh` và `decision-summary.txt`, rồi qua notebook (Bước 10.5).
2. Qua hết kiểm tra thì chạy nền (`setsid nohup`), nên đóng SSH không dừng phiên: phát trace 3.000 s + 60 s drain bằng Locust, ghi từng request vào `requests.csv`, rồi xuất số pod Ready/desired từ Prometheus (`instances.csv`).
3. Kết quả ở `~/evaluation-results/<tag>/<bộ_điều_khiển>/`; từ chối chạy nếu thư mục đó đã có kết quả.

**Khi một phiên lỗi** (`.rc` khác 0): xem log, xử lý lỗi, xóa `~/evaluation-results/<tag>/<bộ_điều_khiển>` và log của phiên đó trên loadgen, rồi chạy lại phiên đó từ lệnh `set-context.sh`. Chạy lại một phiên thì chạy lại cả các phiên sau nó để giữ thứ tự `hpa` → `gatgru` → `reactive` (ví dụ chạy lại `gatgru` thì chạy lại cả `reactive`). Locust thoát mã 1 khi có request lỗi: đó không phải lỗi phiên (`.rc` vẫn 0).

### 10.3 `[app]` Khi đối chứng dừng giữa chừng

Sau khi xử lý lỗi, đưa cụm về trạng thái mặc định (HPA tắt, replica như snapshot):

```bash
bash ~/autoscaler-scripts/set-context.sh restore --yes --snap <SNAP_DIR>
sudo k3s kubectl -n online-boutique get hpa          # kỳ vọng: No resources found
```

### 10.4 `[build]` Chuyển kết quả về repo (sau khi cả ba phiên đã xong)

```bash
TAG=session-v2-20261211
mkdir -p evaluation/results/$TAG
rsync -av --remove-source-files -e "ssh -i $KEY" <user>@<FIP_node-loadgen>:~/evaluation-results/$TAG/ evaluation/results/$TAG/
rsync -av --remove-source-files -e "ssh -i $KEY" <user>@<FIP_node-app>:~/evaluation-evidence/$TAG/ evaluation/results/$TAG/evidence/
# rsync không xóa thư mục: dọn thư mục rỗng còn lại trên node
ssh -i $KEY <user>@<FIP_node-loadgen> 'find ~/evaluation-results -mindepth 1 -type d -empty -delete'
ssh -i $KEY <user>@<FIP_node-app> 'find ~/evaluation-evidence -mindepth 1 -type d -empty -delete'
ls evaluation/results/$TAG          # kỳ vọng: evidence  gatgru  hpa  reactive
ls evaluation/results/$TAG/evidence # kỳ vọng: gatgru  hpa  reactive
```

Không chuyển `~/snapshots` ở bước này.

### 10.5 `[build]` Đánh giá bằng notebook

Mở [`evaluation/evaluate.ipynb`](evaluation/evaluate.ipynb) bằng kernel của `.venv`, đặt `TAG = 'session-v2-20261211'` ở cell cấu hình (để `None` thì notebook lấy phiên mới nhất trong `evaluation/results/`), rồi **Run All**. Chạy không cần giao diện:

```bash
EVAL_RESULTS=$PWD/evaluation/results/$TAG jupyter nbconvert --to notebook --execute \
  evaluation/evaluate.ipynb --output-dir evaluation/results/$TAG/report
```

Notebook đọc `evidence/<bộ_điều_khiển>/policy-configmap.yaml` và dừng với lỗi `sai nhánh controller` nếu phiên `gatgru` không chạy `mode: gatgru-ppo` hoặc phiên `reactive` không chạy `mode: reactive-ppo` (thiếu file thì chỉ cảnh báo).

`report/` gồm `summary.csv`, `summary.json` (chỉ số, hai chênh lệch instance `gatgru_vs_hpa` và `reactive_vs_gatgru`, mode, sha256 trace và số arrival bị bỏ của mỗi phiên), `windows.csv` (từng cửa sổ 30 s) và `timeline.png` (tải thiết kế, instance, p95 theo cửa sổ 30 s, tỉ lệ thành công). Chỉ dùng chỉ số có trong hai bài báo, SLO p95 = 500 ms:

| Chỉ số | Định nghĩa | Tốt khi | Nguồn |
|---|---|---|---|
| Instance theo thời gian (hình) | Instance(t) = tổng pod **Ready** của 10 service được scale (không gồm `redis-cart`, controller, pod hệ thống); kube-state-metrics, bước 10 s | | GRAF |
| Instance trung bình, chênh lệch % | Trung bình Instance(t) trong cửa sổ; hai chênh lệch: (`gatgru` − `hpa`) / `hpa` × 100 và (`reactive` − `gatgru`) / `gatgru` × 100 | Thấp, khi độ trễ không xấu hơn | GRAF |
| p95 | p95 độ trễ phía client của request thành công trong cửa sổ | Thấp | GRAF |
| Số giây vi phạm SLO | Số giây (bin 1 s theo thời điểm gửi) có p95 > 500 ms | Thấp | GRAF |
| Tỉ lệ request thành công | Trung bình qua các cửa sổ 30 s của (thành công / đã kết thúc) | Cao | Agarwal |
| Thời gian phản hồi trung bình | Trung bình độ trễ của request thành công | Thấp | Agarwal |

Request thành công: không lỗi kết nối, mã HTTP 1..399 sau redirect. Độ trễ lấy từ `requests.csv` (driver ghi từng request phía client), không từ Jaeger hay `locust_stats_history.csv`.

**Cách đọc chỉ số instance:** cụm có số node cố định (2 worker × 4 vCPU, không có cluster autoscaler), nên instance là **tài nguyên đặt trước** trên cụm, không phải chi phí. Hình vẽ thêm `desired` (nét đứt): `desired` lớn hơn Ready kéo dài nghĩa là pod `Pending` vì cụm hết chỗ; trong khoảng đó chênh lệch instance phản ánh sức chứa của cụm, không phản ánh bộ điều khiển.

### 10.6 Bằng chứng "đã đưa mô hình vào thực tế"

Thư mục `evaluation/results/<tag>/evidence/gatgru/` và `evidence/reactive/` (phiên `hpa` có thư mục tương ứng để đối chiếu):

| File | Chứng minh |
|---|---|
| `pods.txt`, `controller-deployment.yaml`, `image.txt` | Pod controller chạy trong cụm, trên `node-app`, bằng image đã import |
| `model-files.txt`, `policy-configmap.yaml` | Model đang mount (checksum, `training_meta`), chế độ (`gatgru-ppo` hoặc `reactive-ppo`), gói PPO (`ppo_dir`) và tham số |
| `replica-managers.tsv` | `spec.replicas` của các Deployment do manager `gnn-rl-autoscaler` đặt qua subresource `scale` (phiên `hpa`: `kube-controller-manager`) |
| `controller.log`, `decision-log/` | Từng chu kỳ: nhánh (`arm`, `contract_id`), dự báo (chỉ nhánh GAT-GRU), observation, mặt nạ, xác suất, action PPO, PATCH đã thực thi hoặc lý do `hold` |
| `decision-summary.txt` | Tóm tắt Decision Log trong phiên: một nhánh duy nhất, số quyết định theo `policy_used`, số PATCH, số bản ghi có dự báo (0 với `reactive`) |
| `events-online-boutique.txt`, `hpa.txt` | Sự kiện scale của Kubernetes; không có HPA nào hoạt động trong lúc controller chạy |

Kết hợp với `timeline.png`, đây là bộ bằng chứng theo cách GRAF và Agarwal et al. trình bày.

**Diễn giải trung thực:** mỗi bộ điều khiển chỉ có một phiên trên một trace. Kết luận ở dạng "trên trace này, E89 GAT-GRU-PPO dùng ít hơn N % instance và có M giây vi phạm SLO so với K giây của HPA", không khái quát hóa. So sánh `reactive` với `gatgru` chỉ cho biết dự báo có giúp **trên trace này** hay không; nhánh reactive chưa có notebook huấn luyện trong repo, danh tính checkpoint mới được kiểm gián tiếp (`arm_identity_check` trong `training_meta`, mục 3.3), cần nêu khi trình bày. GAT-GRU học từ 3.661 cửa sổ D0 (chồng lấn) và 11 run D1, ít hơn nhiều so với 50.000 mẫu của GRAF; cần nêu khi so sánh với các bài báo.

## 11. Gỡ sạch

**Kiểm tra trước:** có `<SNAP_DIR>` trên `node-app`.

```bash
# [app]  chưa chạy đối chứng (controller vẫn 0 replica, cụm chưa bị đổi replica)
bash ~/autoscaler-scripts/teardown.sh
# [app]  đã chạy đối chứng: dừng controller, về đúng snapshot (HPA tắt, replica như lúc chụp), rồi gỡ
bash ~/autoscaler-scripts/teardown.sh --restore <SNAP_DIR>

# [app]  đối chiếu với snapshot, dọn các file đã chép lên
bash ~/autoscaler-scripts/verify-clean.sh <SNAP_DIR>       # kỳ vọng OK mọi mục, mã thoát 0
sudo k3s kubectl -n online-boutique get hpa                # kỳ vọng: No resources found
rm -rf ~/autoscaler-bundle ~/autoscaler-scripts ~/evaluation-hpa-baseline.yaml
```
```bash
# [build]  chuyển hẳn snapshot về máy build, rồi dọn loadgen
mkdir -p snapshots
rsync -av --remove-source-files -e "ssh -i $KEY" <user>@<FIP_node-app>:~/snapshots/ snapshots/
ssh -i $KEY <user>@<FIP_node-app> 'find ~/snapshots -depth -type d -empty -delete'
ssh -i $KEY <user>@<FIP_node-app> 'rmdir ~/evaluation-evidence 2>/dev/null; true'      # rỗng sau Bước 10.4
ssh -i $KEY <user>@<FIP_node-loadgen> 'rm -rf ~/autoscaler-scripts ~/evaluation ~/evaluation-venv ~/evaluation-logs; rmdir ~/evaluation-results 2>/dev/null; true'
```

`teardown.sh` lần lượt: dừng controller; với `--restore`, gọi `set-context.sh restore` (áp lại HPA của snapshot nếu có, đặt số replica như snapshot); xóa Role/RoleBinding theo nhãn; xóa namespace `autoscaler` (kèm PVC); gỡ image khỏi containerd. `~/load-testing/` trên loadgen thuộc quy trình thu dataset, không xóa ở bước này. `~/evaluation-results` và `~/evaluation-evidence` chỉ bị xóa khi đã rỗng (kết quả đã chuyển về repo ở Bước 10.4). Không dùng `cluster-setup/07-setup-hpa.sh delete` để khôi phục: lệnh đó scale mọi Deployment về 1, không giữ đúng snapshot.

## 12. Lỗi thường gặp

| Triệu chứng | Nguyên nhân / cách xử lý |
|---|---|
| `ensurepip is not available` khi tạo venv | Chưa cài `python3.12-venv`, hoặc đang dùng `python3` (3.10). Làm lại Bước 1.1 với `python3.12`; không cài `python3.10-venv` (khác runtime đã kiểm chứng) |
| `Command 'python3.12' not found` | Chưa thêm PPA deadsnakes hoặc chưa cài `python3.12` (Bước 1.1) |
| `No space left on device` khi `pip install` | pip tải torch bản CUDA (vài GB thư viện `nvidia-*`). Xóa `.venv` và `~/.cache/pip`, cài torch CPU trước như Bước 1.1. Nếu `/` vẫn thiếu: `sudo vgs` xem `VFree`; nếu còn, `sudo lvextend -r -l +100%FREE /dev/ubuntu-vg/ubuntu-lv` |
| `$'\r': command not found`, `set: pipefail: invalid option name` | Script bị CRLF (chép từ bản checkout trên Windows). Trên node: `sed -i 's/\r$//' ~/autoscaler-scripts/*.sh`; lần sau chép từ máy build Linux |
| `preflight.sh node-app` báo chưa đặt `OBS_IP` dù đã gán | Gán biến trên dòng riêng không truyền sang lệnh `bash`. Viết cùng dòng: `OBS_IP=<IP> bash ~/autoscaler-scripts/preflight.sh node-app`, hoặc `export OBS_IP=<IP>` |
| `connection to the server localhost:8080 refused` | Không chạy qua `sudo k3s kubectl`, hoặc sai node |
| Pod controller `CrashLoopBackOff` | Xem `k -n autoscaler logs`: sai checksum, tự kiểm tra lệch, PPO sai hợp đồng, `decision_period_sec` lệch hợp đồng hoặc ConfigMap không hợp lệ |
| `ModuleNotFoundError: structured_actor` hoặc `sb3_contrib` | Image cũ (trước bản PPO): build lại image (Bước 4.2) và import lại (Bước 5) |
| `Self-test PPO lệch tham chiếu` | Phiên bản torch/sb3-contrib trong image khác máy build lúc chạy `package_ppo.py`: đóng gói lại trên đúng venv rồi nạp lại PVC |
| Lỗi nạp `policy.zip` (sai shape trọng số) | Checkpoint không phải E89 hoặc `structured_actor.py` khác notebook: lấy đúng file từ người huấn luyện |
| `package_ppo.py` báo `... slot âm, nhánh ...`, `Adam chưa từng thấy đầu vào ở slot dự báo` hoặc `slot dự báo từng khác 0 khi huấn luyện` | Chép nhầm checkpoint giữa hai nhánh (ví dụ file reactive đặt tên gatgru): số ô `-inf` trong observation space hoặc trạng thái Adam ở cột dự báo không khớp nhánh. Lấy lại đúng file trong `artifacts/rl/e89/` |
| Pod không Ready, log `mode '...' không khớp gói PPO đang nạp` | ConfigMap ghi `mode` của nhánh này nhưng `ppo_dir` của nhánh kia (sửa ConfigMap bằng tay). Chạy lại `set-context.sh gatgru` hoặc `set-context.sh reactive`, không sửa ConfigMap bằng tay |
| Notebook dừng với `sai nhánh controller` | `evidence/<bộ_điều_khiển>/policy-configmap.yaml` không có `mode` của nhánh đó: phiên đã chạy sai ngữ cảnh (hoặc thư mục bị đổi tên khi chuyển về). Kiểm tra `decision-summary.txt`; nếu sai thật thì chạy lại phiên đó và các phiên sau |
| Log `quyết định [.../hold] ... không có p95 Istio của frontend` | Prometheus không scrape sidecar Istio, hoặc frontend không có sidecar. Kiểm tra: truy vấn `istio_requests_total{destination_workload="frontend"}` trên Prometheus; báo người phụ trách cụm (không sửa `cluster-setup/`) |
| Log `hold ... CPU request của container ứng dụng khác hợp đồng E89` | Manifest ứng dụng trên cụm đổi CPU request. Không sửa hợp đồng để khớp (observation chia CPU cho request lúc huấn luyện), báo người huấn luyện |
| `ErrImageNeverPull` | Image chưa import vào `node-app`, hoặc pod bị xếp sang node khác |
| `scp`/import hết dung lượng trên `node-app` | Xóa `.tar` cũ, kiểm tra `df -h` |
| Pod ứng dụng `Pending` khi scale | Cụm hết chỗ (controller không có trần tổng, giống lúc huấn luyện). Service có pod `Pending` bị mặt nạ khóa cho tới khi pod Ready (mục 0.3). Trong đối chứng, `timeline.png` cho thấy khoảng `desired` > Ready; chênh lệch instance trong khoảng đó phản ánh sức chứa của cụm (Bước 10.5) |
| `Hợp đồng PPO không hợp lệ`, `contract_id` lệch, hoặc log còn đường dẫn `/models/gatgru/v05`, `/models/ppo/v00-dummy` | ConfigMap hoặc PVC còn bản cũ: apply lại `configmap-policy.yaml` (Bước 6), nạp lại PVC (Bước 7), rồi `rollout restart` |
| `PPO huấn luyện với GAT-GRU '...' nhưng đang nạp '...'` | Gói GAT-GRU trên PVC không phải `d1ft-v05s4`: nạp lại đúng gói (Bước 7) |
| `package_gatgru.py` báo không khởi tạo từ v05 seed 4 | Checkpoint trong `d1_finetuned_candidate/` không phải bản đã chốt, hoặc `seed_4.pt` trong repo bị thay: lấy lại đúng file từ người huấn luyện |
| `ContractError` về cạnh hoặc shape | Thứ tự cạnh khác `graph_metadata.json`, hoặc chưa đủ 18 bước lịch sử |
| `403 Forbidden` khi PATCH scale | Thiếu quyền `deployments/scale` hoặc sai namespace |
| `replica-managers.tsv` không có `gnn-rl-autoscaler` | Controller không PATCH lần nào trong phiên (xem `decision-summary.txt`: số PATCH, lý do `hold`), ConfigMap đang ở `mode: shadow`, hoặc không đặt `field_manager` |
| Kiểm tra `~/evaluation-hpa-baseline.yaml` không ra 10 HPA, `maxReplicas: 15` | File `k8s-manifests/hpa/hpa-online-boutique.yaml` trên máy build đã đổi (số HPA, cách ghi `maxReplicas`): kiểm tra file rồi tạo lại (Bước 10.1) |
| `run-session.sh` báo `cụm chưa ở trạng thái đầu phiên` | Chưa chạy `set-context.sh` đúng bộ điều khiển trên `node-app`, chưa chờ in `xong`, hoặc kube-state-metrics chưa cập nhật (chờ khoảng 30 s rồi chạy lại). Chưa phát tải nên không cần dọn |
| `run-session.sh` báo thư mục đã có kết quả | `loadgen:~/evaluation-results/<tag>/<bộ_điều_khiển>` còn từ lần trước: dùng tag khác, hoặc xóa thư mục đó nếu là phiên dở |
| `run-session.sh` báo phiên `có vẻ đang chạy` | Có log nhưng chưa có `.rc`: phiên trước còn chạy (`pgrep -af locust`). Nếu không còn tiến trình: xóa log và thư mục kết quả của phiên đó rồi chạy lại |
| `.rc` khác 0 | Xem `loadgen:~/evaluation-logs/<tag>-<bộ_điều_khiển>.log` (thiếu `driver_report.json`, lỗi xuất số pod, ...). Cụm giữ nguyên ngữ cảnh: Bước 10.3, rồi chạy lại phiên đó (Bước 10.2) |
| `[driver] ... arrival bị bỏ` trong log phiên | Loadgen quá tải (quá 400 session đồng thời): tải thực tế thấp hơn trace. Số arrival bị bỏ ghi trong `summary.json`; nêu khi diễn giải |
| `Không có series số pod nào từ kube-state-metrics` | Prometheus không scrape kube-state-metrics trong lúc phiên chạy: báo người phụ trách cụm, chạy lại phiên |
| Replica dao động liên tục khi controller chạy | Còn HPA trên Deployment đó, hai bộ điều khiển tranh nhau: chạy lại `set-context.sh gatgru` hoặc `set-context.sh reactive` (đúng phiên đang chạy) |

## Bảo mật và dữ liệu

- Không đưa `node-ips.env`, token, kubeconfig hay SSH key vào image, ConfigMap hay `bundle/`; không sao chép `/etc/rancher/k3s/k3s.yaml` khỏi `node-app`.
- Không commit `snapshots/` (bản sao cấu hình cụm, chỉ dùng để khôi phục), `bundle/` và `models/` (đã có trong `.gitignore`).
- `evaluation/results/<tag>/` là kết quả, được chuyển vào repo. Trước khi commit `evaluation/results/<tag>/evidence/`, rà lại vì `policy-configmap.yaml` và `pods.txt` chứa IP nội bộ của cụm.
- Checkpoint là pickle nên PVC `models` mount read-only và controller kiểm checksum trước khi nạp.
