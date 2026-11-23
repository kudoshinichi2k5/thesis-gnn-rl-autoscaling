import csv
import hashlib
import importlib
import json
import sys
from pathlib import Path

import pytest

from research.analyze_continuous_requests import (
    ARMS, _sampled_physical_pod_seconds, analyze, read_requests, summarize,
)


ROOT = Path(__file__).resolve().parents[1]
LOAD = ROOT / "load-testing"
sys.path.insert(0, str(LOAD))
arrival = importlib.import_module("arrival_models")


def test_request_cohorts_and_censoring_are_not_window_p95_averages(tmp_path):
    path = tmp_path / "requests.csv"
    path.write_text(
        "request_id,t_start,t_end,status,latency_ms,error,censored_at\n"
        "1,1,3,200,2000,,\n"
        "2,2,2.1,503,100,HTTP_503,\n"
        "3,2.5,,,,,2.7\n",
        encoding="utf-8",
    )
    rows = read_requests(path)
    window = summarize(rows, 1, 3, 500)
    assert window["operation_starts"] == 3
    assert window["operation_completions"] == 1
    assert window["start_cohort_p95_ms"] == 2000
    assert window["completion_cohort_p95_ms"] == 100
    assert window["slo_fraction_lower"] == pytest.approx(1 / 3)
    assert window["slo_fraction_upper"] == pytest.approx(2 / 3)
    assert window["http_errors_by_start"] == 1


