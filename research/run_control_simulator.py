#!/usr/bin/env python3
"""Run the standalone, non-PPO control-oriented simulator offline."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))

from control_oriented_simulator import (  # noqa: E402
    SERVICE_EDGES,
    ControlOrientedSimulator,
    ContractError,
    ServiceSpec,
)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_provenance(config: dict) -> dict[str, str]:
    provenance = config.get("provenance")
    if not isinstance(provenance, dict):
        raise ContractError("configuration is missing provenance")
    files = {
        "d1_campaign_order_sha256": ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync" / "campaign_order.json",
        "twin_archive_sha256": ROOT / "artifacts/handoffs/digital-twin/results (8).zip",
        "kubernetes_values_sha256": ROOT / "k8s-manifests" / "online-boutique" / "values-override.yaml",
    }
    actual = {}
    for key, path in files.items():
        if not path.is_file():
            raise FileNotFoundError(f"provenance source is missing: {path}")
        digest = file_sha256(path)
        if digest.lower() != str(provenance.get(key, "")).lower():
            raise ContractError(f"provenance hash mismatch for {path}")
        actual[key] = digest
    archive_path = files["twin_archive_sha256"]
    expected_entry = provenance.get("twin_params_entry_sha256")
    with zipfile.ZipFile(archive_path) as archive:
        entry_digest = hashlib.sha256(
            archive.read("digital_twin_rl/digital_twin_params.json")
        ).hexdigest()
    if entry_digest.lower() != str(expected_entry).lower():
        raise ContractError("frozen Twin parameter entry hash mismatch")
    actual["twin_params_entry_sha256"] = entry_digest
    return actual


def build_simulator(config: dict, initial_state: dict) -> ControlOrientedSimulator:
    if config.get("schema") != "control-oriented-simulator-config-v1":
        raise ContractError("unsupported simulator configuration schema")
    if tuple(tuple(edge) for edge in config.get("graph_edges", ())) != SERVICE_EDGES:
        raise ContractError("configuration graph differs from the frozen service graph")
    specs_data = config.get("service_specs")
    if not isinstance(specs_data, dict):
        raise ContractError("configuration service_specs must be a mapping")
    service_specs = {
        service: ServiceSpec(
            cpu_request_cores=float(item["cpu_request_cores"]),
            cpu_limit_cores=float(item["cpu_limit_cores"]),
        )
        for service, item in specs_data.items()
    }
    return ControlOrientedSimulator(
        service_specs=service_specs,
        startup_support=config.get("startup_support", {}),
        initial_state=initial_state,
        pod_budget=config["pod_budget"],
        max_controlled_replicas=config["max_controlled_replicas"],
        graph_edges=tuple(tuple(edge) for edge in config["graph_edges"]),
        min_startup_execution_count=config["min_startup_execution_count"],
    )


def run(config: dict, input_payload: dict) -> dict:
    if input_payload.get("schema") != "control-oriented-input-v1":
        raise ContractError("unsupported simulator input schema")
    if input_payload.get("fixture_type") != "ENGINEERING_FIXTURE_NOT_EMPIRICAL":
        raise ContractError("only explicitly labeled engineering fixtures may be replayed")
    initial_state = input_payload.get("initial_state")
    steps = input_payload.get("steps")
    if not isinstance(initial_state, dict) or not isinstance(steps, list) or not steps:
        raise ContractError("input requires initial_state and a non-empty steps list")
    simulator = build_simulator(config, initial_state)
    rows = []
    for index, item in enumerate(steps):
        if not isinstance(item, dict):
            raise ContractError(f"steps[{index}] must be a mapping")
        expected = {"elapsed_sec", "workload", "action"}
        if set(item) not in (expected, expected | {"forecast"}):
            raise ContractError(
                f"steps[{index}] keys must be {sorted(expected)} or "
                f"{sorted(expected | {'forecast'})}"
            )
        rows.append(simulator.step(
            workload=item["workload"],
            elapsed_sec=item["elapsed_sec"],
            action=item["action"],
            forecast=item.get("forecast"),
        ))
    return {
        "schema": "control-oriented-simulation-result-v1",
        "candidate": "SIMPLIFIED_RESOURCE_LIFECYCLE_ONLY",
        "fixture_type": input_payload["fixture_type"],
        "config_sha256": None,
        "input_sha256": None,
        "source_hashes": None,
        "step_count": len(rows),
        "final_resource_ledger": simulator.resource_ledger(),
        "final_state": rows[-1]["state"],
        "performance_status": "UNSUPPORTED",
        "steps": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT / "research" / "control_simulator_defaults_v1.json",
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    config_path = args.config.resolve()
    input_path = args.input.resolve()
    output_path = args.output.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    input_payload = json.loads(input_path.read_text(encoding="utf-8"))
    verified = verify_provenance(config)
    payload = run(config, input_payload)
    payload["config_sha256"] = file_sha256(config_path)
    payload["input_sha256"] = file_sha256(input_path)
    payload["source_hashes"] = verified
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(json.dumps({
        "output": str(output_path),
        "steps": payload["step_count"],
        "physical_pods": payload["final_resource_ledger"]["physical_pods_total"],
        "performance_status": payload["performance_status"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
