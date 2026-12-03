"""Build current-configuration app/full Pod vectors without touching the simulator."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
R30 = HERE.parent
sys.path.insert(0, str(R30))
from full_pod_accounting import from_kubernetes_spec, integrate_physical_request_cost
from integrated_pipeline import SERVICES

pods = json.loads((R30 / "current_preflight/pods_all.json").read_text())["items"]
observed = {}
for pod in pods:
    if pod["metadata"]["namespace"] != "online-boutique": continue
    service = pod["metadata"].get("labels", {}).get("app")
    if service not in (*SERVICES, "redis-cart"): continue
    request = from_kubernetes_spec(pod["spec"])
    observed.setdefault(service, []).append((pod["metadata"]["uid"], request))
if set(observed) != set((*SERVICES, "redis-cart")) or sum(len(v) for v in observed.values()) != 13:
    raise RuntimeError("current app Pod inventory incomplete")
vectors = {}
for service, pods_for_service in observed.items():
    values = {request for _, request in pods_for_service}
    if len(values) != 1: raise RuntimeError("per-Pod requests differ within service")
    req = values.pop()
    vectors[service] = req
baseline = {service: len(items) for service, items in observed.items()}
current = integrate_physical_request_cost([(0, 1, baseline)], vectors)
minimum = {service: 1 for service in vectors}
minimum_cost = integrate_physical_request_cost([(0, 1, minimum)], vectors)
summary = {"source": "current_preflight/pods_all.json; current configuration only",
           "pod_count": 13, "baseline": baseline,
           "vectors": {service: {"app_cpu_cores": req.app_cpu_cores,
                                 "full_cpu_cores": req.full_cpu_cores,
                                 "app_memory_bytes": req.app_memory_bytes,
                                 "full_memory_bytes": req.full_memory_bytes,
                                 "pod_uids": [uid for uid, _ in observed[service]]}
                       for service, req in sorted(vectors.items())},
           "current_one_second_cost": current, "one_each_one_second_cost": minimum_cost,
           "historical_sidecar_parity": "not established for E74; E74 rescore assumes current 100m sidecar"}
(HERE / "current_full_pod_vectors.json").write_text(json.dumps(summary, indent=2))
print(json.dumps({"pod_count": 13, "current_app_cpu": current["app_cpu_core_seconds"],
                  "current_full_cpu": current["full_pod_cpu_core_seconds"],
                  "min_app_cpu": minimum_cost["app_cpu_core_seconds"],
                  "min_full_cpu": minimum_cost["full_pod_cpu_core_seconds"]}))
