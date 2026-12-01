"""Build an offline, source-complete R31 environment/training handoff.

No notebook, workload, cluster command, training command, or sealed data is run.
"""
from __future__ import annotations

import ast
import csv
import datetime as dt
import difflib
import hashlib
import json
import subprocess
import sys
import zipfile
import io
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DOWNLOADS = Path(r"C:\Users\pc\Downloads")
DEST = DOWNLOADS / "R31_ENV_TRAINING_HANDOFF.zip"
PREFIX = "R31_ENV_TRAINING_HANDOFF/"
sys.path.insert(0, str(ROOT / "research/r30_physical_qualification"))
from full_pod_accounting import from_kubernetes_spec
from integrated_pipeline import e24

def sha(data: bytes) -> str: return hashlib.sha256(data).hexdigest()
def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
def jbytes(obj) -> bytes: return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()

E74_ARCHIVE_NAME = "results (65).zip"
E74_ARCHIVE_SHA256 = "ec5b962b9f6cd79330a5c2f974b49d22e9debb2c776b91533712c9a1094cd1e4"
E74_ARCHIVE_BYTES = 422720478

def repo_e74_archive() -> Path:
    archived = ROOT.parent / "thesis-evidence-archive" / "2026-12-01-e74" / E74_ARCHIVE_NAME
    legacy = ROOT / E74_ARCHIVE_NAME
    return legacy if not archived.exists() and legacy.is_file() else archived

def checked_e74_archive() -> Path:
    path = repo_e74_archive()
    if not path.exists():
        path = DOWNLOADS / E74_ARCHIVE_NAME
    if not path.is_file():
        raise FileNotFoundError(f"E74 archive missing: {path}")
    if path.stat().st_size != E74_ARCHIVE_BYTES or sha_file(path) != E74_ARCHIVE_SHA256:
        raise ValueError(f"E74 archive does not match registered SHA-256: {path}")
    return path


def collect_source() -> dict[str, Path]:
    files = {}
    def add(path, archive_name=None):
        path = Path(path)
        if not path.is_file(): raise FileNotFoundError(path)
        key = archive_name or path.relative_to(ROOT).as_posix()
        if key in files: raise ValueError("duplicate archive path: " + key)
        files[key] = path
    add(__file__)
    for name in (
        "E74_OVERNIGHT_GAE_MATCHED_MULTISEED_COMPACT.ipynb",
        "E75_SERVICE_AWARE_RELATIONAL_PRESSURE_COMPACT.ipynb",
        "E76_LATE_MINIBATCH_FRESH_PPO_COMPACT.ipynb",
        "E77_MATCHED_UPDATE_FRESH_PPO_COMPACT.ipynb",
    ):
        add(DOWNLOADS / name, "notebooks/e74_e77/" + name)
    add(ROOT / "notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb")
    for path in sorted((ROOT / "modeling-common").glob("*.py")): add(path)
    add(ROOT / "modeling-common/requirements-ml.txt")
    for path in sorted((ROOT / "configs/gatgru").glob("*.json")): add(path)
    for directory in ("research/ppo105d_v2", "research/ppo105d_next", "research/ppo105d_gd068"):
        for path in sorted((ROOT / directory).glob("*.py")): add(path)
    for path in sorted((ROOT / "load-testing").iterdir()):
        if path.is_file() and path.suffix in (".py", ".sh", ".json", ".txt"):
            add(path)
    for name in (
        "research/r30_physical_qualification/full_pod_accounting.py",
        "research/r30_physical_qualification/aligned_export.py",
        "research/r30_physical_qualification/integrated_pipeline.py",
        "research/r30_physical_qualification/r30_remote_runner.py",
        "research/r30_physical_qualification/r30_remote_backend.py",
        "research/r30_physical_qualification/prepare_remote_bundle.py",
        "research/r30_physical_qualification/test_workload_measurement_contract.py",
        "research/r30_physical_qualification/final_review/test_final_review.py",
        "research/r30_physical_qualification/MEASUREMENT_CONTRACT_V2.md",
        "research/r30_physical_qualification/Q025_CLOSURE_EVIDENCE.json",
        "research/r30_physical_qualification/Q025_DECISION.md",
        "research/r30_physical_qualification/q025_execution/result_summary.json",
        "research/r30_physical_qualification/q025_execution/partial_aligned/partial_export_status.json",
        "research/r30_physical_qualification/q025_execution/partial_aligned/aligned_operation_bins.csv",
        "research/r30_physical_qualification/q025_execution/partial_aligned/aligned_service_cpu_bins.csv",
        "research/r30_physical_qualification/final_review/current_full_pod_vectors.json",
        "research/r30_physical_qualification/final_review/e74_rescore_verification.json",
        "research/r30_physical_qualification/final_review/node_analysis_summary.json",
        "research/r30_physical_qualification/final_review/node_category_cpu_bounds.csv",
        "research/r30_physical_qualification/final_review/node_category_memory_observed.csv",
        "research/r30_physical_qualification/final_review/verify_e74_rescore.py",
        "research/r30_physical_qualification/remote_bundle/r30-q-v2/source_manifest.json",
        "research/nominal_d1_train_v10_candidate.json",
        "research/ppo_simulator_closure_contract_v1.json",
        "research/targeted_multiservice_calibration_v1.json",
        "research/task1_measurement_capacity_evidence.json",
        "research/task2_twin_dynamics_evidence.json",
        "docs/data_pipeline_spec.md", "docs/RL_DESIGN_PLAN.md",
        "docs/pre_ppo_gate.md", "docs/campaign_readiness.md",
        "dataset/README.md", "README_DL_TO_RL_HANDOFF.md",

    ):
        add(ROOT / name)
    add(ROOT / "docs/research-history/gatgru/GATGRU_TRAINING_CONTEXT.md", "GATGRU_TRAINING_CONTEXT.md")
    for path in sorted((ROOT / "load-testing/scenarios").glob("*.py")): add(path)
    for path in sorted((ROOT / "research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE").glob("*.py")): add(path, "E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/" + path.name)
    add(ROOT / "research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/native/collect_metrics.py", "E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/native/collect_metrics.py")
    for path in sorted((ROOT / "cluster-setup").iterdir()):
        if path.is_file() and path.suffix in (".sh", ".yaml", ".env"): add(path)
    for path in sorted((ROOT / "monitoring-stack").rglob("*.yml")): add(path)
    for path in sorted((ROOT / "terraform-openstack").rglob("*.tf")): add(path)
    for path in sorted((ROOT / "terraform-openstack").rglob("*.tfvars.example")): add(path)
    for path in sorted((ROOT / "k8s-manifests/online-boutique/chart/templates").glob("*.yaml")): add(path)
    for name in ("k8s-manifests/online-boutique/chart/values.yaml",
                 "k8s-manifests/online-boutique/values-override.yaml"):
        add(ROOT / name)
    return files

