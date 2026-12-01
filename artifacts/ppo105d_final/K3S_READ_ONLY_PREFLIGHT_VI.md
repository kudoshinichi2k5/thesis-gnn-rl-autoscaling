# K3s read-only preflight

Đã thêm `research/ppo105d_v2/k3s_readonly_preflight.py`. Tool chỉ đọc contract, coverage reports và campaign manifest trong repository; không gọi `kubectl`, không thay đổi replica/HPA/workload và không kết nối cluster.

## Kết quả offline

- Contract: 10 node features + 3 edge features; 11 service nodes; 10 scalable; `redis-cart` cố định.
- D1 TRAIN edge coverage: 75,64%; D1 VALID: 92,13%.
- Redis sampled service/edge rows: 0/0 ở cả TRAIN và VALID.
- Campaign manifest D3 có mặt; run B7 hiện có một matched pair hoàn tất nhưng audit của chính artefact vẫn cảnh báo chưa chứng minh telemetry completeness và single pair không đủ causal fidelity.
- Live preflight chưa được thực hiện trong session này.

Chạy offline:

```powershell
python research/ppo105d_v2/k3s_readonly_preflight.py --root . --out artifacts/ppo105d_final/K3S_READ_ONLY_PREFLIGHT.json
```

Bước tiếp theo cần operator approval là preflight read-only trên đúng namespace/context, sau đó mới xem xét campaign measurement tối thiểu. Không có approval thì không được scale service, tắt HPA, đổi tracing hay chạy workload.
