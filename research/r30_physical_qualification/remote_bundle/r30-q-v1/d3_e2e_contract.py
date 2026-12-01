"""D3 START/FINAL evidence contract. No Kubernetes or networking side effects.

Shared validator for node-app and node-loadgen. CSV content is never inferred
from a receipt, and a START receipt is not a substitute for FINAL evidence.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

REQUIRED_COLUMNS = ("request_id", "session_id", "endpoint", "t_start", "t_end")


class EvidenceError(ValueError):
    pass


def _obj(path: Path) -> dict[str, Any]:
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise EvidenceError(f"missing or invalid JSON evidence: {path}") from exc
    if not isinstance(result, dict):
        raise EvidenceError("expected a JSON object")
    return result


def operation_evidence(path: Path) -> dict[str, Any]:
    """Ground count in observed CSV rows, hash exact bytes in original order."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise EvidenceError(f"missing client request CSV: {path}") from exc
    if not raw:
        raise EvidenceError("empty client request CSV")
    try:
        txt = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise EvidenceError("non UTF-8 client request CSV") from exc
    parser = csv.DictReader(io.StringIO(txt, newline=""))
    if not parser.fieldnames or not set(REQUIRED_COLUMNS).issubset(parser.fieldnames):
        raise EvidenceError("client request CSV lacks mandatory named columns")
    count = 0
    seen = set()
    for number, row in enumerate(parser, 2):
        if None in row or any(not str(row.get(c) or "").strip() for c in REQUIRED_COLUMNS):
            raise EvidenceError(f"malformed client operation row {number}")
        try:
            t0, t1 = float(row["t_start"]), float(row["t_end"])
        except (ValueError, TypeError) as exc:
            raise EvidenceError(f"invalid operation time row {number}") from exc
        if not math.isfinite(t0) or not math.isfinite(t1) or t1 < t0:
            raise EvidenceError(f"invalid operation ordering row {number}")
        request_id = str(row["request_id"])
        if request_id in seen:
            raise EvidenceError(f"duplicate request_id at row {number}")
        seen.add(request_id)
        count += 1
    if count < 1:
        raise EvidenceError("no observed client operations: insufficient pilot evidence")
    return {
        "actual_client_operation_count": count,
        "actual_client_operation_hash": hashlib.sha256(raw).hexdigest(),
        "client_requests_csv_sha256": hashlib.sha256(raw).hexdigest(),
    }


def _require_equal(value: Mapping[str, Any], field: str, expected: Any) -> None:
    if value.get(field) != expected:
        raise EvidenceError(f"{field} mismatched registered D3 evidence")


def _utc_ns(value: Any) -> int:
    if not isinstance(value, str):
        raise EvidenceError("missing ISO-8601 timestamp")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.utcoffset() is None:
            raise ValueError("naive timestamp")
    except ValueError as exc:
        raise EvidenceError("invalid or timezone-naive UTC timestamp") from exc
    return int(dt.timestamp() * 1_000_000_000)


def verify_start(
    path: Path, row: Mapping[str, Any], run_id: str,
    workload_started_wall_ns: int | None = None,
    receipt_check_wall_ns: int | None = None,
    clock_tolerance_sec: float = 5.0,
) -> dict[str, Any]:
    receipt = _obj(path)
    _require_equal(receipt, "schema", "d3_workload_start_receipt_v1")
    _require_equal(receipt, "d3_run_id", run_id)
    _require_equal(receipt, "pair_id", row["pair_id"])
    _require_equal(receipt, "scenario", row["workload"])
    _require_equal(receipt, "seed", int(row["seed"]))
    _require_equal(receipt, "arrival_trace_hash", row["planned_trace_hash"])
    _require_equal(receipt, "planned_event_hash", row["planned_event_hash"])
    _require_equal(receipt, "planned_event_count", int(row["planned_event_count"]))
    _require_equal(receipt, "run_duration_simulated_seconds", int(row["duration_sec"]))
    if float(receipt.get("workload_multiplier", -1)) != float(row.get("registered_multiplier", 1.0)):
        raise EvidenceError("workload multiplier mismatch")
    if receipt.get("producer") != "locust-d3-adapter":
        raise EvidenceError("unrecognized external workload producer")
    start_ns = _utc_ns(receipt.get("verified_start_utc"))
    if workload_started_wall_ns is not None and receipt_check_wall_ns is not None:
        tolerance = int(clock_tolerance_sec * 1e9)
        if not workload_started_wall_ns - tolerance <= start_ns <= receipt_check_wall_ns + tolerance:
            raise EvidenceError("receipt start outside bounded subprocess/clock window")
    return receipt


def verify_final(
    path: Path, start: Mapping[str, Any], csv_path: Path,
    required_duration_sec: float,
    grace_sec: float = 5.0,
) -> dict[str, Any]:
    receipt = _obj(path)
    _require_equal(receipt, "schema", "d3_workload_final_receipt_v1")
    for name in (
        "d3_run_id", "pair_id", "scenario", "seed", "arrival_trace_hash",
        "planned_event_hash", "planned_event_count", "workload_multiplier",
        "verified_start_utc", "producer",
    ):
        _require_equal(receipt, name, start.get(name))
    if receipt.get("exit_code") != 0:
        raise EvidenceError("workload did not exit successfully")
    if not isinstance(receipt.get("wall_start_ns"), int) or not isinstance(receipt.get("wall_end_ns"), int):
        raise EvidenceError("missing measured workload wall-clock duration")
    elapsed = (receipt["wall_end_ns"] - receipt["wall_start_ns"]) / 1e9
    if not math.isfinite(elapsed) or elapsed + grace_sec < required_duration_sec:
        raise EvidenceError("workload ended before registered horizon")
    evidence = operation_evidence(csv_path)
    for name in ("actual_client_operation_count", "actual_client_operation_hash"):
        _require_equal(receipt, name, evidence[name])
    hashes = receipt.get("artifact_hashes")
    if not isinstance(hashes, dict) or hashes.get("client_requests.csv") != evidence["client_requests_csv_sha256"]:
        raise EvidenceError("client_requests.csv artifact hash absent or mismatched")
    _utc_ns(receipt.get("completed_utc"))
    return receipt


def write_final_from_csv(
    path: Path, start: Mapping[str, Any], csv_path: Path,
    exit_code: int, wall_start_ns: int, wall_end_ns: int,
) -> dict[str, Any]:
    """Create a FINAL receipt only from observed finalized request CSV evidence."""
    if exit_code != 0:
        raise EvidenceError("cannot issue successful FINAL receipt for failed Locust")
    evidence = operation_evidence(csv_path)
    receipt = {
        "schema": "d3_workload_final_receipt_v1",
        **{key: start.get(key) for key in (
            "d3_run_id", "pair_id", "scenario", "seed", "arrival_trace_hash",
            "planned_event_hash", "planned_event_count", "workload_multiplier",
            "verified_start_utc", "producer",
        )},
        "exit_code": exit_code,
        "actual_client_operation_count": evidence["actual_client_operation_count"],
        "actual_client_operation_hash": evidence["actual_client_operation_hash"],
        "artifact_hashes": {"client_requests.csv": evidence["client_requests_csv_sha256"]},
        "wall_start_ns": int(wall_start_ns),
        "wall_end_ns": int(wall_end_ns),
        "completed_utc": datetime.now().astimezone().isoformat(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    from tempfile import NamedTemporaryFile
    import os
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                            delete=False, prefix=".d3-final-", suffix=".tmp") as f:
        tmp = Path(f.name)
        json.dump(receipt, f, sort_keys=True, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return receipt
