"""Single-pass D1 TRAIN/VALID readiness check; never opens TEST or CONTROL."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--campaign-order", required=True, type=Path)
    p.add_argument("--run-root", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[3])
    a = p.parse_args()
    sys.path.insert(0, str(a.repo / "modeling-common"))
    try:
        from d1_causal_pipeline import D1Run
        from verified_two_head_bridge import CampaignSplitGate, prepare_verified_d1_splits
    except Exception as exc:
        report = {"schema": "D1_READINESS_SINGLE_PASS_v1",
                  "training_performed": False, "sealed_test_opened": False,
                  "status": "BLOCKED_RUNTIME_DEPENDENCY", "error": repr(exc)}
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print("READINESS", report["status"], "| report", a.out)
        return 2
    gate = CampaignSplitGate(a.campaign_order)
    splits = {"train": [], "validation": []}; missing = []
    for rid, item in sorted(gate.entries.items()):
        if item["split"] not in splits or item["role"] != "study":
            continue
        d = a.run_root / rid
        required = ("meta.json", "arrival_trace.csv", "node_metrics.csv")
        absent = [f for f in required if not (d / f).is_file()]
        if absent:
            missing.append({"run_id": rid, "split": item["split"], "missing_files": absent}); continue
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8-sig"))
        splits[item["split"]].append(D1Run(rid, d, float(meta["start"]), float(meta["end"]), str(meta["run_id"])))
    report = {"schema": "D1_READINESS_SINGLE_PASS_v1", "campaign_manifest_sha256": gate.sha256,
              "training_performed": False, "sealed_test_opened": False,
              "authorized_counts": {s: sum(x["split"] == s and x["role"] == "study" for x in gate.entries.values()) for s in splits},
              "mounted_counts": {s: len(v) for s, v in splits.items()}, "missing": missing}
    if missing:
        report["status"] = "BLOCKED_MISSING_INDEPENDENT_D1_RUNS"
    else:
        try:
            loader, tr, va, trs, vas, meta = prepare_verified_d1_splits(splits["train"], splits["validation"], a.campaign_order)
            report.update(status="PASS_D1_TRAIN_VALID_CONTRACT_ONLY", split_validation=meta,
                          train_shapes=[list(x.shape) for x in tr], val_shapes=[list(x.shape) for x in va],
                          train_scaled_shapes=[list(x.shape) for x in trs], val_scaled_shapes=[list(x.shape) for x in vas])
        except Exception as exc:
            report.update(status="BLOCKED_D1_RUNTIME_CONTRACT", error=repr(exc))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("READINESS", report["status"], "| mounted", report["mounted_counts"], "| missing", len(missing), "| report", a.out)
    return 0 if report["status"] == "PASS_D1_TRAIN_VALID_CONTRACT_ONLY" else 2


if __name__ == "__main__":
    sys.exit(main())
