import csv
import hashlib
import importlib
import json
import sys
from pathlib import Path

import pytest

from research.controller_evaluation import _client_summary, _cpu_request_seconds, evaluate_block

LOAD = Path(__file__).resolve().parents[1] / "load-testing"
sys.path.insert(0, str(LOAD))
arrival = importlib.import_module("arrival_models")
config = importlib.import_module("scenarios.mmpp").CONFIG
executor = importlib.import_module("cross_scenario_live_executor")


def inventory(epoch, frontend=1):
    def row(name, count):
        return {"uid": name, "template_sha256": name, "ownership_sha256": name,
                "desired": count, "ready": count, "physical": count, "pending": 0, "terminating": 0}
    names = ("frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
             "emailservice", "paymentservice", "productcatalogservice", "recommendationservice",
             "redis-cart", "shippingservice")
    deployments = {name: row(name, frontend if name == "frontend" else 1) for name in names}
    return {"observed_epoch": epoch, "physical_total": frontend + 10, "deployments": deployments}


def build_block(tmp_path):
    coordinator = executor.load_coordinator()
    trace = arrival.build_trace(arrival.scaled_config(config, 0.1), 60, 7)
    pair = {"scenario": "mmpp", "seed": 7, "load_multiplier": 0.1,
            "trace_identity": {"duration_sec": 60,
                               "events_sha256": coordinator.digest(trace["events"]),
                               "rate_sha256": coordinator.digest(trace["rate"])}}
    required = ("locustfile.py", "arrival_models.py", "collect_metrics.py",
                "run-profile-loadgen.sh", "mmpp.py")
    hashes = {name: hashlib.sha256(name.encode()).hexdigest() for name in required}
    registry = {"source_hashes": {f"load-testing/{name}": value for name, value in hashes.items()}}
    arms = []
    for controller in ("hpa", "reactive", "predictive"):
        root = tmp_path / controller
        root.mkdir()
        arrival.write_trace(trace, root)
        origin = 1000
        marker = {"trace_start_epoch": origin, "scenario": "mmpp", "seed": 7,
                  "trace_sha256": arrival.trace_identity(trace)}
        (root / "driver_started.json").write_text(json.dumps(marker))
        sessions, requests = [], []
        for index, event in enumerate(trace["events"]):
            session = f"mmpp-7-{index}"
            start = origin + event["t"]
            planned = event["size"] + 1
            sessions.append([session, start, start, event["size"], planned, 0, event["kind"],
                             event["source"], planned, 0, "completed", ""])
            for _ in range(planned):
                requests.append([session, len(requests) + 1, start, start + 0.1, 200, 100, "", ""])
        def write_csv(name, fields, rows):
            with (root / name).open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(fields)
                writer.writerows(rows)
        write_csv("sessions.csv", ["session_id", "scheduled_ts", "actual_start_ts", "planned_size",
                                   "actual_size", "dropped", "kind", "source", "planned_requests",
                                   "lag_ms", "outcome", "censored_at"], sessions)
        write_csv("client_requests.csv", ["session_id", "request_id", "t_start", "t_end", "status",
                                         "latency_ms", "error", "censored_at"], requests)
        count = len(trace["events"])
        driver = {"trace_start_epoch": origin, "scenario": "mmpp", "seed": 7, "duration": 60,
                  "trace_events_total": count, "planned": count, "started": count, "dropped": 0,
                  "completed": count, "failed": 0, "unfinished": 0, "sessions_started": count,
                  "sessions_completed": count, "driver_exceptions": 0, "session_censored": 0,
                  "requests_started": len(requests), "requests_completed": len(requests),
                  "request_censored": 0}
        (root / "driver_report.json").write_text(json.dumps(driver))
        meta = {"scenario": "mmpp", "seed": 7, "duration_sec": 60, "load_multiplier": 0.1,
                "start": origin, "locust_exit_code": 0, "profiling": {"execution_id": controller},
                "code_sha256": hashes}
        (root / "meta.json").write_text(json.dumps(meta))
        arms.append({"controller": controller, "execution_id": controller, "artifact_dir": root,
                     "baseline_inventory": inventory(990), "restored_inventory": inventory(1070),
                     "lock_acquired_epoch": 980, "controller_to_driver_offset_sec": 0,
                     "clock_uncertainty_sec": 0, "workload_stopped_epoch": 1061,
                     "workload_stop_verified": True,
                     "inventory_history": [inventory(t) for t in (1000, 1010, 1030, 1060)]})
    return registry, pair, arms


