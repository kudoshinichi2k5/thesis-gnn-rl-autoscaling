"""Factual replay validation for the existing request-stage simulator.

No fitting or policy optimization occurs here.  D1 TRAIN-only replay is compared
to complete/compatible measurements in fixed 30-second windows.
"""
from __future__ import annotations

import csv
import io
import json
import math
import random
import hashlib
from collections import defaultdict
from pathlib import Path
from statistics import median
from typing import Iterable, Mapping

from boutique_request_paths import operation_stages
from control_oriented_simulator import ServiceSpec
from request_queue_simulator import CONTROLLED, RequestQueueSimulator


SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice",
    "currencyservice", "emailservice", "paymentservice",
    "productcatalogservice", "recommendationservice", "redis-cart",
    "shippingservice",
)

REPRESENTATIVE_EXECUTIONS = {
    "nhpp": "1dd565e9b789d6b6cb22",
    "mmpp": "f44a52f17e188be177d9",
    "onoff": "8928a94fc5d7b48f95e7",
    "pareto": "294e916740b8975d3498",
}

REPLAY_MODULES = (
    "request_queue_simulator.py",
    "boutique_request_paths.py",
    "session_workload.py",
    "control_oriented_simulator.py",
    "request_queue_gym.py",
    "factual_replay_validation.py",
)


