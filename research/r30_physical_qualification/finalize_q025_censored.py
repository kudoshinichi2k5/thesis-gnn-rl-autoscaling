"""Read-only reconciliation and aligned export of the sole stopped Q0.25 attempt."""
import hashlib
import json
import os
import subprocess
from pathlib import Path

import integrated_pipeline as r30
import aligned_export
import telemetry_native

HERE = Path(__file__).resolve().parent
BASE = HERE / "q025_execution"
ATTEMPT = "95c4b222-9b0a-4eb3-a0b7-ecd1f407931b"
FOLDER = BASE / "remote_raw_copy" / ATTEMPT
AUTH = json.loads(Path("/tmp/r30-q025-owner-authorization.json").read_text())
assert AUTH["permitted_arm_ids"] == ["Q-NHPP-220100-0.25-HOLD-ONE"]
cmd = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
       "-i", "/root/.ssh/kltn_autoscaling", "ubuntu@192.168.120.235",
       "python3", "/home/ubuntu/load-testing/r30-q-v1/r30_remote_runner.py",
       "status", "--folder", "/home/ubuntu/r30-q-runs/" + ATTEMPT,
       "--nonce", AUTH["nonce"]]
result = subprocess.run(cmd, capture_output=True, text=True,
                        env=dict(os.environ, SSH_AUTH_SOCK="/tmp/kltn-r30-ssh-agent.sock"), timeout=20)
assert result.returncode == 0, result.stderr[-300:]
status = json.loads(result.stdout)
assert status["owner_alive"] is False
reconciliation = {"attempt_id": ATTEMPT, "owner_alive": False,
                  "final_exists": status["final_exists"], "checked_epoch": status["checked_epoch"],
                  "nonce_sha256": hashlib.sha256(AUTH["nonce"].encode()).hexdigest()}
(BASE / "termination_reconciliation.json").write_text(json.dumps(reconciliation, indent=2) + "\n")
start = json.loads((FOLDER / "driver_started.json").read_text())["trace_start_epoch"]
stop = json.loads((FOLDER / "stop_receipt.json").read_text())["checked_epoch"]
receipt = {"status": "SAFETY_CENSORED", "start_epoch": start, "end_epoch": stop,
           "drain_seconds": 0, "planned_duration_seconds": 900,
           "source": "driver_started.json and stop_receipt.json", "not_a_clean_Q_result": True}
(FOLDER / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
measurement = r30.load_module("r30_q025_partial_measurement", r30.E24 / "measurement.py")
telemetry = measurement.collect("http://192.168.120.137:9090", "online-boutique", start, stop)
telemetry = telemetry_native.enrich("http://192.168.120.137:9090", "online-boutique",
                                   telemetry, measurement.queries("online-boutique"))
(FOLDER / "telemetry_raw.json").write_text(json.dumps(telemetry, allow_nan=False))
out = BASE / "partial_aligned"
try:
    summary = aligned_export.export(FOLDER, out, journal_path=BASE / "attempt_1/journal.jsonl")
    export = {"status": "PARTIAL_ALIGNED", **summary, "telemetry_missing": telemetry["missing"]}
except Exception as exc:
    export = {"status": "PARTIAL_EXPORT_FAILED", "error": repr(exc),
              "telemetry_missing": telemetry["missing"]}
out.mkdir(parents=True, exist_ok=True)
(out / "partial_export_status.json").write_text(json.dumps(export, indent=2) + "\n")
print(json.dumps({"termination": reconciliation, "exposure_seconds": stop - start,
                  "export": export}))
