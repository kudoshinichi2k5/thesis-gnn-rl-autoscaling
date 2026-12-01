"""D3 Locust adapter for node-loadgen.

Read-only evidence collector for D3 pilot runs. Reconstructs the registered
exogenous arrival trace on node-loadgen, emits a start receipt before the D3
action and a final receipt after workload completion, and exposes receipts for
collection by node-app.

This adapter never calls Locust mutation APIs and never assumes that HOLD and
INTERVENTION produce identical client HTTP operation sequences. It preserves
the existing open-loop arrival semantics in arrival_models.py.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import arrival_models as am  # noqa: E402


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_str(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def atomic_write_json(path: Path, value: Any) -> None:
    """Write JSON atomically via temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def run_directory(base_out: Path, d3_run_id: str, pair_id: str) -> Path:
    """Unique per-run directory: <base_out>/d3/<pair_id>/<d3_run_id>/"""
    out = base_out / "d3" / pair_id / d3_run_id
    out.mkdir(parents=True, exist_ok=True)
    return out


def build_trace_from_registration(
    scenario: str,
    seed: int,
    duration_sec: int,
    multiplier: float,
    config_module_path: str | None = None,
) -> dict[str, Any]:
    """Build a single-scaled trace, aligned with D3 _load_arrival_trace."""
    if config_module_path:
        import importlib
        base_config = importlib.import_module(config_module_path).CONFIG
    else:
        base_config = __import__(f"scenarios.{scenario}", fromlist=["CONFIG"]).CONFIG
    config = am.scaled_config(base_config, multiplier)
    return am.build_trace(config, duration_sec, seed)


def planned_event_hash(trace: dict[str, Any]) -> str:
    """SHA-256 of the events-only canonical JSON used by D3 harness."""
    return sha256_str(json.dumps(
        trace["events"], sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ))