def resource_table() -> dict:
    path = ROOT / "research/r30_physical_qualification/q025_preflight_dec1/pods_all.json"
    receipt_path = ROOT / "research/r30_physical_qualification/q025_preflight_dec1/receipts.json"
    data, receipts = json.loads(path.read_text()), json.loads(receipt_path.read_text())
    services = ("frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
                "emailservice", "paymentservice", "productcatalogservice",
                "recommendationservice", "redis-cart", "shippingservice")
    grouped = {s: [] for s in services}
    for pod in data["items"]:
        meta = pod["metadata"]
        if meta.get("namespace") != "online-boutique": continue
        service = meta.get("labels", {}).get("app")
        if service not in grouped: continue
        spec = pod["spec"]
        full = from_kubernetes_spec(spec)
        app = spec.get("containers", [])
        init = spec.get("initContainers", [])
        entry = {
            "pod_uid": meta["uid"], "pod_name": meta["name"],
            "node": spec.get("nodeName"),
            "app_containers": [{"name": c["name"], "requests": c.get("resources", {}).get("requests"),
                                "limits": c.get("resources", {}).get("limits")} for c in app],
            "init_and_native_sidecars": [
                {"name": c["name"], "restartPolicy": c.get("restartPolicy"),
                 "requests": c.get("resources", {}).get("requests"),
                 "limits": c.get("resources", {}).get("limits")} for c in init],
            "pod_overhead": spec.get("overhead"),
            "app_cpu_request_cores": full.app_cpu_cores,
            "full_pod_cpu_request_cores": full.full_cpu_cores,
            "app_memory_request_bytes": full.app_memory_bytes,
            "full_pod_memory_request_bytes": full.full_memory_bytes,
            "app_cpu_limit_cores": sum(e24.quantity(c["resources"]["limits"]["cpu"]) for c in app),
            "native_sidecar_cpu_limit_cores": sum(
                e24.quantity(c["resources"]["limits"]["cpu"]) for c in init
                if c.get("restartPolicy") == "Always"),
        }
        grouped[service].append(entry)
    if set(grouped) != set(services) or any(not rows for rows in grouped.values()):
        raise RuntimeError("incomplete 11-service Pod inventory")
    for service, rows in grouped.items():
        specs = [{k: row[k] for k in ("app_containers", "init_and_native_sidecars",
                                         "pod_overhead", "app_cpu_request_cores",
                                         "full_pod_cpu_request_cores", "app_memory_request_bytes",
                                         "full_pod_memory_request_bytes", "app_cpu_limit_cores",
                                         "native_sidecar_cpu_limit_cores")} for row in rows]
        if any(spec != specs[0] for spec in specs[1:]):
            raise RuntimeError("inconsistent Pod spec within service: " + service)
    return {"schema": "r31-observed-pod-resources-v1", "scope": "historical Q0.25 read-only preflight snapshot; not live current-state verification",
            "snapshot_path": str(path), "snapshot_sha256": sha(path.read_bytes()),
            "snapshot_capture_epoch_bounds": [receipts["pods_all"]["local_before_epoch"], receipts["pods_all"]["local_after_epoch"]],
            "pod_count": sum(map(len, grouped.values())), "service_count": len(grouped),
            "limits_note": "Container CPU limits are observed spec values, not measured capacity or calibrated throughput. Full-Pod request follows native-sidecar effective-request semantics.",
            "services": grouped}

