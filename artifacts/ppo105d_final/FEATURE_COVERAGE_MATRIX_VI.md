# Ma trận coverage Feature Contract v2 — bằng chứng hiện có

## Phạm vi và quyết định

Contract giữ nguyên kiến trúc nghiên cứu `11 node × 10 feature` và `15 edge × 3 feature`, với lưới 10 giây, lịch sử 18 bin và forecast 6 horizon. Ma trận này mô tả **observability hiện có**, không biến coverage thiếu thành zero và không coi dữ liệu mô phỏng là đo đạc thật.

## Coverage định lượng

| Split | Node | Edge | Redis node sampled rows | `cartservice → redis-cart` rows | Ý nghĩa |
|---|---:|---:|---:|---:|---|
| D1 TRAIN, 11 run | 25.531/25.531 | 26.335/34.815 = 75,64% | 0 | 0 | node grid đầy đủ; edge identity không đầy đủ |
| D1 VALID, run `2d98c92cf406e07a4533` | 2.321/2.321 | 2.916/3.165 = 92,13% | 0 | 0 | một run correlated; thiếu action event provenance |

Nguồn: `artifacts/ppo105d_gd073/{train,valid}/*coverage*` và identity CSV. `redis-cart` vẫn có node grid theo topology, nhưng không có sampled Jaeger service-span population; đây không phải physical zero.

## 10 node features

| Feature | Unit / cửa sổ | Population thật | Simulator/provider | Action dependence | Trạng thái |
|---|---|---|---|---|---|
| `rps_in` | sampled spans/s, 10s | Jaeger server spans theo service/operation | stage invocation proxy, cùng bin | gián tiếp | real partial; simulator diagnostic |
| `rps_in_delta` | spans/s delta, 2 bin causal | derived từ cùng service population | derived proxy | gián tiếp | inherits domain mismatch |
| `rps_per_replica` | spans/s/available replica, 10s | Jaeger + K8s available gauge | proxy/ready replica | trực tiếp ở denominator | partial, chưa parity |
| `latency_p50_ms` | ms, 10s | Jaeger server-span duration | không có accepted model | gián tiếp | simulator blocked |
| `latency_p95_ms` | ms, 10s | Jaeger server-span duration | không có accepted tail model | gián tiếp | simulator blocked |
| `cpu_cores` | cores, rate 40s | Prometheus CPU counter | accounting model, fit TRAIN | trực tiếp/gián tiếp | engineering/calibration input |
| `mem_mib` | MiB, gauge 10s | Prometheus working-set gauge | chưa có action-response model | trực tiếp/gián tiếp | scientific blocker |
| `net_rx_kBps` | kB/s, rate 40s | Prometheus receive counters | chưa có network model | gián tiếp | scientific blocker |
| `net_tx_kBps` | kB/s, rate 40s | Prometheus transmit counters | chưa có network model | gián tiếp | scientific blocker |
| `replicas` | replicas, instantaneous | K8s available gauge | ready/physical lifecycle | trực tiếp | candidate; không phải K8s equivalence |

Missingness: chỉ chấp nhận zero khi có observed empty population; gauge được causal forward-fill tối đa 3 bin kèm age; span/identity thiếu là out-of-support. Các chi tiết schema nằm trong `configs/gatgru/feature_contract_v02.json`.

## 3 dynamic edge features

| Feature | Unit / cửa sổ | Population thật | Simulator/provider | Action dependence | Trạng thái |
|---|---|---|---|---|---|
| `call_rate` | sampled edge spans/s, 10s | Jaeger dynamic caller/callee identity | cần event có caller/callee thật | gián tiếp | blocked identity |
| `call_ratio` | ratio, cùng 10s | edge rate / caller service rate | chỉ derived sau khi identity tồn tại | gián tiếp | blocked identity |
| `edge_latency_p95_ms` | ms, 10s | correlated dynamic edge spans | chưa có calibrated counterfactual model | gián tiếp | blocked identity/action response |

## Redis conclusion

Với **frozen sampled-Jaeger semantics và dữ liệu hiện có**, `redis-cart` và edge `cartservice → redis-cart` không thể được xác định từ quan sát đã thu: cả D1 TRAIN lẫn D1 VALID có 0 rows. Không được suy ra edge từ static graph, nhân sampling rate, hoặc điền zero. Mệnh đề “sẽ không bao giờ quan sát được” chưa được chứng minh toàn cục; mệnh đề đúng hiện tại là “không observable trong population/collection hiện có”.

Minimal unblock experiment: một matched `cartservice +1/HOLD` hoặc trace-focused campaign, HPA disabled, ghi sampling configuration và dynamic caller/callee Jaeger identity, đồng thời thu Prometheus memory/RX/TX, desired/ready/available/API clocks và client QoS. Acceptance: Redis node và edge có provenance cùng semantics trên các bin action-relevant; nếu vẫn 0 thì contract phải giữ missing/out-of-support và scientific gate vẫn NO_GO.
