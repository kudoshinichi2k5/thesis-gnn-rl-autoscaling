#!/usr/bin/env python3
"""Package the diagnostic profile workflow and update the canonical notebook."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "research" / "kaggle_packages" / "thesis_empirical_profiles_v1.zip"
NOTEBOOK = ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb"
FILES = [
    "research/empirical_profiles_v1/manifest.json",
    "research/empirical_profiles_v1/profiles.jsonl",
    "research/profile_evidence.py",
    "research/build_empirical_profiles.py",
    "modeling-common/empirical_profile_env.py",
    "modeling-common/control_oriented_simulator.py",
    "modeling-common/twin_reward.py",
    "modeling-common/gatgru_serving.py",
    "modeling-common/gatgru_measurement_adapter.py",
    "modeling-common/gatgru_inference.py",
    "modeling-common/gatgru_inference_projection.py",
    "modeling-common/forecast_data.py",
    "modeling-common/forecast_torch.py",
    "artifacts/gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt",
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lines(text):
    return text.splitlines(keepends=True)


def main():
    if PACKAGE.exists():
        raise FileExistsError(f"refusing to overwrite versioned package: {PACKAGE}")
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    prior_handoff = notebook.get("metadata", {}).get("profile_handoff_version")
    if prior_handoff not in (None, "v1"):
        raise ValueError("unrecognized notebook handoff version")
    payloads = {name: (ROOT / name).read_bytes() for name in FILES}
    package_manifest = {
        "schema": "profile-kaggle-input-v1",
        "files_sha256": {name: sha(data) for name, data in payloads.items()},
        "requirements": {
            "diagnostic": "Python >=3.10, standard library",
            "environment_inference": "numpy, pandas, torch and gymnasium (Kaggle CPU environment)",
        },
        "training_eligible": False,
    }
    with zipfile.ZipFile(PACKAGE, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in payloads.items():
            archive.writestr(name, payload)
        archive.writestr("package_manifest.json", json.dumps(package_manifest, indent=2))
    digest = sha(PACKAGE.read_bytes())
    header = """# Diagnostic profile-driven Digital Twin

Chế độ mặc định `validation` chỉ phân tích D1 TRAIN; không fit model, không train PPO và không mở TEST.
Chỉ upload một ZIP profile vào dataset `thesis-kienle`, mở notebook `thesis` và Run All trên CPU.
Các mode: `calibration` (thống kê mô tả), `validation` (mặc định), `ppo_training`, `evaluation`.
Hai mode cuối bị chặn vì chưa có bằng chứng hay policy được duyệt. Có thể đặt biến môi trường
`THESIS_MODE` trước khi chạy; không cần đổi code để chạy mặc định. Kết quả là một ZIP duy nhất.
"""
    setup = f"""import hashlib, json, os, sys, tempfile, zipfile
from pathlib import Path

MODE = os.environ.get("THESIS_MODE", "validation")
if MODE not in ("calibration", "validation", "ppo_training", "evaluation"):
    raise ValueError("Unsupported THESIS_MODE: " + MODE)
expected = "{digest}"
matches = list(Path("/kaggle/input").rglob("{PACKAGE.name}"))
if len(matches) != 1:
    raise RuntimeError(f"Expected exactly one {PACKAGE.name} under /kaggle/input, found {{len(matches)}}")
package = matches[0]
if hashlib.sha256(package.read_bytes()).hexdigest() != expected:
    raise RuntimeError("Input ZIP SHA-256 mismatch")
scratch = tempfile.TemporaryDirectory(prefix="thesis-profile-", dir="/kaggle/working")
root = Path(scratch.name)
with zipfile.ZipFile(package) as archive:
    manifest = json.loads(archive.read("package_manifest.json"))
    if set(archive.namelist()) != set(manifest["files_sha256"]) | {{"package_manifest.json"}}:
        raise RuntimeError("Unexpected or missing package members")
    for name, expected_hash in manifest["files_sha256"].items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or "\\\\" in name:
            raise RuntimeError("Unsafe member path")
        data = archive.read(name)
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise RuntimeError("Member SHA-256 mismatch: " + name)
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
sys.path.insert(0, str(root / "research"))
from profile_evidence import analyze
print("Verified package:", package, "mode:", MODE)
"""
    execute = """report, predictions = analyze(root / "research" / "empirical_profiles_v1")
report["mode"] = MODE
report["status"] = "COMPLETE_DIAGNOSTIC" if MODE in ("calibration", "validation") else "BLOCKED"
if report["status"] == "BLOCKED":
    report["blocking_reason"] = "No independently validated reversible profile environment or approved trained policy"
output = Path("/kaggle/working/thesis_profile_results_v1.zip")
with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as result:
    result.writestr("profile_evidence.json", json.dumps(report, indent=2, allow_nan=False))
    result.writestr("matched_predictions.json", json.dumps(predictions, indent=2, allow_nan=False))
    result.writestr("input_package_manifest.json", json.dumps(manifest, indent=2))
scratch.cleanup()
print(json.dumps({k: report[k] for k in ("status", "population", "matched_independent_trace_rows",
      "execution_heldout_same_scenario_exact_rate_rows")}, indent=2))
print("Result ZIP:", output)
if report["status"] == "BLOCKED":
    raise RuntimeError(report["blocking_reason"])
"""
    legacy = notebook["cells"][4:] if prior_handoff else notebook["cells"]
    for cell in legacy:
        cell["cell_type"] = "raw"
        cell.pop("outputs", None)
        cell.pop("execution_count", None)
    notebook["cells"] = [
        {"cell_type": "markdown", "metadata": {}, "source": lines(header)},
        {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": lines(setup)},
        {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": lines(execute)},
        {"cell_type": "markdown", "metadata": {}, "source": lines("## Lịch sử notebook trước đây (không thực thi)\n")},
        *legacy,
    ]
    notebook["metadata"]["profile_handoff_version"] = "v1"
    NOTEBOOK.write_bytes((json.dumps(notebook, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    print(json.dumps({"input_zip": str(PACKAGE), "input_sha256": digest,
                      "notebook": str(NOTEBOOK), "notebook_sha256": sha(NOTEBOOK.read_bytes())}, indent=2))


if __name__ == "__main__":
    main()
