"""Guarded scheduling core; not a live entry point or an authorization to scale."""
from __future__ import annotations

import math
import re
import time
from typing import Any, Callable


ARMS = {
    "HOLD_1": (1, 1),
    "UP_1_TO_2": (1, 2),
    "HOLD_2": (2, 2),
    "DOWN_2_TO_1": (2, 1),
}
CONTROLLED = frozenset({
    "frontend", "cartservice", "currencyservice", "productcatalogservice",
    "recommendationservice",
})


def _check_inventory(inventory: dict, snapshot: dict, service: str, expected: int) -> None:
    deployments = inventory.get("deployments")
    baseline = snapshot.get("deployments")
    if not isinstance(deployments, dict) or not isinstance(baseline, dict) or set(deployments) != set(baseline):
        raise RuntimeError("deployment inventory changed or is incomplete")
    if len(deployments) < 11 or "redis-cart" not in deployments:
        raise RuntimeError("namespace inventory lacks canonical deployments")
    if inventory.get("hpa_count") != 0 or inventory.get("competing_scalers") != []:
        raise RuntimeError("competing scaler detected")
    physical = 0
    for name, old in baseline.items():
        item = deployments[name]
        for field in ("uid", "template_sha256", "ownership_sha256"):
            if not old.get(field) or item.get(field) != old[field]:
                raise RuntimeError(f"deployment identity changed: {name}")
        desired = expected if name == service else old["desired"]
        if item.get("desired") != desired:
            raise RuntimeError(f"unexpected desired replicas: {name}")
        count = item.get("physical")
        if type(count) is not int or count < 0:
            raise RuntimeError(f"invalid physical inventory: {name}")
        if any(type(item.get(field)) is not int or item[field] < 0
               for field in ("ready", "pending", "terminating")):
            raise RuntimeError(f"invalid Pod state: {name}")
        if item["ready"] + item["terminating"] > count or item["pending"] > count - item["terminating"]:
            raise RuntimeError(f"inconsistent Pod state: {name}")
        physical += count
        if name != service and (item.get("pending") or item.get("terminating")
                                or item.get("ready") != desired or count != desired):
            raise RuntimeError(f"background deployment changed: {name}")
    if deployments["redis-cart"]["desired"] != 1:
        raise RuntimeError("Redis must remain at one replica")
    if inventory.get("physical_total") != physical or physical > 17:
        raise RuntimeError("physical Pod budget exceeded or inconsistent")


