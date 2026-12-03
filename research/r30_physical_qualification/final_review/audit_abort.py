"""Search retained exact node samples around the retry abort; do not interpolate."""
import datetime as dt
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
R30 = HERE.parent
journal = R30 / "q_execution/q05_retry1/journal.jsonl"
events = [json.loads(line) for line in journal.read_text().splitlines() if line]
fail = next(r for r in events if r["event"] == "PRIMARY_FAILURE")
fail_epoch = dt.datetime.fromisoformat(fail["time_utc"]).timestamp()
samples = []
for row in events:
    if row["event"] not in {"NODE_METRICS_SAMPLE", "NODE_METRICS_RAW_PRECHECK"}: continue
    item = next((x for x in row["metrics"]["items"] if x["metadata"]["name"] == "node-app-worker-2"), None)
    if item is not None:
        samples.append({"journal_event": row["event"], "journal_time_utc": row["time_utc"],
                        "source_timestamp": item["timestamp"], "window": item.get("window"),
                        "cpu_raw": item["usage"]["cpu"], "memory_raw": item["usage"]["memory"]})
before = [s for s in samples if dt.datetime.fromisoformat(s["journal_time_utc"]).timestamp() < fail_epoch]
after = [s for s in samples if dt.datetime.fromisoformat(s["journal_time_utc"]).timestamp() > fail_epoch]
remote_files = sorted(p.name for p in (R30 / "q_execution/retry_remote_raw_copy").iterdir())
preflight = json.loads((R30 / "current_preflight/node_metrics.json").read_text())
preflight_worker = next(x for x in preflight["items"] if x["metadata"]["name"] == "node-app-worker-2")
result = {"failure_utc": fail["time_utc"], "failure_error": fail["error"],
          "exact_failing_node_metric": None, "failing_dimension": None,
          "reason": "q_validate_snapshot raised before NODE_METRICS_SAMPLE write; no raw precheck event existed in the executed version",
          "last_accepted_before_failure": before[-1] if before else None,
          "first_sample_after_failure": after[0] if after else None,
          "remote_workload_file_names": remote_files,
          "remote_workload_node_metric_present": any("node_metric" in name for name in remote_files),
          "preflight_snapshot_worker_source_timestamp": preflight_worker["timestamp"],
          "preflight_snapshot_is_failing_sample": preflight_worker["timestamp"] == fail["time_utc"],
          "search_scope": ["retry journal", "copied remote workload files", "current preflight node metrics"]}
(HERE / "abort_sample_audit.json").write_text(json.dumps(result, indent=2))
print(json.dumps({k: result[k] for k in ("exact_failing_node_metric", "failing_dimension", "reason")}))
