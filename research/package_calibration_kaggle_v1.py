#!/usr/bin/env python3
"""Build the one versioned Kaggle calibration input package."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "research" / "kaggle_packages" / "thesis_calibration_v1.zip"

SOURCES = {
    "thesis-kienle-d1-train/v2.zip":
        "research/kaggle_packages/thesis_kienle_d1_train_additions_v2.zip",
    "calibration_pipeline.py":
        "modeling-common/calibration_pipeline.py",
    "request_queue_simulator.py":
        "modeling-common/request_queue_simulator.py",
    "boutique_request_paths.py":
        "modeling-common/boutique_request_paths.py",
    "session_workload.py":
        "modeling-common/session_workload.py",
    "request_queue_gym.py":
        "modeling-common/request_queue_gym.py",
    "d1_aligned_30s_v2.jsonl":
        "research/performance_development_v2/d1_aligned_30s_v2.jsonl",
    "d1_performance_manifest.json":
        "research/performance_development_v2/manifest.json",
    "d2_pilot_windows_enriched.csv":
        "research/thesis_dynamics_development_v1/d2_pilot_windows_enriched.csv",
    "d2_dataset_manifest.json":
        "research/thesis_dynamics_development_v1/d2_dataset_manifest.json",
    "v5_transitions_30s.jsonl":
        "research/thesis_dynamics_development_v1/v5_transitions_30s.jsonl",
    "v5_action_alignment.json":
        "research/thesis_dynamics_development_v1/v5_action_alignment.json",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(output: Path = OUTPUT) -> dict:
    if output.exists():
        raise FileExistsError(f"refusing to overwrite versioned package: {output}")
    payload = {name: (ROOT / source).read_bytes() for name, source in SOURCES.items()}
    manifest = json.loads(payload["d1_performance_manifest.json"])
    if manifest["sealed_test_accessed"] is not False:
        raise ValueError("sealed TEST access flag is not fail-open for calibration")
    inventory = {name: sha256(data) for name, data in payload.items()}
    package_manifest = {
        "schema": "thesis-calibration-kaggle-v1",
        "files_sha256": inventory,
        "fit_population": "D1_TRAIN_ONLY",
        "development_comparison": ["D1_HISTORICAL_VALIDATION_CONTROL", "D2_DIAGNOSTIC", "V5_DIAGNOSTIC"],
        "sealed_test_accessed": False,
        "model_fitting_performed": False,
        "local_fitting_performed": False,
        "dependencies": ["numpy", "pandas", "gymnasium"],
        "forbidden_modes": ["PPO_TRAINING", "SEALED_TEST", "LIVE_CLUSTER"],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as archive:
        for name, data in payload.items():
            archive.writestr(name, data)
        archive.writestr("package_manifest.json", json.dumps(package_manifest, indent=2))
    digest = sha256(output.read_bytes())
    update_notebook(digest)
    return {
        "input_zip": str(output),
        "sha256": digest,
        "package_manifest_sha256": sha256(json.dumps(package_manifest, indent=2).encode("utf-8")),
    }


def update_notebook(package_digest: str) -> None:
    notebook_path = ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    legacy = notebook["cells"][4:] if len(notebook["cells"]) >= 4 else []
    def lines(text: str) -> list[str]:
        return text.splitlines(keepends=True)
    header = """# CALIBRATION_ONLY - mô hình mô phỏng request-stage

Run All thực thi riêng chế độ calibration. Nó không train GAT-GRU/PPO, không mở TEST,
không truy cập cluster. Tệp đầu vào duy nhất là ZIP versioned dưới đây.
"""
    setup = f"""import hashlib, json, os, sys, tempfile, zipfile
from pathlib import Path

MODE = os.environ.get("THESIS_MODE", "CALIBRATION_ONLY")
if MODE != "CALIBRATION_ONLY":
    raise RuntimeError("Notebook này chặn mọi mode fit/train khác ngoài CALIBRATION_ONLY")
expected = "{package_digest}"
matches = list(Path("/kaggle/input").rglob("{OUTPUT.name}"))
if len(matches) != 1:
    raise RuntimeError(f"Expected exactly one {OUTPUT.name} under /kaggle/input")
package = matches[0]
if hashlib.sha256(package.read_bytes()).hexdigest() != expected:
    raise RuntimeError("Input package SHA-256 mismatch")
scratch = tempfile.TemporaryDirectory(prefix="thesis-calibration-", dir="/kaggle/working")
root = Path(scratch.name)
with zipfile.ZipFile(package) as archive:
    manifest = json.loads(archive.read("package_manifest.json"))
    inventory = manifest["files_sha256"]
    if set(archive.namelist()) != set(inventory) | {{"package_manifest.json"}}:
        raise RuntimeError("Unexpected or missing calibration package members")
    for name, wanted in inventory.items():
        member = PurePosixPath(name) if False else Path(name)
        data = archive.read(name)
        if hashlib.sha256(data).hexdigest() != wanted:
            raise RuntimeError("Calibration package member hash mismatch: " + name)
        target = root / member
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
sys.path.insert(0, str(root))
from calibration_pipeline import run_calibration
print("Verified CALIBRATION_ONLY package:", package)
"""
    execute = """nested = root / "thesis-kienle-d1-train" / "v2.zip"
d1_archive = root / "thesis-kienle-d1-train" / "v2.zip"
report = run_calibration(d1_archive)
report["mode"] = MODE
report["sealed_test_accessed"] = False
report["model_fitting_performed"] = True
report["local_fitting_performed"] = False
output = Path("/kaggle/working/thesis_calibration_results_v1.zip")
with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as result:
    result.writestr("calibration_parameters.json",
                    json.dumps(report["nominal"], indent=2, allow_nan=False))
    result.writestr("measured_vs_simulated.json",
                    json.dumps(report["validation"], indent=2, allow_nan=False))
    result.writestr("provenance.json",
                    json.dumps(report["provenance"], indent=2, allow_nan=False))
    result.writestr("input_package_manifest.json",
                    json.dumps(manifest, indent=2, allow_nan=False))
print(json.dumps({
    "status": "KAGGLE_CALIBRATION_EXECUTED",
    "fit_population": report["nominal"]["fit_population"],
    "sealed_test_accessed": False,
    "result_zip": str(output),
}, indent=2))
print("Result ZIP:", output)
"""
    notebook["cells"] = [
        {"cell_type": "markdown", "metadata": {}, "source": lines(header)},
        {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": lines(setup)},
        {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": lines(execute)},
        {"cell_type": "markdown", "metadata": {}, "source": lines("## Legacy notebook cells (raw, not executed)\n")},
        *legacy,
    ]
    notebook["metadata"]["calibration_handoff_version"] = "v1"
    notebook["metadata"]["calibration_only"] = True
    notebook["metadata"]["ppo_training_allowed"] = False
    notebook_path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