def test_real_trace_serialization_and_matched_client_cohorts(tmp_path):
    registry, pair, arms = build_block(tmp_path)
    result = evaluate_block(registry, pair, arms, controlled_services=("frontend",), reference_controller="hpa")
    assert result["matched_trace_verified"] is True
    assert result["live_readiness"] is False
    for arm in result["arms"]:
        assert arm["period"]["start_cohort_p95_ms"] == 100
        assert arm["physical_pod_seconds"] == 110
        assert arm["physical_inventory_covered_sec"] == 10
        assert len(arm["windows"]) == 2
        assert arm["first_15_windows"]["status"] == "INSUFFICIENT_WINDOWS"
    assert result["comparisons"][0]["period_p95_difference_ms"] == 0
    assert result["comparisons"][0]["physical_pod_seconds_difference"] is None
    with (arms[1]["artifact_dir"] / "arrival_trace.csv").open("a") as stream:
        stream.write("1,request,invalid,1,mmpp\n")
    with pytest.raises(ValueError, match="event count mismatch"):
        evaluate_block(registry, pair, arms, controlled_services=("frontend",), reference_controller="hpa")


def test_mismatched_restore_and_exceeded_budget_fail(tmp_path):
    registry, pair, arms = build_block(tmp_path)
    arms[1]["restored_inventory"] = inventory(1070, frontend=2)
    with pytest.raises(ValueError, match="not restored"):
        evaluate_block(registry, pair, arms, controlled_services=("frontend",), reference_controller="hpa")
    arms[1]["restored_inventory"] = inventory(1070)
    arms[1]["inventory_history"].append(inventory(1050, frontend=8))
    with pytest.raises(ValueError, match="budget exceeded"):
        evaluate_block(registry, pair, arms, controlled_services=("frontend",), reference_controller="hpa")


def test_slo_censor_bounds_and_start_cohort():
    rows = [
        {"start": 1.0, "end": 1.5, "latency": 500.0, "censored": None,
         "status": 0, "error": "Timeout"},
        {"start": 1.0, "end": None, "latency": None, "censored": 1.25,
         "status": None, "error": "right_censored"},
    ]
    result = _client_summary(rows, 1, 2, 500)
    assert result["slo_fraction_lower"] == pytest.approx(0.5)
    assert result["slo_fraction_upper"] == 1
    assert result["start_cohort_p95_ms"] == 500


def test_cpu_request_accounting_needs_clock_and_complete_service_keys(tmp_path):
    path = tmp_path / "node_metrics.csv"
    path.write_text("timestamp,service,cpu_request_cores\n"
                    "0,frontend,0.2\n0,redis-cart,0.1\n"
                    "10,frontend,0.3\n10,redis-cart,0.1\n"
                    "20,frontend,0.3\n", encoding="utf-8")
    args = (path, {"frontend", "redis-cart"}, 0, 30, 10)
    assert _cpu_request_seconds(*args, None, None)["status"] == "UNAVAILABLE"
    result = _cpu_request_seconds(*args, 0, 0.1)
    assert result["request_core_seconds"] == pytest.approx(3.0)
    assert result["covered_sec"] == 10
    with path.open("a") as stream:
        stream.write("10,frontend,0.3\n")
    with pytest.raises(ValueError, match="duplicate"):
        _cpu_request_seconds(*args, 0, 0.1)
