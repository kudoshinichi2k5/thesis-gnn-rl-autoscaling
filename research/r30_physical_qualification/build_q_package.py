"""Create the single compact Q evidence ZIP from recorded source and observations."""
from __future__ import annotations
import hashlib
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEST = Path(r"C:\Users\pc\Downloads\R30_Q_EXECUTION_EVIDENCE.zip")


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def packed_bytes(path):
    data = path.read_bytes()
    if "q_execution" not in path.parts or path.suffix not in (".json", ".jsonl"):
        return data
    def redact(value):
        if isinstance(value, dict):
            return {k: ("sha256:" + hashlib.sha256(str(v).encode()).hexdigest()) if k == "nonce"
                    else redact(v) for k, v in value.items()}
        if isinstance(value, list): return [redact(v) for v in value]
        return value
    if path.suffix == ".jsonl":
        lines = [json.dumps(redact(json.loads(line)), allow_nan=False) for line in data.decode().splitlines() if line]
        return ("\n".join(lines) + "\n").encode()
    return json.dumps(redact(json.loads(data)), indent=2, allow_nan=False).encode()


def main():
    files = []
    for name in ("integrated_pipeline.py", "r30_remote_backend.py", "r30_remote_runner.py",
                 "aligned_export.py", "telemetry_native.py", "telemetry_reconcile.py",
                 "registration.py", "readonly_preflight.py", "telemetry_preflight.py",
                 "refresh_istio_token.py", "prepare_remote_bundle.py", "remote_backend_preflight.py",
                 "finalize_q05_registration.py", "finalize_q05_retry.py", "finalize_q10_registration.py",
                 "make_q_authorization.py", "reconcile_failed_attempt.py", "export_partial_q.py",
                 "clock_probe.py", "remote_trace_probe.py",
                 "test_integrated_pipeline.py", "Q_DECISION.md", "Q_VALIDATION.log",
                 "Q_VALIDATION_STATUS.json"):
        p = HERE / name
        if p.exists(): files.append(p)
    for directory in ("registration", "current_preflight", "remote_bundle/r30-q-v1", "q_execution"):
        root = HERE / directory
        if root.exists():
            files.extend(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                         and not ("partial_aligned" in " ".join(p.parts) and
                                  p.name in {"operations_raw.csv", "sessions_raw.csv", "in_flight_raw.csv"}))
    files = sorted(set(files))
    manifest = {p.relative_to(HERE).as_posix():
                {"original_sha256": sha(p), "packaged_sha256": hashlib.sha256(packed_bytes(p)).hexdigest()}
                for p in files}
    manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode()
    with zipfile.ZipFile(DEST, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("R30_Q_EXECUTION_EVIDENCE/FILE_SHA256.json", manifest_bytes)
        for p in files:
            z.writestr("R30_Q_EXECUTION_EVIDENCE/" + p.relative_to(HERE).as_posix(), packed_bytes(p))
    with zipfile.ZipFile(DEST) as z:
        bad = z.testzip()
        if bad: raise RuntimeError("ZIP CRC failure: " + bad)
    if DEST.stat().st_size >= 20 * 1024 * 1024:
        raise RuntimeError("Q evidence ZIP exceeds 20 MiB")
    print(json.dumps({"zip": str(DEST), "bytes": DEST.stat().st_size,
                      "sha256": sha(DEST), "files": len(files)}))


if __name__ == "__main__": main()
