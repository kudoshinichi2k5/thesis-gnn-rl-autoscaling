"""One compact, self-contained R30 environment-identification follow-up ZIP."""
import hashlib
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
R30 = HERE.parent
DEST = Path(r"C:\Users\pc\Downloads\R30_ENV_IDENTIFICATION_FOLLOWUP.zip")
REVIEW = Path(r"C:\Users\pc\Downloads\R30_Q_FINAL_REVIEW.zip")
PRIOR = Path(r"C:\Users\pc\Downloads\R30_Q_EXECUTION_EVIDENCE.zip")
E74 = Path(r"D:\School\HK7\E74_ANALYSIS_20261130\E74_FULL_RESEARCH_ANALYSIS_EVIDENCE.zip")


def sha(data): return hashlib.sha256(data).hexdigest()


files = {}
for path in HERE.iterdir():
    if path.is_file() and path.name != "build_package.py":
        files["final_review/" + path.name] = path.read_bytes()
files["final_review/build_package.py"] = (HERE / "build_package.py").read_bytes()
for name in ("integrated_pipeline.py", "aligned_export.py", "full_pod_accounting.py",
             "test_integrated_pipeline.py", "telemetry_native.py"):
    files["source/" + name] = (R30 / name).read_bytes()
files["source/staged_source_manifest.json"] = (R30 / "remote_bundle/r30-q-v1/source_manifest.json").read_bytes()
for dirname, label in (("first_partial_aligned", "first"), ("retry_partial_aligned", "retry")):
    for name in ("aligned_operation_bins.csv", "aligned_service_cpu_bins.csv", "export_manifest.json"):
        files[f"corrected_panels/{label}/{name}"] = (R30 / "q_execution" / dirname / name).read_bytes()
with zipfile.ZipFile(REVIEW) as z:
    for name in ("e74_fullpod_rescore.csv", "e74_fullpod_panel_means.csv",
                 "paired_fullpod_vs_persistence.csv", "paired_fullpod_vs_reactive.csv"):
        files["review_inputs/" + name] = z.read(name)
provenance = {"prior_q_archive_sha256": sha(PRIOR.read_bytes()),
              "research_review_zip_sha256": sha(REVIEW.read_bytes()),
              "e74_archive_sha256": sha(E74.read_bytes()),
              "prior_q_raw_evidence_copied": False,
              "e74_full_archive_copied": False,
              "E72_original_source_opened": False,
              "new_workload_launches": 0, "replica_writes": 0,
              "cluster_reads": "retained Prometheus historical query and staged native verify-trace"}
files["PROVENANCE.json"] = json.dumps(provenance, indent=2).encode()
manifest = {name: sha(data) for name, data in sorted(files.items())}
files["FILE_SHA256.json"] = json.dumps(manifest, indent=2).encode()
with zipfile.ZipFile(DEST, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for name, data in sorted(files.items()):
        z.writestr("R30_ENV_IDENTIFICATION_FOLLOWUP/" + name, data)
with zipfile.ZipFile(DEST) as z:
    if z.testzip(): raise RuntimeError("ZIP CRC failed")
    prefix = "R30_ENV_IDENTIFICATION_FOLLOWUP/"
    for name, digest in manifest.items():
        if sha(z.read(prefix + name)) != digest: raise RuntimeError("ZIP hash mismatch " + name)
if DEST.stat().st_size >= 20 * 1024 * 1024:
    raise RuntimeError("package exceeds 20 MiB")
print(json.dumps({"zip": str(DEST), "bytes": DEST.stat().st_size,
                  "sha256": sha(DEST.read_bytes()), "files": len(files)}))
