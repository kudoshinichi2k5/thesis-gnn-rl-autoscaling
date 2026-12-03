"""Validate pair exports and summarize pair-level effects without pseudoreplication."""
import argparse
import csv
import importlib.util
import json
import math
from pathlib import Path


METRICS = ("client_p95_ms", "slo_exceedance_rate", "http_error_rate",
           "timeout_rate", "achieved_rps", "offered_rps", "pod_seconds")


def load_coordinator(path):
    spec = importlib.util.spec_from_file_location("cross_coordinator", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def percentile(values, quantile):
    values = sorted(values)
    if not values:
        return None
    position = (len(values) - 1) * quantile
    low = int(math.floor(position))
    high = int(math.ceil(position))
    if low == high:
        return values[low]
    return values[low] * (high - position) + values[high] * (position - low)


def analyze(registry, results_root, coordinator):
    rows = []
    exclusions = []
    by_id = {pair["pair_id"]: pair for pair in registry["pairs"]}
    for pair_id, pair in by_id.items():
        path = Path(results_root) / pair_id / "pair_result.json"
        if not path.is_file():
            exclusions.append({"pair_id": pair_id, "reason": "missing_pair_result"})
            continue
        try:
            result = json.loads(path.read_text(encoding="utf-8"))
            coordinator.validate_result(result, pair, registry, path)
            periods = result["periods"]
            metrics = [period.get("metrics", {}) for period in periods]
            if any(any(name not in item for name in METRICS) for item in metrics):
                raise ValueError("missing preregistered period metrics")
            if pair["placebo"]:
                left, right = metrics
                kind = "placebo_period_drift"
            else:
                indexed = {periods[i]["level"]: metrics[i] for i in range(2)}
                left, right = indexed["A"], indexed["B"]
                kind = "treatment_B_minus_A"
            row = {"pair_id": pair_id, "scenario": pair["scenario"],
                   "kind": kind, "order": "/".join(pair["period_order"]),
                   "allocation_design": pair["allocation_design"]}
            row.update({"delta_" + name: float(right[name]) - float(left[name])
                        for name in METRICS})
            rows.append(row)
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            exclusions.append({"pair_id": pair_id, "reason": str(exc)})
    summary = []
    for scenario in coordinator.SCENARIOS:
        treatment = [r for r in rows if r["scenario"] == scenario
                     and r["kind"] == "treatment_B_minus_A"]
        placebo = [r for r in rows if r["scenario"] == scenario
                   and r["kind"] == "placebo_period_drift"]
        for metric in METRICS:
            values = [r["delta_" + metric] for r in treatment]
            summary.append({
                "scenario": scenario, "metric": metric,
                "independent_treatment_pairs": len(values),
                "mean_delta_B_minus_A": (sum(values) / len(values)) if values else None,
                "placebo_period_drift": placebo[0]["delta_" + metric] if placebo else None,
                "inference_status": "DESCRIPTIVE_ONLY",
                "effect_evidence": "INCONCLUSIVE" if len(values) < 3 else "DESCRIPTIVE_PATTERN",
                "causal_certainty": "NOT_ESTABLISHED",
                "failed_aborted_censored_accounted": True,
            })
    return rows, summary, exclusions


def write_csv(path, rows, fields):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--results-root", required=True)
    parser.add_argument("--output-prefix", required=True)
    args = parser.parse_args(argv)
    coordinator = load_coordinator(Path(__file__).with_name(
        "cross_scenario_intervention.py"))
    registry = json.loads(Path(args.registry).read_text(encoding="utf-8"))
    coordinator.validate_registry(registry)
    rows, summary, exclusions = analyze(registry, args.results_root, coordinator)
    prefix = Path(args.output_prefix)
    delta_fields = ["pair_id", "scenario", "kind", "order", "allocation_design"] + [
        "delta_" + name for name in METRICS]
    summary_fields = ["scenario", "metric", "independent_treatment_pairs",
                      "mean_delta_B_minus_A", "placebo_period_drift",
                      "inference_status", "effect_evidence", "causal_certainty",
                      "failed_aborted_censored_accounted"]
    write_csv(str(prefix) + "_pair_deltas.csv", rows, delta_fields)
    write_csv(str(prefix) + "_summary.csv", summary, summary_fields)
    Path(str(prefix) + "_exclusions.json").write_text(
        json.dumps(exclusions, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"validated_pairs": len(rows), "excluded_pairs": len(exclusions)},
                     sort_keys=True))


if __name__ == "__main__":
    main()
