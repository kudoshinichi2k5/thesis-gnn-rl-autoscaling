"""One bounded offline R35 handoff; reads existing named artifacts only."""
from __future__ import annotations

import csv
import hashlib
import json
import statistics
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
R32 = ROOT / "artifacts/handoffs/r32-control/R32_D1_VALID_CONTROL_EXISTING.zip"
V5 = ROOT / "dataset/continuous-intervention-v1/frontend-pilot-20261120-r3.zip"
PANEL = ROOT / "research/transition_inflight_evidence/transition_phase_panel.csv"
OUT = Path.home() / "Downloads/R35_ENV_TARGETED_GAP_HANDOFF.zip"
SERVICES = ("frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
            "emailservice", "paymentservice", "productcatalogservice",
            "recommendationservice", "shippingservice")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def original_excerpt():
    with zipfile.ZipFile(V5) as archive:
        entry = next(n for n in archive.namelist()
                     if "arm-04-down-2-to-1" in n and n.endswith(".execution.jsonl"))
        lines = [(json.loads(line), line) for line in archive.read(entry).splitlines(keepends=True) if line.strip()]
        prefix = entry.removesuffix(".execution.jsonl") + "/"
        meta = json.loads(archive.read(prefix + "meta.json"))
        trace_meta = json.loads(archive.read(prefix + "trace_meta.json"))
    action = next(obj["epoch"] for obj, _ in lines if obj.get("kind") == "ACTION_REQUESTED")
    candidates = [(obj, line) for obj, line in lines if obj.get("kind") == "INVENTORY"]
    before = max((x for x in candidates if x[0]["epoch"] < action), key=lambda x: x[0]["epoch"])
    after = min((x for x in candidates if x[0]["epoch"] > action), key=lambda x: x[0]["epoch"])
    selected = [before] + [(obj, line) for obj, line in lines
                           if obj.get("kind") in ("ACTION_REQUESTED", "ACTION_COMMAND_ACCEPTED",
                                                  "ACTION_DESIRED_OBSERVED")] + [after]
    selected.sort(key=lambda pair: pair[0]["epoch"])
    path = HERE / "RELEVANT_ORIGINAL_EVENTS.jsonl"
    path.write_bytes(b"".join(line for _, line in selected))
    removed = "b178a842-28b4-4d73-b671-d8d7a5524edd"
    assert any(p.get("uid") == removed for p in before[0]["lifecycle"]["pods"])
    assert not any(p.get("uid") == removed for p in after[0]["lifecycle"]["pods"])
    evidence = {
        "archive": str(V5.relative_to(ROOT)).replace("\\", "/"), "archive_sha256": sha(V5),
        "entry": entry, "selected_original_event_kinds": [obj["kind"] for obj, _ in selected],
        "run_id": meta["run_id"], "scenario": meta["scenario"], "seed": meta["seed"],
        "meta_trace_sha256": meta.get("trace_sha256"),
        "trace_meta_trace_sha256": trace_meta.get("trace_sha256"),
        "client_outcomes_source": prefix + "client_requests.csv",
        "action_epoch": action, "last_pre_epoch": before[0]["epoch"],
        "first_post_epoch": after[0]["epoch"], "removed_pod_uid": removed,
        "interpretation": "UID/EndpointSlice disappearance interval only; no exact termination or drain",
    }
    (HERE / "EXCERPT_PROVENANCE.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


def receipts_and_source():
    with zipfile.ZipFile(R32) as archive:
        metas = sorted(n for n in archive.namelist() if n.startswith("runs/") and n.endswith("/meta.json"))
        assert len(metas) == 11
        rows = []
        hashes = set()
        for name in metas:
            prefix = name.rsplit("/", 1)[0] + "/"
            meta = json.loads(archive.read(name))
            hashes.add(meta["collection_code_sha256"]["run-profiling.py"])
            rows.append({"split": prefix.split("/")[1], "run_id": meta["run_id"],
                         "driver_started_exists": prefix + "driver_started.json" in archive.namelist(),
                         "start_receipt_exists": prefix + "start_receipt.json" in archive.namelist(),
                         "stop_receipt_exists": prefix + "stop_receipt.json" in archive.namelist()})
        assert hashes == {"0fbf2e7bf823a50d253659e05458b1a3f2e5a70f1fd8bfcdc6f4202e505439cf"}
        study = json.loads(archive.read("campaign/study.json"))
        gaps = []
        for name in archive.namelist():
            if name.startswith("runs/") and name.endswith("/capacity_events.jsonl"):
                snapshots = [json.loads(line)["epoch"] for line in archive.read(name).splitlines()
                             if line and json.loads(line).get("kind") == "snapshot"]
                gaps.extend(b - a for a, b in zip(snapshots, snapshots[1:]))
        summary = {"archive": str(R32.relative_to(ROOT)).replace("\\", "/"),
                   "archive_sha256": sha(R32), "collector_sha256": next(iter(hashes)),
                   "configured_sleep_sec": study["plan"]["capacity_poll_sec"],
                   "snapshot_gap_count": len(gaps), "snapshot_gap_min_sec": min(gaps),
                   "snapshot_gap_median_sec": statistics.median(gaps),
                   "snapshot_gap_p95_sec": sorted(gaps)[int(.95 * (len(gaps)-1))],
                   "snapshot_gap_max_sec": max(gaps),
                   "archived_nodes": [{"name": n["name"], "kubelet_version": n["nodeInfo"].get("kubeletVersion"),
                                       "runtime_version": n["nodeInfo"].get("containerRuntimeVersion")}
                                      for n in study["cluster_context"]["nodes"]]}
    with (HERE / "RECEIPT_AVAILABILITY.csv").open("w", newline="", encoding="utf-8") as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (HERE / "D1_COLLECTOR_IDENTITY.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    assert sha(HERE / "AT_EXECUTION_run-profiling.py") == next(iter(hashes))


def coverage():
    with PANEL.open(newline="", encoding="utf-8-sig") as stream:
        source = list(csv.DictReader(stream))
    actions = {(r["run_id"], r["service"], r["action_index"]): r for r in source
               if r["source"] == "D1" and r["phase"] == "action_to_ready"
               and r["from_desired"] != r["to_desired"]}
    assert len(actions) == 178
    totals = Counter((int(r["to_desired"]) - int(r["from_desired"]),
                      r["isolated_single_service_action"]) for r in actions.values())
    assert totals[(1, "True")] == 28 and totals[(-1, "False")] == 56
    assert totals[(-1, "True")] == 0 and totals[(-2, "True")] == 14
    rows = []
    for service in SERVICES:
        for label, delta in (("UP+1", 1), ("DOWN-1", -1)):
            hits = [r for r in actions.values()
                    if r["service"] == service and int(r["to_desired"]) - int(r["from_desired"]) == delta]
            isolated = sum(r["isolated_single_service_action"] == "True" for r in hits)
            extra = ("v5_frontend_down_interval_censored_pod_and_endpoint_disappearance" if
                     service == "frontend" and delta == -1 else
                     "R31_frontend_up_safety_censored" if service == "frontend" and delta == 1 else
                     "D3_recommendation_up_rollback_no_container_end" if service == "recommendationservice" else
                     "D2_frontend_currency_ready_only" if service in ("frontend", "currencyservice") else "")
            rows.append({"service": service, "action": label,
                         "D1_recorded_commands": len(hits), "D1_isolated_schedule": isolated,
                         "D1_ready_observation": "first_sample_target_for_DOWN" if delta == -1 and hits else
                                                  "target_snapshot" if hits else "NOT_AVAILABLE",
                         "pod_UID_owner_node": "v5_frontend_original_snapshots" if service == "frontend" and delta == -1 else
                                               "R31_frontend_UID_node_owner_not_in_timeseries" if service == "frontend" and delta == 1 else
                                               "D3_recommendation_UID_node_owner_not_in_timeseries" if service == "recommendationservice" else
                                               "NOT_AVAILABLE_for_D1_command",
                         "EndpointSlice_ready_serving_terminating": "v5_before_after_only_no_drain_transition" if service == "frontend" and delta == -1 else
                                                                    "NOT_AVAILABLE_for_D1_command",
                         "actual_container_termination": "NOT_AVAILABLE",
                         "actual_resource_release_time": "NOT_AVAILABLE",
                         "aligned_request_outcomes": "D1_phase_aligned_descriptive" if hits else
                                                     "NOT_AVAILABLE_for_isolated_action",
                         "other_existing_evidence": extra,
                         "uncertain_or_missing": "Pod_UID_owner_node_deletion_EndpointSlice_container_end_drain" if hits else
                                                 "command_and_physical_lifecycle_and_aligned_intervention_outcomes"})
    with (HERE / "COVERAGE.csv").open("w", newline="", encoding="utf-8") as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def package():
    receipts_and_source()
    original_excerpt()
    coverage()
    names = ["COVERAGE.csv", "SOURCE_MAP.md", "MISSING.md", "PLAN_OR_NO_GO.md",
             "RECEIPT_AVAILABILITY.csv", "D1_COLLECTOR_IDENTITY.json",
             "RELEVANT_ORIGINAL_EVENTS.jsonl", "EXCERPT_PROVENANCE.json",
             "AT_EXECUTION_run-profiling.py", "build_handoff.py"]
    manifest = {"schema": "r35-targeted-offline-provenance-v1",
                "created_utc": datetime.now(timezone.utc).isoformat(),
                "no_live_access": True, "sealed_test_accessed": False,
                "files": [{"path": name, "bytes": (HERE / name).stat().st_size,
                           "sha256": sha(HERE / name)} for name in names]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in names:
            archive.write(HERE / name, name)
        archive.writestr("PROVENANCE.json", json.dumps(manifest, indent=2) + "\n")
    with zipfile.ZipFile(OUT) as archive:
        assert archive.testzip() is None
        for row in manifest["files"]:
            assert hashlib.sha256(archive.read(row["path"])).hexdigest() == row["sha256"]
    return {"path": str(OUT), "bytes": OUT.stat().st_size, "sha256": sha(OUT),
            "zip_integrity": "PASS"}


if __name__ == "__main__":
    print(json.dumps(package()))
