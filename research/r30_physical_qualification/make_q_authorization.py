"""Materialize the owner's exact Q0.5 approval for one bounded local execution."""
import datetime as dt
import argparse
import json
import secrets
from pathlib import Path
from integrated_pipeline import digest, e24

here = Path(__file__).parent
p = argparse.ArgumentParser()
p.add_argument("--retry", action="store_true")
args = p.parse_args()
manifest_path = here / ("registration/Q05_RETRY1_REGISTERED.json" if args.retry else "registration/Q05_REGISTERED.json")
manifest = json.loads(manifest_path.read_text())
expected = ("070fd0857691d3f214c8314642572ebbb112ddfa74f730ad41b526ae3eed93ee"
            if args.retry else "cfad034bfa373a029303e4fca3fa3c027dd6834f72d658c032c35db0fe7e5292")
if e24.filehash(manifest_path) != expected:
    raise RuntimeError("approved manifest bytes changed")
approved_digest = ("8a64ac8ffd7c7fd0fc9dd1249fcc44ca0b85df51870b1c2e2afb93f62cef884a"
                   if args.retry else "55e470643cdb78c4f6ed1456c587187d9c9cb8f7f74f0bdd5e7c8a51e32ec8e6")
if digest(manifest) != approved_digest:
    raise RuntimeError("approved canonical digest changed")
now = dt.datetime.now(dt.timezone.utc)
auth = {"approved": True, "approved_by": "owner_in_chat_2026-11-30",
        "approval_scope": "Q0.5 retry only; no scaling; Q1 separately authorized" if args.retry else
                          "Q0.5 workload only; no scaling; Q1 separately authorized",
        "approved_manifest_file_sha256": expected,
        "nonce": secrets.token_hex(24),
        "expires_utc": (now + dt.timedelta(hours=2)).isoformat(),
        "manifest_sha256": digest(manifest),
        "permitted_arm_ids": ["Q-NHPP-220100-0.5-HOLD-RETRY1" if args.retry else "Q-NHPP-220100-0.5-HOLD"],
        "allow_workload": True, "allow_rollback": False, "permitted_mutations": [],
        **{k: manifest[k] for k in ("context", "server", "namespace", "namespace_uid")}}
path = Path("/tmp/r30-q05-retry1-owner-authorization.json" if args.retry else
            "/tmp/r30-q05-owner-authorization.json")
path.write_text(json.dumps(auth, indent=2))
path.chmod(0o600)
receipt = {k: v for k, v in auth.items() if k != "nonce"}
receipt["nonce_sha256"] = __import__("hashlib").sha256(auth["nonce"].encode()).hexdigest()
evidence = here / "q_execution"
evidence.mkdir(exist_ok=True)
(evidence / ("retry_approval_scope_receipt.json" if args.retry else "approval_scope_receipt.json")).write_text(json.dumps(receipt, indent=2))
print(json.dumps({"auth_path": str(path), "manifest_sha256": digest(manifest),
                  "permitted_arm_ids": auth["permitted_arm_ids"],
                  "expires_utc": auth["expires_utc"]}))
