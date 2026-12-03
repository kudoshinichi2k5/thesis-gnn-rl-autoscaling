"""Fail-closed, read-only shadow admission for the frozen CPU forecaster."""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any


MODEL_COMMON = Path(__file__).resolve().parents[1] / "modeling-common"
if str(MODEL_COMMON) not in sys.path:
    sys.path.insert(0, str(MODEL_COMMON))

from forecast_data import SERVICES  # noqa: E402
from comparison_baselines import SCOPES, sizing_recommendation  # noqa: E402
from predictive_sizing import recommend_replicas  # noqa: E402


SCHEMA = "shadow-inventory-snapshot-v2"
CONTROLLED = (
    "frontend",
    "cartservice",
    "currencyservice",
    "productcatalogservice",
    "recommendationservice",
)
APPROVED_CHECKPOINT_SHA256 = (
    "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c"
)
TIMESTAMP_KEYS = (
    "inventory",
    "forecast",
    "cpu_request",
    "cpu_throttle",
    "cooldown",
)
INVENTORY_FIELDS = ("desired", "ready", "physical", "pending", "terminating")
MAX_TOTAL_PHYSICAL_PODS = 17


def _hold(reason: str, observed_at: Any = None) -> dict[str, Any]:
    return {
        "schema": "read-only-shadow-decision-v1",
        "mode": "SHADOW",
        "action": "HOLD",
        "reason": reason,
        "observed_at_epoch": observed_at,
        "mutates_cluster": False,
        "action_disposition": "NO_ACTION",
    }


def _is_finite_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _exact_finite_map(value: Any, keys: tuple[str, ...]) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == set(keys)
        and all(_is_finite_number(item) for item in value.values())
    )