def notebook_context() -> dict:
    names = ["E74_OVERNIGHT_GAE_MATCHED_MULTISEED_COMPACT.ipynb",
             "E75_SERVICE_AWARE_RELATIONAL_PRESSURE_COMPACT.ipynb",
             "E76_LATE_MINIBATCH_FRESH_PPO_COMPACT.ipynb",
             "E77_MATCHED_UPDATE_FRESH_PPO_COMPACT.ipynb"]
    context = []
    for name in names:
        path = DOWNLOADS / name
        book = json.loads(path.read_text(encoding="utf-8"))
        sources = ["".join(cell.get("source", [])) for cell in book["cells"]]
        first = sources[0].splitlines()[0]
        kaggle = sorted({line.strip() for source in sources for line in source.splitlines()
                         if "/kaggle/input/" in line and len(line) < 250})
        context.append({"filename": name, "sha256": sha(path.read_bytes()),
                        "title": first, "cell_count": len(book["cells"]),
                        "kaggle_input_assignments": kaggle})
    return {"notebooks": context,
            "expected_dataset_path": "/kaggle/input/thesis-kienle/d1_train_only_v6_replay",
            "expected_model_path": "/kaggle/input/models/kudo123a/gatgru/tensorflow2/default/3/final_gatgru_finetuned.pt",
            "local_v6_package_found": False,
            "local_v5_package_is_not_v6": True,
            "source_note": "E74-E77 notebooks are copied byte-for-byte from Downloads; cells were inspected as text only and not executed."}

def extracted_download_source() -> tuple[dict[str, bytes], dict]:
    """Read only named source/config members; never traverse nested results payloads."""
    selected = {}
    records = []
    plans = {
        65: ("E74_OVERNIGHT/", ["worker.py", "overnight_status.json", "per_seed_gates.csv"]),
        66: ("E75_ATTEMPTS/20261130T063019_304405Z/artifacts/", [
            "executed_notebook_cells.py", "core_open_balanced.py", "corrected_core_exact.py",
            "relational_pressure_features.py", "shared_observation_functions.py",
            "history_observation_functions.py", "client_qos_observation_functions.py",
            "operational_gate.py", "shadow_gae_stats.py", "bounded_latency_shortfall.py",
            "reduced_calibration.json", "capacity_ensemble_contract.json",
            "e48_environment_contract.json", "e75_observation_contract.json",
            "e75_observation_schema.csv", "e75_research_protocol.json",
            "e75_decision_screen.json", "run_manifest.json", "E75_RESEARCH_REPORT_VI.md"]),
        67: ("E75_DIAGNOSTIC_ATTEMPTS/20261130T081840_330214Z/artifacts/", [
            "diagnostic_manifest.json", "diagnostic_source_checks.csv",
            "e75_observation_contract.json", "e75_observation_schema.csv"]),
        68: ("E76_ATTEMPTS/20261130T084217_663247Z/artifacts/", [
            "executed_notebook_cells.py", "core_open_balanced.py", "corrected_core_exact.py",
            "shared_observation_functions.py", "history_observation_functions.py",
            "client_qos_observation_functions.py", "operational_gate.py",
            "shadow_gae_stats.py", "bounded_latency_shortfall.py",
            "reduced_calibration.json", "capacity_ensemble_contract.json",
            "e48_environment_contract.json", "e76_observation_schema.csv",
            "e76_research_protocol.json", "e76_decision_screen.json",
            "run_manifest.json", "E76_RESEARCH_REPORT_VI.md"]),
    }
    for num, (prefix, names) in plans.items():
        archive = checked_e74_archive() if num == 65 else DOWNLOADS / f"results ({num}).zip"
        with zipfile.ZipFile(archive) as z:
            members = set(z.namelist())
            for name in names:
                member = prefix + name
                target = f"downloads_result_source/results_{num}/{name}"
                if member not in members:
                    records.append({"status": "NOT_FOUND", "archive": str(archive),
                                    "member": member, "checked": "ZIP central directory"})
                    continue
                data = z.read(member)
                selected[target] = data
                records.append({"status": "FOUND", "archive": str(archive), "member": member,
                                "packaged_path": target, "bytes": len(data), "sha256": sha(data)})
    # Extract E77 code cells as text. This is a review copy, not a runnable
    # replacement for the untouched notebook; no notebook cell is executed.
    e77 = DOWNLOADS / "E77_MATCHED_UPDATE_FRESH_PPO_COMPACT.ipynb"
    book = json.loads(e77.read_text(encoding="utf-8"))
    parts = []
    for index, cell in enumerate(book["cells"]):
        if cell["cell_type"] == "code":
            parts.append(f"\n# ===== E77 NOTEBOOK CODE CELL {index} =====\n" + "".join(cell.get("source", [])) + "\n")
    target = "downloads_result_source/E77_extracted_notebook_code_cells.py.txt"
    selected[target] = "".join(parts).encode("utf-8")
    records.append({"status": "EXTRACTED_FROM_NOTEBOOK", "source": str(e77),
                    "packaged_path": target, "bytes": len(selected[target]),
                    "sha256": sha(selected[target]), "not_executed": True})
    # The named E77 result archive is absent in both locations inspected.
    checked = [str(DOWNLOADS / "results (69).zip"), str(ROOT / "results (69).zip"),
               str(DOWNLOADS / "E77*RESULT*.zip"), str(ROOT / "E77*RESULT*.zip")]
    records.append({"status": "NOT_FOUND", "artifact": "E77 result ZIP",
                    "checked_locations": checked,
                    "basis": "Downloads and repository root filename inventory; no result archive claimed"})
    return selected, {"source_extraction": records,
                      "note": "Only listed source and contract members were read. Nested results ZIPs, checkpoints and raw ledgers were not opened."}