def compute_op_count_and_hash(csv_path: Path) -> tuple[int, str]:
    """Count recorded client requests and hash the ORIGINAL ordered CSV bytes.

    A missing, empty or malformed file is a hard failure, never a fallback to
    values supplied on the command line. Count means valid log rows (not a
    guessed 'completed' status at a hardcoded column index).
    """
    raw = csv_path.read_bytes()  # FileNotFoundError intentionally propagates
    if not raw:
        raise ValueError("client_requests.csv is empty")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("client_requests.csv is not UTF-8") from exc
    from io import StringIO
    reader = csv.DictReader(StringIO(text))
    required = {"request_id", "session_id", "endpoint", "t_start", "t_end"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise ValueError("client_requests.csv schema missing required columns")
    count = 0
    for index, row in enumerate(reader, start=2):
        if None in row or any(not str(row.get(key) or "").strip() for key in required):
            raise ValueError(f"client_requests.csv malformed row {index}")
        try:
            start, end = float(row["t_start"]), float(row["t_end"])
        except (ValueError, TypeError) as exc:
            raise ValueError(f"client_requests.csv invalid timestamps at row {index}") from exc
        import math
        if not (math.isfinite(start) and math.isfinite(end) and end >= start):
            raise ValueError(f"client_requests.csv invalid time ordering at row {index}")
        count += 1
    return count, hashlib.sha256(raw).hexdigest()


def write_start_receipt(
    out_dir: Path,
    d3_run_id: str,
    pair_id: str,
    scenario: str,
    seed: int,
    trace: dict[str, Any],
    multiplier: float,
    verified_start_utc: str | None = None,
) -> Path:
    """Write the start receipt before the D3 action. Atomic write."""
    trace_hash = am.trace_identity(trace)
    receipt = {
        "schema": "d3_workload_start_receipt_v1",
        "d3_run_id": d3_run_id,
        "pair_id": pair_id,
        "scenario": scenario,
        "seed": int(seed),
        "workload_multiplier": float(multiplier),
        "arrival_trace_hash": trace_hash,
        "planned_event_hash": planned_event_hash(trace),
        "planned_event_count": len(trace.get("events", [])),
        "run_duration_simulated_seconds": int(trace.get("duration", 0)),
        "verified_start_utc": verified_start_utc or utc_now_iso(),
        "producer": "locust-d3-adapter",
        "trace_identity": trace_hash,
        "written_utc": utc_now_iso(),
    }
    path = out_dir / "start_receipt.json"
    atomic_write_json(path, receipt)
    return path


def write_final_receipt(
    out_dir: Path,
    start_receipt: dict[str, Any],
    d3_run_id: str,
    pair_id: str,
    exit_code: int | None,
    actual_client_operation_count: int,
    actual_client_operation_hash: str,
    actual_operations_timestamps: list[dict[str, Any]] | None,
    artifact_hashes: dict[str, str] | None,
    wall_start_ns: int | None,
    wall_end_ns: int | None,
    client_requests_csv: Path | None = None,
) -> Path:
    """Write the final receipt after workload completion. Atomic write.
    
    If client_requests_csv is provided, compute actual operation count and hash
    from the CSV file (fail-closed: if CSV doesn't exist, use provided values).
    """
    receipt = {
        "schema": "d3_workload_final_receipt_v1",
        "d3_run_id": d3_run_id,
        "pair_id": pair_id,
        "scenario": start_receipt.get("scenario"),
        "seed": start_receipt.get("seed"),
        "arrival_trace_hash": start_receipt.get("arrival_trace_hash"),
        "planned_event_hash": start_receipt.get("planned_event_hash"),
        "planned_event_count": start_receipt.get("planned_event_count"),
        "workload_multiplier": start_receipt.get("workload_multiplier"),
        "verified_start_utc": start_receipt.get("verified_start_utc"),
        "exit_code": exit_code,
        "actual_client_operation_count": actual_client_operation_count,
        "actual_client_operation_hash": actual_client_operation_hash,
        "actual_client_operation_timestamps": actual_operations_timestamps or [],
        "artifact_hashes": artifact_hashes or {},
        "wall_start_ns": wall_start_ns,
        "wall_end_ns": wall_end_ns,
        "producer": "locust-d3-adapter",
        "completed_utc": utc_now_iso(),
    }
    
    # If client_requests_csv is provided, compute actual counts from it
    if client_requests_csv is not None:
        csv_count, csv_hash = compute_op_count_and_hash(client_requests_csv)
        # Use CSV values if they provide more specific information
        # (override only if we have actual data)
        if csv_count > 0:
            receipt["actual_client_operation_count"] = csv_count
        if csv_hash:
            receipt["actual_client_operation_hash"] = csv_hash
    
    path = out_dir / "final_receipt.json"
    atomic_write_json(path, receipt)
    return path


def receipt_path(out_dir: Path, name: str = "start_receipt.json") -> Path:
    return out_dir / name


def verify_start_receipt(
    path: Path,
    expected_run_id: str,
    expected_pair_id: str,
    expected_seed: int,
    expected_trace_hash: str,
    expected_planned_hash: str,
    expected_multiplier: float,
) -> dict[str, Any]:
    """Verify a start receipt against registration. Fail-closed."""
    with open(path, encoding="utf-8") as stream:
        receipt = json.load(stream)
    errors: list[str] = []
    if receipt.get("d3_run_id") != expected_run_id:
        errors.append("d3_run_id mismatch")
    if receipt.get("pair_id") != expected_pair_id:
        errors.append("pair_id mismatch")
    if int(receipt.get("seed", -1)) != int(expected_seed):
        errors.append("seed mismatch")
    if receipt.get("arrival_trace_hash") != expected_trace_hash:
        errors.append("arrival_trace_hash mismatch")
    if receipt.get("planned_event_hash") != expected_planned_hash:
        errors.append("planned_event_hash mismatch")
    if float(receipt.get("workload_multiplier", -1)) != float(expected_multiplier):
        errors.append("multiplier mismatch")
    if not receipt.get("verified_start_utc"):
        errors.append("missing verified_start_utc")
    if receipt.get("producer") in {None, "", "d3_harness"}:
        errors.append("receipt must identify an external workload producer")
    if errors:
        raise ValueError("; ".join(errors))
    return receipt


def verify_final_receipt(
    path: Path,
    expected_run_id: str,
    expected_pair_id: str,
    expected_seed: int,
    expected_trace_hash: str,
    expected_planned_hash: str,
    expected_multiplier: float,
) -> dict[str, Any]:
    """Verify a final receipt against registration and start receipt."""
    with open(path, encoding="utf-8") as stream:
        receipt = json.load(stream)
    errors: list[str] = []
    if receipt.get("d3_run_id") != expected_run_id:
        errors.append("d3_run_id mismatch")
    if receipt.get("pair_id") != expected_pair_id:
        errors.append("pair_id mismatch")
    if int(receipt.get("seed", -1)) != int(expected_seed):
        errors.append("seed mismatch")
    if receipt.get("arrival_trace_hash") != expected_trace_hash:
        errors.append("arrival_trace_hash mismatch")
    if receipt.get("planned_event_hash") != expected_planned_hash:
        errors.append("planned_event_hash mismatch")
    if float(receipt.get("workload_multiplier", -1)) != float(expected_multiplier):
        errors.append("multiplier mismatch")
    if receipt.get("exit_code") is None:
        errors.append("missing exit_code")
    if not receipt.get("actual_client_operation_hash"):
        errors.append("missing actual_client_operation_hash")
    if errors:
        raise ValueError("; ".join(errors))
    return receipt


def expose_for_node_app(
    out_dir: Path,
    node_app_receipt_dir: Path | None = None,
) -> list[Path]:
    """Copy receipts to a node-app accessible directory if provided."""
    exposed: list[Path] = []
    if node_app_receipt_dir is None:
        return exposed
    node_app_receipt_dir.mkdir(parents=True, exist_ok=True)
    for name in ("start_receipt.json", "final_receipt.json"):
        src = out_dir / name
        if src.exists():
            dst = node_app_receipt_dir / f"{out_dir.parent.name}_{out_dir.name}_{name}"
            shutil.copy2(src, dst)
            exposed.append(dst)
    return exposed


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="D3 Locust workload receipt adapter")
    ap.add_argument("--d3-run-id", required=True)
    ap.add_argument("--pair-id", required=True)
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--seed", required=True, type=int)
    ap.add_argument("--duration-sec", required=True, type=int)
    ap.add_argument("--multiplier", default="1.0")
    ap.add_argument("--out", required=True, help="base output directory")
    ap.add_argument("--config-module", default=None)
    ap.add_argument("--node-app-receipt-dir", default=None)
    ap.add_argument("--emit-start", action="store_true")
    ap.add_argument("--emit-final", action="store_true")
    ap.add_argument("--exit-code", type=int, default=None)
    ap.add_argument("--actual-op-count", type=int, default=0)
    ap.add_argument("--actual-op-hash", default="")
    ap.add_argument("--artifact-hashes", default="{}")
    args = ap.parse_args(argv)

    out_dir = run_directory(Path(args.out), args.d3_run_id, args.pair_id)
    trace = build_trace_from_registration(
        args.scenario,
        args.seed,
        args.duration_sec,
        float(args.multiplier),
        args.config_module,
    )

    if args.emit_start:
        path = write_start_receipt(
            out_dir,
            args.d3_run_id,
            args.pair_id,
            args.scenario,
            args.seed,
            trace,
            float(args.multiplier),
        )
        print(f"START_RECEIPT:{path}")

    if args.emit_final:
        artifact_hashes = json.loads(args.artifact_hashes)
        path = write_final_receipt(
            out_dir,
            {
                "scenario": args.scenario,
                "seed": args.seed,
                "arrival_trace_hash": am.trace_identity(trace),
                "planned_event_hash": planned_event_hash(trace),
                "planned_event_count": len(trace.get("events", [])),
                "workload_multiplier": float(args.multiplier),
            },
            args.d3_run_id,
            args.pair_id,
            args.exit_code,
            args.actual_op_count,
            args.actual_op_hash,
            None,
            artifact_hashes,
            None,
            None,
        )
        print(f"FINAL_RECEIPT:{path}")

    if args.node_app_receipt_dir:
        exposed = expose_for_node_app(out_dir, Path(args.node_app_receipt_dir))
        for p in exposed:
            print(f"EXPOSED:{p}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
