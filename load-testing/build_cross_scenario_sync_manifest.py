"""Create a deterministic WSL -> node-app -> loadgen sync manifest."""
import hashlib
import json
import argparse
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
NODE_APP_FILES = (
    "load-testing/cross-scenario-intervention-v3.json",
    "load-testing/cross_scenario_intervention.py",
    "load-testing/cross_scenario_live_executor.py",
    "load-testing/cross-scenario-pair-result-v3.schema.json",
    "load-testing/analyze_cross_scenario.py",
    "load-testing/build_cross_scenario_sync_manifest.py",
    "load-testing/sync-cross-scenario.sh",
    "load-testing/shadow_controller.py",
    "load-testing/run-profiling.py",
    "load-testing/profiling-plan.json",
    "load-testing/arrival_models.py",
    "load-testing/collect_metrics.py",
    "load-testing/calibration.py",
    "load-testing/locustfile.py",
    "load-testing/run-profile-loadgen.sh",
    "load-testing/scenarios/nhpp.py",
    "load-testing/scenarios/mmpp.py",
    "load-testing/scenarios/onoff.py",
    "load-testing/scenarios/pareto.py",
    "research/p2/cross_scenario_registry_v3.json",
)
LOADGEN_FILES = tuple(path for path in NODE_APP_FILES if path.startswith(
    ("load-testing/arrival_", "load-testing/collect_", "load-testing/calibration.",
     "load-testing/locust", "load-testing/run-profile", "load-testing/scenarios/")))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest_entries(root, entries):
    """Return mismatches for one sync stage; used locally and by tests."""
    mismatches = []
    for entry in entries:
        path = Path(root) / entry["path"]
        actual = sha256(path) if path.is_file() else "MISSING"
        if actual != entry["sha256"]:
            mismatches.append({"path": entry["path"], "expected": entry["sha256"],
                               "actual": actual})
    return mismatches


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    roles = {}
    for role, files in (("node_app", NODE_APP_FILES), ("loadgen", LOADGEN_FILES)):
        roles[role] = [
            {"path": name, "sha256": sha256(ROOT / name),
             # Git/WSL execution intent cannot be inferred from NTFS mode bits.
             "executable": name.endswith(".sh")}
            for name in files
        ]
    payload = {
        "schema": "cross-scenario-sync-manifest-v1",
        "source_of_truth": "WSL repository",
        "roles": roles,
        "excludes": ["dataset", "notebooks", "zip archives", "private keys", "tokens"],
    }
    rendered = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