def dataset_schema() -> dict:
    return {"schema": "r31-d1-train-input-schema-inventory-v1",
            "basis": "E74-E77 notebook source admission and modeled source contracts; no sealed raw data opened",
            "package_manifest": {"path": "package_manifest.json", "schema": "kaggle-d1-train-only-package-v6-replay",
                                 "required_policy": {"permitted_split": "D1 TRAIN", "permitted_role": "study",
                                                     "sealed_test_payloads_included": False,
                                                     "validation_or_test_raw_payloads_included": False},
                                 "files_sha256_required": True},
            "campaign_root": "dataset/digital-twin-calibration-v2-official-v6-2-rsync",
            "per_execution_files": {
                "meta.json": "profiling.replicas, scenario, split and role checked by notebook",
                "arrival_trace.csv": ["t", "kind", "source", "size"],
                "node_metrics.csv": ["service", "timestamp", "replicas", "replicas_desired",
                                     "cpu_request_cores", "cpu_limit_cores"],
                "service_metrics.csv": "GAT-GRU node/queue calibration; see docs/data_pipeline_spec.md",
                "edge_metrics.csv": "GAT-GRU graph edge features; see configs/gatgru",
                "client_requests.csv": "client operation start, completion, latency and error fields",
                "capacity_events.jsonl": ["kind", "epoch", "index", "before", "snapshot"]},
            "graph_shapes": {"node_history": [18, 11, 10], "edge_history": [18, 15, 3],
                             "forecast": [6, 11, 2]},
            "limitation": "Column lists other than arrival/node fields are interface descriptions, not a freshly read v6 package schema; exact v6 manifest is absent locally."}

def source_diff() -> bytes:
    chunks = []
    for name in ("locustfile.py", "r30_remote_runner.py"):
        old = (ROOT / "research/r30_physical_qualification/remote_bundle/r30-q-v1" / name).read_text(encoding="utf-8").splitlines(keepends=True)
        new_path = ROOT / ("load-testing/locustfile.py" if name == "locustfile.py" else "research/r30_physical_qualification/r30_remote_runner.py")
        new = new_path.read_text(encoding="utf-8").splitlines(keepends=True)
        chunks.extend(difflib.unified_diff(old, new, fromfile="r30-q-v1/" + name,
                                           tofile="r31-current/" + name))
    prior_zip = DOWNLOADS / "R30_Q025_EXECUTION_EVIDENCE.zip"
    with zipfile.ZipFile(prior_zip) as z:
        for name in ("r30_remote_backend.py", "aligned_export.py"):
            old = z.read("R30_Q025_EXECUTION_EVIDENCE/" + name).decode("utf-8").splitlines(keepends=True)
            new = (ROOT / "research/r30_physical_qualification" / name).read_text(encoding="utf-8").splitlines(keepends=True)
            chunks.extend(difflib.unified_diff(old, new,
                fromfile="R30_Q025_EXECUTION_EVIDENCE/" + name,
                tofile="r31-current/" + name))
    result = subprocess.run(["git", "diff", "--", "load-testing/locustfile.py",
                             "load-testing/test_profiling.py"], cwd=ROOT, capture_output=True)
    if result.returncode: raise RuntimeError(result.stderr.decode(errors="replace"))
    return ("".join(chunks) + "\n# Tracked working-tree diff (may overlap the v1-to-current diff above)\n").encode() + result.stdout

