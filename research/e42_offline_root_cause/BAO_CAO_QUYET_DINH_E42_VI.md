# E42 — Bằng chứng nguyên nhân offline cho sai khác SLO

Ngày: 28/11/2026. Phạm vi là D1 TRAIN raw đã đóng băng; không truy cập cluster/SSH/kubectl, không đo mới, không PPO/GAT-GRU training hay load checkpoint, không fit risk regressor và không mở sealed TEST.

## Quyết định

**NO_ACTIONABLE_CORRECTION.** E42 tái tạo chính xác sai khác E41 và loại trừ “khác composition endpoint” như lời giải thích chính cho bin mục tiêu. Tuy nhiên dữ liệu quan sát không liên kết được một client operation với trace/service instance/CPU sample, và hai execution có cấu hình focus-service ban đầu khác nhau. Vì vậy không có biến môi trường đơn lẻ nào được nhận diện đủ để sửa simulator, policy hay deployment. Không suy diễn quan hệ nhân quả từ các tương quan dưới đây.

## Tái tạo cohort E39/E41

Quy ước bin chính xác là cửa sổ 10 giây `floor(meta.start/10) + bin*10`. Ở Pareto bin 75, cả `294e916740b8975d3498` (A) và `37bac30acf5e38fa82af` (B) có 478 client operation starts hoàn chỉnh. A có 97/478 = 20.2929% vượt 500 ms; B có 403/478 = 84.3096%; chênh **64.0167 điểm phần trăm**. Vector available replica giống nhau: `[3,1,2,1,2,1,1,2,2,1,1]` theo thứ tự được ghi trong bảng.

## Endpoint: composition không giải thích chênh lệch

Phân rã chuẩn hoá lấy A làm rủi ro tham chiếu: thay đổi tỷ trọng endpoint đóng góp **-0.1064 pp**, còn thay đổi rủi ro trong chính endpoint đóng góp **64.1231 pp** (sai số làm tròn 0.0000 pp). Mọi endpoint đều xấu hơn đáng kể ở B:

| Endpoint | A: starts, late | B: starts, late | Rủi ro A → B |
|---|---:|---:|---:|
| GET / | 69, 10 | 68, 57 | 14.49% → 83.82% |
| GET /cart | 75, 6 | 78, 59 | 8.00% → 75.64% |
| POST /cart | 256, 61 | 261, 224 | 23.83% → 85.82% |
| POST /cart/checkout | 78, 20 | 71, 63 | 25.64% → 88.73% |

Redirects chủ yếu đi cùng `POST /cart` và gần như cân bằng (256 so với 261); client errors đều bằng 0. Vì vậy redirect/error composition không là correction được chứng minh.

## Các tín hiệu môi trường cùng bin

- Session đang chồng lấp: 132 (A) so với 143 (B). Đây là khác biệt thực, nhưng chưa được random hoá hay ghép session identity.
- Tổng CPU ghi nhận: 1.975910 so với 2.077902 cores; mean throttle ratio: 0.003843 so với 0.004050. Riêng currencyservice throttle gần như bằng nhau (0.033085 so với 0.032577). Các khác biệt CPU/throttle là mô tả, không chứng minh bottleneck.
- Available và desired replicas đều bằng nhau tại bin này; trong ±20 giây log lifecycle chỉ có snapshot/health, không có transition event. Do đó không có bằng chứng một replica transition tại bin 75 gây sai khác.
- Jaeger có 921 spans, p95 server-span 212.741 ms (A) và 884, 426.408 ms (B). Dữ liệu này không có request/session ID chung với `client_requests.csv`; không thể quy late client operations cho một service/span cụ thể.
- Initial configuration khác nhau: A focus `productcatalogservice`, B focus `currencyservice`. Match availability ở một bin không xoá các lịch sử/scheduling/request-mix tiềm ẩn trước đó.

## Kiểm tra ngoài ví dụ đơn lẻ

Lập lại điều kiện E41 trên 11 D1 TRAIN executions: cùng family + trace SHA, exact vector available replica, và starts lệch không quá 2% của số nhỏ hơn. Có 25 matched bin pairs: NHPP 12 (mean absolute gap 19.4074 pp; 5 >20 pp), ON/OFF 5 (1.4092 pp; 0 >20 pp), Pareto 8 (46.6761 pp; 7 >20 pp); tổng 12/25 >20 pp. Điều này xác nhận sai khác không chỉ là bin 75, nhưng các pairs không độc lập và không phải causal repetitions.

## Các hướng đã loại trừ

E42 không lặp lại endpoint-conditioned risk/link fitting: user-supplied E41 đã ghi E38/E39 failed và cấm fit risk regressor mới. Các bảng endpoint hiện tại chỉ là accounting mô tả của outcome thật. Không chuyển endpoint mix, Jaeger span latency, CPU, throttle hay session concurrency thành feature/target mới vì lineage theo operation chưa tồn tại.

## Correction có thể chứng minh và bước sau

Không có correction môi trường hành động được từ raw TRAIN hiện hữu. Correction duy nhất được hỗ trợ là **correction về phép đo cho lần được phê duyệt sau này**: ghi một identity chung client operation → frontend/server trace → service instance, đồng bộ timestamp, và lấy CPU/throttle/available replica cùng cửa sổ. Đây không phải thay đổi policy, không phải chứng minh nguyên nhân, và cần scope/approval riêng trước khi đo.

## Tái lập

Chạy từ repository root:

```powershell
python research/e42_offline_root_cause/analyze_e42.py --data-root dataset/digital-twin-calibration-v2-official-v6-2-rsync --out research/e42_offline_root_cause/results
python research/e42_offline_root_cause/test_e42.py
```

`reproducibility_manifest.json` ghi SHA-256 của mọi raw input đã đọc. Các bảng CSV là raw-derived; không bao gồm sealed TEST hoặc dữ liệu live mới.
