"""Materialize the owner's exact, one-use Q0.25 approval outside the evidence tree."""
import datetime as dt
import hashlib
import json
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "research/r30_physical_qualification/registration/Q025_REGISTERED.json"
FILE_HASH = "7925391bd49635fa051af9217aa98abfa8797ed0871eb940daf4049201b5122b"
CANONICAL = "25b7ba334edf0e45eb3ac288e10e1970dcf3e22767adc91183bbb5e55a5d0d3f"
ARM = "Q-NHPP-220100-0.25-HOLD-ONE"
OUT = Path("/tmp/r30-q025-owner-authorization.json")

raw = MANIFEST.read_bytes()
assert hashlib.sha256(raw).hexdigest() == FILE_HASH
m = json.loads(raw)
assert hashlib.sha256(json.dumps(m, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest() == CANONICAL
assert len(m["arms"]) == 1 and m["arms"][0]["arm_id"] == ARM
assert m["arms"][0]["action"] == "HOLD" and m["max_budget_runs"] == 1
assert not OUT.exists(), "Authorization file already exists; do not issue a second nonce"
now = dt.datetime.now(dt.timezone.utc)
auth = {
    "approved": True,
    "approved_by": "thesis_cluster_owner_explicit_chat_approval_2026-12-01",
    "expires_utc": (now + dt.timedelta(hours=2)).isoformat(),
    "nonce": secrets.token_urlsafe(32),
    "manifest_sha256": CANONICAL,
    "permitted_arm_ids": [ARM],
    "allow_workload": True,
    "context": m["context"], "server": m["server"],
    "namespace": m["namespace"], "namespace_uid": m["namespace_uid"],
    "permitted_mutations": [], "allow_rollback": False,
}
fd = os.open(OUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(auth, f, indent=2)
    f.write("\n")
receipt = {k: v for k, v in auth.items() if k != "nonce"}
receipt["nonce_sha256"] = hashlib.sha256(auth["nonce"].encode()).hexdigest()
receipt["manifest_file_sha256"] = FILE_HASH
receipt["approval_scope"] = "one exact Q0.25 HOLD attempt; no retry or scaling"
evidence = ROOT / "research/r30_physical_qualification/q025_execution/authorization_receipt.json"
evidence.parent.mkdir(parents=True, exist_ok=True)
evidence.write_text(json.dumps(receipt, indent=2) + "\n")
print(json.dumps({"status": "AUTH_READY", "manifest_file_sha256": FILE_HASH,
                  "canonical_digest": CANONICAL, "arm_id": ARM,
                  "expires_utc": auth["expires_utc"]}))