def validation_log() -> bytes:
    commands = [
        [sys.executable, "-m", "unittest", "discover", "-s", "research/r30_physical_qualification", "-p", "test_workload_measurement_contract.py", "-v"],
        [sys.executable, "-m", "unittest", "discover", "-s", "research/r30_physical_qualification/final_review", "-p", "test_final_review.py", "-v"],
        [sys.executable, "-m", "unittest", "discover", "-s", "research/r30_physical_qualification", "-p", "test_integrated_pipeline.py", "-v"],
        [sys.executable, "-m", "unittest", "discover", "-s", "load-testing", "-p", "test_profiling.py", "-k", "ExecutionLoggingTests", "-v"],
    ]
    lines = []
    for command in commands:
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        lines.append("COMMAND: " + " ".join(command) + "\nEXIT: " + str(run.returncode) + "\n" + run.stdout + run.stderr)
        if run.returncode: raise RuntimeError("offline validation failed: " + lines[-1][-1000:])
    return ("\n".join(lines)).encode()

def external_inventory() -> dict:
    candidates = [
        (repo_e74_archive(), "E74 historical result archive outside the checkout; do not duplicate"),
        (DOWNLOADS / "R30_Q025_EXECUTION_EVIDENCE.zip", "original Q0.25 raw evidence archive; immutable"),
        (ROOT / "research/kaggle_packages/d1_train_only_v5_replay.zip", "older D1 TRAIN Kaggle package; not the notebook's required v6 input"),
        (ROOT / "dataset/digital-twin-calibration-v2-official-v6-2-rsync", "historical raw campaign directory; not copied"),
        (ROOT / "artifacts/gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt", "model binary; not copied"),
        (DOWNLOADS / "E75_D1_STOCHASTIC_EVAL_COMPACT.ipynb", "evaluation-only notebook contains embedded policy weights; inventoried, not copied"),
        (DOWNLOADS / "E75_D1_STOCHASTIC_EVAL_ONLY.ipynb", "evaluation-only notebook contains embedded policy weights; inventoried, not copied"),
    ]
    rows = []
    for path, note in candidates:
        row = {"path": str(path), "present": path.exists(), "reason_not_included": note}
        if path.is_file(): row["bytes"] = path.stat().st_size
        if path.name == "R30_Q025_EXECUTION_EVIDENCE.zip":
            row["known_sha256"] = "2013bfb663d757581348f3088f1a3b3580e90b482043b5b79ec14547cee2fff3"
        if path.name == "final_gatgru_finetuned.pt":
            row["known_sha256_from_training_notebook"] = "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c"
        rows.append(row)
    rows.append({"path": "/kaggle/input/thesis-kienle/d1_train_only_v6_replay",
                 "present_locally": False, "reason_not_included": "required Kaggle-mounted v6 input absent locally; exact manifest and raw payload not fabricated"})
    return {"external_inventory": rows}

def artifact_inventory(source_files: dict[str, Path], extracted_meta: dict) -> dict:
    """Inventory the handoff inputs and the four corresponding result archives."""
    selected = [
        *(DOWNLOADS / name for name in (
            "E74_OVERNIGHT_GAE_MATCHED_MULTISEED_COMPACT.ipynb",
            "E75_SERVICE_AWARE_RELATIONAL_PRESSURE_COMPACT.ipynb",
            "E75_D1_STOCHASTIC_EVAL_COMPACT.ipynb",
            "E75_D1_STOCHASTIC_EVAL_ONLY.ipynb",
            "E76_LATE_MINIBATCH_FRESH_PPO_COMPACT.ipynb",
            "E77_MATCHED_UPDATE_FRESH_PPO_COMPACT.ipynb",
            "results (65).zip", "results (66).zip", "results (67).zip", "results (68).zip",
            "KLTN_MASTER_R30.md", "R30_Q025_EXECUTION_EVIDENCE.zip")),
        repo_e74_archive(),
    ]
    rows = []
    for path in selected:
        if path.is_file():
            rows.append({"status": "FOUND", "path": str(path), "bytes": path.stat().st_size,
                         "sha256": sha_file(path),
                         "provenance": "Downloads original" if path.parent == DOWNLOADS else "local historical archive",
                         "packaged": False if path.suffix == ".zip" or path.name.startswith("KLTN_MASTER")
                         or "STOCHASTIC_EVAL" in path.name else True})
        else:
            rows.append({"status": "NOT_FOUND", "path": str(path), "checked": str(path.parent)})
    rows.extend(record for record in extracted_meta["source_extraction"]
                if record["status"] == "NOT_FOUND")
    return {"schema": "r31-two-source-artifact-inventory-v1",
            "scope": "E74-E77 notebooks and corresponding result archives, R30 evidence and Master; all packaged repository files have individual hashes in FILE_SHA256.json",
            "artifacts": rows,
            "provenance_rule": "Archive SHA-256 hashes raw ZIP bytes; selected source members retain their own member SHA-256. No nested results/checkpoint/raw ledger payload was opened."}

