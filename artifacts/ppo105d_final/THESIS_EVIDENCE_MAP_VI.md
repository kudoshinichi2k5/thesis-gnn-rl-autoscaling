# Evidence map RQ1–RQ3

| Câu hỏi | Evidence hiện có | Trạng thái |
|---|---|---|
| RQ1: forecast GAT–GRU | frozen v01 checkpoint, original D0/D1 pipeline, VALID forecasting evidence | Đã có ở forecast domain |
| RQ2: simulator observation/action fidelity | D1 TRAIN/VALID lifecycle, GD073/GD074 bridge, request-stage/resource proxy | Chưa đủ cho Jaeger edge, memory/network, causal QoS |
| RQ3: predictive PPO vs reactive/HPA | Reactive 65D engineering smoke; 105D engineering path đã chuẩn bị | Chưa có scientific PPO hoặc native HPA run |

Không chuyển bằng chứng forecast thành bằng chứng counterfactual control. Không chuyển HPA-like simulator thành native HPA.