def bind_verified_forecast(
    snapshot: dict[str, Any],
    inference_result: dict[str, Any],
) -> dict[str, Any]:
    """Bind the serving output to a fresh inventory snapshot without mutating either."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA:
        raise ValueError("inventory snapshot schema is invalid")
    if not isinstance(inference_result, dict) or (
        inference_result.get("schema") != "gatgru-shadow-serving-v1"
        or inference_result.get("mode") != "SHADOW"
        or inference_result.get("mutates_cluster") is not False
        or inference_result.get("checkpoint_sha256") != APPROVED_CHECKPOINT_SHA256
    ):
        raise ValueError("forecast result is not from the approved read-only serving boundary")
    horizons = inference_result.get("forecast_horizon_sec")
    if not isinstance(horizons, list) or 60 not in horizons:
        raise ValueError("forecast result lacks the required +60-second horizon")
    computed_at = inference_result.get("inference_computed_at_epoch")
    observed_at = inference_result.get("observed_at_epoch")
    age = inference_result.get("observation_age_sec")
    if (
        not _is_finite_number(computed_at)
        or not _is_finite_number(observed_at)
        or not _is_finite_number(age)
        or age < 0
        or age > 20
        or computed_at < observed_at
        or not math.isclose(computed_at - observed_at, age, rel_tol=0.0, abs_tol=0.01)
    ):
        raise ValueError("forecast result has invalid as-of or computation timing")
    forecasts = inference_result.get("forecasts")
    sixty_second = forecasts.get(60) if isinstance(forecasts, dict) else None
    if sixty_second is None and isinstance(forecasts, dict):
        sixty_second = forecasts.get("60")
    cpu_cores = sixty_second.get("cpu_cores") if isinstance(sixty_second, dict) else None
    if not _exact_finite_map(cpu_cores, tuple(SERVICES)):
        raise ValueError("forecast result does not contain all checkpoint services")
    if any(float(value) < 0 for value in cpu_cores.values()):
        raise ValueError("forecast result contains negative projected CPU")

    timestamps = snapshot.get("telemetry_observed_at_epoch")
    if not isinstance(timestamps, dict) or set(timestamps) != set(TIMESTAMP_KEYS):
        raise ValueError("inventory snapshot must contain every telemetry timestamp")
    copied = dict(snapshot)
    copied["telemetry_observed_at_epoch"] = dict(timestamps)
    copied["telemetry_observed_at_epoch"]["forecast"] = float(computed_at)
    copied["forecast_observed_at_epoch"] = float(observed_at)
    copied["checkpoint_sha256"] = inference_result["checkpoint_sha256"]
    copied["forecast_horizon_sec"] = 60
    copied["forecast_cpu_cores"] = {
        service: float(cpu_cores[service]) for service in CONTROLLED
    }
    return copied


def _check_snapshot(snapshot: Any, *, now: float, max_age_sec: float) -> str | None:
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA:
        return "INVALID_OR_UNSUPPORTED_SNAPSHOT_SCHEMA"
    timestamps = snapshot.get("telemetry_observed_at_epoch")
    if not isinstance(timestamps, dict) or set(timestamps) != set(TIMESTAMP_KEYS):
        return "MISSING_TELEMETRY_TIMESTAMPS"
    for key in TIMESTAMP_KEYS:
        value = timestamps[key]
        if not _is_finite_number(value):
            return "INVALID_TELEMETRY_TIMESTAMP"
        age = now - float(value)
        if age < 0:
            return "FUTURE_TELEMETRY_TIMESTAMP"
        if age > max_age_sec:
            return "STALE_" + key.upper() + "_TELEMETRY"

    observed_at = snapshot.get("forecast_observed_at_epoch")
    if not _is_finite_number(observed_at):
        return "INVALID_FORECAST_OBSERVATION_TIMESTAMP"
    if observed_at > timestamps["forecast"]:
        return "FORECAST_OBSERVATION_AFTER_COMPUTATION"
    if now - observed_at > max_age_sec:
        return "STALE_FORECAST_OBSERVATION"

    if snapshot.get("forecast_horizon_sec") != 60:
        return "UNSUPPORTED_FORECAST_HORIZON"
    if snapshot.get("checkpoint_sha256") != APPROVED_CHECKPOINT_SHA256:
        return "UNAPPROVED_CHECKPOINT"
    if snapshot.get("cpu_population_mapping_verified") is not True:
        return "CPU_POPULATION_MAPPING_UNVERIFIED"

    inventory = {}
    for field in INVENTORY_FIELDS:
        values = snapshot.get(field)
        if not isinstance(values, dict) or set(values) != set(SERVICES):
            return "INCOMPLETE_" + field.upper() + "_INVENTORY"
        if any(type(value) is not int or value < 0 for value in values.values()):
            return "INVALID_" + field.upper() + "_INVENTORY"
        inventory[field] = values

    for service in SERVICES:
        desired = inventory["desired"][service]
        ready = inventory["ready"][service]
        physical = inventory["physical"][service]
        pending = inventory["pending"][service]
        terminating = inventory["terminating"][service]
        if desired != ready + pending or physical != ready + pending + terminating:
            return "INCONSISTENT_" + service.upper() + "_INVENTORY"
        if pending or terminating or desired != ready or ready != physical:
            return "POD_TRANSITION_IN_PROGRESS"
        if service in CONTROLLED and not 1 <= desired <= 3:
            return "CONTROLLED_REPLICA_BOUND_EXCEEDED"

    for field in ("desired", "ready", "physical"):
        if sum(inventory[field].values()) > MAX_TOTAL_PHYSICAL_PODS:
            return "CURRENT_PHYSICAL_BUDGET_EXCEEDED"
    if any(
        inventory[field]["redis-cart"] != 1
        for field in ("desired", "ready", "physical")
    ):
        return "REDIS_CART_MUST_REMAIN_FIXED_AT_ONE"

    forecasts = snapshot.get("forecast_cpu_cores")
    requests = snapshot.get("cpu_request_cores")
    throttling = snapshot.get("cpu_throttle_ratio")
    cooldown = snapshot.get("cooldown_ticks")
    if not _exact_finite_map(forecasts, CONTROLLED):
        return "INCOMPLETE_OR_INVALID_CPU_FORECAST"
    if not _exact_finite_map(requests, CONTROLLED):
        return "INCOMPLETE_OR_INVALID_CPU_REQUESTS"
    if not _exact_finite_map(throttling, CONTROLLED):
        return "INCOMPLETE_OR_INVALID_THROTTLING"
    if (
        not isinstance(cooldown, dict)
        or set(cooldown) != set(CONTROLLED)
        or any(type(value) is not int or value < 0 for value in cooldown.values())
    ):
        return "INCOMPLETE_OR_INVALID_COOLDOWN"
    if any(float(value) < 0 for value in forecasts.values()):
        return "NEGATIVE_CPU_FORECAST"
    if any(float(value) <= 0 for value in requests.values()):
        return "INVALID_CPU_REQUEST"
    if any(not 0 <= float(value) <= 1 for value in throttling.values()):
        return "INVALID_THROTTLING_RATIO"
    return None


def validate_proposal(
    proposal: dict[str, Any],
    *,
    desired: dict[str, int],
    physical: dict[str, int],
    max_total_physical_pods: int = MAX_TOTAL_PHYSICAL_PODS,
    max_replicas: int = 3,
) -> tuple[bool, str]:
    """Reject anything beyond one supported, one-step scale-up recommendation."""
    if proposal.get("mutates_cluster") is not False:
        return False, "MUTATING_PROPOSAL"
    if proposal.get("action") == "HOLD":
        return True, "NO_RECOMMENDATION"
    if proposal.get("action") != "RECOMMEND":
        return False, "UNKNOWN_PROPOSAL_ACTION"
    proposed = proposal.get("proposed_replicas")
    if not isinstance(proposed, dict) or set(proposed) != set(CONTROLLED):
        return False, "INVALID_PROPOSED_REPLICA_VECTOR"
    deltas = []
    for service in CONTROLLED:
        target = proposed[service]
        current = desired[service]
        if type(target) is not int or not 1 <= target <= 3:
            return False, "INVALID_TARGET_REPLICAS"
        delta = target - current
        if delta and target > max_replicas:
            return False, "INVALID_TARGET_REPLICAS"
        if delta not in (0, 1):
            return False, "UNSUPPORTED_ACTION_STEP_OR_DOWNSCALE"
        if delta:
            deltas.append(delta)
    if len(deltas) != 1:
        return False, "UNSUPPORTED_JOINT_ACTION"
    projected_physical = sum(physical.values()) + 1
    projected_desired = sum(desired.values()) + 1
    if max(projected_physical, projected_desired) > max_total_physical_pods:
        return False, "PHYSICAL_BUDGET_WOULD_BE_EXCEEDED"
    if proposal.get("projected_physical_pods_including_redis") != projected_physical:
        return False, "PROJECTION_BUDGET_MISMATCH"
    return True, "ONE_STEP_SCALE_UP_DISPLAY_ONLY"


def recommend(
    snapshot: dict[str, Any],
    now: float | None = None,
    max_age_sec: float = 20.0,
    *,
    scope: str | None = None,
    max_replicas: int = 3,
) -> dict[str, Any]:
    if scope is not None and scope not in SCOPES:
        raise ValueError("invalid controlled scope")
    if type(max_replicas) is not int or not 1 <= max_replicas <= 3:
        raise ValueError("invalid controlled replica bound")
    now_epoch = time.time() if now is None else float(now)
    if not math.isfinite(now_epoch) or not _is_finite_number(max_age_sec) or max_age_sec < 0:
        return _hold("INVALID_CLOCK_OR_FRESHNESS_BOUND")
    reason = _check_snapshot(snapshot, now=now_epoch, max_age_sec=float(max_age_sec))
    if reason is not None:
        return _hold(reason)

    desired = snapshot["desired"]
    physical = snapshot["physical"]
    original_replicas = dict(desired)
    services = CONTROLLED if scope is None else SCOPES[scope]
    if any(desired[s] > max_replicas for s in services):
        return _hold("CONTROLLED_REPLICA_BOUND_EXCEEDED",
                     snapshot["telemetry_observed_at_epoch"]["inventory"])
    inputs = dict(
        cpu_request_cores={s: snapshot["cpu_request_cores"][s] for s in services},
        desired=desired,
        ready=snapshot["ready"],
        physical=physical,
        pending=snapshot["pending"],
        terminating=snapshot["terminating"],
        cooldown={s: snapshot["cooldown_ticks"][s] for s in services},
        cpu_population_mapping_verified=True,
        cpu_throttle_ratio={s: snapshot["cpu_throttle_ratio"][s] for s in services},
        max_total_including_redis=MAX_TOTAL_PHYSICAL_PODS,
        max_replicas=max_replicas,
        drain_supported_services=(),
    )
    cpu = {s: snapshot["forecast_cpu_cores"][s] for s in services}
    if scope is None:
        proposal = recommend_replicas(forecast_cpu_cores=cpu, controlled_services=services, **inputs)
    else:
        proposal = sizing_recommendation(variant="predictive", scope=scope, cpu_cores=cpu, **inputs)
        if proposal.get("action") == "RECOMMEND":
            proposal["proposed_replicas"] = {
                service: proposal["proposed_replicas"].get(service, desired[service])
                for service in CONTROLLED
            }
    accepted, disposition = validate_proposal(
        proposal,
        desired=desired,
        physical=physical,
        max_total_physical_pods=MAX_TOTAL_PHYSICAL_PODS,
        max_replicas=max_replicas,
    )
    rollback_contract = {
        "live_rollback_enabled": False,
        "cluster_mutation_performed": False,
        "baseline_desired_replicas": original_replicas,
        "verification": (
            "Compare a fresh complete inventory to baseline; do not restore until "
            "the remote workload is confirmed stopped."
        ),
    }
    if not accepted:
        result = _hold("PROPOSAL_REJECTED_" + disposition, snapshot["telemetry_observed_at_epoch"]["inventory"])
        result.update(
            rejected_proposal=proposal,
            action_disposition="REJECTED",
            rollback_contract=rollback_contract,
        )
        return result
    result = dict(proposal)
    result.update(
        schema="read-only-shadow-decision-v1",
        observed_at_epoch=snapshot["telemetry_observed_at_epoch"]["inventory"],
        action_disposition="DISPLAY_ONLY",
        rejection_contract={
            "status": disposition,
            "joint_actions_allowed": False,
            "downscales_allowed": False,
            "cluster_mutation_allowed": False,
        },
        rollback_contract=rollback_contract,
    )
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--now", type=float)
    parser.add_argument("--max-age-sec", type=float, default=20.0)
    parser.add_argument("--scope", choices=tuple(SCOPES))
    parser.add_argument("--max-replicas", type=int, default=3)
    args = parser.parse_args(argv)
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    print(
        json.dumps(
            recommend(snapshot, now=args.now, max_age_sec=args.max_age_sec, scope=args.scope,
                      max_replicas=args.max_replicas),
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
