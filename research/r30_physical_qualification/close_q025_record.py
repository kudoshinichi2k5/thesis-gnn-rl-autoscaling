"""Derive a closure note from immutable Q0.25 observations; no remote access."""
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ATTEMPT = "95c4b222-9b0a-4eb3-a0b7-ecd1f407931b"
BASE = HERE / "q025_execution"
RAW = BASE / "remote_raw_copy" / ATTEMPT
PACK = Path(r"C:\Users\pc\Downloads\R30_Q025_EXECUTION_EVIDENCE.zip")
EXPECTED_PACK_SHA = "2013bfb663d757581348f3088f1a3b3580e90b482043b5b79ec14547cee2fff3"
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
assert sha(PACK) == EXPECTED_PACK_SHA
summary = json.loads((BASE / "result_summary.json").read_text())
assert summary["status"] == "SAFETY_CENSORED" and not summary["clean_qualification"]
assert summary["termination"]["retry_count"] == 0
rows = list(csv.DictReader((RAW / "sessions.csv").open(newline="")))
started = [row for row in rows if row.get("actual_start_ts") and row.get("lag_ms")]
peak = max(started, key=lambda row: float(row["lag_ms"]))
status_path = BASE / "attempt_1/workloads" / ATTEMPT / "remote_status.jsonl"
statuses = [json.loads(line) for line in status_path.read_text().splitlines()]
trigger = [row for row in statuses if row.get("max_scheduler_lag_ms", 0) > 100]
assert len(trigger) == 1 and abs(float(peak["lag_ms"]) - trigger[0]["max_scheduler_lag_ms"]) < 1e-8
report = json.loads((RAW / "driver_report.json").read_text())
assert report["scheduling_lag_ms"]["p99"] < 100
record = {
    "classification": "SAFETY_CENSORED_NO_GO",
    "historical_classification_changed": False,
    "attempt_id": ATTEMPT,
    "original_evidence_zip_sha256": EXPECTED_PACK_SHA,
    "historical_lag_semantics": "worker_start_monotonic_minus_scheduled_monotonic_ms",
    "controller_guard": "cumulative_max_scheduler_lag_ms_over_100",
    "native_guard": "rolling_30_second_p99_over_100_after_20_samples",
    "trigger_status_observed_epoch": trigger[0]["checked_epoch"],
    "trigger_status_max_lag_ms": trigger[0]["max_scheduler_lag_ms"],
    "trigger_session_row": peak,
    "driver_whole_exposure_p99_ms": report["scheduling_lag_ms"]["p99"],
    "raw_sessions_sha256": sha(RAW / "sessions.csv"),
    "raw_status_jsonl_sha256": sha(status_path),
    "note": "This preserves the original worker-start measurement and stop. The new dispatch contract applies only to future source bundles.",
}
out = HERE / "Q025_CLOSURE_EVIDENCE.json"
out.write_text(json.dumps(record, indent=2) + "\n")
print(json.dumps({"closure": str(out), "status": record["classification"],
                  "peak_session_id": peak["session_id"], "peak_lag_ms": peak["lag_ms"]}))
