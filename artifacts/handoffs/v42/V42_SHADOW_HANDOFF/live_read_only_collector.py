"""Read-only V4.2 telemetry acquisition boundary.

Reuses load-testing/collect_metrics.py for the repository's recorded Prometheus
and Jaeger queries/semantics. Kubernetes access is GET-only through kubectl.
Any unsupported identity, missing history, failed query, stale timestamp,
unknown cooldown, or resource-contract mismatch fails closed. This is a
development shadow adapter, not a controller/executor.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
HANDOFF = Path(__file__).resolve().parent
CONTRACT = json.loads((HANDOFF / "policy_representation.json").read_text(encoding="utf-8"))
SERVICES = CONTRACT["all_services"]
CONTROLLED = CONTRACT["service_order"]
EDGES = [tuple(edge) for edge in CONTRACT["graph_edges"]]
POD_BUDGET = int(json.loads((HANDOFF / "reduced_calibration.json").read_text(encoding="utf-8"))["pod_budget"])
POD_RE = re.compile(r"^(?P<service>.+)-[a-z0-9]{5,10}-[a-z0-9]{5}$")


class CollectionBlocked(RuntimeError):
    pass


def kubectl_read(args: list[str], timeout: float = 12.0) -> dict:
    """Invoke only explicit kubectl get requests; never accept arbitrary verbs."""
    allowed = {"deployments", "pods", "hpa", "events"}
    if not args or args[0] != "get" or len(args) < 2 or args[1] not in allowed:
        raise ValueError("only kubectl get deployments|pods|hpa|events is permitted")
    cmd = ["kubectl", *args, "-o", "json", "--request-timeout=8s"]
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CollectionBlocked(f"Kubernetes read-only GET failed: {type(exc).__name__}") from exc
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise CollectionBlocked("kubectl returned invalid JSON") from exc


def _matches(selector: dict, labels: dict) -> bool:
    if not selector or not all(labels.get(k) == v for k, v in selector.get("matchLabels", {}).items()):
        return False
    for req in selector.get("matchExpressions", []):
        key, op, vals = req.get("key"), req.get("operator"), req.get("values", [])
        if op == "In" and labels.get(key) not in vals: return False
        if op == "NotIn" and labels.get(key) in vals: return False
        if op == "Exists" and key not in labels: return False
        if op == "DoesNotExist" and key in labels: return False
        if op not in {"In", "NotIn", "Exists", "DoesNotExist"}: return False
    return True


def _cpu_cores(quantity) -> float:
    if quantity is None: return 0.0
    value = str(quantity)
    if value.endswith("m"): return float(value[:-1]) / 1000.0
    if value.endswith("u"): return float(value[:-1]) / 1_000_000.0
    if value.endswith("n"): return float(value[:-1]) / 1_000_000_000.0
    return float(value)


def _cooldown_fraction(now_epoch: float, last_scale_epoch: float | None, max_event_age_sec: float = 90.0) -> float:
    if last_scale_epoch is None:
        raise CollectionBlocked("scale-event history unavailable; cooldown cannot be verified")
    age = float(now_epoch) - float(last_scale_epoch)
    if age < 0:
        raise CollectionBlocked("scale event timestamp is in the future; clock alignment is invalid")
    if age > max_event_age_sec:
        return 0.0
    return float(np.clip(1.0 - age / 90.0, 0.0, 1.0))


def inventory_from_kubernetes(namespace="online-boutique", *, now_epoch=None, max_event_age_sec=90.0):
    """Read deployment/pod/HPA/events. Unknown action cooldown fails closed."""
    deployments = kubectl_read(["get", "deployments", "-n", namespace]).get("items", [])
    pods = kubectl_read(["get", "pods", "-n", namespace]).get("items", [])
    hpas = kubectl_read(["get", "hpa", "-n", namespace]).get("items", [])
    events = kubectl_read(["get", "events", "-n", namespace]).get("items", [])
    by_name = {d.get("metadata", {}).get("name"): d for d in deployments}
    names = [s for s in SERVICES if s in by_name]
    if set(names) != set(SERVICES):
        raise CollectionBlocked("deployment identity coverage is incomplete")
    now = time.time() if now_epoch is None else float(now_epoch)
    desired, ready, physical, requests, cooldown = {}, {}, {}, {}, {}
    event_scale_time = {}
    for ev in events:
        obj = ev.get("involvedObject", {})
        name = obj.get("name", "")
        match = POD_RE.match(name)
        svc = name if name in SERVICES else (match.group("service") if match else None)
        if svc not in SERVICES or ev.get("reason") not in {"ScalingReplicaSet", "SuccessfulRescale"}:
            continue
        stamp = ev.get("eventTime") or ev.get("lastTimestamp") or ev.get("metadata", {}).get("creationTimestamp")
        if not stamp: continue
        try: epoch = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
        except (ValueError, TypeError): continue
        event_scale_time[svc] = max(event_scale_time.get(svc, -math.inf), epoch)
    for svc in SERVICES:
        d = by_name[svc]; spec = d.get("spec", {}); status = d.get("status", {})
        if type(spec.get("replicas")) is not int: raise CollectionBlocked(f"desired replicas missing: {svc}")
        desired[svc] = spec["replicas"]
        selected = [p for p in pods if _matches(spec.get("selector", {}), p.get("metadata", {}).get("labels", {}))
                    and p.get("status", {}).get("phase") not in {"Succeeded", "Failed"}]
        physical[svc] = len(selected)
        ready[svc] = sum(any(c.get("type") == "Ready" and c.get("status") == "True"
                                 for c in p.get("status", {}).get("conditions", [])) for p in selected)
        per_pod = []
        for p in selected:
            cs = p.get("spec", {}).get("containers", [])
            app = [c for c in cs if c.get("name") not in {"istio-proxy", "istio-init", "POD"}]
            if not app: raise CollectionBlocked(f"application container identity missing: {svc}")
            per_pod.append(sum(_cpu_cores(c.get("resources", {}).get("requests", {}).get("cpu")) for c in app))
        if per_pod and not np.allclose(per_pod, CONTRACT["request_per_pod"][SERVICES.index(svc)], rtol=0, atol=1e-6):
            raise CollectionBlocked(f"per-pod CPU request differs from frozen contract: {svc}")
        if not per_pod: raise CollectionBlocked(f"cannot verify per-pod CPU request with no physical pod: {svc}")
        requests[svc] = float(np.median(per_pod))
        last = event_scale_time.get(svc)
        try:
            cooldown[svc] = _cooldown_fraction(now, last, max_event_age_sec)
        except CollectionBlocked as exc:
            raise CollectionBlocked(f"{svc}: {exc}") from exc
    if any(h.get("spec", {}).get("scaleTargetRef", {}).get("name") in SERVICES for h in hpas):
        hpa_targets = [h["spec"]["scaleTargetRef"]["name"] for h in hpas
                       if h.get("spec", {}).get("scaleTargetRef", {}).get("name") in SERVICES]
    else: hpa_targets = []
    return {"desired": [desired[s] for s in SERVICES], "ready": [ready[s] for s in SERVICES],
            "physical": [physical[s] for s in SERVICES], "request_per_pod": [requests[s] for s in SERVICES],
            "cooldown": [cooldown[s] for s in SERVICES], "hpa_targets": hpa_targets,
            "resource_verification": "cpu_requests_and_pod_counts_only; node schedulability not established"}


def acquire_history(prometheus_url, jaeger_url, namespace, end_epoch=None, *, timeout=15):
    """Use the repo collector and frozen forecast_data transforms for 18 bins.

    Fetches 24 causal bins because the canonical forecast_data pipeline drops
    its six-bin warm-up. Missing resource samples, failed queries, truncated
    traces, or incomplete Jaeger service registration are fatal.
    """
    collector_dir = ROOT / "load-testing"
    if not collector_dir.is_dir(): raise CollectionBlocked("repository telemetry collector is absent")
    sys.path.insert(0, str(collector_dir))
    try:
        import collect_metrics as cm
    except Exception as exc:
        raise CollectionBlocked(f"existing telemetry collector unavailable: {type(exc).__name__}") from exc
    end = int((time.time() if end_epoch is None else end_epoch) // 10) * 10
    start = end - 240
    report = {"prometheus_series": {}, "jaeger_truncated_windows": 0, "jaeger_failed_queries": [],
              "prometheus_query_failures": []}
    node = cm.collect_prometheus(prometheus_url, namespace, start, end, 10, "40s", report)
    if report["prometheus_query_failures"]: raise CollectionBlocked("Prometheus required feature query failed")
    if any(report["prometheus_series"].get(k, 0) == 0 for k in ("cpu_cores", "mem_bytes", "net_rx_bps", "net_tx_bps", "replicas")):
        raise CollectionBlocked("required Prometheus series absent")
    edges, services = cm.collect_jaeger(jaeger_url, namespace, start, end, 10, 1500, report)
    required_trace_services = {s for s in SERVICES if s != "redis-cart"}
    if set(report.get("jaeger_services", {})) != required_trace_services:
        raise CollectionBlocked("Jaeger traced service coverage differs from registered training sources")
    if report["jaeger_failed_queries"] or report["jaeger_truncated_windows"]:
        raise CollectionBlocked("Jaeger query failed or returned truncated trace windows")
    if not services: raise CollectionBlocked("no Jaeger sampled server spans in causal history")
    # Match the notebook's exact D1 feature path: prepare_runs then
    # build_run_arrays(correct_coverage=False), retaining observed-span rates.
    import pandas as pd
    from forecast_data import prepare_runs, build_run_arrays
    node_rows = []
    for (stamp, svc), fields in node.items():
        row = {"timestamp": stamp, "service": svc}
        row.update(fields)
        node_rows.append(row)
    svc_rows = []
    for (stamp, svc), agg in services.items():
        svc_rows.append({"timestamp": stamp, "service": svc, "request_count": agg["n"],
                         "error_count": agg["err"], "latency_p50_ms": cm._pct(agg["lat"], .5),
                         "latency_p95_ms": cm._pct(agg["lat"], .95)})
    edge_rows = []
    for (stamp, src, dst), agg in edges.items():
        edge_rows.append({"timestamp": stamp, "source": src, "target": dst,
                          "call_count": agg["n"], "error_count": agg["err"],
                          "latency_p50_ms": cm._pct(agg["lat"], .5),
                          "latency_p95_ms": cm._pct(agg["lat"], .95)})
    run = {"key": "live-read-only", "scenario": "live", "meta": {"start": start, "end": end},
           "node": pd.DataFrame(node_rows), "svc": pd.DataFrame(svc_rows),
           "edge": pd.DataFrame(edge_rows), "locust": pd.DataFrame(), "report": report}
    prepare_runs([run])
    x_all, e_all, _, _ = build_run_arrays(run, EDGES, correct_coverage=False)
    if len(x_all) < 18 or len(e_all) < 18:
        raise CollectionBlocked("canonical feature pipeline did not produce 18 complete causal bins")
    x, e = x_all[-18:], e_all[-18:]
    from forecast_data import NF, EF
    x = x[:, :, [NF.index(name) for name in CONTRACT["node_features"]]]
    e = e[:, :, [EF.index(name) for name in CONTRACT["edge_features"]]]
    # The training preprocessing has explicit zero-fill for absent sampled Jaeger
    # rows. Prometheus resource channels are required measurements and may not
    # silently use the pipeline's generic missing-value fill.
    raw_fields = ("cpu_cores", "cpu_sidecar_cores", "mem_bytes", "net_rx_bps", "net_tx_bps", "replicas")
    required_samples = [(start + 60 + i * 10, svc) for i in range(18) for svc in SERVICES]
    for key in required_samples:
        fields = node.get(key)
        if not fields or any(fields.get(name) is None for name in raw_fields):
            raise CollectionBlocked("required Prometheus resource observation missing in the 18-bin window")
    # forecast_data maps samples at start+bin*10 to bin index `bin`; after
    # dropping indices 0..5, the trained 18-sample history is t=6..23.
    bin_ends = [start + 60 + i * 10 for i in range(18)]
    return {"start_epoch": start, "end_epoch": end, "node_history": x, "edge_history": e,
            "bin_end_epoch": bin_ends, "missingness_validated": True,
            "provenance": "Prometheus range API + Jaeger sampled spans; canonical forecast_data preprocessing",
            "request_window": "40s trailing CPU; 10s bins; source 240s; six canonical warm-up bins removed",
            "report": report}


def validate_history_payload(payload, *, max_age_sec=20.0, now_epoch=None):
    """Strict gate for a caller-provided complete tensor before model inference."""
    if not isinstance(payload, dict): raise CollectionBlocked("history payload must be an object")
    x = np.asarray(payload.get("node_history"), dtype=np.float32)
    e = np.asarray(payload.get("edge_history"), dtype=np.float32)
    stamps = payload.get("bin_end_epoch")
    now = time.time() if now_epoch is None else float(now_epoch)
    if x.shape != (18, 11, 10) or e.shape != (18, 15, 3): raise CollectionBlocked("tensor dimensions mismatch")
    if not np.isfinite(x).all() or not np.isfinite(e).all(): raise CollectionBlocked("missing/nonfinite tensor values")
    if not isinstance(stamps, list) or len(stamps) != 18 or any(type(v) not in (int, float) for v in stamps):
        raise CollectionBlocked("18 explicit bin end timestamps required")
    if any(b - a != 10 for a, b in zip(stamps, stamps[1:])): raise CollectionBlocked("bins are not contiguous 10s intervals")
    if stamps[-1] > now or now - stamps[-1] > max_age_sec: raise CollectionBlocked("latest completed observation is stale or future dated")
    if payload.get("missingness_validated") is not True: raise CollectionBlocked("missingness/provenance not validated")
    return x, e


def infer_validated_snapshot(history, inventory, *, backend="sb3", policies=None, now_epoch=None):
    """Produce auditable, read-only decisions from an acquired live snapshot."""
    now = time.time() if now_epoch is None else float(now_epoch)
    x, e = validate_history_payload(history, now_epoch=now)
    if not str(inventory.get("resource_verification", "")).startswith("cpu_requests_and_pod_counts_only"):
        # Equality is intentionally strict; no optimistic resource admission.
        raise CollectionBlocked("live resource verification evidence unavailable")
    for key in ("desired", "ready", "physical", "request_per_pod", "cooldown"):
        values = np.asarray(inventory.get(key), dtype=float)
        if values.shape != (11,) or not np.isfinite(values).all():
            raise CollectionBlocked(f"live inventory field invalid: {key}")
    if sum(inventory["physical"]) > POD_BUDGET or sum(inventory["desired"]) > POD_BUDGET:
        raise CollectionBlocked("current inventory exceeds trained simulator budget")
    if any(inventory[k][9] != 1 for k in ("desired", "ready", "physical")):
        raise CollectionBlocked("Redis fixed-one replica contract violated")
    from shadow_policy import ShadowPolicy, POLICIES
    policy_engine = ShadowPolicy(backend=backend)
    selected = POLICIES if policies is None else tuple(policies)
    latest = float(history["bin_end_epoch"][-1])
    snapshot = {"telemetry_valid": True, "node_history": x, "edge_history": e,
                "desired": inventory["desired"], "ready": inventory["ready"],
                "physical": inventory["physical"], "cooldown": inventory["cooldown"],
                "request_per_pod": inventory["request_per_pod"]}
    forecast = policy_engine.predictor.predict(x[None], e[None])[0]
    decisions = [policy_engine.decide(name, snapshot) for name in selected]
    if any(not d["action_mask"][d["action_id"]] or d["executed"] is not False for d in decisions):
        raise CollectionBlocked("illegal action or executor flag in shadow inference")
    forecast_by_policy = {}
    idx = {svc: i for i, svc in enumerate(SERVICES)}
    for name in selected:
        if name == "PREDICTIVE_PPO":
            forecast_by_policy[name] = {svc: {"30s": {"sampled_rps": float(forecast[2, idx[svc], 0]), "cpu_cores": float(forecast[2, idx[svc], 1])},
                                               "60s": {"sampled_rps": float(forecast[5, idx[svc], 0]), "cpu_cores": float(forecast[5, idx[svc], 1])}}
                                        for svc in CONTROLLED}
        elif name == "PERSISTENCE_PPO":
            forecast_by_policy[name] = {svc: {"30s": {"sampled_rps": float(x[-1, idx[svc], 0]), "cpu_cores": float(x[-1, idx[svc], 5])},
                                               "60s": {"sampled_rps": float(x[-1, idx[svc], 0]), "cpu_cores": float(x[-1, idx[svc], 5])}}
                                        for svc in CONTROLLED}
        else:
            forecast_by_policy[name] = None
    return {"schema": "v42_live_shadow_decision_v1", "mode": "READ_ONLY_SHADOW",
            "observed_bin_end_epoch": latest, "computed_epoch": now,
            "telemetry_age_sec": now - latest, "source_quality": {
                "prometheus_jaeger_provenance": history["provenance"],
                "prometheus_jaeger_query_report": history["report"],
                "missingness_validated": history["missingness_validated"],
                "timestamp_count": len(history["bin_end_epoch"]),
                "node_shape": list(x.shape), "edge_shape": list(e.shape),
                "resource_verification": inventory["resource_verification"],
                "hpa_targets": inventory["hpa_targets"]},
            "gatgru_reference_forecast_6x11x2_rps_cpu": forecast.tolist(),
            "policy_forecasts_30_60s": forecast_by_policy, "decisions": decisions,
            "executed": False, "cluster_mutations": 0}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prometheus", required=True); ap.add_argument("--jaeger", required=True)
    ap.add_argument("--namespace", default="online-boutique"); ap.add_argument("--out", required=True)
    ap.add_argument("--backend", choices=("sb3", "torch"), default="sb3")
    ap.add_argument("--decisions", type=int, default=20, help="maximum valid shadow cycles; no policy actions are executed")
    ap.add_argument("--period-sec", type=float, default=30.0)
    args = ap.parse_args(argv)
    if not 1 <= args.decisions <= 20 or args.period_sec < 10:
        raise SystemExit("decisions must be 1..20 and period-sec must be at least 10")
    started = time.time()
    result = {"mode": "READ_ONLY_SHADOW", "executed": False, "started_epoch": started,
              "requested_shadow_cycles": args.decisions, "valid_shadow_cycles": 0,
              "valid_policy_decisions": 0, "skipped_cycles": [], "status": "BLOCKED",
              "actions_executed": 0, "cluster_mutations": 0}
    out = Path(args.out); log_path = out.with_suffix(".jsonl")
    if log_path.exists(): raise SystemExit(f"Refusing to overwrite existing shadow log: {log_path}")
    for idx in range(args.decisions):
        due = started + idx * args.period_sec
        if idx and time.time() < due: time.sleep(due - time.time())
        try:
            history = acquire_history(args.prometheus, args.jaeger, args.namespace)
            inventory = inventory_from_kubernetes(args.namespace)
            decision = infer_validated_snapshot(history, inventory, backend=args.backend)
            decision["cycle_index"] = idx
            with log_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(decision, ensure_ascii=False, separators=(",", ":")) + "\n")
            result["valid_shadow_cycles"] += 1
            result["valid_policy_decisions"] += len(decision["decisions"])
            result["last_valid_cycle_epoch"] = decision["computed_epoch"]
            result["status"] = "TARGET_REACHED" if result["valid_shadow_cycles"] == args.decisions else "PARTIAL"
        except CollectionBlocked as exc:
            result["skipped_cycles"].append({"cycle_index": idx, "reason": str(exc), "time_epoch": time.time()})
            # Fail fast when a required source is unreachable; retrying would not
            # add evidence and may create unnecessary read load on the endpoint.
            break
    result["finished_epoch"] = time.time()
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": result["status"], "valid_shadow_cycles": result["valid_shadow_cycles"],
                      "valid_policy_decisions": result["valid_policy_decisions"],
                      "skipped_cycles": result["skipped_cycles"]}, ensure_ascii=False))
    return 0 if result["status"] != "BLOCKED" else 2


if __name__ == "__main__": raise SystemExit(main())
