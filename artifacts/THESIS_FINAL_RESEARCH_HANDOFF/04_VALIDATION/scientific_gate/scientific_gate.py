"""Machine-readable scientific gate for frozen v01 observation evidence.

This gate intentionally rejects attestation-only JSON.  A future Kaggle or
measurement run must provide raw/source-hashed paired evidence and numeric
metrics under an explicitly declared action domain.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Mapping


REQUIRED_METRICS = (
    "node_coverage_fraction", "edge_coverage_fraction", "forecast_shift_metric",
    "forecast_reference_metric", "desired_available_alignment_fraction",
    "client_p95_response_metric", "error_response_metric", "action_support_fraction",
)


def evaluate_scientific_gate(evidence: Mapping[str, object], *, config: Mapping[str, object]) -> dict:
    """Return PASS/FAIL without allowing missing evidence to become a pass."""
    reasons: list[str] = []
    if evidence.get("split") != "D1_VALID":
        reasons.append("evidence split must be D1_VALID")
    if evidence.get("sealed_test_accessed") is not False:
        reasons.append("sealed TEST policy is not explicitly false")
    if evidence.get("raw_source_hashed") is not True:
        reasons.append("raw/source-hashed paired evidence is missing")
    if evidence.get("attestation_only") is True:
        reasons.append("attestation-only evidence cannot satisfy the gate")
    if not isinstance(evidence.get("action_domain"), Mapping) or not evidence["action_domain"].get("enforced"):
        reasons.append("action domain is not declared and enforced")
    if evidence.get("train_fit_only") is not True:
        reasons.append("TRAIN-only fit policy is not proven")
    metrics = evidence.get("metrics")
    if not isinstance(metrics, Mapping):
        reasons.append("numeric validation metrics are missing")
        metrics = {}
    for name in REQUIRED_METRICS:
        value = metrics.get(name)
        if not isinstance(value, (int, float)):
            reasons.append(f"missing numeric metric: {name}")
    min_coverage = float(config.get("min_channel_coverage", 1.0))
    max_shift_ratio = config.get("max_forecast_shift_ratio")
    if isinstance(metrics.get("node_coverage_fraction"), (int, float)) and metrics["node_coverage_fraction"] < min_coverage:
        reasons.append("node channel coverage below predeclared threshold")
    if isinstance(metrics.get("edge_coverage_fraction"), (int, float)) and metrics["edge_coverage_fraction"] < min_coverage:
        reasons.append("edge channel coverage below predeclared threshold")
    if isinstance(max_shift_ratio, (int, float)) and isinstance(metrics.get("forecast_shift_metric"), (int, float)) and isinstance(metrics.get("forecast_reference_metric"), (int, float)):
        if metrics["forecast_shift_metric"] > float(max_shift_ratio) * max(float(metrics["forecast_reference_metric"]), 1e-12):
            reasons.append("forecast shift exceeds the experiment-specific predeclared threshold")
    passed = not reasons
    return {"schema": "scientific-gate-v1", "status": "PASS" if passed else "FAIL",
            "scientific_go": passed, "reasons": reasons,
            "required_metrics": list(REQUIRED_METRICS), "config": dict(config),
            "evidence_summary": {"split": evidence.get("split"), "raw_source_hashed": evidence.get("raw_source_hashed"),
                                  "attestation_only": evidence.get("attestation_only"), "sealed_test_accessed": evidence.get("sealed_test_accessed")}}


def write_gate_report(path: str | Path, evidence: Mapping[str, object], *, config: Mapping[str, object]) -> dict:
    report = evaluate_scientific_gate(evidence, config=config)
    Path(path).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report