def test_four_arms_verify_canonical_trace_and_reject_mismatch(tmp_path):
    duration = 140
    config = importlib.import_module("scenarios.mmpp").CONFIG
    trace = arrival.build_trace(arrival.scaled_config(config, 0.1), duration, 7)
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    registration = {
        "schema": "continuous-intervention-registration-v1",
        "scenario": "mmpp", "seed": 7, "load_multiplier": 0.1,
        "duration_sec": duration, "planned_sec": 2, "stable_offset_sec": 120,
        "max_lateness_sec": 10,
        "slo_ms": 500, "trace_identity": arrival.trace_identity(trace),
        "source_sha256": {"load-testing/arrival_models.py": sha(LOAD / "arrival_models.py"),
                          "load-testing/scenarios/mmpp.py": sha(LOAD / "scenarios" / "mmpp.py")},
        "arms": {arm: arm for arm in ARMS},
    }
    (tmp_path / "registration.json").write_text(json.dumps(registration))
    (tmp_path / "execution_manifest.json").write_text(json.dumps({
        "schema": "continuous-intervention-execution-v1",
        "status": "COMPLETE_RESTORED", "restore_verified": True,
        "lock_released": True,
        "per_pod_request_drain_attribution": "UNAVAILABLE_NOT_REQUIRED",
    }))
    arm_states = {
        "HOLD_1": (1, 1), "UP_1_TO_2": (1, 2),
        "HOLD_2": (2, 2), "DOWN_2_TO_1": (2, 1),
    }
    for arm in ARMS:
        folder = tmp_path / arm
        folder.mkdir()
        arrival.write_trace(trace, folder)
        marker = {"trace_start_epoch": 1000, "scenario": "mmpp", "seed": 7,
                  "trace_sha256": registration["trace_identity"]}
        (folder / "driver_started.json").write_text(json.dumps(marker))
        count = len(trace["events"])
        driver = {"trace_start_epoch": 1000, "scenario": "mmpp", "seed": 7,
                  "duration": duration, "planned": count, "started": count, "dropped": 0,
                  "completed": count, "failed": 0, "unfinished": 0,
                  "sessions_started": count, "sessions_completed": count,
                  "driver_exceptions": 0, "session_censored": 0}
        session_fields = [
            "session_id", "scheduled_ts", "actual_start_ts", "planned_size", "actual_size",
            "dropped", "kind", "source", "planned_requests", "lag_ms", "outcome", "censored_at",
        ]
        session_rows = []
        request_rows = []
        latency = 1000 if arm == "UP_1_TO_2" else 100
        for index, event in enumerate(trace["events"]):
            session_id = f"mmpp-7-{index}"
            start = 1000 + event["t"]
            planned = event["size"] + 1
            session_rows.append([session_id, start, start, event["size"], planned, 0,
                                 event["kind"], event["source"], planned, 0, "completed", ""])
            for _ in range(planned):
                request_rows.append([session_id, len(request_rows) + 1, start,
                                     start + latency / 1000, 200, latency, "", ""])
        driver.update(requests_started=len(request_rows), requests_completed=len(request_rows),
                      request_censored=0)
        (folder / "driver_report.json").write_text(json.dumps(driver))
        (folder / "latest_health.json").write_text(json.dumps({
            "schema": "continuous-loadgen-health-v1",
            "status": "STOPPED_VERIFIED", "recorder_closed": True,
            "requests_started": driver["requests_started"],
            "requests_completed": driver["requests_completed"],
            "sessions_started": driver["started"],
            "sessions_completed": driver["completed"],
        }))
        with (folder / "sessions.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(session_fields)
            writer.writerows(session_rows)
        with (folder / "client_requests.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["session_id", "request_id", "t_start", "t_end", "status",
                             "latency_ms", "error", "censored_at"])
            writer.writerows(request_rows)
        initial, target = arm_states[arm]
        names = [
            "frontend", "cartservice", "currencyservice", "productcatalogservice",
            "recommendationservice", "redis-cart", "adservice", "checkoutservice",
            "emailservice", "paymentservice", "shippingservice",
        ]
        def state(frontend):
            return {"observed_epoch": 1003, "physical_total": 10 + frontend, "deployments": {
                name: {
                    "uid": name, "template_sha256": name, "ownership_sha256": name,
                    "desired": frontend if name == "frontend" else 1,
                    "ready": frontend if name == "frontend" else 1,
                    "physical": frontend if name == "frontend" else 1,
                    "pending": 0, "terminating": 0,
                }
                for name in names
            }}
        events = [
            {"kind": "ARM_INITIALIZED", "inventory": state(initial)},
            {"kind": "DRIVER_STARTED", "origin": 1000, "clock_offset_sec": 0},
            {"kind": "ACTION_REQUESTED", "epoch": 1002, "from": initial, "to": target},
            {"kind": "ACTION_HOLD" if initial == target else "ACTION_COMMAND_ACCEPTED", "epoch": 1002.1},
            {"kind": "INVENTORY", "epoch": 1003, "inventory": state(target),
             "lifecycle": {"pods": [], "endpoint_slices": []}},
            {"kind": "ARM_COLLECTED"},
        ]
        (tmp_path / f"{arm}.execution.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in events)
        )
    result = analyze(tmp_path, tmp_path / "analysis.json")
    assert result["start_cohort_p95_differences_ms"]["up_vs_hold_1"]["first_10s"] == 900
    assert result["status"] == "VALIDATED_ENGINEERING_MEASUREMENT_PILOT"
    assert result["execution_validation"]["baseline_equivalent_across_arms"] is True
    up_journal = tmp_path / "UP_1_TO_2.execution.jsonl"
    original_journal = up_journal.read_text()
    events = [json.loads(line) for line in original_journal.splitlines()]
    for event in events:
        if event["kind"] == "INVENTORY":
            event["inventory"]["observed_epoch"] = 1001
    up_journal.write_text("".join(json.dumps(row) + "\n" for row in events))
    with pytest.raises(ValueError, match="target replica state was never physically observed"):
        analyze(tmp_path, tmp_path / "invalid_early_observation.json")
    up_journal.write_text(original_journal)
    driver_path = tmp_path / "HOLD_1" / "driver_report.json"
    driver = json.loads(driver_path.read_text())
    driver["requests_started"] += 1
    driver_path.write_text(json.dumps(driver))
    health_path = tmp_path / "HOLD_1" / "latest_health.json"
    health = json.loads(health_path.read_text())
    health["requests_started"] += 1
    health_path.write_text(json.dumps(health))
    with pytest.raises(ValueError, match="operation conservation"):
        analyze(tmp_path, tmp_path / "invalid_counters.json")
    driver["requests_started"] -= 1
    driver_path.write_text(json.dumps(driver))
    health["requests_started"] -= 1
    health_path.write_text(json.dumps(health))
    sessions_path = tmp_path / "HOLD_1" / "sessions.csv"
    original_sessions = sessions_path.read_text()
    session_lines = original_sessions.splitlines()
    sessions_path.write_text("\n".join(session_lines[:-1]) + "\n")
    with pytest.raises(ValueError, match="missing registered emitted session"):
        analyze(tmp_path, tmp_path / "invalid_sessions.json")
    sessions_path.write_text(original_sessions)
    (tmp_path / "HOLD_1" / "arrival_trace.csv").write_text("tampered")
    with pytest.raises(ValueError, match="serialization"):
        analyze(tmp_path, tmp_path / "invalid.json")


def test_pod_seconds_only_interpolates_between_observations():
    rows = [
        {"kind": "INVENTORY", "inventory": {"observed_epoch": 2, "physical_total": 14}},
        {"kind": "INVENTORY", "inventory": {"observed_epoch": 5, "physical_total": 15}},
        {"kind": "INVENTORY", "inventory": {"observed_epoch": 8, "physical_total": 14}},
    ]
    result = _sampled_physical_pod_seconds(rows, 0, 10)
    assert result["left_step_estimate"] == 87
    assert result["covered_sec"] == 6
    assert result["period_sec"] == 10
    rows[1]["inventory"]["observed_epoch"] = 2
    with pytest.raises(ValueError, match="duplicate"):
        _sampled_physical_pod_seconds(rows, 0, 10)
