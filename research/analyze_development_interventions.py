#!/usr/bin/env python3
"""Recover descriptive D2 action/hold trajectories without model fitting."""
from __future__ import annotations

import argparse
import hashlib
import io
import itertools
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd


PAIRS = (
    ("frontend", "pilot_01_frontend_AAA", "pilot_05_frontend_ABA", "pilot_06_frontend_BAB"),
    ("currencyservice", "pilot_02_currencyservice_AAA", "pilot_04_currencyservice_ABA",
     "pilot_03_currencyservice_BAB"),
)


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def run(package: Path, raw_client: Path, analysis_source: Path, output: Path) -> dict:
    if output.exists():
        raise FileExistsError(output)
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read("d2_pilot_development/dataset_manifest.json"))
        for path in (raw_client, analysis_source):
            expected = manifest["source_sha256"][path.name]
            if digest(path) != expected:
                raise ValueError(f"source hash mismatch: {path}")
        def table(name: str) -> pd.DataFrame:
            data = archive.read(f"d2_pilot_development/{name}")
            if hashlib.sha256(data).hexdigest() != manifest["output_sha256"][name]:
                raise ValueError(f"panel hash mismatch: {name}")
            return pd.read_csv(io.BytesIO(data))

        windows = table("pilot_windows_enriched.csv")
        events = table("action_events.csv")
        audit = table("run_audit.csv")
        command_audit = pd.read_csv(archive.open("fixed_step_expanded_dev_v1/action_event_audit.csv"))
        execution = pd.read_csv(archive.open("fixed_step_expanded_dev_v1/execution_summary.csv"))
        state = pd.read_csv(archive.open("fixed_step_expanded_dev_v1/expanded_state_action_10s.csv"))
        client = pd.read_csv(archive.open("fixed_step_expanded_dev_v1/expanded_client_performance_30s.csv"))

    desired_fields = sorted(c for c in state.columns if c.startswith("current_desired_"))
    d1_events = []
    for row in state[state.action_count > 0].itertuples(index=False):
        events_for_row = json.loads(row.action_events_json)
        previous = state[
            (state.execution_id == row.execution_id)
            & (state.timestamp_epoch < min(e["command_started_epoch"] for e in events_for_row))
        ].sort_values("timestamp_epoch").tail(1)
        if previous.empty:
            raise ValueError(f"missing pretreatment observation for {row.execution_id}")
        info = execution.loc[execution.execution_id == row.execution_id]
        if len(info) != 1:
            raise ValueError("execution identity is not unique")
        previous = previous.iloc[0]
        d1_events.append({
            "execution_id": row.execution_id, "elapsed_sec": row.elapsed_sec,
            "trace_group": info.iloc[0].workload_trace_group,
            "role": info.iloc[0].role, "split": info.iloc[0].split,
            "pretreatment_timestamp_epoch": previous.timestamp_epoch,
            "pretreatment_inventory_age_sec": previous.current_capacity_snapshot_age_sec,
            "pretreatment_desired_vector": json.dumps(
                {name.removeprefix("current_desired_"): (
                    None if pd.isna(previous[name]) else int(previous[name])
                ) for name in desired_fields},
                sort_keys=True,
            ),
            "recorded_command_events": json.dumps(events_for_row, sort_keys=True),
            "command_count": len(events_for_row),
        })
    d1 = pd.DataFrame(d1_events)
    d1_pairs = []
    for (trace, offset), group in d1[d1.role == "study"].groupby(["trace_group", "elapsed_sec"]):
        for left, right in itertools.combinations(group.to_dict("records"), 2):
            if left["pretreatment_desired_vector"] == right["pretreatment_desired_vector"]:
                d1_pairs.append({
                    "trace_group": trace, "elapsed_sec": offset,
                    "execution_a": left["execution_id"], "execution_b": right["execution_id"],
                    "pretreatment_desired_vector": left["pretreatment_desired_vector"],
                    "recorded_command_events_a": left["recorded_command_events"],
                    "recorded_command_events_b": right["recorded_command_events"],
                    "interpretation": (
                        "same observed desired vector only; prior actions differ, Redis and "
                        "terminating inventory unknown; neither run is a pure hold"
                    ),
                })
    d1_responses = []
    for pair in d1_pairs:
        columns = [
            "execution_id", "elapsed_sec", "timestamp_epoch", "window_end_epoch",
            "client_operation_starts", "client_completions_by_end_time",
            "client_http_errors", "client_transport_errors", "client_timeouts",
            "client_unfinished_start_cohort", "client_completion_cohort_p95_ms",
            "client_start_cohort_p95_ms",
        ] + [c for c in client.columns if c.startswith("current_cpu_cores_")]
        selected = client[
            client.execution_id.isin([pair["execution_a"], pair["execution_b"]])
            & client.elapsed_sec.between(pair["elapsed_sec"] - 30, pair["elapsed_sec"] + 480)
        ][columns].copy()
        selected["trace_group"] = pair["trace_group"]
        selected["boundary_offset_sec"] = pair["elapsed_sec"]
        d1_responses.append(selected)

    trajectories = []
    comparisons = []
    with zipfile.ZipFile(raw_client) as raw:
        for service, control_id, treatment_id, bab_id in PAIRS:
            c_events = events[events.run_id == control_id].sort_values("action_index")
            t_events = events[events.run_id == treatment_id].sort_values("action_index")
            if (c_events.delta.tolist() != [0, 0]
                    or t_events.delta.tolist() != [1, -1]
                    or c_events.from_ready.iloc[0] != 1
                    or t_events.from_ready.iloc[0] != 1):
                raise ValueError("unexpected AAA/ABA intervention design")
            c_audit = audit.loc[audit.run_id == control_id].iloc[0]
            t_audit = audit.loc[audit.run_id == treatment_id].iloc[0]
            if json.loads(c_audit.baseline_replicas_json) != json.loads(t_audit.baseline_replicas_json):
                raise ValueError("original baseline deployment vectors differ")

            clients = {
                run_id: pd.read_csv(raw.open(f"{run_id}/client_requests.csv"))
                for run_id in (control_id, treatment_id, bab_id)
            }
            session_match = set(clients[control_id].session_id) == set(clients[treatment_id].session_id)
            for run_id, arm in ((control_id, "hold_AAA"), (treatment_id, "up_down_ABA"),
                                (bab_id, "down_up_BAB_unmatched")):
                requests = clients[run_id]
                for row in windows[windows.run_id == run_id].itertuples(index=False):
                    starts = requests[
                        (requests.t_start >= row.window_start_epoch)
                        & (requests.t_start < row.window_end_epoch)
                    ]
                    completions = requests[
                        (requests.t_end >= row.window_start_epoch)
                        & (requests.t_end < row.window_end_epoch)
                    ]
                    observed = starts[starts.latency_ms.notna() & starts.censored_at.isna()]
                    errors = starts[
                        starts.error.notna() | (pd.to_numeric(starts.status, errors="coerce") >= 400)
                    ]
                    trajectories.append({
                        "service": service, "arm": arm, "run_id": run_id,
                        "phase": row.phase_index, "offset_sec": row.offset_sec,
                        "stable": row.stable, "straddles_action": row.straddles_action,
                        "focus_ready_asof_start": row.focus_ready_asof_start,
                        "focus_cpu_cores": row.focus_cpu_cores,
                        "client_completed_rps": row.client_completed_rps,
                        "completion_cohort_p95_ms": row.client_p95_ms,
                        "raw_start_count": len(starts),
                        "raw_completion_count": len(completions),
                        "start_cohort_observed_latency_count": len(observed),
                        "start_cohort_p95_ms": (
                            float(np.sort(observed.latency_ms.to_numpy())[
                                int(np.ceil(0.95 * len(observed))) - 1
                            ])
                            if len(observed) else None
                        ),
                        "start_cohort_errors": len(errors),
                        "start_cohort_http_errors": int(
                            (pd.to_numeric(starts.status, errors="coerce") >= 400).sum()
                        ),
                        "start_cohort_timeout_errors": int(
                            starts.error.fillna("").str.contains("timeout", case=False).sum()
                        ),
                        "start_cohort_censored": int(starts.censored_at.notna().sum()),
                    })
            comparisons.append({
                "service": service, "control": control_id, "treatment": treatment_id,
                "design": "A hold versus A-to-B at first boundary; third phase is carryover",
                "same_original_deployment_snapshot": True,
                "observed_session_id_sets_equal": session_match,
                "session_ids_do_not_verify_scheduled_trace": True,
                "action_up_ready_interval_sec": [
                    float(t_events.iloc[0].converged_snapshot_lower_sec),
                    float(t_events.iloc[0].converged_snapshot_upper_sec),
                ],
                "action_down_ready_interval_sec": [
                    float(t_events.iloc[1].converged_snapshot_lower_sec),
                    float(t_events.iloc[1].converged_snapshot_upper_sec),
                ],
                "traffic_draining_verified": False,
                "independent_workload_trace_groups": 1,
            })

    frame = pd.DataFrame(trajectories)
    hold = frame[frame.arm == "hold_AAA"]
    treatment = frame[frame.arm == "up_down_ABA"]
    paired = hold.merge(treatment, on=["service", "phase", "offset_sec"], suffixes=("_hold", "_aba"),
                        validate="one_to_one")
    paired["completion_p95_difference_ms"] = (
        paired.completion_cohort_p95_ms_aba - paired.completion_cohort_p95_ms_hold
    )
    paired["cpu_difference_cores"] = paired.focus_cpu_cores_aba - paired.focus_cpu_cores_hold
    paired["throughput_difference_rps"] = (
        paired.client_completed_rps_aba - paired.client_completed_rps_hold
    )
    counts = command_audit.groupby(["split", "role"])[
        ["command_events_recorded", "command_events_usable", "action_groups_usable"]
    ].sum().reset_index().to_dict("records")
    report = {
        "schema": "d2-development-intervention-descriptive-v1",
        "source_package_sha256": digest(package),
        "d1_command_counts": counts,
        "d1_same_trace_same_observed_desired_vector_different_runs": len(d1_pairs),
        "comparisons": comparisons,
        "limitations": [
            "Matched nominal window offsets do not prove identical actual scheduled arrivals.",
            "Only one MMPP trace; runs/windows are not independent traces and no valid uncertainty interval is available.",
            "Phase 3 has prior treatment; no matched hold-B control exists for downscaling.",
            "Completion and start cohorts differ; neither request drain nor counterfactual errors are identified.",
            "Original baseline snapshots do not establish full physical/terminating inventory or all background states at every boundary.",
        ],
    }
    output.mkdir(parents=True)
    frame.to_csv(output / "d2_window_trajectories.csv", index=False)
    paired.to_csv(output / "d2_aaa_aba_paired_windows.csv", index=False)
    d1.to_csv(output / "d1_recorded_action_vectors.csv", index=False)
    pd.DataFrame(d1_pairs).to_csv(output / "d1_same_trace_desired_vector_pairs.csv", index=False)
    if d1_responses:
        pd.concat(d1_responses, ignore_index=True).to_csv(
            output / "d1_paired_factual_response_windows.csv", index=False
        )
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--client-raw", type=Path, required=True)
    parser.add_argument("--analysis-source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.package, args.client_raw, args.analysis_source, args.output), indent=2))
