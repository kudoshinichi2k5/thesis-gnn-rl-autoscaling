import csv
import hashlib
import json
import math
from pathlib import Path

import pytest

from research.ppo105d_v2.scientific_gate import evaluate_scientific_gate


COLUMNS = [
    "timestamp", "split", "execution_id", "service", "target", "horizon_s", "action",
    "node_observed", "node_total", "edge_observed", "edge_total",
    "forecast_input_prediction", "observed_target", "forecast_sim",
    "forecast_reference_abs_error",
    "desired_real", "available_real", "ready_real",
    "desired_sim", "available_sim", "ready_sim",
    "client_p95_real_ms", "client_p95_sim_ms", "error_real_fraction", "error_sim_fraction",
    "action_supported",
]
CONFIG = {
    "min_channel_coverage": 1.0, "max_forecast_shift_ratio": 1.0,
    "min_desired_available_alignment": 1.0, "min_action_support": 1.0,
    "max_client_p95_mae_ms": 10.0, "max_error_fraction_mae": 0.01,
}


def _write_evidence(tmp_path: Path, **overrides) -> Path:
    row = {
        "timestamp": 10, "split": "D1_VALID", "execution_id": "valid-1",
        "service": "frontend", "target": "rps_in", "horizon_s": 30, "action": "HOLD",
        "node_observed": 10, "node_total": 10, "edge_observed": 3, "edge_total": 3,
        "forecast_input_prediction": 100, "observed_target": 102, "forecast_sim": 103,
        "forecast_reference_abs_error": 2,
        "desired_real": 1, "available_real": 1, "ready_real": 1,
        "desired_sim": 1, "available_sim": 1, "ready_sim": 1,
        "client_p95_real_ms": 250, "client_p95_sim_ms": 252,
        "error_real_fraction": 0.01, "error_sim_fraction": 0.012,
        "action_supported": 1,
    }
    row.update(overrides)
    raw = tmp_path / "paired.csv"
    with raw.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerow(row)
    digest = hashlib.sha256(raw.read_bytes()).hexdigest()
    manifest = {
        "schema": "scientific-evidence-manifest-v3", "split": "D1_VALID",
        "fit_split": "D1_TRAIN", "sealed_test_accessed": False,
        "validation_execution_ids": ["valid-1"],
        "action_domain": {"enforced": True, "allowed_actions": ["HOLD"]},
        "approved_provenance": {
            "source_package_sha256": "2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b",
            "simulator_sha256": "db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c",
            "checkpoint_sha256": "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c",
        },
        "provenance": {
            "source_package_sha256": "2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b",
            "simulator_sha256": "db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c",
            "checkpoint_sha256": "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c",
        },
        "expected_coverage": {"row_count": 1, "services": ["frontend"], "targets": ["rps_in"], "horizons_s": [30]},
        "files": [{"path": "paired.csv", "sha256": digest, "role": "paired_observations"}],
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_attestation_only_dictionary_fails():
    report = evaluate_scientific_gate({"split": "D1_VALID", "raw_source_hashed": True}, config=CONFIG)
    assert report["status"] == "FAIL"
    assert "evidence_manifest" in report["reasons"][0]


def test_missing_provenance_fails_even_with_hashed_rows(tmp_path):
    manifest = _write_evidence(tmp_path)
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload.pop("provenance")
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    report = evaluate_scientific_gate({"evidence_manifest": manifest}, config=CONFIG)
    assert report["status"] == "FAIL"
    assert any("provenance" in reason for reason in report["reasons"])


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_nonfinite_raw_metric_fails(tmp_path, bad):
    manifest = _write_evidence(tmp_path, forecast_sim=bad)
    report = evaluate_scientific_gate({"evidence_manifest": manifest}, config=CONFIG)
    assert report["status"] == "FAIL"
    assert any("NaN or infinity" in reason for reason in report["reasons"])


def test_hash_mismatch_fails(tmp_path):
    manifest = _write_evidence(tmp_path)
    (tmp_path / "paired.csv").write_text("tampered", encoding="utf-8")
    report = evaluate_scientific_gate({"evidence_manifest": manifest}, config=CONFIG)
    assert report["status"] == "FAIL"
    assert any("SHA256 mismatch" in reason for reason in report["reasons"])


def test_sealed_test_row_fails(tmp_path):
    manifest = _write_evidence(tmp_path, split="D1_TEST")
    report = evaluate_scientific_gate({"evidence_manifest": manifest}, config=CONFIG)
    assert report["status"] == "FAIL"
    assert any("TEST" in reason for reason in report["reasons"])


def test_action_outside_declared_domain_fails(tmp_path):
    manifest = _write_evidence(tmp_path, action="UP")
    report = evaluate_scientific_gate({"evidence_manifest": manifest}, config=CONFIG)
    assert report["status"] == "FAIL"
    assert any("domain" in reason for reason in report["reasons"])


def test_stale_forecast_reference_is_rejected(tmp_path):
    manifest = _write_evidence(tmp_path, forecast_reference_abs_error=99)
    report = evaluate_scientific_gate({"evidence_manifest": manifest}, config=CONFIG)
    assert report["status"] == "FAIL"
    assert any("stale" in reason for reason in report["reasons"])


def test_duplicate_composite_identity_is_rejected(tmp_path):
    manifest = _write_evidence(tmp_path)
    raw = tmp_path / "paired.csv"
    lines = raw.read_text(encoding="utf-8").splitlines()
    raw.write_text("\n".join(lines + [lines[-1]]) + "\n", encoding="utf-8")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["files"][0]["sha256"] = hashlib.sha256(raw.read_bytes()).hexdigest()
    payload["expected_coverage"]["row_count"] = 2
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    report = evaluate_scientific_gate({"evidence_manifest": manifest}, config=CONFIG)
    assert report["status"] == "FAIL"
    assert any("duplicate" in reason for reason in report["reasons"])


def test_valid_hashed_rows_recompute_and_pass(tmp_path):
    manifest = _write_evidence(tmp_path)
    report = evaluate_scientific_gate({"evidence_manifest": manifest}, config=CONFIG)
    assert report["status"] == "PASS"
    assert report["recomputed_evidence"]["metrics"]["forecast_shift_metric"] == 1.0
