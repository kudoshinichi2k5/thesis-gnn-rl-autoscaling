#!/usr/bin/env python3
"""Compare validated P2 pairs with separately frozen Twin predictions."""
import argparse
import importlib.util
import json
import math
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
METRICS = ("client_p95_ms", "slo_exceedance_rate", "http_error_rate",
           "timeout_rate", "achieved_rps", "pod_seconds")


def load_coordinator():
    spec = importlib.util.spec_from_file_location(
        "p2_coordinator", ROOT / "load-testing" / "cross_scenario_intervention.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def interval_direction(interval):
    if interval is None:
        return "INCONCLUSIVE"
    if (not isinstance(interval, list) or len(interval) != 2
            or any(isinstance(x, bool) or not isinstance(x, (int, float))
                   or not math.isfinite(x) for x in interval) or interval[0] > interval[1]):
        raise ValueError("invalid effect interval")
    if interval[0] > 0:
        return "POSITIVE"
    if interval[1] < 0:
        return "NEGATIVE"
    return "INCONCLUSIVE"


def verify_candidate(candidate, coordinator):
    files = candidate.get("files")
    entries = candidate.get("archive_entries")
    if not isinstance(files, dict) or not files or not isinstance(entries, dict) or not entries:
        raise ValueError("candidate file and archive hashes are required")
    for relative, expected in files.items():
        path = (ROOT / relative).resolve()
        if ROOT.resolve() not in path.parents or not path.is_file():
            raise ValueError("candidate source path is invalid: %s" % relative)
        if coordinator.file_sha256(path) != expected:
            raise ValueError("candidate source hash mismatch: %s" % relative)
    archive = candidate.get("archive")
    if archive not in files:
        raise ValueError("candidate archive is not hashed")
    with zipfile.ZipFile(ROOT / archive) as source:
        for name, expected in entries.items():
            if coordinator.digest(source.read(name)) != expected:
                raise ValueError("candidate archive entry hash mismatch: %s" % name)


def compare_pair(pair, result, prediction, registry_sha, candidate_sha, frozen_epoch, coordinator):
    if (prediction.get("pair_id") != pair["pair_id"]
            or prediction.get("pair_identity_sha256") != pair["pair_identity_sha256"]
            or prediction.get("registry_sha256") != registry_sha
            or prediction.get("candidate_sha256") != candidate_sha
            or prediction.get("trace_identity") != pair["trace_identity"]
            or prediction.get("background_vector") != result["experimental_baseline"]["vector"]
            or prediction.get("initial_state_sha256") != coordinator.digest(
                result["experimental_baseline"]["stable_inventory"])
            or prediction.get("mode") not in ("autonomous", "conditional")):
        raise ValueError("Twin prediction provenance or initial state mismatch")
    if frozen_epoch >= result["execution"]["started_epoch"]:
        raise ValueError("Twin candidate was not frozen before acquisition")
    actual = result["periods"]
    predicted = prediction.get("periods")
    if (not isinstance(predicted, list) or len(predicted) != 2
            or [item.get("level") for item in predicted] != pair["period_order"]
            or any(item.get("measurement") != actual[index]["measurement"]
                   for index, item in enumerate(predicted))):
        raise ValueError("prediction period order or measurement contract mismatch")
    if pair["placebo"]:
        left, right, kind = 0, 1, "placebo_period_drift"
    else:
        left, right = pair["period_order"].index("A"), pair["period_order"].index("B")
        kind = "treatment_B_minus_A"
    rows = []
    for metric in METRICS:
        values = [actual[left]["metrics"].get(metric), actual[right]["metrics"].get(metric),
                  predicted[left].get("metrics", {}).get(metric),
                  predicted[right].get("metrics", {}).get(metric)]
        if any(value is None for value in values):
            rows.append({"metric": metric, "status": "UNSUPPORTED"})
            continue
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(value) for value in values):
            raise ValueError("non-finite effect input: %s" % metric)
        measured, twin = values[1] - values[0], values[3] - values[2]
        intervals = prediction.get("effect_intervals", {}).get(metric, {})
        for value, interval in ((measured, intervals.get("measured")),
                                (twin, intervals.get("predicted"))):
            if interval is not None:
                interval_direction(interval)
                if not interval[0] <= value <= interval[1]:
                    raise ValueError("effect estimate lies outside its interval: %s" % metric)
        measured_direction = interval_direction(intervals.get("measured"))
        twin_direction = interval_direction(intervals.get("predicted"))
        agreement = ("INCONCLUSIVE" if "INCONCLUSIVE" in (measured_direction, twin_direction)
                     else measured_direction == twin_direction)
        rows.append({"metric": metric, "status": "DESCRIPTIVE",
                     "delta_real": measured, "delta_twin": twin,
                     "effect_error": twin - measured, "absolute_effect_error": abs(twin - measured),
                     "measured_direction": measured_direction, "predicted_direction": twin_direction,
                     "direction_agreement": agreement})
    return {"pair_id": pair["pair_id"], "scenario": pair["scenario"], "kind": kind,
            "mode": prediction["mode"], "inference_status": "DESCRIPTIVE_ONLY",
            "metrics": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--results-root", required=True)
    parser.add_argument("--predictions", required=True)
    parser.add_argument("--candidate-manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    coordinator = load_coordinator()
    registry = coordinator.read_json(args.registry)
    coordinator.validate_registry(registry)
    candidate = coordinator.read_json(args.candidate_manifest)
    if candidate.get("p2_outcomes_used") is not False:
        raise ValueError("candidate must declare that no P2 outcomes were used")
    verify_candidate(candidate, coordinator)
    frozen = candidate.get("frozen_epoch")
    if isinstance(frozen, bool) or not isinstance(frozen, (int, float)) or not math.isfinite(frozen):
        raise ValueError("candidate freeze timestamp is invalid")
    candidate_sha = coordinator.file_sha256(args.candidate_manifest)
    registry_sha = coordinator.digest(registry)
    predictions = coordinator.read_json(args.predictions)
    if not isinstance(predictions, list):
        raise ValueError("predictions must be a list")
    pairs = {pair["pair_id"]: pair for pair in registry["pairs"]}
    seen, rows, exclusions = set(), [], []
    for prediction in predictions:
        key = (prediction.get("pair_id"), prediction.get("mode"))
        if key in seen or key[0] not in pairs:
            raise ValueError("duplicate or unregistered pair/mode")
        seen.add(key)
        pair = pairs[key[0]]
        result_path = Path(args.results_root) / pair["pair_id"] / "pair_result.json"
        if not result_path.is_file():
            exclusions.append({"pair_id": pair["pair_id"], "mode": key[1],
                               "reason": "missing_pair_result"})
            continue
        result = coordinator.read_json(result_path)
        coordinator.validate_result(result, pair, registry, result_path)
        rows.append(compare_pair(pair, result, prediction, registry_sha, candidate_sha,
                                 frozen, coordinator))
    payload = {"schema": "p2-twin-effect-comparison-v1", "registry_sha256": registry_sha,
               "candidate_sha256": candidate_sha, "rows": rows, "exclusions": exclusions,
               "claim": "descriptive only; intervals and prediction modes require independent provenance"}
    coordinator.atomic_json(args.output, payload, exclusive=True)
    print(json.dumps({"compared": len(rows), "excluded": len(exclusions)}))


if __name__ == "__main__":
    main()