def project_layout(inventory: dict) -> bytes:
    repo_groups = [
        ("notebooks/rl", "repository PPO notebooks and earlier source; E74-E77 Kaggle originals are in Downloads"),
        ("modeling-common", "environment components, queue, QoS, lifecycle, observation, reward and GAT-GRU interfaces"),
        ("configs/gatgru", "graph and feature contracts"),
        ("load-testing", "native arrival models, Locust driver, collectors and workload measurement contract"),
        ("E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE", "E24 measurement and Kubernetes campaign primitives"),
        ("research/r30_physical_qualification", "Q0.25 evidence, full-Pod accounting and R31 local contract revision"),
        ("research/ppo105d_v2", "legacy PPO105D auxiliary sources and scientific gates"),
        ("dataset", "raw and split data; inventory only, not repackaged"),
        ("artifacts", "checkpoints, results and archived handoffs; inventory only"),
        ("k8s-manifests/online-boutique", "Helm application deployment templates and resource values"),
        ("cluster-setup", "K3s/Istio setup scripts and generated node IP file"),
        ("monitoring-stack", "Prometheus and Grafana deployment configuration"),
        ("terraform-openstack", "OpenStack infrastructure source; state and secrets excluded"),
        ("research/r31_env_training_handoff", "this handoff builder"),
    ]
    lines = ["# Actual project layout for R31", "",
        "Two filesystem roots were inventoried independently. This is a location map, not a claim that Kaggle source lives in the repository.",
        "", "## Repository: " + str(ROOT), "", "```text", str(ROOT)]
    for rel, role in repo_groups:
        path = ROOT / rel
        lines.append("├── " + rel.replace("/", "\\") + ("/" if path.is_dir() else " [NOT_FOUND]"))
    lines += ["```", "", "| Repository path | Exists | Function |", "|---|---|---|"]
    for rel, role in repo_groups:
        path = ROOT / rel
        lines.append(f"| `{path}` | {'YES' if path.exists() else 'NOT_FOUND'} | {role} |")
    lines += ["", "## Downloads: " + str(DOWNLOADS), "", "```text", str(DOWNLOADS),
              "├── E74_OVERNIGHT_GAE_MATCHED_MULTISEED_COMPACT.ipynb",
              "├── E75_SERVICE_AWARE_RELATIONAL_PRESSURE_COMPACT.ipynb",
              "├── E75_D1_STOCHASTIC_EVAL_{COMPACT,ONLY}.ipynb",
              "├── E76_LATE_MINIBATCH_FRESH_PPO_COMPACT.ipynb",
              "├── E77_MATCHED_UPDATE_FRESH_PPO_COMPACT.ipynb",
              "├── results (65).zip  [E74 worker and results]",
              "├── results (66).zip  [E75 training source and results]",
              "├── results (67).zip  [E75 stochastic diagnostic]",
              "├── results (68).zip  [E76 training source and results]",
              "├── results (69).zip  [NOT_FOUND: no E77 result ZIP found]",
              "├── KLTN_MASTER_R30.md",
              "├── R30_Q025_EXECUTION_EVIDENCE.zip",
              "└── R31_ENV_TRAINING_HANDOFF.zip", "```", "",
              "Downloads also contains earlier numbered `results (1)` through `(64)` ZIPs and many earlier PPO notebooks. They are historical archives, not copied into this handoff.",
              "", "## Source location and custody", "",
              "| Study | Notebook path | Result archive | Extracted source in this handoff |",
              "|---|---|---|---|"]
    rows = [
        ("E74", "E74_OVERNIGHT_GAE_MATCHED_MULTISEED_COMPACT.ipynb", "results (65).zip", "downloads_result_source/results_65/worker.py"),
        ("E75 relational", "E75_SERVICE_AWARE_RELATIONAL_PRESSURE_COMPACT.ipynb", "results (66).zip", "downloads_result_source/results_66/executed_notebook_cells.py"),
        ("E75 stochastic evaluation", "E75_D1_STOCHASTIC_EVAL_COMPACT.ipynb", "results (67).zip", "selected diagnostic contracts; notebook contains embedded policy weights and is inventoried"),
        ("E76", "E76_LATE_MINIBATCH_FRESH_PPO_COMPACT.ipynb", "results (68).zip", "downloads_result_source/results_68/executed_notebook_cells.py"),
        ("E77", "E77_MATCHED_UPDATE_FRESH_PPO_COMPACT.ipynb", "NOT_FOUND in Downloads/repo root", "downloads_result_source/E77_extracted_notebook_code_cells.py.txt"),
    ]
    for study, notebook, archive, source in rows:
        lines.append(f"| {study} | `{DOWNLOADS / notebook}` | `{archive}` | `{source}` |")
    lines += ["", "All source copied from Downloads retains its original byte hash in `FILE_SHA256.json`. `ZIP_RESULT_SOURCE_MAP.json` gives the exact archive member. E77 extracted code is a text review copy of notebook cells, not an independently executed result.",
              "", "## Missing and intentionally omitted", "",
              "- E77 result ZIP: **NOT_FOUND** after checking `results (69).zip` and `E77*RESULT*.zip` in both Downloads and repository root. No source/result was synthesized.",
              "- Required Kaggle `d1_train_only_v6_replay`: **NOT_FOUND locally** in Downloads and `research/kaggle_packages`; the existing v5 package is not substituted.",
              "- Raw datasets, model binaries, nested results archives and sealed TEST payloads are not included. Their paths and hashes where inspected are in `ARTIFACT_INVENTORY.json` and `EXTERNAL_LARGE_ARTIFACT_INVENTORY.json`.",
              "- Q0.25 remains SAFETY_CENSORED / NO-GO; the original R30 evidence ZIP is inventoried, not copied.", ""]
    return ("\n".join(lines)).encode("utf-8")

