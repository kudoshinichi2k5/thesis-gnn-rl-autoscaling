# Đối chứng HPA và autoscaler MAPE-K trên cùng trace

Thư mục này sinh tải và tính chỉ số để so sánh **HPA** với **autoscaler MAPE-K** (GAT-GRU + PPO E80) trên cụm thật. Nó tách khỏi `load-testing/` (bộ sinh tải dùng để dựng dataset): mô hình NHPP và MMPP được **chép** sang đây, nên sửa `load-testing/` không làm đổi phiên đối chứng.

Cách triển khai controller trước khi chạy: [DEPLOY_AUTOSCALER_MODELS.md](../DEPLOY_AUTOSCALER_MODELS.md) (Bước 1–8).

## Thiết kế

**Một trace, hai phiên.** Trace được dựng tất định từ [`session-v1.json`](session-v1.json): các pha nối liền nhau, tổng 50 phút.

| Pha | Thời gian | Tải | Đo |
|---|---|---|---|
| P0 | 0–10 phút | Poisson 1,5 session/s (khoảng 9 request/s) | Không (warm-up) |
| NHPP | 10–25 phút | `nhpp`, seed 2016: khoảng 13 → 8 → đỉnh 76 → 13 request/s | Có |
| MMPP | 25–40 phút | `mmpp`, seed 2030: Normal/Idle → High 90 request/s → Idle | Có |
| P4 | 40–50 phút | Poisson 1,5 session/s | Có |

Mỗi session: trang chủ + K ~ Geometric(5) hành động, think time ~ Exp(2 s), cùng tỉ lệ hành động với dataset. Driver dùng luồng đến mở: session bắt đầu đúng lịch, không chờ request trước.

**Thứ tự AB:** phiên A = HPA (CPU 70%, 1..15 replica), phiên B = MAPE-K. Trước P0 của mỗi phiên, `set-context.sh` dừng controller, xóa HPA, đưa mọi service về 1 replica rồi mới bật đúng một bộ điều khiển. Kết thúc: cụm về đúng snapshot.

**Cửa sổ đánh giá:** một cửa sổ duy nhất, từ cuối P0 tới hết phiên (600–3.000 s). Không đánh giá riêng từng pha.

## Chỉ số

Chỉ dùng chỉ số có trong GRAF (Park et al., IEEE/ACM ToN 2024) và Agarwal et al. (IEEE TSC 2024). SLO: p95 = 500 ms.

| Chỉ số | Định nghĩa | Nguồn |
|---|---|---|
| Instance theo thời gian (hình) | Instance(t) = tổng pod **Ready** của 10 service được scale (không gồm `redis-cart`, controller, pod hệ thống); kube-state-metrics, bước 10 s | GRAF |
| Instance trung bình, chênh lệch % | Trung bình Instance(t) trong cửa sổ; chênh lệch = (MAPE-K − HPA) / HPA × 100 | GRAF |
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
| `run-session.sh` | loadgen | Chạy một phiên: phát trace, xuất số pod |
| `run-comparison.sh` | build | Điều phối qua SSH: phiên HPA rồi phiên MAPE-K, thu bằng chứng, khôi phục snapshot |
| `evaluate.py` | build | Tính chỉ số, vẽ `timeline.png` |
| `test_evaluation.py` | build | Test offline (trace và cách tính chỉ số trên dữ liệu có đáp án) |

## Chạy

```bash
# [build] test offline
python evaluation/test_evaluation.py                           # kỳ vọng: ĐẠT

# [build] xem kế hoạch, rồi chạy (khoảng 2 giờ, cần sự đồng ý của người phụ trách cụm)
bash evaluation/run-comparison.sh --node-app <user>@<FIP_node-app> --loadgen <user>@<FIP_node-loadgen> \
     --snap <SNAP_DIR> --dry-run
bash evaluation/run-comparison.sh --node-app <user>@<FIP_node-app> --loadgen <user>@<FIP_node-loadgen> \
     --snap <SNAP_DIR> --tag session-v1-<ngày> --yes

# [build] chuyển kết quả về repo (lệnh in ở cuối run-comparison.sh), rồi tính chỉ số
python evaluation/evaluate.py evaluation/results/session-v1-<ngày>
```

Kết quả trong `evaluation/results/<tag>/`:

```text
hpa/, autoscaler/     session.json, session_meta.json, driver_report.json, trace_meta.json,
                      arrival_trace.csv, designed_rate.csv, requests.csv, instances.csv, locust_*.csv
evidence/<bộ_điều_khiển>/   collect-evidence.sh: ai đặt spec.replicas, log và Decision Log controller
report/               summary.csv, summary.json, windows.csv, timeline.png
```

Trước khi commit `evidence/`, rà lại vì `policy-configmap.yaml` và `pods.txt` chứa IP nội bộ của cụm.
