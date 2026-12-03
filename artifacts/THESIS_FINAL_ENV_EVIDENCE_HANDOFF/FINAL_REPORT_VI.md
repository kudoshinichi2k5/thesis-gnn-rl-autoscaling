# Báo cáo bàn giao bằng chứng môi trường V4.2

## Kết luận điều hành

Source hiện hành là `notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb`, SHA-256 `86b97108213a08ec47a61d127cf2d8efb13b915dca3f6ae4e728eed63fdfbdec`. Các audit cũ dùng notebook/hash khác được giữ như bằng chứng lịch sử, không được gọi là xác nhận lại source hiện hành.

V4.2 là reduced-order, action-conditioned environment có backlog, capacity bottleneck và lifecycle trễ. Các bất biến conservation, non-negative backlog, mask, lifecycle và reward residual có bằng chứng implementation. Tuy nhiên capacity/latency là proxy calibration-domain; chưa có HTTP error model; causal action-response frontend còn chưa phân biệt được đầy đủ; và action space hiện là `Discrete(21)`, không tương đương yêu cầu gốc `MultiDiscrete([3]*10)`.

## Quyết định

| Hạng mục | Quyết định | Căn cứ |
|---|---|---|
| Mathematical correctness | PARTIAL/ĐỦ CHO VERIFICATION | Công thức conservation và assert nội bộ nhất quán; không phải chứng minh queue thực |
| Correct implementation | GO CÓ ĐIỀU KIỆN | Mask/lifecycle/reward residual có kiểm tra; giữ source hash và regression evidence |
| Sufficient for control-oriented RL training | PARTIAL | Có thể dùng cho nghiên cứu development với giới hạn reduced-order; không gọi là fidelity đã xác nhận |
| Limited simulation experiments | GO CÓ ĐIỀU KIỆN | Chỉ dùng protocol locked, D1 TRAIN/development traces, checkpoint frozen, không dùng TEST |
| Final simulation experiments | PARTIAL | Còn phải freeze claim về action scope và protocol; multi-seed chỉ sau khi freeze |
| Live observation compatibility | NO-GO/CHƯA XÁC NHẬN | Preflight live bị chặn bởi context/DNS/SSH; không có telemetry live hợp lệ trong handoff |
| Active Kubernetes pilot | NO-GO | Chưa có authorized read-only evidence và frontend action-response experiment; không mutate cluster |

## Evidence và giới hạn

D0-D3, replay và prior audit được trích dẫn trong `EVIDENCE_REGISTRY.csv`. Bằng chứng D1/D3 cũ không được nâng cấp thành causal proof. `ACTION_RESPONSE_SUPPORT_MATRIX.csv` phân biệt hướng tác động được suy ra từ cấu trúc với hướng đã quan sát. Protocol độc lập đã lock trước policy evaluation, có hash notebook/calibration/vendor và trace identities.

Frontend prospective experiment chưa chạy: preflight cho thấy kube context không thuộc cluster thesis, DNS không phân giải và SSH tới endpoint thử nghiệm timeout. Vì vậy ranking reversal Predictive/Persistence chưa được giải quyết bằng đo lường mới. Không có workload, scale, HPA patch hay cluster mutation trong phiên.

Literature review trong `LITERATURE_REVIEW_VI.md` chỉ dùng để đặt validation frame: verification phải tách khỏi operational validity; forecast-assisted autoscaling và simulator-to-real đều cần đánh giá ngoài miền; không có nguồn nào cung cấp ngưỡng MAE hoặc chứng nhận V4.2.

## Không sửa semantics

Không có defect blocking nào được chứng minh đến mức cần sửa environment. Không đổi reward, observation, action space, capacity, startup/drain hay checkpoint. `CANDIDATE_PATCHES/README_VI.md` ghi rõ lý do. Thay đổi D3 runner chỉ hỗ trợ protocol/preflight, không phải patch mô hình.

## Bảo toàn nghiên cứu

Sealed TEST không được mở; không train/retrain; không tạo tải; không thay đổi Kubernetes; không tạo Git operation. Archive kèm theo source, frozen inputs, raw historical evidence được phép tái sử dụng, protocol locked, scripts và manifest hash.
