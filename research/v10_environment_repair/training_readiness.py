"""Audit V10 closed-loop preflight output; never trains or authorizes PPO."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import zipfile

import pandas as pd


NODE_FEATURES = (
    "rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms",
    "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps",
    "net_tx_kBps", "replicas",
)
EDGE_FEATURES = ("call_rate", "call_ratio", "edge_latency_p95_ms")
UNSUPPORTED_ZERO_FEATURES = ("mem_mib", "net_rx_kBps", "net_tx_kBps")
UNRESOLVED_MEASUREMENT_BLOCKERS = (
    "Simulator RPS / D1 sampled-span RPS contract unresolved",
    "Per-edge source RPC instrumentation not validated",
    "Latency surrogates not independently validated against K3s",
)


def evaluate(report: dict, features: pd.DataFrame, paired: pd.DataFrame) -> dict:
    """Return a fail-closed readiness summary from the V10 archive tables."""
    problems = []
    observations = []

    if report.get("uses_frozen_gat_actual_prediction") is not True:
        problems.append("Frozen GAT checkpoint prediction was not verified")
    if report.get("forecast_receives_action_conditioned_history") is not True:
        problems.append("Forecast did not receive action-conditioned history")
    if report.get("policy_training_performed") is True or report.get(
        "training_timesteps", 0
    ) != 0:
        problems.append("Preflight unexpectedly trained a policy")

    required_feature_columns = {"kind", "feature", "zero_fraction"}
    if not required_feature_columns <= set(features.columns):
        raise ValueError(
            "feature diagnostics require columns "
            + ", ".join(sorted(required_feature_columns))
        )
    if not paired.empty and not {
        "family", "decision", "max_edge_feature_delta", "max_gat_forecast_delta"
    } <= set(paired.columns):
        raise ValueError(
            "paired action diagnostics do not match the V10 report schema"
        )

    for kind, names in (("node", NODE_FEATURES), ("edge", EDGE_FEATURES)):
        for name in names:
            rows = features[(features["kind"] == kind) & (features["feature"] == name)]
            if rows.empty:
                problems.append(f"Missing feature diagnostic: {kind}.{name}")
            elif name in UNSUPPORTED_ZERO_FEATURES and rows["zero_fraction"].min() >= 1.0:
                problems.append(
                    f"{name}: 100% missing zero sentinel, not a measurement"
                )

    if paired.empty:
        problems.append("No paired action-response rows were supplied")
    else:
        post_action = paired[paired["decision"] > 0]
        unchanged_edge_families = [
            family
            for family, rows in post_action.groupby("family")
            if (rows["max_edge_feature_delta"] == 0).all()
        ]
        if unchanged_edge_families:
            observations.append(
                "Edge inputs unchanged post-action for: "
                + ",".join(sorted(unchanged_edge_families))
                + " (not necessarily wrong absent a bottleneck)"
            )
        if post_action.empty or not (
            post_action["max_gat_forecast_delta"] > 0
        ).any():
            problems.append("No action sensitivity observed in GAT forecasts")

    problems.extend(UNRESOLVED_MEASUREMENT_BLOCKERS)
    return {
        "decision": "DO_NOT_TRAIN_MAIN_PREDICTIVE_PPO",
        "structural_closed_loop_verified": report.get(
            "forecast_receives_action_conditioned_history"
        ) is True,
        "main_reason": (
            "Semantic feature mismatch, not checkpoint loading or evidence PPO "
            "reward is wrong"
        ),
        "blocking_findings": problems,
        "nonblocking_diagnostics": observations,
        "next_action": (
            "Integrate provenance-backed observer events; resolve sampled-rate "
            "conversion and missing resource channels on D1 TRAIN; validate on "
            "held-out development; then rerun the paired diagnostic before "
            "considering PPO."
        ),
    }


def read_archive(path: Path) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Read required files without extracting the supplied ZIP archive."""
    required = (
        "V10_PREFLIGHT_REPORT.json",
        "gat_input_feature_diagnostics.csv",
        "paired_action_response.csv",
    )
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        missing = [name for name in required if name not in names]
        if missing:
            raise ValueError(f"V10 archive is missing required files: {missing}")
        report = json.loads(archive.read(required[0]))
        features = pd.read_csv(archive.open(required[1]))
        paired = pd.read_csv(archive.open(required[2]))
    return report, features, paired


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Read-only V10 measurement-contract readiness audit."
    )
    parser.add_argument("--zip", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report, features, paired = read_archive(args.zip)
    result = evaluate(report, features, paired)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
