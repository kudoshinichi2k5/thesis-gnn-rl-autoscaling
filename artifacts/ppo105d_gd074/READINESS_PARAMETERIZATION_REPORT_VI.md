# GD074 — Readiness parameterization

Đã fit candidate profile từ 33 D1 TRAIN lifecycle events, theo service/direction median và pooled-direction fallback khi support < 2. Profile được lưu ở `D1_READINESS_TRAIN_FIT.json`; maps `startup_seconds`/`drain_seconds` chỉ là simulator candidate. Simulator fixed-delay cũ vẫn là benchmark.

D1 VALID có 17/17 thay đổi desired→available được corroborate ở mức sampled telemetry trong một run tương quan. Local raw-grid reconstruction cho profile hiện tại có MAE `14.5294 s`; task handoff nêu một audit độc lập với `3.5294 s` so với pooled `9.4118 s`, nhưng các file/script audit có tên `D1_ACTION_RECONCILIATION.json` và `D1_READINESS_TRAIN_FIT_VALID_AUDIT.json` không có trong checkout để rerun. Đây là discrepancy về convention action-time/interval, không được che bằng cách chọn số đẹp.

Do đó readiness profile chưa được dùng để tuyên bố physical API ACK, Pod readiness fidelity hoặc scientific GO. Notebook PPO chỉ dùng profile khi `READINESS_PROFILE_PATH` được set; mặc định `FIXED_BENCHMARK`, và profile được đưa vào dynamics fingerprint.
