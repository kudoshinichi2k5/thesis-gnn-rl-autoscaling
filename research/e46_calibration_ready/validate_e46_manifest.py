"""Offline invariants for the bounded E46 readiness manifest."""
import json
from pathlib import Path

root = Path(__file__).parent
m = json.loads((root / "frozen_four_arm_manifest.json").read_text(encoding="utf-8"))
assert m["status"] == "READINESS_ONLY_NOT_AUTHORIZED_NOT_EXECUTED"
assert m["accounting"]["slo_ms"] == 500
assert len(m["blocks"]) == 4
assert [(b["block_id"], b["action"]) for b in m["blocks"]] == [
    ("A", "HOLD"), ("A", "SCALE_UP"), ("B", "SCALE_UP"), ("B", "HOLD")
]
assert not m["authorization"]["live_authorization"]
assert m["safety"]["hpa_must_be_absent"] and m["safety"]["rollback_required"]
print("E46_MANIFEST_PASS four arms, counterbalance, 500-ms contract, no authorization")