def main():
    files = collect_source()
    extracted, extracted_meta = extracted_download_source()
    e74_book = json.loads((DOWNLOADS / "E74_OVERNIGHT_GAE_MATCHED_MULTISEED_COMPACT.ipynb").read_text(encoding="utf-8"))
    e74_tree = ast.parse("".join(e74_book["cells"][3]["source"]))
    e74_assignment = next(node for node in e74_tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "WORKER_SOURCE" for target in node.targets))
    if ast.literal_eval(e74_assignment.value).encode() != extracted["downloads_result_source/results_65/worker.py"]:
        raise RuntimeError("E74 notebook worker differs from result ZIP worker")
    artifact_index = artifact_inventory(files, extracted_meta)
    resources = resource_table()
    csv_output = io.StringIO(newline="")
    writer = csv.DictWriter(csv_output, fieldnames=[
        "service", "physical_pods", "app_cpu_request_cores_per_pod",
        "app_cpu_limit_cores_per_pod", "native_sidecar_cpu_request_cores_per_pod",
        "native_sidecar_cpu_limit_cores_per_pod", "full_pod_cpu_request_cores_per_pod",
        "app_memory_request_bytes_per_pod", "full_pod_memory_request_bytes_per_pod"])
    writer.writeheader()
    for service, rows in sorted(resources["services"].items()):
        row = rows[0]
        writer.writerow({"service": service, "physical_pods": len(rows),
            "app_cpu_request_cores_per_pod": row["app_cpu_request_cores"],
            "app_cpu_limit_cores_per_pod": row["app_cpu_limit_cores"],
            "native_sidecar_cpu_request_cores_per_pod": row["full_pod_cpu_request_cores"] - row["app_cpu_request_cores"],
            "native_sidecar_cpu_limit_cores_per_pod": row["native_sidecar_cpu_limit_cores"],
            "full_pod_cpu_request_cores_per_pod": row["full_pod_cpu_request_cores"],
            "app_memory_request_bytes_per_pod": row["app_memory_request_bytes"],
            "full_pod_memory_request_bytes_per_pod": row["full_pod_memory_request_bytes"]})
    generated = {
        "OBSERVED_11_SERVICE_POD_RESOURCES.json": jbytes(resources),
        "CPU_REQUEST_LIMIT_11_SERVICES.csv": csv_output.getvalue().encode(),
        "E74_E77_NOTEBOOK_CONTEXT.json": jbytes(notebook_context()),
        "DATASET_SCHEMAS_AND_INPUT_CONTRACT.json": jbytes(dataset_schema()),
        "EXTERNAL_LARGE_ARTIFACT_INVENTORY.json": jbytes(external_inventory()),
        "ARTIFACT_INVENTORY.json": jbytes(artifact_index),
        "ZIP_RESULT_SOURCE_MAP.json": jbytes(extracted_meta),
        "PROJECT_LAYOUT.md": project_layout(artifact_index),
        "SOURCE_DIFF.patch": source_diff(),
        "VALIDATION.log": validation_log(),
    }
    report = """# R31 environment and training handoff

This is a source and evidence handoff, not a training authorization or scientific GO.
Four E74–E77 training notebooks are preserved byte-for-byte from Downloads.
E74 worker source was verified byte-for-byte against the embedded notebook
literal. E75 and E76 executed source was extracted from their result ZIPs.
E77 code cells were extracted from its notebook; its result ZIP is NOT_FOUND.
The E75 stochastic evaluation-only notebooks contain embedded policy weights
and are inventoried rather than copied. The main repository notebook and all
current modeling-common Python sources are included. No notebook cell ran.

The Q0.25 attempt remains SAFETY_CENSORED / NO-GO. Its original raw evidence ZIP
is not duplicated; the closure, selected derived panels, and original archive
path/hash are supplied. R31 source v2 is local only and has not been staged on
the cluster. Full-Pod request vectors come from the Q0.25 read-only snapshot,
not a fresh live cluster read. CPU limits are observed Pod container specs,
not capacity or demand estimates. Pod UID occupancy bounds cannot cover a Pod
born and deleted entirely between snapshots.

The E74–E77 Kaggle notebooks expect d1_train_only_v6_replay and a frozen
GAT–GRU checkpoint. The exact v6 package is not present locally; the older v5
package cannot be substituted. Their embedded numerical calibration is a
candidate, not causally identified physical capacity. Q0.25 did not complete
the arrival horizon. Action-conditioned QoS, saturation, host contention and
independent TEST performance remain unestablished. Do not silently convert
missing evidence into a PASS or alter reward to force actions.

PROJECT_LAYOUT.md maps the repository and Downloads separately.
ZIP_RESULT_SOURCE_MAP.json identifies every result-ZIP member read.
FILE_SHA256.json maps every included file to its original source path, byte
count and SHA-256. ARTIFACT_INVENTORY.json hashes the relevant original
notebooks, Master, result ZIPs and R30 evidence. No nested result ZIP,
checkpoint, raw ledger, or sealed TEST payload was opened or copied.
No workload or PPO training ran.
"""
    generated["README.md"] = report.encode()
    for name in ("PROJECT_LAYOUT.md", "ARTIFACT_INVENTORY.json",
                 "ZIP_RESULT_SOURCE_MAP.json", "VALIDATION.log"):
        (HERE / name).write_bytes(generated[name])
    manifest = {}
    for archive_name, path in sorted(files.items()):
        data = path.read_bytes()
        manifest[archive_name] = {"source_path": str(path), "bytes": len(data), "sha256": sha(data),
                                  "kind": "source_or_selected_derived_evidence"}
    for name, data in sorted(generated.items()):
        manifest[name] = {"source_path": "generated_by_build_handoff.py", "bytes": len(data),
                          "sha256": sha(data), "kind": "generated_inventory_or_validation"}
    by_target = {r["packaged_path"]: r for r in extracted_meta["source_extraction"]
                 if "packaged_path" in r}
    for name, data in sorted(extracted.items()):
        record = by_target[name]
        source = record.get("archive", record.get("source"))
        if record.get("member"): source += "!" + record["member"]
        manifest[name] = {"source_path": source, "bytes": len(data),
                          "sha256": sha(data), "kind": "extracted_downloads_source_or_contract"}
    manifest_bytes = jbytes({"schema": "r31-handoff-sha256-v1",
                              "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                              "files": manifest})
    with zipfile.ZipFile(DEST, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr(PREFIX + "FILE_SHA256.json", manifest_bytes)
        for name, path in sorted(files.items()): z.writestr(PREFIX + name, path.read_bytes())
        for name, data in sorted(generated.items()): z.writestr(PREFIX + name, data)
        for name, data in sorted(extracted.items()): z.writestr(PREFIX + name, data)
    with zipfile.ZipFile(DEST) as z:
        if z.testzip() is not None: raise RuntimeError("ZIP CRC failure")
        for name, item in manifest.items():
            if sha(z.read(PREFIX + name)) != item["sha256"]: raise RuntimeError("manifest hash mismatch: " + name)
    if DEST.stat().st_size >= 20 * 1024 * 1024: raise RuntimeError("handoff exceeds 20 MiB")
    print(json.dumps({"zip": str(DEST), "bytes": DEST.stat().st_size,
                      "sha256": sha(DEST.read_bytes()), "included_files": len(manifest),
                      "notebooks": 5, "download_result_source_files": len(extracted),
                      "validation": "PASS"}))

if __name__ == "__main__": main()
