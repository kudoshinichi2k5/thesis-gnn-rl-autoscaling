# D3 prospective intervention collection

`d3_prospective_collection.py` là harness thu thập bằng chứng TRAIN-only cho
manifest B7. Mặc định là dry-run và không gọi Kubernetes mutation.

## Dry-run

```powershell
$env:PYTHONPATH = (Resolve-Path .\modeling-common).Path
python research\d3\d3_prospective_collection.py `
  --manifest research\d3\m73_b7_targeted_experiment_manifest.csv `
  --out artifacts\d3 `
  --dry-run
```

Output là `artifacts/d3/d3_dry_run.json`, có hash manifest, trace identity,
seed, action, cặp HOLD và ghi rõ rằng open-loop trace không chứng minh các
client operations thực tế giống nhau.

## Preflight read-only

Preflight bắt buộc có kube-context tường minh và chỉ đọc Nodes, Deployments,
Pods toàn cluster, Events, HPA cùng tài nguyên namespace. Nó ghi allocatable
CPU/memory/pod, requests của mọi namespace, init/overhead/missingness,
taints/scheduling blockers, UID/generation/resourceVersion, replica vector và
hash artifact. Thiếu request hoặc placement proof không được tính là
headroom; snapshot không tự cấp quyền mutation.

```powershell
python research\d3\d3_prospective_collection.py `
  --preflight `
  --namespace online-boutique `
  --kube-context <explicit-k3s-context> `
  --out artifacts\d3\preflight
```

Chỉ operator sau khi xem snapshot mới tạo capacity proof. Proof phải chứa:
`schema`, `proof_id`, `namespace`, `cluster_context`, `expires_epoch`,
`preflight_sha256`, `capacity_evidence.observed_from_cluster=true` và `capacity_ok=true`,
`max_total_app_pods`, `max_cpu_cores`, `max_memory_bytes`, `capacity_ok`,
`operator_signature`, `signature_scheme=Ed25519`, `operator_identity` và
`trusted_public_key_sha256`. Live command phải thêm:

```powershell
--trusted-public-key <pinned-ed25519-public-key>
```

Chữ ký được kiểm tra trên canonical proof payload và public-key hash; chuỗi
signature không hợp lệ hoặc key không đúng sẽ bị từ chối.
`capacity_ok` tự khai báo nhưng thiếu preflight evidence sẽ bị từ chối.

## Workload receipt

Workload phải ghi JSON vào `$env:D3_RECEIPT_PATH` trước thời điểm action. Schema
tối thiểu:

```json
{
  "d3_run_id": "...",
  "pair_id": "B7_11001",
  "scenario": "pareto",
  "seed": 11001,
  "arrival_trace_hash": "...",
  "workload_multiplier": 1.0,
  "verified_start_utc": "...",
  "planned_event_count": 123,
  "planned_event_hash": "..."
}
```

Receipt được đối chiếu với run/pair/scenario/seed/trace hash; thiếu hoặc lệch
thì run bị abort trước mutation. HTTP operation logs là miền đo riêng, không
được suy ra bằng seed.

## One-pair pilot (chưa được phép tự chạy)

Chỉ chạy sau khi người vận hành phê duyệt rõ ràng. Cần tạo capacity proof
được kiểm tra độc lập, preflight artifact còn hạn và allowlist dịch vụ; không
dùng file ví dụ thiếu chứng cứ. Harness chỉ chạy đúng một pair.

```powershell
python research\d3\d3_prospective_collection.py `
  --manifest research\d3\m73_b7_targeted_experiment_manifest.csv `
  --out artifacts\d3\B7_11001 `
  --execute --approve-live `
  --namespace online-boutique `
  --kube-context <explicit-k3s-context> `
  --pair-id B7_11001 `
  --preflight-artifact <preflight.json> `
  --capacity-proof <capacity-proof.json> `
  --allowed-services <allowed-services.json> `
  --max-replicas 3 `
  --prometheus http://<prometheus-host>:9090 `
  --istio-prometheus http://<prometheus-host>:9090 `
  --jaeger http://<jaeger-host>:16686 `
  --workload-command <registered-locust-command>
```

Harness sẽ từ chối namespace khác, service ngoài chart Online Boutique,
`redis-cart`, replica ngoài bound, proof hết hạn/thiếu, hoặc thiếu workload
command. Mỗi run ghi JSONL bền vững từ warmup đến horizon 600s cho cả HOLD và
INTERVENTION; resource telemetry là per-service/pod, có unit/window/query
provenance. Action multi-service vẫn là các API write tuần tự, có request/ack
clock riêng và precondition `--current-replicas`. Trước từng write harness
recheck context, Deployment identity/generation, HPA, node readiness, replica
vector và proof freshness. Sau run, full vector được restore và chờ
spec/ready/available ổn định trong settling interval. Không có đường tắt để
biến missing telemetry thành zero.

Pilot được đăng ký đầu tiên là `B7_11001`:
`recommendationservice` UP+1 và MATCHED_HOLD. Chỉ thực hiện sau khi capacity
proof và workload receipt được operator duyệt.

## Scientific boundary

- D3 không đọc TEST và không fit model.
- D3 không sửa reward, simulator physics hoặc checkpoint GAT-GRU.
- `availableReplicas`, `readyReplicas`, `spec.replicas` được lưu riêng.
- Pod lifecycle/API events được lưu cùng UTC wall time, monotonic time và
  clock uncertainty.
- Prometheus CPU/memory/RX/TX được gắn query/source/missingness; client,
  Istio source/destination và Jaeger là các provenance population riêng.
  Không nhân sampling factor, không gộp reporter populations, không giả định
  có edge Redis.
- `artifacts/d3/<run-id>/telemetry.jsonl` được flush/fsync từng snapshot;
  `run.json` giữ receipt, action clocks, rollback và interval evidence.

## Acceptance checklist

- [x] Dry-run mặc định, không mutation; manifest 10 cặp/20 dòng.
- [x] Preflight read-only, explicit context/namespace, 3-node evidence.
- [x] Receipt identity/hash handshake trước action.
- [x] HOLD và INTERVENTION đều có time series từ warmup đến horizon.
- [x] Missingness không bị đổi thành zero; reporter/Jaeger tách riêng.
- [x] Replica `-1`, Redis, HPA, context và resource preconditions được guard.
- [x] Restore full vector và stable barrier; artifact giữ lại khi lỗi.
- [x] Không đọc D1 TEST, không train DL/PPO, không đổi reward/physics.

## Blockers hiện tại

Chưa có capacity proof gắn với preflight cluster thực, workload receipt thực,
Prometheus/Jaeger live provenance hoặc operator approval. Vì vậy chưa chạy
K3s và chưa có evidence intervention thực; PPO105D vẫn `NO_GO`.
