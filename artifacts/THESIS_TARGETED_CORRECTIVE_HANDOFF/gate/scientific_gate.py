"""Fail-closed scientific gate for paired real/simulator observations.

The v3 protocol separates forecast reference error from simulator error,
allows multiple services/targets at one timestamp, and compares replica
trajectories rather than desired==available booleans.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Mapping

REQUIRED_METRICS = (
    "node_coverage_fraction", "edge_coverage_fraction",
    "forecast_shift_metric", "forecast_reference_metric",
    "desired_available_alignment_fraction", "client_p95_response_metric",
    "error_response_metric", "action_support_fraction",
)
REQUIRED_COLUMNS = (
    "timestamp", "split", "execution_id", "service", "target", "horizon_s",
    "action", "node_observed", "node_total", "edge_observed", "edge_total",
    "forecast_input_prediction", "observed_target", "forecast_sim",
    "desired_real", "available_real", "ready_real",
    "desired_sim", "available_sim", "ready_sim",
    "client_p95_real_ms", "client_p95_sim_ms",
    "error_real_fraction", "error_sim_fraction", "action_supported",
)
APPROVED_PROVENANCE = {
    "source_package_sha256": "2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b",
    "simulator_sha256": "db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c",
    "checkpoint_sha256": "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c",
}


class ScientificEvidenceError(ValueError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _finite(value: object, label: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ScientificEvidenceError(f"{label} is not numeric") from None
    if not math.isfinite(result):
        raise ScientificEvidenceError(f"{label} is NaN or infinity")
    return result


def _fraction(value: object, label: str) -> float:
    result = _finite(value, label)
    if not 0 <= result <= 1:
        raise ScientificEvidenceError(f"{label} is outside [0,1]")
    return result


def _nonnegative_int(value: object, label: str) -> int:
    result = _finite(value, label)
    if result < 0 or result != int(result):
        raise ScientificEvidenceError(f"{label} is not a nonnegative integer")
    return int(result)


def _relative(root: Path, value: object) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ScientificEvidenceError("manifest file path is missing")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ScientificEvidenceError(f"non-portable evidence path: {value}")
    resolved = (root / path).resolve()
    if root != resolved and root not in resolved.parents:
        raise ScientificEvidenceError(f"evidence path escapes root: {value}")
    return resolved


def _load_manifest(path: str | Path) -> tuple[dict, Path, Path]:
    manifest_path = Path(path).resolve()
    if not manifest_path.is_file():
        raise ScientificEvidenceError("evidence manifest does not exist")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if manifest.get("schema") != "scientific-evidence-manifest-v3":
        raise ScientificEvidenceError("unsupported evidence manifest schema")
    if manifest.get("split") != "D1_VALID" or manifest.get("fit_split") != "D1_TRAIN":
        raise ScientificEvidenceError("manifest split contract is invalid")
    if manifest.get("sealed_test_accessed") is not False:
        raise ScientificEvidenceError("sealed TEST exclusion is not explicit")
    provenance = manifest.get("provenance")
    if not isinstance(provenance, Mapping):
        raise ScientificEvidenceError("source provenance is missing")
    approved = manifest.get("approved_provenance", APPROVED_PROVENANCE)
    if not isinstance(approved, Mapping):
        raise ScientificEvidenceError("approved provenance is invalid")
    for key, expected in APPROVED_PROVENANCE.items():
        if provenance.get(key) != expected or approved.get(key) != expected:
            raise ScientificEvidenceError(f"unapproved provenance identity: {key}")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise ScientificEvidenceError("manifest has no raw files")
    paired = None
    root = manifest_path.parent
    for item in files:
        if not isinstance(item, Mapping):
            raise ScientificEvidenceError("manifest file entry is invalid")
        target = _relative(root, item.get("path"))
        if not target.is_file() or _sha256(target) != str(item.get("sha256", "")).lower():
            raise ScientificEvidenceError(f"raw evidence SHA256 mismatch or missing: {item.get('path')}")
        if item.get("role") == "paired_observations":
            if paired is not None:
                raise ScientificEvidenceError("multiple paired observation files declared")
            paired = target
    if paired is None:
        raise ScientificEvidenceError("paired observation raw file is not declared")
    return manifest, manifest_path, paired


def recompute_metrics_from_manifest(path: str | Path) -> dict:
    manifest, manifest_path, paired = _load_manifest(path)
    executions = set(manifest.get("validation_execution_ids", ()))
    domain = manifest.get("action_domain")
    if not executions or not isinstance(domain, Mapping) or domain.get("enforced") is not True:
        raise ScientificEvidenceError("execution identities or action domain are missing")
    actions = set(domain.get("allowed_actions", ()))
    if not actions:
        raise ScientificEvidenceError("allowed action identities are missing")
    expected = manifest.get("expected_coverage", {})
    totals = dict.fromkeys(("node_observed", "node_total", "edge_observed", "edge_total"), 0.0)
    forecast_errors, reference_errors, replica_errors = [], [], []
    p95_errors, error_errors, support = [], [], []
    identities, last_time = set(), {}
    services, targets, horizons = set(), set(), set()
    rows = 0
    with paired.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = sorted(set(REQUIRED_COLUMNS) - set(reader.fieldnames or ()))
        if missing:
            raise ScientificEvidenceError(f"paired observation schema missing columns: {missing}")
        for line, row in enumerate(reader, 2):
            split = str(row["split"]).strip()
            if split != "D1_VALID" or "TEST" in split.upper():
                raise ScientificEvidenceError(f"invalid or TEST split at line {line}")
            execution = str(row["execution_id"]).strip()
            service = str(row["service"]).strip()
            target = str(row["target"]).strip()
            horizon = _finite(row["horizon_s"], f"line {line}.horizon_s")
            action = str(row["action"]).strip()
            if execution not in executions or not service or not target or action not in actions:
                raise ScientificEvidenceError(f"identity outside declared domain at line {line}")
            timestamp = _finite(row["timestamp"], f"line {line}.timestamp")
            if execution in last_time and timestamp < last_time[execution]:
                raise ScientificEvidenceError(f"timestamp chronology violation at line {line}")
            last_time[execution] = timestamp
            identity = (execution, timestamp, service, target, horizon, action)
            if identity in identities:
                raise ScientificEvidenceError(f"duplicate composite row identity at line {line}")
            identities.add(identity)
            services.add(service); targets.add(target); horizons.add(horizon)
            counts = {key: _nonnegative_int(row[key], f"line {line}.{key}") for key in totals}
            if counts["node_observed"] > counts["node_total"] or counts["edge_observed"] > counts["edge_total"]:
                raise ScientificEvidenceError(f"observed count exceeds total at line {line}")
            for key, value in counts.items():
                totals[key] += value
            input_prediction = _finite(row["forecast_input_prediction"], f"line {line}.forecast_input_prediction")
            observed = _finite(row["observed_target"], f"line {line}.observed_target")
            simulated = _finite(row["forecast_sim"], f"line {line}.forecast_sim")
            reference = abs(input_prediction - observed)
            if "forecast_reference_abs_error" in row and row["forecast_reference_abs_error"]:
                declared = _finite(row["forecast_reference_abs_error"], f"line {line}.forecast_reference_abs_error")
                if not math.isclose(declared, reference, rel_tol=1e-6, abs_tol=1e-9):
                    raise ScientificEvidenceError(f"forecast reference error is stale at line {line}")
            reference_errors.append(reference); forecast_errors.append(abs(simulated - observed))
            replica = []
            for prefix in ("real", "sim"):
                values = [_nonnegative_int(row[f"{name}_{prefix}"], f"line {line}.{name}_{prefix}")
                          for name in ("desired", "available", "ready")]
                if values[2] > values[1]:
                    raise ScientificEvidenceError(f"ready exceeds available at line {line}")
                replica.append(values)
            scale = max(1, replica[0][0], replica[1][0])
            replica_errors.append(sum(abs(a - b) for a, b in zip(replica[0], replica[1])) / (3 * scale))
            p95_errors.append(abs(_finite(row["client_p95_real_ms"], f"line {line}.p95_real") -
                                  _finite(row["client_p95_sim_ms"], f"line {line}.p95_sim")))
            error_errors.append(abs(_fraction(row["error_real_fraction"], f"line {line}.error_real") -
                                   _fraction(row["error_sim_fraction"], f"line {line}.error_sim")))
            supported = _finite(row["action_supported"], f"line {line}.action_supported")
            if supported not in (0, 1):
                raise ScientificEvidenceError(f"action_supported is not binary at line {line}")
            support.append(supported); rows += 1
    if not rows or totals["node_total"] <= 0 or totals["edge_total"] <= 0:
        raise ScientificEvidenceError("paired evidence is empty")
    for key, actual in (("row_count", rows), ("services", services), ("targets", targets), ("horizons_s", horizons)):
        declared = expected.get(key)
        if declared is not None and (actual != set(declared) if isinstance(actual, set) else actual != declared):
            raise ScientificEvidenceError(f"expected coverage mismatch: {key}")
    mean = lambda values: sum(values) / len(values)
    return {
        "schema": "recomputed-scientific-metrics-v3", "manifest_path": str(manifest_path),
        "paired_observation_path": str(paired), "row_count": rows,
        "execution_count": len(last_time), "metrics": {
            "node_coverage_fraction": totals["node_observed"] / totals["node_total"],
            "edge_coverage_fraction": totals["edge_observed"] / totals["edge_total"],
            "forecast_shift_metric": mean(forecast_errors),
            "forecast_reference_metric": mean(reference_errors),
            "desired_available_alignment_fraction": 1.0 - min(1.0, mean(replica_errors)),
            "client_p95_response_metric": mean(p95_errors),
            "error_response_metric": mean(error_errors),
            "action_support_fraction": mean(support),
        }, "action_domain": dict(domain), "validation_execution_ids": sorted(last_time),
        "sealed_test_accessed": False, "fit_split": "D1_TRAIN",
    }


def evaluate_scientific_gate(evidence: Mapping[str, object], *, config: Mapping[str, object]) -> dict:
    reasons, recomputed = [], None
    manifest = evidence.get("evidence_manifest")
    if not manifest:
        reasons.append("evidence_manifest is required; attestations are not evidence")
    else:
        try:
            recomputed = recompute_metrics_from_manifest(manifest)
        except (ScientificEvidenceError, OSError, ValueError, json.JSONDecodeError) as exc:
            reasons.append(f"evidence verification failed: {exc}")
    metrics = {} if recomputed is None else recomputed["metrics"]
    for name in REQUIRED_METRICS:
        if not isinstance(metrics.get(name), (int, float)) or not math.isfinite(float(metrics[name])):
            reasons.append(f"missing or non-finite recomputed metric: {name}")
    if metrics:
        if metrics["node_coverage_fraction"] < _fraction(config.get("min_channel_coverage", 1), "min coverage"):
            reasons.append("node channel coverage below threshold")
        if metrics["edge_coverage_fraction"] < _fraction(config.get("min_channel_coverage", 1), "min coverage"):
            reasons.append("edge channel coverage below threshold")
        if metrics["forecast_shift_metric"] > _finite(config.get("max_forecast_shift_ratio", 1), "shift ratio") * max(metrics["forecast_reference_metric"], 1e-12):
            reasons.append("simulator forecast error exceeds reference error ratio")
        if metrics["desired_available_alignment_fraction"] < _fraction(config.get("min_replica_alignment", 1), "replica alignment"):
            reasons.append("real/sim replica trajectory alignment below threshold")
        if metrics["client_p95_response_metric"] > _finite(config.get("max_client_p95_mae_ms", 1e300), "p95 threshold"):
            reasons.append("client p95 error exceeds threshold")
        if metrics["error_response_metric"] > _fraction(config.get("max_error_fraction_mae", 1), "error threshold"):
            reasons.append("error response gap exceeds threshold")
        if metrics["action_support_fraction"] < _fraction(config.get("min_action_support", 1), "action support"):
            reasons.append("action domain is not fully supported")
    return {"schema": "scientific-gate-v3", "status": "PASS" if not reasons else "FAIL",
            "scientific_go": not reasons, "reasons": reasons,
            "required_metrics": list(REQUIRED_METRICS), "config": dict(config),
            "recomputed_evidence": recomputed}


def write_gate_report(path: str | Path, evidence: Mapping[str, object], *, config: Mapping[str, object]) -> dict:
    report = evaluate_scientific_gate(evidence, config=config)
    Path(path).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report
