"""Decision-fidelity diagnostics for already-produced predictions; never fits."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Mapping, Sequence


TARGETS = ("client_p95_ms", "client_error_fraction", "slo_violation_fraction")


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    return float(value)


def score_predictions(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Report one/multi-step factual accuracy without pooling split or trace groups."""
    groups: dict[tuple[str, str, str, str], list[dict]] = defaultdict(list)
    identities = set()
    for row in rows:
        if row.get("split") not in {"train_oof", "development_diagnostic", "independent_validation"}:
            raise ValueError("unapproved split for development evaluation")
        if row.get("mode") not in {"one_step", "conditional_rollout", "autonomous_rollout"}:
            raise ValueError("unknown rollout mode")
        for key in ("trace_group", "execution_id", "model"):
            if not isinstance(row.get(key), str) or not row[key]:
                raise ValueError(f"missing {key}")
        if type(row.get("step")) is not int or row["step"] < 1:
            raise ValueError("step must be a positive integer")
        identity = (row["execution_id"], row["step"], row["mode"], row["model"])
        if identity in identities:
            raise ValueError(f"duplicate prediction: {identity}")
        identities.add(identity)
        if row.get("supported") is not True:
            raise ValueError("unsupported rows cannot be scored as valid predictions")
        for target in TARGETS:
            actual = _finite(row.get("actual", {}).get(target), f"actual {target}")
            estimate = _finite(row.get("predicted", {}).get(target), f"predicted {target}")
            if actual < 0 or estimate < 0 or (target != "client_p95_ms" and max(actual, estimate) > 1):
                raise ValueError(f"invalid {target}")
        for field in ("actual", "predicted"):
            cpu = row.get(field, {}).get("cpu_cores")
            if cpu is not None:
                if not isinstance(cpu, Mapping) or not cpu:
                    raise ValueError(f"{field} cpu_cores must be a nonempty service mapping")
                for service, value in cpu.items():
                    if not isinstance(service, str) or not service or _finite(value, "CPU") < 0:
                        raise ValueError("invalid CPU service or value")
        actual_cpu = row["actual"].get("cpu_cores", {})
        predicted_cpu = row["predicted"].get("cpu_cores", {})
        if set(actual_cpu) != set(predicted_cpu):
            raise ValueError("actual and predicted CPU services differ")
        key = (row["split"], row["mode"], row["model"], row["trace_group"])
        groups[key].append(dict(row))
    result = []
    for (split, mode, model, trace), values in sorted(groups.items()):
        result.append({
            "split": split, "mode": mode, "model": model, "trace_group": trace,
            "windows": len(values),
            "execution_count": len({r["execution_id"] for r in values}),
            "mae": {
                target: sum(abs(r["actual"][target] - r["predicted"][target]) for r in values) / len(values)
                for target in TARGETS
            },
            "cpu_mae": {
                service: {
                    "windows": len(available),
                    "cores": sum(abs(r["actual"]["cpu_cores"][service] -
                                     r["predicted"]["cpu_cores"][service]) for r in available) / len(available),
                }
                for service in sorted({s for row in values for s in row["actual"].get("cpu_cores", {})})
                for available in [[r for r in values if service in r["actual"].get("cpu_cores", {})]]
            },
        })
    return {"schema": "thesis-twin-fidelity-v1", "trace_group_scores": result,
            "validation": "scores are descriptive; no independent validation inferred",
            "unavailable": ["causal action effect", "per-Pod drain"]}


def compare_reward_intervals(hold: Mapping[str, Any], action: Mapping[str, Any]) -> dict[str, str]:
    """Larger reward is better; overlapping intervals cannot identify a robust choice."""
    def interval(value: Mapping[str, Any]) -> tuple[float, float]:
        low = _finite(value.get("lower"), "reward lower")
        high = _finite(value.get("upper"), "reward upper")
        if low > high:
            raise ValueError("reward interval is reversed")
        return low, high

    hold_low, hold_high = interval(hold)
    action_low, action_high = interval(action)
    if action_low > hold_high:
        choice = "ACTION_ROBUSTLY_BETTER"
    elif hold_low > action_high:
        choice = "HOLD_ROBUSTLY_BETTER"
    else:
        choice = "OVERLAPPING_UNCERTAINTY"
    return {"decision": choice, "assumption": "intervals supplied by validated calibration"}
