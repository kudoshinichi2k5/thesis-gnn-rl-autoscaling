# Đối chứng HPA, E89 GAT-GRU + PPO và E89 PPO reactive trên cùng trace

Thư mục này sinh tải và tính chỉ số để so sánh ba bộ điều khiển trên cụm thật: **HPA** truyền thống, autoscaler MAPE-K **E89 GAT-GRU + PPO** (GAT-GRU dự báo, PPO quyết định) và **E89 PPO reactive** (chỉ RL, không dự báo). Nó tách khỏi `load-testing/` (bộ sinh tải dùng để dựng dataset): mô hình NHPP và MMPP được **chép** sang đây, nên sửa `load-testing/` không làm đổi phiên đối chứng.

Cách triển khai controller trước khi chạy: [DEPLOY_AUTOSCALER_MODELS.md](../DEPLOY_AUTOSCALER_MODELS.md) (Bước 1–8). Phiên đối chứng cũ với PPO E80 (`results/session-v1-20261210/`) không còn dùng.

## Thiết kế

**Một trace, ba phiên, hai phép so sánh.** Trace được dựng tất định từ [`session-v1.json`](session-v1.json): các pha nối liền nhau, tổng 50 phút.

| Pha | Thời gian | Tải | Đo |
|---|---|---|---|
| P0 | 0–10 phút | Poisson 1,5 session/s (khoảng 9 request/s) | Không (warm-up) |
| NHPP | 10–25 phút | `nhpp`, seed 2016: khoảng 13 → 8 → đỉnh 76 → 13 request/s | Có |
| MMPP | 25–40 phút | `mmpp`, seed 2030: Normal/Idle → High 90 request/s → Idle | Có |
| P4 | 40–50 phút | Poisson 1,5 session/s | Có |

Mỗi session: trang chủ + K ~ Geometric(5) hành động, think time ~ Exp(2 s), cùng tỉ lệ hành động với dataset. Driver dùng luồng đến mở: session bắt đầu đúng lịch, không chờ request trước.

| Phiên | Bộ điều khiển | Quyết định dựa trên |
|---|---|---|
| `hpa` | HPA (CPU 70%, 1..15 replica) | CPU hiện tại |
| `gatgru` | Controller E89, mode `gatgru-ppo` | Số đo hiện tại, lịch sử 3 phút và dự báo GAT-GRU +30 s/+60 s |
| `reactive` | Controller E89, mode `reactive-ppo` | Số đo hiện tại và lịch sử 3 phút; không dự báo |

- `gatgru` so với `hpa`: bộ điều khiển chủ động (DL + RL) so với HPA.
- `reactive` so với `gatgru`: phần đóng góp của dự báo DL. Hai PPO cùng seed 2027, 491.520 bước, cùng mô phỏng, reward, action và mặt nạ; chỉ khác 40 slot dự báo (nhánh reactive luôn bằng 0).

**Thứ tự hpa → gatgru → reactive, trong cùng một ngày.** Trước P0 của mỗi phiên, `set-context.sh` dừng controller, xóa HPA, đưa mọi service về 1 replica rồi mới bật đúng một bộ điều khiển. Kết thúc: cụm về đúng snapshot.

**Cửa sổ đánh giá:** một cửa sổ duy nhất, từ cuối P0 tới hết phiên (600–3.000 s). Không đánh giá riêng từng pha.

## Chỉ số

Chỉ dùng chỉ số có trong GRAF (Park et al., IEEE/ACM ToN 2024) và Agarwal et al. (IEEE TSC 2024). SLO: p95 = 500 ms.

| Chỉ số | Định nghĩa | Nguồn |
|---|---|---|
| Instance theo thời gian (hình) | Instance(t) = tổng pod **Ready** của 10 service được scale (không gồm `redis-cart`, controller, pod hệ thống); kube-state-metrics, bước 10 s | GRAF |
| Instance trung bình, chênh lệch % | Trung bình Instance(t) trong cửa sổ; chênh lệch = (`gatgru` − `hpa`) / `hpa` × 100 và (`reactive` − `gatgru`) / `gatgru` × 100 | GRAF |
| p95 | p95 độ trễ phía client của request thành công trong cửa sổ | GRAF |
| Số giây vi phạm SLO | Số giây (bin 1 s theo thời điểm gửi) có p95 > 500 ms | GRAF |
| Tỉ lệ request thành công | Trung bình qua các cửa sổ 30 s của (thành công / đã kết thúc) | Agarwal |
| Thời gian phản hồi trung bình | Trung bình độ trễ của request thành công | Agarwal |

