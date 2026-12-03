"""Offline/read-only K3s campaign preflight.

This tool inspects repository manifests and frozen evidence only.  It never
calls kubectl, changes replicas, changes HPA ownership, or contacts a cluster.
It is intentionally useful before an operator-approved live preflight.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load(path: Path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def build_report(root: Path) -> dict:
    contract = _load(root / "configs/gatgru/feature_contract_v02.json")
    train = _load(root / "artifacts/ppo105d_gd073/train/train_coverage_report.json")
    valid = _load(root / "artifacts/ppo105d_gd073/valid/valid_coverage_report.json")
    d3 = root / "research/d3/m73_b7_targeted_experiment_manifest.csv"
    return {
        "schema": "ppo105d-k3s-readonly-preflight-v1",
        "mode": "OFFLINE_READ_ONLY",
        "live_cluster_contacted": False,
        "mutation_performed": False,
        "sealed_test_accessed": False,
        "contract": {
            "node_features": len(contract["features"]["node"]),
            "edge_features": len(contract["features"]["edge"]),
            "services": len(contract["services"]),
            "scalable_services": len(contract["scalable_services"]),
            "redis_cart_fixed": "redis-cart" not in contract["scalable_services"],
        },
        "frozen_evidence": {
            "train_edge_grid_coverage": train["aggregate"]["edge_rows"] / train["aggregate"]["expected_edge_rows"],
            "valid_edge_grid_coverage": valid["summary"]["edge_grid_coverage"],
            "train_redis_cart_service_rows": train["aggregate"]["redis_cart_service_rows"],
            "train_cart_to_redis_edge_rows": train["aggregate"]["cart_to_redis_edge_rows"],
            "valid_redis_cart_service_rows": valid["summary"]["redis_cart_service_rows"],
            "valid_cart_to_redis_edge_rows": valid["summary"]["cart_to_redis_edge_rows"],
        },
        "local_campaign_manifest_present": d3.exists(),
        "live_preflight_required": [
            "verify namespace/context and node readiness",
            "verify HPA absent or explicitly owned by the approved protocol",
            "verify redis-cart remains fixed",
            "record API request and response clocks plus desired/ready/available",
            "collect Prometheus memory/network and dynamic Jaeger caller/callee identity",
        ],
        "decision": "READY_FOR_OPERATOR_APPROVAL_ONLY" if d3.exists() else "BLOCKED_MANIFEST_MISSING",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build_report(args.root.resolve())
    rendered = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
