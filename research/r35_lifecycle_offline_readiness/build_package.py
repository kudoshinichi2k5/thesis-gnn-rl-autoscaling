"""Package only bounded offline source and notes; no cluster or archive reads."""
import hashlib
import json
import pathlib
import subprocess
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = pathlib.Path.home() / "Downloads" / "R35_LIFECYCLE_OFFLINE_READINESS.zip"
INCLUDE = ["passive_lifecycle.py", "test_passive_lifecycle.py", "MEASUREMENT_CONTRACT.md",
           "SAFETY_BLOCKERS.md", "PLAN_OR_NO_GO.md", "VALIDATION_LOG.txt", "build_package.py"]
REFERENCES = [
    "research/r30_physical_qualification/integrated_pipeline.py",
    "research/r30_physical_qualification/r30_remote_backend.py",
    "research/r31_env_metrics_campaign/AT_RUN_r30_remote_backend.py",
    "load-testing/workload_measurement_contract.py", "load-testing/locustfile.py",
    "research/r31_env_metrics_campaign/attempt_01/result.json",
    "research/r31_env_metrics_campaign/attempt_02_up/result.json",
    "research/r35_env_targeted_gap_handoff/RELEVANT_ORIGINAL_EVENTS.jsonl",
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    provenance = {"schema": "r35-b3-offline-v1", "base_commit": commit,
                  "status": "NO-GO", "cluster_queries": 0, "workloads": 0,
                  "included": {}, "source_references": {},
                  "historical_fixture": "R35 original excerpt referenced, not re-exported",
                  "test_command": "PYTHONPATH=<repo>;<repo>/research/r30_physical_qualification;<repo>/load-testing python -m unittest research.r35_lifecycle_offline_readiness.test_passive_lifecycle research.r30_physical_qualification.test_workload_measurement_contract research.r30_physical_qualification.test_integrated_pipeline -v"}
    for name in INCLUDE:
        provenance["included"][name] = {"size": (HERE / name).stat().st_size,
                                         "sha256": sha(HERE / name)}
    for name in REFERENCES:
        path = ROOT / name
        provenance["source_references"][name] = ({"size": path.stat().st_size,
                                                    "sha256": sha(path)} if path.exists() else "NOT_FOUND")
    payload = json.dumps(provenance, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name in INCLUDE:
            z.write(HERE / name, name)
        z.writestr("PROVENANCE.json", payload)
    with zipfile.ZipFile(OUT) as z:
        assert z.testzip() is None
    print(f"{OUT}\nsize={OUT.stat().st_size}\nsha256={sha(OUT)}")


if __name__ == "__main__":
    main()