Request thành công: không lỗi kết nối, mã HTTP 1..399 sau redirect. Request còn dở khi phiên dừng (`censored`) không tính.

Cách đọc chỉ số instance: cụm có số node cố định (2 worker × 4 vCPU, không có cluster autoscaler), nên instance là **tài nguyên đặt trước** trên cụm, không phải chi phí. Hình vẽ cả `desired` (nét đứt): `desired` lớn hơn Ready kéo dài nghĩa là pod `Pending` vì cụm hết chỗ. Trong khoảng đó chênh lệch instance phản ánh sức chứa của cụm, không phản ánh bộ điều khiển.

## Các file

| File | Chạy ở | Vai trò |
|---|---|---|
| `session-v1.json` | | Cấu hình phiên: pha, seed, SLO, cửa sổ 30 s |
| `arrival_models.py`, `scenarios/` | loadgen | Bản sao mô hình NHPP, MMPP từ `load-testing/` |
| `session_trace.py` | loadgen, build | Dựng trace gộp; `python session_trace.py session-v1.json` in tóm tắt |
| `locustfile.py` | loadgen | Driver luồng mở, ghi từng request vào `requests.csv` |
| `export_instances.py` | loadgen | Xuất số pod Ready/desired theo thời gian từ Prometheus |
| `requirements-loadgen.txt` | loadgen | Locust cho venv `~/evaluation-venv` (`run-session.sh` tự tạo) |
| `run-session.sh` | loadgen | Chạy một phiên: kiểm tra trạng thái cụm, phát trace (chạy nền), xuất số pod |
| `evaluate.ipynb` | build | Tính chỉ số, kiểm mode của controller trong `evidence/`, vẽ `timeline.png` |
| `test_evaluation.py` | build | Test offline (trace và cách tính chỉ số của notebook trên dữ liệu có đáp án) |

## Chạy

Lệnh gõ tay trên từng máy, theo đúng thứ tự; đầy đủ ở [DEPLOY_AUTOSCALER_MODELS.md](../DEPLOY_AUTOSCALER_MODELS.md), Bước 10. Khoảng 3 giờ, cần sự đồng ý của người phụ trách cụm.

| # | Máy | Việc |
|---|---|---|
| 1 | build | `python evaluation/test_evaluation.py`; chép `evaluation/` lên `loadgen:~/evaluation/`; tạo `node-app:~/evaluation-hpa-baseline.yaml` (Bước 10.1) |
| 2 | node-app | `set-context.sh hpa --yes --hpa-manifest ~/evaluation-hpa-baseline.yaml` |
| 3 | loadgen | `bash ~/evaluation/run-session.sh hpa <TAG>`, chờ `~/evaluation-logs/<TAG>-hpa.rc` = 0 |
| 4 | node-app | `collect-evidence.sh ~/evaluation-evidence/<TAG>/hpa --since 3900` |
| 5 | node-app | `set-context.sh gatgru --yes` |
| 6 | loadgen | `bash ~/evaluation/run-session.sh gatgru <TAG>`, chờ `.rc` = 0 |
| 7 | node-app | `collect-evidence.sh ~/evaluation-evidence/<TAG>/gatgru --since 3900` |
| 8 | node-app | `set-context.sh reactive --yes` |
| 9 | loadgen | `bash ~/evaluation/run-session.sh reactive <TAG>`, chờ `.rc` = 0 |
| 10 | node-app | `collect-evidence.sh ~/evaluation-evidence/<TAG>/reactive --since 3900`; `set-context.sh restore --yes --snap <SNAP_DIR>` |
| 11 | build | Chuyển `loadgen:~/evaluation-results/<TAG>/` và `node-app:~/evaluation-evidence/<TAG>/` về `evaluation/results/<TAG>/` (Bước 10.4) |
| 12 | build | Mở `evaluation/evaluate.ipynb`, đặt `TAG`, Run All (Bước 10.5) |

Kết quả trong `evaluation/results/<tag>/`:

```text
hpa/, gatgru/, reactive/   session.json, session_meta.json, driver_report.json, trace_meta.json,
                            arrival_trace.csv, designed_rate.csv, requests.csv, instances.csv, locust_*.csv
evidence/<bộ_điều_khiển>/   collect-evidence.sh: ai đặt spec.replicas, mode/nhánh, log và Decision Log controller
report/                     summary.csv, summary.json, windows.csv, timeline.png
```

Trước khi commit `evidence/`, rà lại vì `policy-configmap.yaml` và `pods.txt` chứa IP nội bộ của cụm.
