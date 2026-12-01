"""Package the single Q0.25 attempt with raw evidence and source closure."""
import hashlib
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEST = Path(r"C:\Users\pc\Downloads\R30_Q025_EXECUTION_EVIDENCE.zip")
PREFIX = "R30_Q025_EXECUTION_EVIDENCE/"

def sha(data): return hashlib.sha256(data).hexdigest()

def packed_bytes(path):
    data = path.read_bytes()
    if "q025_execution" not in path.parts or path.suffix not in (".json", ".jsonl"):
        return data
    def redact(value):
        if isinstance(value, dict):
            return {k: ("sha256:" + sha(str(v).encode())) if k == "nonce" else redact(v)
                    for k, v in value.items()}
        if isinstance(value, list): return [redact(v) for v in value]
        return value
    if path.suffix == ".jsonl":
        return ("\n".join(json.dumps(redact(json.loads(line)), allow_nan=False)
                          for line in data.decode().splitlines() if line) + "\n").encode()
    return (json.dumps(redact(json.loads(data)), indent=2, allow_nan=False) + "\n").encode()

def main():
    assert (HERE / "q025_execution/attempt_1/journal.jsonl").exists()
    files = []
    for name in ("integrated_pipeline.py", "r30_remote_backend.py", "r30_remote_runner.py",
                 "aligned_export.py", "telemetry_native.py", "telemetry_reconcile.py",
                 "registration.py", "readonly_preflight.py", "telemetry_preflight.py",
                 "refresh_istio_token.py", "prepare_remote_bundle.py", "remote_backend_preflight.py",
                 "finalize_q025.py", "make_q025_authorization.py", "build_q025_package.py",
                 "finalize_q025_censored.py", "summarize_q025.py",
                 "clock_probe.py", "remote_trace_probe.py", "q025_contract_check.py",
                 "test_integrated_pipeline.py", "Q025_DECISION.md", "Q025_VALIDATION.log"):
        p = HERE / name
        if p.exists(): files.append(p)
    for directory in ("q025_execution", "q025_preflight_dec1", "registration",
                      "final_review", "remote_bundle/r30-q-v1"):
        root = HERE / directory
        if root.exists():
            files.extend(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    files = sorted(set(files))
    manifest = {p.relative_to(HERE).as_posix():
                {"original_sha256": sha(p.read_bytes()), "packaged_sha256": sha(packed_bytes(p))}
                for p in files}
    DEST.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(DEST, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr(PREFIX + "FILE_SHA256.json", json.dumps(manifest, indent=2, sort_keys=True))
        for p in files: z.writestr(PREFIX + p.relative_to(HERE).as_posix(), packed_bytes(p))
    nonce = json.loads((HERE / "q025_execution/remote_raw_copy/95c4b222-9b0a-4eb3-a0b7-ecd1f407931b/owner.json").read_text())["nonce"].encode()
    with zipfile.ZipFile(DEST) as z:
        assert z.testzip() is None
        names = z.namelist()
        assert len(names) == len(files) + 1
        for name in names:
            assert nonce not in z.read(name), "authorization nonce leaked into package: " + name
    print(json.dumps({"zip": str(DEST), "bytes": DEST.stat().st_size,
                      "sha256": sha(DEST.read_bytes()), "files": len(files)}))

if __name__ == "__main__": main()
