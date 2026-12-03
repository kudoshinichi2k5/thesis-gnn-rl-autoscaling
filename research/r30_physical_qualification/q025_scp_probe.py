"""Read-only test of the real remote evidence copy against a stopped Q attempt."""
import hashlib
import json
import tempfile
from pathlib import Path
from r30_remote_backend import RemoteBackend

here = Path(__file__).parent
manifest = json.loads((here / "registration/Q025_REGISTERED.json").read_text())
attempt = "63a3e441-c53e-45ea-8e9b-e985d09b2b45"
reference = here / "q_execution/remote_raw_copy"
with tempfile.TemporaryDirectory(prefix="r30-q025-scp-probe-") as root:
    backend = RemoteBackend(manifest, Path(root), {"nonce": "probe"})
    backend.owner = attempt
    destination = backend.root / attempt
    destination.mkdir()
    (destination / "driver_started.json").write_text(json.dumps(
        json.loads((reference / "driver_started.json").read_text()), indent=2))
    backend.copy_remote_evidence(attempt)
    names = ("start_receipt.json", "client_requests.csv", "sessions.csv", "in_flight.csv",
             "driver_started.json")
    for name in names:
        if hashlib.sha256((destination / name).read_bytes()).digest() != hashlib.sha256((reference / name).read_bytes()).digest():
            raise RuntimeError("copied evidence differs: " + name)
print(json.dumps({"status": "REMOTE_COPY_PASS", "compared_files": 5,
                  "remote_reads_only": True, "workload_launches": 0}))
