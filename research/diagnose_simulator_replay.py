#!/usr/bin/env python3
"""Compare the saved D1 TRAIN simulator replay with recorded action inventories."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN_ROOT = ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
COMMAND_PATH = ROOT / "research" / "transition_inflight_evidence" / "transition_commands.csv"
REPLAY_ROOT = ROOT / "research" / "action_dynamics_candidate_v1" / "run_007"
DEFAULT_OUTPUT = ROOT / "research" / "simulator_replay_diagnostic_v1"
CONTROLLED = (
    "frontend", "cartservice", "currencyservice",
    "productcatalogservice", "recommendationservice",
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError(f"refusing to write empty diagnostics: {path}")
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def _float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _source_inventory(event: dict[str, Any]) -> dict[str, Any]:
    state = event.get("before")
    if not isinstance(state, dict) or len(state) != 10:
        raise ValueError(f"action_start {event.get('index')} has no complete 10-service inventory")
    missing = [service for service in CONTROLLED if service not in state]
    if missing:
        raise ValueError(f"action_start inventory missing controlled services: {missing}")
    return state


def _redis_replica_at(rows: list[dict[str, str]], timestamp: float) -> int:
    candidates = [
        row for row in rows
        if row.get("service") == "redis-cart"
        and (_float(row.get("timestamp")) is not None)
        and float(row["timestamp"]) <= timestamp
    ]
    if not candidates:
        raise ValueError(f"no prior redis-cart node metric at {timestamp}")
    selected = max(candidates, key=lambda row: float(row["timestamp"]))
    age = timestamp - float(selected["timestamp"])
    if age > 10:
        raise ValueError(f"redis-cart replica metric is stale by {age:.3f}s")
    replicas = _float(selected.get("replicas"))
    if replicas is None:
        raise ValueError("redis-cart replica metric is unavailable")
    return int(round(replicas))


def _physical_total(
    state: dict[str, Any], node_rows: list[dict[str, str]], timestamp: float
) -> int:
    if any(_float(item.get("total")) is None for item in state.values()):
        raise ValueError("capacity journal contains a missing physical total")
    return sum(int(round(float(item["total"]))) for item in state.values()) + (
        _redis_replica_at(node_rows, timestamp)
    )


def diagnose(output: Path, budget: int = 17) -> dict[str, Any]:
    order = json.loads((CAMPAIGN_ROOT / "campaign_order.json").read_text(encoding="utf-8"))
    train_ids = {
        row["cell_id"] for row in order["executions"]
        if row.get("split") == "train" and row.get("role") == "study"
    }
    if len(train_ids) != 11:
        raise ValueError("expected 11 D1 TRAIN study executions")
    commands = [
        row for row in _read_csv(COMMAND_PATH)
        if row.get("source") == "D1" and row.get("split", "").lower() == "train"
    ]
    if len(commands) != 33 or {row["run_id"] for row in commands} != train_ids:
        raise ValueError("D1 TRAIN commands do not match the permitted execution set")
    actions = _read_csv(REPLAY_ROOT / "simulator_actions.csv")
    action_lookup = {
        (row["run_id"], int(row["action_index"])): row for row in actions
    }
    if len(action_lookup) != 33:
        raise ValueError("saved simulator action log must contain all 33 D1 TRAIN commands")

    output.mkdir(parents=True, exist_ok=False)
    diagnostic_rows = []
    final_alignment_rows = []
    initial_mismatches = []
    for run_id in sorted(train_ids):
        folder = CAMPAIGN_ROOT / run_id
        node_rows = _read_csv(folder / "node_metrics.csv")
        events = [
            json.loads(line)
            for line in (folder / "capacity_events.jsonl").read_text(
                encoding="utf-8-sig"
            ).splitlines()
            if line.strip()
        ]
        starts = {
            int(event["index"]): event
            for event in events if event.get("kind") == "action_start"
        }
        run_commands = sorted(
            [row for row in commands if row["run_id"] == run_id],
            key=lambda row: int(row["action_index"]),
        )
        if len(starts) != 3 or len(run_commands) != 3:
            raise ValueError(f"{run_id} does not have three indexed action starts")
        first_node_by_service: dict[str, dict[str, str]] = {}
        for row in sorted(node_rows, key=lambda item: float(item["timestamp"])):
            first_node_by_service.setdefault(row["service"], row)
        sim_desired = {
            service: int(round(float(first_node_by_service[service]["replicas"])))
            for service in first_node_by_service
        }
        if len(sim_desired) != 11:
            raise ValueError(f"{run_id} initial simulator inventory is incomplete")
        first_source = _source_inventory(starts[0])
        initial_diff = {
            service: {
                "simulator": sim_desired[service],
                "recorded": int(first_source[service]["desired"]),
            }
            for service in CONTROLLED
            if sim_desired[service] != int(first_source[service]["desired"])
        }
        if initial_diff:
            initial_mismatches.append({"execution_id": run_id, "mismatches": initial_diff})

        for position, command in enumerate(run_commands):
            index = int(command["action_index"])
            start_event = starts[index]
            actual = _source_inventory(start_event)
            timestamp = float(start_event["epoch"])
            source_vector = {
                service: int(actual[service]["desired"]) for service in CONTROLLED
            }
            sim_vector = {service: sim_desired[service] for service in CONTROLLED}
            mismatches = {
                service: {"simulator": sim_vector[service], "recorded": source_vector[service]}
                for service in CONTROLLED if sim_vector[service] != source_vector[service]
            }
            physical_before = _physical_total(actual, node_rows, timestamp)
            delta = int(float(command["delta_replicas"]))
            projected_up_total = physical_before + 1 if delta > 0 else None
            next_event = starts.get(index + 1)
            if next_event is not None:
                next_state = _source_inventory(next_event)
                physical_after = _physical_total(
                    next_state, node_rows, float(next_event["epoch"])
                )
                after_source = "next_action_start_inventory"
            else:
                later_snapshots = []
                for event in events:
                    if (
                        event.get("kind") == "snapshot"
                        and timestamp < float(event.get("epoch", -math.inf)) <= timestamp + 30
                    ):
                        later_snapshots.append(event)
                if later_snapshots:
                    latest = max(later_snapshots, key=lambda event: float(event["epoch"]))
                    physical_after = _physical_total(
                        latest["state"], node_rows, float(latest["epoch"])
                    )
                    after_source = "latest_snapshot_within_30s"
                else:
                    physical_after = None
                    after_source = "unavailable"
            replay = action_lookup[(run_id, index)]
            status = replay["simulator_status"]
            detail = replay.get("detail", "")
            if "physical Pod budget exceeded" in detail:
                if mismatches:
                    classification = "SIMULATOR_BUDGET_BLOCK_AFTER_STATE_DIVERGENCE"
                elif projected_up_total is not None and projected_up_total > budget:
                    classification = "ALIGNED_SIMULATOR_BLOCK_AND_ACTUAL_BUDGET_WOULD_BE_EXCEEDED"
                else:
                    classification = "SIMULATOR_BUDGET_BLOCK_NOT_EXPLAINED_BY_RECORDED_PRESTATE"
            elif delta < -1:
                classification = (
                    "UNSUPPORTED_MULTI_STEP_RESET_WITH_STATE_DIVERGENCE"
                    if mismatches else "UNSUPPORTED_MULTI_STEP_RESET"
                )
            elif mismatches:
                classification = "ACTION_REPLAY_STATE_DIVERGENCE"
            elif "insufficient independent TRAIN executions" in detail:
                classification = "OUT_OF_SUPPORT_ACTION"
            elif status == "APPLIED":
                classification = "ALIGNED_ACTION_APPLIED"
            else:
                classification = "OTHER_SIMULATOR_BLOCK"

            if physical_after is not None and physical_after > budget:
                classification += ";ACTUAL_PHYSICAL_BUDGET_EXCEEDANCE_OBSERVED"
            diagnostic_rows.append({
                "execution_id": run_id,
                "action_index": index,
                "source_action_epoch": timestamp,
                "service": command["service"],
                "from_desired": int(float(command["from_desired"])),
                "to_desired": int(float(command["to_desired"])),
                "delta_replicas": delta,
                "source_desired_vector_json": json.dumps(source_vector, sort_keys=True),
                "simulator_desired_vector_before_json": json.dumps(sim_vector, sort_keys=True),
                "desired_vector_mismatches_json": json.dumps(mismatches, sort_keys=True),
                "desired_vector_aligned": not mismatches,
                "actual_physical_pods_before": physical_before,
                "actual_physical_pods_after": physical_after,
                "actual_after_inventory_source": after_source,
                "actual_projected_physical_after_scale_up": projected_up_total,
                "pod_budget": budget,
                "simulator_status": status,
                "simulator_detail": detail,
                "classification": classification,
            })
            if status == "APPLIED":
                sim_desired[command["service"]] += delta

        final_command_time = float(run_commands[-1]["command_epoch"])
        final_snapshots = [
            event for event in events
            if event.get("kind") == "snapshot"
            and final_command_time < float(event.get("epoch", -math.inf))
            <= final_command_time + 30
        ]
        if final_snapshots:
            final_snapshot = max(
                final_snapshots, key=lambda event: float(event["epoch"])
            )
            final_epoch = float(final_snapshot["epoch"])
            actual_final_state = final_snapshot["state"]
            actual_final_vector = {
                service: int(actual_final_state[service]["desired"])
                for service in CONTROLLED
            }
            final_mismatches = {
                service: {
                    "simulator": sim_desired[service],
                    "recorded": actual_final_vector[service],
                }
                for service in CONTROLLED
                if sim_desired[service] != actual_final_vector[service]
            }
            final_physical = _physical_total(
                actual_final_state, node_rows, final_epoch
            )
        else:
            final_epoch = None
            actual_final_vector = {}
            final_mismatches = {
                service: {"simulator": sim_desired[service], "recorded": None}
                for service in CONTROLLED
            }
            final_physical = None
        final_alignment_rows.append({
            "execution_id": run_id,
            "final_observation_epoch": final_epoch,
            "simulator_desired_vector_after_recorded_commands_json": json.dumps(
                {service: sim_desired[service] for service in CONTROLLED},
                sort_keys=True,
            ),
            "actual_desired_vector_after_final_reset_json": json.dumps(
                actual_final_vector, sort_keys=True
            ),
            "final_state_mismatches_json": json.dumps(
                final_mismatches, sort_keys=True
            ),
            "final_state_aligned": not final_mismatches,
            "actual_final_physical_pods": final_physical,
            "pod_budget": budget,
        })

    _write_csv(output / "simulator_replay_diagnostic.csv", diagnostic_rows)
    _write_csv(output / "final_state_alignment.csv", final_alignment_rows)
    classifications: dict[str, int] = {}
    for row in diagnostic_rows:
        for label in row["classification"].split(";"):
            classifications[label] = classifications.get(label, 0) + 1
    report = {
        "schema": "d1-train-simulator-replay-diagnostic-v1",
        "data_policy": {
            "executions": len(train_ids),
            "commands": len(diagnostic_rows),
            "source": "D1 TRAIN capacity_events.jsonl, node_metrics.csv, transition_commands.csv, saved run_007 simulator_actions.csv",
            "model_fitting_performed": False,
            "simulator_executed_or_modified": False,
            "pod_budget_bypassed": False,
        },
        "pod_budget": budget,
        "classification_counts": classifications,
        "initial_replica_vector_mismatch_execution_count": len(initial_mismatches),
        "initial_replica_mismatches": initial_mismatches,
        "final_state_divergent_execution_count": sum(
            not row["final_state_aligned"] for row in final_alignment_rows
        ),
        "final_state_alignments": final_alignment_rows,
        "actual_physical_budget_exceedance_count": sum(
            row["actual_physical_pods_after"] is not None
            and row["actual_physical_pods_after"] > budget
            for row in diagnostic_rows
        ),
        "state_aligned_replay": all(row["desired_vector_aligned"] for row in diagnostic_rows),
        "historical_replay_faithful": False,
        "interpretation": (
            "Historical output is not a faithful replay: simulator state diverges after unsupported actions; "
            "multi-step resets remain unmodeled. Actual inventory above the configured budget is reported "
            "as recorded evidence and is not repaired or simulated away."
        ),
    }
    (output / "diagnostic_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--budget", type=int, default=17)
    args = parser.parse_args(argv)
    report = diagnose(args.output, args.budget)
    print(json.dumps({
        "output": str(args.output.resolve()),
        "commands": report["data_policy"]["commands"],
        "budget": report["pod_budget"],
        "actual_exceedances": report["actual_physical_budget_exceedance_count"],
        "faithful": report["historical_replay_faithful"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
