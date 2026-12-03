"""Summarize recorded Q0.25 safety-censored evidence without inferential promotion."""
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE / "q025_execution"
ATTEMPT = "95c4b222-9b0a-4eb3-a0b7-ecd1f407931b"
RAW = BASE / "remote_raw_copy" / ATTEMPT
J = [json.loads(x) for x in (BASE / "attempt_1/journal.jsonl").read_text().splitlines()]
S = [json.loads(x) for x in (BASE / "attempt_1/workloads" / ATTEMPT / "remote_status.jsonl").read_text().splitlines()]
REPORT = json.loads((RAW / "driver_report.json").read_text())
START = json.loads((RAW / "start_receipt.json").read_text())
FINAL = json.loads((RAW / "final_receipt.json").read_text())
STOP = json.loads((RAW / "stop_receipt.json").read_text())
ops = list(csv.DictReader((RAW / "client_requests.csv").open()))
sessions = list(csv.DictReader((RAW / "sessions.csv").open()))
events = {key: [x for x in J if x.get("event") == key] for key in
          ("PROCESS_STARTED", "DRIVER_ORIGIN", "PRIMARY_FAILURE", "STOP_CONFIRMED",
           "BASELINE_VERIFIED", "STATE_SAMPLE", "NODE_METRICS_SAMPLE", "NODE_METRICS_RAW_PRECHECK")}
trigger_status = S[-1]
assert events["PRIMARY_FAILURE"][-1]["error"] == "GateError('remote_safety_lag')"
assert FINAL["actual_client_operation_count"] == len(ops)
assert REPORT["sessions_started"] == len(sessions)
assert STOP["status"] == "STOPPED"
assert events["BASELINE_VERIFIED"]
out = {
    "status": "SAFETY_CENSORED", "clean_qualification": False,
    "attempt_id": ATTEMPT,
    "approved_manifest_file_sha256": "7925391bd49635fa051af9217aa98abfa8797ed0871eb940daf4049201b5122b",
    "approved_canonical_digest": "25b7ba334edf0e45eb3ac288e10e1970dcf3e22767adc91183bbb5e55a5d0d3f",
    "trigger": {"controller_error": events["PRIMARY_FAILURE"][-1]["error"],
                "observed_utc": events["PRIMARY_FAILURE"][-1]["time_utc"],
                "last_polled_max_scheduler_lag_ms": trigger_status["max_scheduler_lag_ms"],
                "registered_controller_ceiling_ms": 100,
                "last_polled_client_p95_ms": trigger_status["recent_p95_ms"],
                "last_polled_error_fraction": trigger_status["recent_error_fraction"]},
    "exposure": {"driver_trace_start_epoch": json.loads((RAW / "driver_started.json").read_text())["trace_start_epoch"],
                 "stop_checked_epoch": STOP["checked_epoch"],
                 "seconds": STOP["checked_epoch"] - json.loads((RAW / "driver_started.json").read_text())["trace_start_epoch"],
                 "planned_arrival_seconds": 900, "planned_drain_seconds": 120,
                 "sessions_started": len(sessions), "sessions_completed": REPORT["sessions_completed"],
                 "sessions_censored": REPORT["session_censored"],
                 "operations_recorded": len(ops), "operations_censored": REPORT["request_censored"],
                 "http_error_responses": REPORT["http_error_responses"],
                 "transport_errors": REPORT["transport_errors"], "dropped": REPORT["dropped"]},
    "raw_evidence": {"journal_events": len(J), "pod_state_samples": len(events["STATE_SAMPLE"]),
                     "node_metric_samples": len(events["NODE_METRICS_SAMPLE"]),
                     "raw_node_prechecks": len(events["NODE_METRICS_RAW_PRECHECK"]),
                     "remote_status_samples": len(S),
                     "native_trace_identity": START["arrival_trace_hash"],
                     "planned_event_hash": START["planned_event_hash"],
                     "final_operation_hash": FINAL["actual_client_operation_hash"]},
    "termination": {"owned_process_stopped": True,
                    "stop_confirmed_utc": events["STOP_CONFIRMED"][-1]["time_utc"],
                    "baseline_verified_utc": events["BASELINE_VERIFIED"][-1]["time_utc"],
                    "retry_count": 0, "scaling_mutations": 0},
    "limitations": ["The 900-second arrival horizon was not completed.",
                    "This run cannot qualify the environment or authorize Q0.5/Q1.0.",
                    "The aligned panels describe observed exposure only."],
}
(BASE / "result_summary.json").write_text(json.dumps(out, indent=2) + "\n")
print(json.dumps(out))
