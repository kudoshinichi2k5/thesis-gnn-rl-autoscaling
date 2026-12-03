"""Reconcile and align observed exposure from safety-censored Q attempts."""
import argparse
import json
from pathlib import Path

import integrated_pipeline as r30
import aligned_export
import telemetry_native

here = Path(__file__).parent
parser = argparse.ArgumentParser()
parser.add_argument("--retry", action="store_true")
args = parser.parse_args()
folder = here / ("q_execution/retry_remote_raw_copy" if args.retry else "q_execution/remote_raw_copy")
journal = here / ("q_execution/q05_retry1/journal.jsonl" if args.retry else
                  "q_execution/q05_attempt_1/journal.jsonl")
start = json.loads((folder / "driver_started.json").read_text())["trace_start_epoch"]
stop = json.loads((folder / "stop_receipt.json").read_text())["checked_epoch"]
receipt = {"status": "SAFETY_CENSORED", "start_epoch": start, "end_epoch": stop,
           "drain_seconds": 0, "planned_duration_seconds": 900,
           "source": "driver_started.json and stop_receipt.json", "not_a_clean_Q_result": True}
(folder / "receipt.json").write_text(json.dumps(receipt, indent=2))
measurement = r30.load_module("r30_partial_measurement", r30.E24 / "measurement.py")
telemetry = measurement.collect("http://192.168.120.137:9090", "online-boutique", start, stop)
telemetry = telemetry_native.enrich("http://192.168.120.137:9090", "online-boutique",
                                   telemetry, measurement.queries("online-boutique"))
(folder / "telemetry_raw.json").write_text(json.dumps(telemetry, allow_nan=False))
out = here / ("q_execution/retry_partial_aligned" if args.retry else "q_execution/first_partial_aligned")
try:
    summary = aligned_export.export(folder, out, journal_path=journal)
    result = {"status": "PARTIAL_ALIGNED", **summary, "telemetry_missing": telemetry["missing"]}
except Exception as exc:
    result = {"status": "PARTIAL_EXPORT_FAILED", "error": repr(exc),
              "telemetry_missing": telemetry["missing"]}
(out / "partial_export_status.json").write_text(json.dumps(result, indent=2))
print(json.dumps(result))
