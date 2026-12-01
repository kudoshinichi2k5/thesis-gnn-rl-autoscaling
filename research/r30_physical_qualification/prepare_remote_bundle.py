"""Prepare exact versioned D3 dependency closure locally; no remote writes."""
from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEST = HERE / "remote_bundle" / "r30-q-v2"


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    sources = {"r30_remote_runner.py": HERE / "r30_remote_runner.py"}
    for name in ("locustfile.py", "workload_measurement_contract.py", "arrival_models.py", "d3_locust_adapter.py", "d3_e2e_contract.py"):
        sources[name] = ROOT / "load-testing" / name
    for name in ("__init__.py", "nhpp.py", "mmpp.py", "onoff.py", "pareto.py"):
        sources["scenarios/" + name] = ROOT / "load-testing" / "scenarios" / name
    entries = []
    for relative, source in sources.items():
        dest = DEST / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        entries.append({"path": relative, "sha256": sha(dest)})
    manifest = {"schema": "r30-remote-q-source-v1", "status": "LOCAL_STAGING_ONLY",
                "target": "/home/ubuntu/load-testing/r30-q-v2",
                "venv": "/home/ubuntu/load-testing/.venv",
                "files": entries}
    (DEST / "source_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    archive = HERE / "r30-q-v2-source.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(DEST.rglob("*")):
            if path.is_file(): z.write(path, path.relative_to(DEST).as_posix())
    print(json.dumps({"target": manifest["target"], "files": len(entries),
                      "source_manifest_sha256": sha(DEST / "source_manifest.json"),
                      "locustfile_sha256": next(x["sha256"] for x in entries if x["path"] == "locustfile.py"),
                      "archive_sha256": sha(archive), "archive_bytes": archive.stat().st_size}))


if __name__ == "__main__": main()
