# Preflight chỉ đọc

Preflight không cần quyền workload/mutation, nhưng phải chạy trên máy có `kubectl` và đúng thesis context. E23 không chạy lệnh live. Không lấy context hiện hành mặc định.

Xác minh thủ công trước khi tạo snapshot:

```text
kubectl config current-context
kubectl --context <THESIS_CONTEXT> cluster-info
kubectl --context <THESIS_CONTEXT> get namespace <THESIS_NAMESPACE> -o json
kubectl --context <THESIS_CONTEXT> -n <THESIS_NAMESPACE> get deploy,pod,hpa -o json
kubectl --context <THESIS_CONTEXT> get nodes -o json
kubectl --context <THESIS_CONTEXT> get pods -A -o json
kubectl --context <THESIS_CONTEXT> -n <THESIS_NAMESPACE> get events --sort-by=.lastTimestamp
```

Các lệnh chỉ đọc trên phải được lưu thành `snapshot.json` theo schema executor: `context`, `server`, `namespace`, `namespace_uid`, `deployments`, `pods`, `all_pods`, `nodes`, `hpas`, `controllers_unknown`. Snapshot phải có Deployment UID/resourceVersion/template resources, desired/ready/available, Pod UID/node/conditions/deletion, node allocatable CPU/memory/pods/taints, controller ownership và HPA. Thiếu trường thì không finalize.

Prometheus qualification chỉ đọc sau khi endpoint đã được xác nhận cùng cluster:

```text
python SOURCE/measurement.py collect --authorize-read-only --prometheus <VERIFIED_PROMETHEUS_URL> --namespace <THESIS_NAMESPACE> --start <EPOCH_START> --end <EPOCH_END> --out preflight_metrics.json
```

Kiểm tra phải bao phủ app CPU, sidecar CPU, memory, requests/limits, raw throttled/total periods và throttled seconds, restarts/OOM, desired/ready/available, pod info/placement, source timestamp freshness, HTTP counters và latency histogram. Nonempty series đơn lẻ không đủ; mọi missingness, duplicate reporter, reset counter hoặc stale sample phải ghi rõ.

Snapshot read-only không phải authorization. Chỉ sau review snapshot, finalize manifest với `finalize_registration.py`, tạo authorization riêng và kiểm tra hash mới được xem xét một qualification arm.
