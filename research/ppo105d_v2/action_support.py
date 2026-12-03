"""Count observed replica-action support without claiming causal identification."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from collections import Counter
from pathlib import Path

CONTROLLED = ("frontend", "adservice", "cartservice", "checkoutservice", "currencyservice", "emailservice", "paymentservice", "productcatalogservice", "recommendationservice", "shippingservice")


def _rows(raw: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def _action_counts(before: dict, after: dict) -> Counter:
    counts = Counter()
    for service in CONTROLLED:
        delta = int(after.get(service, 0)) - int(before.get(service, 0))
        counts["up" if delta > 0 else "down" if delta < 0 else "hold"] += 1
    counts["changed_components"] = sum(v for k, v in counts.items() if k in {"up", "down"})
    return counts


def summarize_schedule(events: list[dict], node_rows: list[dict]) -> dict:
    start = next((e for e in events if e.get("kind") == "start"), None)
    if not start:
        return {"status": "NO_START_PROFILE"}
    profile = start["profile"]
    current = dict(profile.get("replicas", {}))
    schedule = list(profile.get("schedule", []))
    counts = Counter(); actions = []
    node = sorted(((float(r["timestamp"]), r) for r in node_rows), key=lambda item: item[0])
    for item in schedule:
        target = dict(item.get("replicas", {}))
        delta = _action_counts(current, target)
        counts.update(delta); counts["joint_events"] += 1
        changed = {s: int(target.get(s, 0)) - int(current.get(s, 0)) for s in CONTROLLED if int(target.get(s, 0)) != int(current.get(s, 0))}
        actions.append({"at_sec": item.get("at_sec"), "transition_mode": item.get("transition_mode"), "changed": changed, "action_support": "planned_only"})
        current = target
    return {"status": "PLANNED_ACTION_SUPPORT_ONLY", "joint_event_count": len(schedule), "component_counts": dict(counts), "actions": actions, "observed_replica_effect_linked": False, "reason": "capacity schedule is an intervention design; this report does not infer causal effect from before/after rows"}


def archive_action_support(zip_path: str | Path) -> dict:
    out = {"split": "D1 TRAIN", "runs": {}, "sealed_test_accessed": False}
    root = "dataset/digital-twin-calibration-v2-official-v6-2-rsync"
    with zipfile.ZipFile(zip_path) as z:
        manifest = json.loads(z.read("package_manifest.json"))
        for run_id in manifest["dataset_policy"]["execution_ids"]:
            prefix = f"{root}/{run_id}/"
            events = [json.loads(line) for line in z.read(prefix + "capacity_events.jsonl").decode().splitlines() if line.strip()]
            out["runs"][run_id] = summarize_schedule(events, _rows(z.read(prefix + "node_metrics.csv")))
    return out


def directory_action_support(run_dir: str | Path, split: str = "D1 VALID") -> dict:
    path = Path(run_dir)
    run_id = json.loads((path / "meta.json").read_text(encoding="utf-8"))["run_id"]
    if not (path / "capacity_events.jsonl").is_file():
        return {"split": split, "run_id": run_id, "sealed_test_accessed": False, "result": {"status": "ACTION_EVIDENCE_MISSING", "required_artifact": "capacity_events.jsonl"}}
    events = [json.loads(line) for line in (path / "capacity_events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    return {"split": split, "run_id": run_id, "sealed_test_accessed": False, "result": summarize_schedule(events, list(csv.DictReader((path / "node_metrics.csv").open(encoding="utf-8-sig"))))}
