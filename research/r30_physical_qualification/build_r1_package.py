"""Build one compact R30-R1 evidence archive; does not contact cluster."""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ZIP = REPO / "artifacts/handoffs/r30-qualification/R30_PHYSICAL_QUALIFICATION_R1.zip"


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    command = [sys.executable, "-m", "unittest", "discover", "-s", str(HERE), "-p", "test_*.py", "-v"]
    test = subprocess.run(command, capture_output=True, text=True, cwd=REPO)
    (HERE / "R1_VALIDATION.log").write_text(test.stdout + test.stderr, encoding="utf-8")
    (HERE / "R1_VALIDATION_STATUS.json").write_text(json.dumps({
        "command": command, "exit_code": test.returncode,
        "scope": "offline software checks only"}, indent=2), encoding="utf-8")
    if test.returncode: raise SystemExit(test.returncode)
    with (HERE / "TEN_SERVICE_COVERAGE.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 10 or len({r["service"] for r in rows}) != 10:
        raise RuntimeError("coverage matrix must contain exactly ten distinct services")
    names = ["integrated_pipeline.py", "readonly_preflight.py", "telemetry_preflight.py",
             "registration.py", "aligned_export.py", "build_r1_package.py", "test_integrated_pipeline.py",
             "R1_BAO_CAO_DIEU_HANH_VI.md", "R1_OPERATOR_AND_SCHEMA.md",
             "TEN_SERVICE_COVERAGE.csv", "R1_VALIDATION.log", "R1_VALIDATION_STATUS.json"]
    files = [HERE / n for n in names]
    files += sorted((HERE / "current_preflight").glob("*"))
    files += sorted((HERE / "registration").glob("*"))
    files = [p for p in files if p.is_file()]
    source = [REPO / x for x in (
        "research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py",
        "research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py",
        "research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/workload_bridge.py",
        "research/e46_r1_final_package/slo_accounting.py",
        "load-testing/d3_remote_runner.py", "load-testing/d3_locust_adapter.py",
        "load-testing/arrival_models.py", "load-testing/locustfile.py")]
    evidence = [Path(r"C:\Users\pc\Downloads\KLTN_MASTER_R30.md"),
                Path(r"C:\Users\pc\Downloads\DECISION_AND_PROTOCOL.md"),
                Path(r"C:\Users\pc\Downloads\R30_ENV_SELECTION.zip"),
                Path(r"C:\Users\pc\Downloads\R30_PREFLIGHT_REVIEW.zip")]
    hashes = {str(p): sha(p) for p in [*files, *source, *evidence] if p.is_file()}
    (HERE / "R1_SOURCE_HASHES.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    files.append(HERE / "R1_SOURCE_HASHES.json")
    with zipfile.ZipFile(ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in files:
            z.write(path, "R30_PHYSICAL_QUALIFICATION_R1/" + path.relative_to(HERE).as_posix())
    with zipfile.ZipFile(ZIP) as z:
        bad = z.testzip()
        if bad: raise RuntimeError("ZIP CRC failed: " + bad)
    if ZIP.stat().st_size >= 20 * 1024 * 1024:
        raise RuntimeError("R1 package exceeds 20 MiB")
    print(json.dumps({"zip": str(ZIP), "bytes": ZIP.stat().st_size,
                      "sha256": sha(ZIP), "files": len(files), "test_exit_code": test.returncode}))


if __name__ == "__main__": main()