def capture(
    *,
    process: Any,
    marker: dict,
    registration: dict,
    snapshot: dict,
    inspect: Callable[[], tuple[dict, dict]],
    validate_physical: Callable[[dict, dict], int],
    check_health: Callable[[], dict],
    apply_scale: Callable[[str, int, dict], dict],
    emit: Callable[[dict], None],
    clock_measurement: tuple[float, float, float],
    remote_alive: Callable[[], bool],
    clock: Callable[[], float] = time.time,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Track one driver without launching it; caller must stop/verify before restoration.

    Live admission, lock ownership, remote process identity, clock bounds, stop,
    restoration, and durable output are deliberately not implemented here.
    """
    service = registration["service"]
    arm = registration["arm"]
    if service not in CONTROLLED or arm not in ARMS:
        raise ValueError("unregistered service or intervention arm")
    initial, target = ARMS[arm]
    duration = float(registration["duration_sec"])
    planned = float(registration["planned_sec"])
    poll = float(registration["poll_sec"])
    lateness = float(registration["max_lateness_sec"])
    max_age = float(registration["max_observation_age_sec"])
    if not all(math.isfinite(x) for x in (duration, planned, poll, lateness, max_age)):
        raise ValueError("timing must be finite")
    if not 0 < planned < duration or poll <= 0 or lateness < 0 or max_age <= 0:
        raise ValueError("invalid intervention timing")
    trace = registration["trace_identity"]
    if not isinstance(trace, str) or not re.fullmatch(r"[0-9a-f]{64}", trace):
        raise ValueError("missing registered trace identity")
    if (marker.get("trace_sha256") != trace or marker.get("seed") != registration["seed"]
            or marker.get("scenario") != registration["scenario"]):
        raise RuntimeError("driver trace identity mismatch")
    origin = float(marker["trace_start_epoch"])
    bound, offset, uncertainty = clock_measurement
    max_clock_error = float(registration["max_clock_error_sec"])
    if (not all(math.isfinite(x) for x in (origin, bound, offset, uncertainty, max_clock_error))
            or bound < 0 or uncertainty < 0 or max_clock_error < 0
            or bound < abs(offset) + uncertainty or bound > max_clock_error):
        raise ValueError("invalid or excessive clock error bound")
    wall_origin = clock()
    mono_origin = monotonic()
    if not math.isfinite(wall_origin) or not math.isfinite(mono_origin):
        raise ValueError("invalid trace clock")
    initial_elapsed = wall_origin + offset - origin
    if initial_elapsed < 0:
        raise RuntimeError("driver trace starts in the future")

    def elapsed():
        monotonic_delta = monotonic() - mono_origin
        if abs(clock() - wall_origin - monotonic_delta) > max_clock_error - bound:
            raise RuntimeError("local clock changed beyond the registered error bound")
        return initial_elapsed + monotonic_delta

    def observe(expected_replicas):
        inventory, lifecycle = inspect()
        if validate_physical(inventory, lifecycle) != inventory.get("physical_total"):
            raise RuntimeError("physical inventory validation is incomplete")
        _check_inventory(inventory, snapshot, service, expected_replicas)
        for value in (inventory.get("observed_epoch"), lifecycle.get("observed_epoch")):
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or not 0 <= clock() - value <= max_age):
                raise RuntimeError("missing, future or stale observation")
        return inventory, lifecycle

    expected = initial
    acted = False
    desired_verified = False
    next_poll = monotonic()
    previous_health_sequence = None
    emit({"kind": "DRIVER_STARTED", "origin": origin, "arm": arm, "planned_sec": planned,
          "clock_error_bound_sec": bound, "clock_offset_sec": offset,
          "clock_uncertainty_sec": uncertainty})
    try:
        while elapsed() < duration:
            if process.poll() is not None or remote_alive() is not True:
                raise RuntimeError("workload process lost before period end")
            inventory, lifecycle = observe(expected)
            focal = inventory["deployments"][service]
            if not acted and (focal.get("ready") != initial or focal["physical"] != initial
                              or focal.get("pending") or focal.get("terminating")):
                raise RuntimeError("pretreatment focal inventory is not stable")
            health = check_health()
            if not isinstance(health, dict) or health.get("status") != "PASS":
                evidence = {
                    "kind": "HEALTH_FAILED",
                    "epoch": clock(),
                    "category": health.get("category", "INVALID_HEALTH_RESULT")
                    if isinstance(health, dict) else "INVALID_HEALTH_RESULT",
                    "reason": health.get("reason", "invalid health result")
                    if isinstance(health, dict) else "health callback returned non-object",
                    "health": health,
                }
                emit(evidence)
                raise RuntimeError(
                    f"online health check did not pass: {evidence['category']}: "
                    f"{evidence['reason']}"
                )
            sequence = health.get("sequence")
            if sequence is not None:
                if (isinstance(sequence, bool) or not isinstance(sequence, int)
                        or sequence < 1 or (previous_health_sequence is not None
                                            and sequence < previous_health_sequence)):
                    emit({"kind": "HEALTH_FAILED", "epoch": clock(),
                          "category": "INSTRUMENTATION_FAILURE",
                          "reason": "health sample sequence regressed or is invalid",
                          "health": health, "previous_sequence": previous_health_sequence})
                    raise RuntimeError("health sample sequence regressed or is invalid")
                previous_health_sequence = sequence
            for value in (health.get("observed_epoch"),):
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or not 0 <= clock() - value <= max_age):
                    raise RuntimeError("missing, future or stale observation")
            emit({"kind": "INVENTORY", "epoch": clock(), "inventory": inventory,
                  "lifecycle": lifecycle, "health": health})
            if acted and target != initial and not desired_verified:
                emit({"kind": "ACTION_DESIRED_OBSERVED", "epoch": clock(),
                      "service": service, "desired": expected})
                desired_verified = True
            current_elapsed = elapsed()
            if not acted and current_elapsed >= planned:
                # The inventory used for the optimistic scale precondition must
                # be refreshed after the potentially slow health checks.
                inventory, lifecycle = observe(expected)
                focal = inventory["deployments"][service]
                if (focal.get("ready") != initial or focal["physical"] != initial
                        or focal.get("pending") or focal.get("terminating")):
                    raise RuntimeError("pretreatment focal inventory is not stable")
                current_elapsed = elapsed()
                if current_elapsed - planned > lateness or current_elapsed >= duration:
                    raise RuntimeError("missed intervention deadline")
                if process.poll() is not None or remote_alive() is not True:
                    raise RuntimeError("workload process lost during intervention")
                if (elapsed() - planned > lateness or elapsed() >= duration
                        or clock() - inventory["observed_epoch"] > max_age
                        or clock() - lifecycle["observed_epoch"] > max_age):
                    raise RuntimeError("intervention preconditions expired")
                if target > initial and inventory["physical_total"] + 1 > 17:
                    raise RuntimeError("scale-up would exceed physical Pod budget")
                emit({"kind": "ACTION_REQUESTED", "epoch": clock(), "service": service,
                      "from": initial, "to": target, "planned_sec": planned})
                if target == initial:
                    evidence = {"status": "HOLD"}
                else:
                    evidence = apply_scale(service, target, inventory["deployments"][service])
                    if not isinstance(evidence, dict) or evidence.get("status") != "ACCEPTED":
                        raise RuntimeError("scale command rejected or unconfirmed")
                emit({"kind": "ACTION_COMMAND_ACCEPTED" if target != initial else "ACTION_HOLD",
                      "epoch": clock(), "evidence": evidence})
                expected = target
                acted = True
                if process.poll() is not None or remote_alive() is not True:
                    raise RuntimeError("workload process lost during intervention")
            next_poll += poll
            remaining = duration - elapsed()
            if not acted:
                remaining = min(remaining, planned - elapsed())
            wait = min(max(0.0, next_poll - monotonic()), max(0.0, remaining))
            if wait > 0:
                sleep(wait)
        if not acted:
            raise RuntimeError("intervention boundary not reached")
        if target != initial and not desired_verified:
            raise RuntimeError("no fresh observation of the requested desired replicas")
        emit({"kind": "WINDOW_COMPLETED", "epoch": clock()})
    except BaseException as exc:
        emit({
            "kind": "FAILED", "epoch": clock(),
            "error_type": type(exc).__name__, "error": repr(exc),
            "traceback": __import__("traceback").format_exc(),
        })
        raise
