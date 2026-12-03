"""TRAIN-fit, VALID-evaluated readiness/availability delay candidate.

This models sampled desired->available observation delay, not Kubernetes API
acknowledgement or exact Pod readiness. It is optional simulator
parameterization; the fixed simulator remains the benchmark.
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Mapping


SERVICES = ("frontend", "adservice", "cartservice", "checkoutservice", "currencyservice", "emailservice", "paymentservice", "productcatalogservice", "recommendationservice", "shippingservice")


def _direction(row: Mapping[str, str]) -> str:
    return "UP" if str(row.get("action_category", "")).startswith("UP") else "DOWN"


def read_train_intervals(path: str | Path) -> list[dict]:
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    required = {"service", "action_category", "available_stable_hit_lag_lower_s", "available_stable_hit_lag_upper_s"}
    if rows and not required.issubset(rows[0]):
        raise ValueError("TRAIN lifecycle evidence lacks required interval columns")
    return rows


def fit_train_profile(rows: Iterable[Mapping[str, str]], *, min_service_direction_events: int = 2) -> dict:
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    pooled: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        service, direction = str(row["service"]), _direction(row)
        lo, hi = float(row["available_stable_hit_lag_lower_s"]), float(row["available_stable_hit_lag_upper_s"])
        if hi < lo or lo < 0:
            raise ValueError("invalid TRAIN readiness interval")
        midpoint = (lo + hi) / 2.0
        grouped[(service, direction)].append(midpoint)
        pooled[direction].append(midpoint)
    params = {}
    for service in SERVICES:
        for direction in ("UP", "DOWN"):
            values = grouped.get((service, direction), [])
            fallback = len(values) < min_service_direction_events
            source = values if not fallback else pooled.get(direction, [])
            if not source:
                raise ValueError(f"no TRAIN support for {service}/{direction}")
            params[f"{service}:{direction}"] = {
                "delay_seconds": float(statistics.median(source)),
                "support_count": len(values),
                "fit_source": "service_direction" if not fallback else "pooled_direction",
                "uncertainty_interval_seconds": [float(min(source)), float(max(source))],
            }
    return {"schema": "gd074-readiness-delay-profile-v1", "fit_split": "D1 TRAIN", "min_service_direction_events": min_service_direction_events, "params": params, "scientific_status": "CANDIDATE_NOT_PHYSICAL_ACK"}


def simulator_maps(profile: Mapping[str, object], *, default_drain_seconds: float = 5.0) -> tuple[dict[str, float], dict[str, float]]:
    """Return optional RequestQueueSimulator startup/drain maps."""
    params = profile.get("params", {})
    startup, drain = {}, {}
    for service in SERVICES:
        startup[service] = float(params[f"{service}:UP"]["delay_seconds"])
        drain[service] = float(params[f"{service}:DOWN"]["delay_seconds"])
    return startup, drain


def evaluate_valid(profile: Mapping[str, object], rows: Iterable[Mapping[str, object]]) -> dict:
    errors = []
    by_direction = defaultdict(list)
    by_service = defaultdict(list)
    for row in rows:
        key = f"{row['service']}:{row['direction']}"
        actual = float(row["available_interval_midpoint_seconds"])
        predicted = float(profile["params"][key]["delay_seconds"])
        error = abs(predicted - actual)
        item = {"service": row["service"], "direction": row["direction"], "predicted_seconds": predicted, "actual_interval_midpoint_seconds": actual, "absolute_error_seconds": error, "support_scope": "single_VALID_run"}
        errors.append(item); by_direction[row["direction"]].append(error); by_service[row["service"]].append(error)
    mae = statistics.mean(x["absolute_error_seconds"] for x in errors) if errors else None
    return {"schema": "gd074-readiness-delay-valid-evaluation-v1", "eval_split": "D1 VALID", "n_events": len(errors), "mae_seconds": mae, "by_direction_mae_seconds": {k: statistics.mean(v) for k, v in by_direction.items()}, "by_service_mae_seconds": {k: statistics.mean(v) for k, v in by_service.items()}, "events": errors, "limitations": ["VALID is one correlated run", "interval midpoint is not exact API or Pod readiness time", "no causal QoS benefit is identified", "joint interaction model is not fitted"]}