def _rows(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("CSV header is missing")
    return list(reader)


def _finite(value: object) -> float:
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError("invalid nonnegative finite replay measurement")
    return result


def relative_epoch(epoch: object, origin_epoch: float) -> float:
    relative = float(epoch) - origin_epoch
    if not math.isfinite(relative):
        raise ValueError("invalid replay-relative timestamp")
    return relative


def _read_csv_file(path: Path) -> list[dict[str, str]]:
    return _rows(path.read_text(encoding="utf-8-sig"))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def resolve_duplicate_campaigns(dataset_root: Path) -> Path:
    candidates = sorted(dataset_root.rglob("digital-twin-calibration-v2-official-v6-2-rsync"))
    if not candidates:
        raise FileNotFoundError("authorized D1 campaign copy is missing")
    identities: dict[str, tuple[Path, dict[str, str]]] = {}
    relevant = (
        "meta.json", "node_metrics.csv", "service_metrics.csv",
        "arrival_trace.csv", "capacity_events.jsonl", "client_requests.csv",
        "client_windows_30s.csv", "locust_stats_history.csv",
    )
    for candidate in candidates:
        hashes = {}
        for execution in candidate.iterdir():
            if not execution.is_dir():
                continue
            for filename in relevant:
                path = execution / filename
                if path.is_file():
                    hashes[f"{execution.name}/{filename}"] = _sha256_file(path)
        fingerprint = json.dumps(hashes, sort_keys=True, separators=(",", ":"))
        identities.setdefault(hashlib.sha256(fingerprint.encode()).hexdigest(), (candidate, hashes))
    if len(identities) != 1:
        raise ValueError("conflicting D1 campaign copies detected")
    return next(iter(identities.values()))[0]


def resolve_verified_module_root(dataset_root: Path) -> Path:
    candidates = {
        path.parent.resolve()
        for name in REPLAY_MODULES
        for path in dataset_root.rglob(name)
    }
    if not candidates:
        raise FileNotFoundError("no packaged replay modules found")
    identities: dict[str, tuple[Path, dict[str, str]]] = {}
    for root in candidates:
        hashes = {}
        for name in REPLAY_MODULES:
            path = root / name
            if path.is_file():
                hashes[name] = _sha256_file(path)
        fingerprint = json.dumps(hashes, sort_keys=True, separators=(",", ":"))
        identities.setdefault(hashlib.sha256(fingerprint.encode()).hexdigest(), (root, hashes))
    if len(identities) != 1:
        raise ValueError("multiple conflicting packaged simulator versions detected")
    root, hashes = next(iter(identities.values()))
    if set(hashes) != set(REPLAY_MODULES):
        raise FileNotFoundError("one complete replay module package is missing")
    return root


def _operation_from_endpoint(endpoint: str) -> str | None:
    endpoint = endpoint.strip()
    if endpoint == "GET /":
        return "browse"
    if endpoint.startswith("GET /product/"):
        return "product"
    if endpoint == "GET /cart":
        return "view_cart"
    if endpoint == "POST /cart":
        return "add"
    if endpoint == "POST /cart/checkout":
        return "checkout"
    if endpoint == "POST /setCurrency":
        return "currency"
    return None


def authorize_replay_executions(
    authorized_ids: Iterable[str],
) -> dict[str, str]:
    authorized = set(authorized_ids)
    missing = {
        scenario: execution
        for scenario, execution in REPRESENTATIVE_EXECUTIONS.items()
        if execution not in authorized
    }
    if missing:
        raise PermissionError(
            "representative replay execution is absent or unauthorized: "
            + json.dumps(missing, sort_keys=True)
        )
    return dict(REPRESENTATIVE_EXECUTIONS)


def bounded_scale_action(
    service: str,
    current: int,
    target: int,
    minimum: int,
    maximum: int,
) -> int:
    if service == "redis-cart":
        if target != 1:
            raise ValueError("redis-cart must remain at exactly one replica")
        return 0
    if type(target) is not int or target < minimum or target > maximum:
        raise ValueError(
            f"{service}: target replica {target} outside {minimum}..{maximum}"
        )
    if abs(target - current) > 1:
        raise ValueError(
            f"{service}: target change {current}->{target} exceeds one replica "
            "per 30-second replay interval"
        )
    return target - current


def _initial_and_schedule(
    campaign: Path,
    execution_id: str,
) -> tuple[dict[str, int], dict[int, dict[str, int]], float, dict[str, tuple[float, float]], float]:
    node = _read_csv_file(campaign / execution_id / "node_metrics.csv")
    first = {}
    for row in sorted(node, key=lambda item: float(item["timestamp"])):
        service = row["service"]
        if service in SERVICES and service not in first:
            first[service] = int(round(_finite(row["replicas"])))
    if set(first) != set(SERVICES):
        raise ValueError(f"{execution_id}: initial replica vector is incomplete")

    events = [
        json.loads(line)
        for line in (campaign / execution_id / "capacity_events.jsonl")
        .read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    start = next((event for event in events if event.get("kind") == "start"), None)
    if start is None:
        raise ValueError(f"{execution_id}: missing capacity start event")
    profile = start["profile"]
    initial_profile = profile.get("replicas")
    if not isinstance(initial_profile, dict):
        raise ValueError(f"{execution_id}: missing initial replica profile")
    initial = dict(first)
    initial.update({
        service: int(initial_profile.get(service, first[service]))
        for service in SERVICES
        if service != "redis-cart"
    })
    initial["redis-cart"] = 1
    if any(initial[service] < 1 for service in SERVICES):
        raise ValueError(f"{execution_id}: replica schedule has invalid initial zero")
    scheduled = {}
    for item in profile.get("schedule", []):
        scheduled[int(item["at_sec"])] = {
            service: int(item["replicas"].get(service, initial[service]))
            for service in SERVICES
            if service != "redis-cart"
        }
        scheduled[int(item["at_sec"])]["redis-cart"] = 1
    resource = {}
    for row in node:
        service = row["service"]
        if service not in SERVICES:
            continue
        request = float(row.get("cpu_request_cores") or 0)
        limit = float(row.get("cpu_limit_cores") or 0)
        if request > 0 and limit > 0:
            resource.setdefault(service, []).append((request, limit))
    resource_values = {}
    for service in SERVICES:
        pairs = resource.get(service)
        resource_values[service] = (
            median(p[0] for p in pairs),
            median(p[1] for p in pairs),
        ) if pairs else (0.1, 1.0)
    origin = float(start["epoch"]) - float(profile.get("warmup_sec", 0))
    return initial, scheduled, float(profile.get("duration_sec", 2100)), resource_values, origin


def replay_execution(
    campaign: Path,
    execution_id: str,
    nominal: Mapping[str, object],
    *,
    variant: Mapping[str, float] | None = None,
) -> dict:
    if execution_id not in set(REPRESENTATIVE_EXECUTIONS.values()):
        raise ValueError("execution is outside the predefined representative replay set")
    meta = json.loads((campaign / execution_id / "meta.json").read_text(encoding="utf-8-sig"))
    scenario = str(meta.get("scenario"))
    initial, schedule, duration, resource_values, origin = _initial_and_schedule(campaign, execution_id)

    sampling = float((variant or {}).get("sampling_fraction", 0.10))
    capacity_efficiency = float((variant or {}).get("capacity_efficiency", 0.80))
    startup = float((variant or {}).get("startup_seconds", 25.0))
    drain = float((variant or {}).get("drain_seconds", 5.0))
    rpc_ms = float((variant or {}).get("rpc_network_overhead_ms", 0.0))

    candidate_demand = nominal["cpu_demand_core_seconds_per_invocation"]
    demand = {
        service: float(candidate_demand[service]) * (sampling / 0.10)
        for service in SERVICES
    }
    # RPC overhead is not physical CPU work; it can only be reported as unsupported
    # wall-time sensitivity, never hidden in CPU demand.
    limits = nominal["service_evidence"]
    capacity = {}
    for service in SERVICES:
        limit = limits[service].get("cpu_limit_cores_observed_median")
        base_limit = float(limit) if limit is not None else 1.0
        capacity[service] = capacity_efficiency * base_limit

    maximum = {
        service: 1 if service == "redis-cart" else 4
        for service in SERVICES
    }
    minimum = dict.fromkeys(SERVICES, 1)
    specs = {}
    for service in SERVICES:
        request_cores, limit_cores = resource_values[service]
        effective_limit = limit_cores if limit_cores > 0 else 2.0
        specs[service] = ServiceSpec(request_cores, effective_limit)
        capacity[service] = capacity_efficiency * effective_limit
    sim = RequestQueueSimulator(
        specs=specs,
        demand_core_seconds=demand,
        effective_capacity_cores=capacity,
        startup_seconds=dict.fromkeys(SERVICES, startup),
        drain_seconds=dict.fromkeys(SERVICES, drain),
        initial_replicas=initial,
        min_replicas=minimum,
        max_replicas=maximum,
        tick_seconds=1.0,
        queue_limits=10000,
    )

    arrival_rows = _read_csv_file(campaign / execution_id / "arrival_trace.csv")
    client_requests_path = campaign / execution_id / "client_requests.csv"
    exact_http_operations = 0
    approximate_session_arrivals = 0
    operation_history = []
    if client_requests_path.is_file():
        client_requests = _read_csv_file(client_requests_path)
        by_session = defaultdict(list)
        for row in client_requests:
            if row.get("censored_at"):
                continue
            by_session[row["session_id"]].append(row)
        for session_id in sorted(by_session):
            cart_items = 0
            for row in sorted(by_session[session_id], key=lambda item: float(item["t_start"])):
                operation = _operation_from_endpoint(row["endpoint"])
                if operation is None:
                    continue
                relative_start = float(row["t_start"]) - origin
                if relative_start < 0 or relative_start > duration:
                    continue
                if operation == "add":
                    cart_items = min(9, cart_items + 1)
                elif operation == "checkout":
                    if cart_items == 0:
                        operation = "add"
                        cart_items = 1
                elif operation == "view_cart":
                    cart_items = min(9, cart_items)
                cart = cart_items if operation in ("view_cart", "checkout", "add") else 0
                sim.schedule(relative_start, operation_stages(operation, cart_items=cart))
                exact_http_operations += 1
                operation_history.append({
                    "source": "client_requests.csv",
                    "session_id": session_id,
                    "relative_start_sec": relative_start,
                    "operation": operation,
                    "endpoint": row["endpoint"],
                })
                if operation == "checkout":
                    cart_items = 0
    else:
        rng = random.Random(1000 + int(execution_id[:8], 16) % 100000)
        for row in arrival_rows:
            relative_start = float(row["t"])
            if relative_start > duration:
                continue
            if row["kind"] == "session":
                operation = "browse"
                operation_history.append({
                    "source": "arrival_trace_approximate",
                    "relative_start_sec": relative_start,
                    "operation": operation,
                })
            else:
                operation = rng.choice(("browse", "product", "view_cart", "add", "currency"))
                operation_history.append({
                    "source": "arrival_trace_approximate",
                    "relative_start_sec": relative_start,
                    "operation": operation,
                })
            approximate_session_arrivals += 1
            sim.schedule(relative_start, operation_stages(operation, cart_items=0))

    # Replay the recorded schedule in 30-second control intervals.
    schedule_limitations = []
    for at, target in schedule.items():
        if target.get("redis-cart", 1) != 1:
            raise ValueError(f"{execution_id}: replay attempts to scale fixed redis-cart")
    sim_cpu_windows = {service: [] for service in SERVICES}
    for interval in range(0, int(duration), 30):
        at = interval
        before = sim.snapshot()
        if at in schedule:
            target = schedule[at]
            for service in CONTROLLED:
                desired = target[service]
                current = sim.snapshot()["services"][service]["desired"]
                try:
                    delta = bounded_scale_action(
                        service, current, desired,
                        minimum[service], maximum[service],
                    )
                except ValueError as exc:
                    if "exceeds one replica" in str(exc):
                        schedule_limitations.append(
                            f"{execution_id}/{service}/{at}: "
                            f"recorded {current}->{desired} not representable in "
                            "a 30-second one-replica step"
                        )
                        continue
                    raise
                if delta:
                    applied = sim.scale({
                        **dict.fromkeys(CONTROLLED, 0),
                        service: delta,
                    })
                    if applied.get(service) != delta:
                        raise RuntimeError(
                            f"{execution_id}: bounded action rejected for {service}"
                        )
        sim.advance(30)
        after = sim.snapshot()
        for service in SERVICES:
            consumed = (
                after["services"][service]["cpu_core_seconds"]
                - before["services"][service]["cpu_core_seconds"]
            )
            sim_cpu_windows[service].append(consumed / 30.0)

    snapshot = sim.snapshot()
    window_seconds = 30
    measured_cpu_windows = {service: defaultdict(list) for service in SERVICES}
    for row in _read_csv_file(campaign / execution_id / "node_metrics.csv"):
        timestamp = _finite(row["timestamp"])
        relative = timestamp - origin
        if 0 <= relative < duration:
            start = int(relative // window_seconds) * window_seconds
            measured_cpu_windows[row["service"]][start].append(_finite(row["cpu_cores"]))

    completed = []
    for request in sim.requests.values():
        if request.completed_at is not None:
            completed.append(request.completed_at)

    simulated_throughput = []
    for start in range(0, int(duration), window_seconds):
        count = sum(start <= value < start + window_seconds for value in completed)
        simulated_throughput.append({"window_start_sec": start,
                                     "completed_operations": count,
                                     "completed_per_second": count / window_seconds})

    client_windows = _read_csv_file(campaign / execution_id / "client_windows_30s.csv")
    measured_throughput = []
    actual_completion_windows = []
    for row in client_windows:
        epoch = _finite(row.get("timestamp") or row.get("timestamp_epoch"))
        relative = epoch - origin
        if 0 <= relative < duration:
            count = int(float(row.get("completion_count", 0) or 0))
            measured_throughput.append({
                "window_start_sec": int(relative // window_seconds) * window_seconds,
                "window_start_epoch": epoch,
                "completed_operations": count,
                "completed_per_second": count / window_seconds,
                "population": "completed_http_operations",
            })
            if row.get("completion_count") and count > 0:
                actual_completion_windows.append({
                    "window_start_sec": int(relative // window_seconds) * window_seconds,
                    "window_start_epoch": epoch,
                    "completion_count": count,
                    "latency_p95_ms": (
                        _finite(row["latency_p95_ms"])
                        if row.get("latency_p95_ms") not in (None, "", "N/A")
                        else None
                    ),
                })

    def percentile(values: list[float], fraction: float) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * fraction))))
        return ordered[index]

    actual_client_requests = []
    if client_requests_path.is_file():
        actual_client_requests = _read_csv_file(client_requests_path)
    latency_rows = []
    for start in range(0, int(duration), window_seconds):
        simulated_latencies = [
            (request.completed_at - request.arrival) * 1000.0
            for request in sim.requests.values()
            if request.completed_at is not None
            and start <= request.completed_at < start + window_seconds
        ]
        actual_latencies = []
        for row in actual_client_requests:
            end_epoch = float(row["t_end"])
            if start <= end_epoch - origin < start + window_seconds:
                if row.get("censored_at"):
                    continue
                actual_latencies.append(_finite(row["latency_ms"]))
        latency_rows.append({
            "window_start_sec": start,
            "measured_p50_ms": percentile(actual_latencies, 0.50),
            "measured_p95_ms": percentile(actual_latencies, 0.95),
            "measured_mean_ms": (
                sum(actual_latencies) / len(actual_latencies)
                if actual_latencies else None
            ),
            "measured_count": len(actual_latencies),
            "simulated_p50_ms": percentile(simulated_latencies, 0.50),
            "simulated_p95_ms": percentile(simulated_latencies, 0.95),
            "simulated_mean_ms": (
                sum(simulated_latencies) / len(simulated_latencies)
                if simulated_latencies else None
            ),
            "simulated_count": len(simulated_latencies),
            "comparison_status": (
                "SUPPORTED_COMPLETION_COHORT"
                if exact_http_operations > 0 and actual_latencies
                else "UNSUPPORTED_REQUEST_POPULATION_NOT_ALIGNED"
            ),
        })

    cpu_rows = []
    for service in SERVICES:
        measured_values = [
            median(values)
            for values in measured_cpu_windows[service].values()
            if values
        ]
        simulated_values = sim_cpu_windows[service]
        measured_mean = (
            sum(measured_values) / len(measured_values)
            if measured_values else None
        )
        simulated_mean = (
            sum(simulated_values) / len(simulated_values)
            if simulated_values else None
        )
        cpu_rows.append({
            "service": service,
            "measured_mean_of_30s_medians_cores": measured_mean,
            "simulated_mean_of_30s_means_cores": simulated_mean,
            "unit": "mean CPU cores",
            "absolute_error_cores": (
                None if measured_mean is None or simulated_mean is None
                else abs(simulated_mean - measured_mean)
            ),
            "relative_error": (
                None if measured_mean in (None, 0) or simulated_mean is None
                else abs(simulated_mean - measured_mean) / measured_mean
            ),
        })

    return {
        "execution_id": execution_id,
        "scenario": scenario,
        "scheduled_arrivals": exact_http_operations + approximate_session_arrivals,
        "scheduled_session_arrivals": approximate_session_arrivals,
        "exact_http_operations": exact_http_operations,
        "operation_history_source": (
            "client_requests.csv" if exact_http_operations > 0
            else "arrival_trace_approximate_session_semantics"
        ),
        "operation_history": operation_history,
        "duration_sec": duration,
        "rpc_network_overhead_ms": rpc_ms,
        "rpc_sensitivity_effect": "UNSUPPORTED_IN_REQUEST_QUEUE_CORE",
        "schedule_limitations": schedule_limitations,
        "cpu": cpu_rows,
        "throughput_windows": {
            "simulated": simulated_throughput,
            "measured_completion_windows": measured_throughput,
            "population": "completed_http_operations",
        },
        "client_latency_completion_windows": latency_rows,
        "request_accounting": {
            "offered": snapshot["offered_requests"],
            "admitted": snapshot["admitted_requests"],
            "completed": snapshot["requests"]["completed"],
            "rejected": snapshot["rejected_requests"],
            "cancelled": snapshot["requests"]["cancelled"],
            "unfinished": snapshot["unfinished_requests"],
            "conserved": (
                snapshot["offered_requests"]
                == snapshot["requests"]["completed"] + snapshot["rejected_requests"]
                + snapshot["requests"]["cancelled"] + snapshot["unfinished_requests"]
            ),
        },
        "variant": {
            "sampling_fraction": sampling,
            "capacity_efficiency": capacity_efficiency,
            "startup_seconds": startup,
            "drain_seconds": drain,
            "rpc_network_overhead_ms": rpc_ms,
        },
    }


def run_replay_validation(
    campaign: Path,
    nominal: Mapping[str, object],
    authorized_ids: Iterable[str] | None = None,
) -> dict:
    if authorized_ids is not None:
        authorize_replay_executions(authorized_ids)
    variant_cases = {
        "nominal": {"sampling_fraction": 0.10, "capacity_efficiency": 0.80,
                    "startup_seconds": 25.0, "drain_seconds": 5.0,
                    "rpc_network_overhead_ms": 0.0},
        "low_capacity_slow_readiness": {"sampling_fraction": 0.05,
                    "capacity_efficiency": 0.60, "startup_seconds": 35.0,
                    "drain_seconds": 10.0, "rpc_network_overhead_ms": 10.0},
        "high_capacity_fast_readiness": {"sampling_fraction": 0.20,
                    "capacity_efficiency": 1.00, "startup_seconds": 15.0,
                    "drain_seconds": 2.0, "rpc_network_overhead_ms": 0.0},
    }
    executions = []
    for scenario, execution_id in REPRESENTATIVE_EXECUTIONS.items():
        campaign_execution = campaign / execution_id
        if not campaign_execution.is_dir():
            raise FileNotFoundError(
                f"required authorized representative execution missing: "
                f"{scenario}/{execution_id}"
            )
        executions.append({
            "scenario": scenario,
            "variants": {
                name: replay_execution(
                    campaign, execution_id, nominal, variant=variant
                )
                for name, variant in variant_cases.items()
            },
        })

    missing = sorted(set(REPRESENTATIVE_EXECUTIONS) - {
        row["scenario"] for row in executions
    })
    return {
        "schema": "factual-replay-validation-v1",
        "status": "SIM_REPLAY_LIMITED",
        "sealed_test_accessed": False,
        "action_causal_claim": False,
        "selected_executions": REPRESENTATIVE_EXECUTIONS,
        "missing_scenarios": missing,
        "predeclared_variant_cases": variant_cases,
        "executions": executions,
        "limitations": [
            "D1 replay is factual and cannot establish action-causal validity.",
            "Operation mix and arrivals are reconstructed deterministically for representative replay.",
            "Jaeger spans are not converted to a complete invocation census.",
            "The request-stage core has no RPC/network wall-time parameter; RPC sensitivity is unsupported.",
            "Client p95 is reported only when a matching completion-window CSV is available.",
            "Repeated D1 windows are correlated, not independent traces.",
        ],
    }
