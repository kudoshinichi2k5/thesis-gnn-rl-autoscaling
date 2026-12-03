"""Mechanistic queue and lifecycle guards for the Grey-box Twin.

No coefficient in this module is fitted from validation data.  Congestion is a
mass-balance state, not a fabricated latency or HTTP-error model.
"""
from __future__ import annotations

from math import isfinite


UNSUPPORTED = "UNSUPPORTED"


def queue_step(offered_rps, previous_backlog, capacity_rps, tick_seconds):
    """Advance independent fluid queues and expose congestion explicitly."""
    offered = tuple(float(value) for value in offered_rps)
    previous = tuple(float(value) for value in previous_backlog)
    capacity = tuple(float(value) for value in capacity_rps)
    if not offered or not (len(offered) == len(previous) == len(capacity)):
        raise ValueError("queue vectors must have the same non-zero length")
    tick = float(tick_seconds)
    if not isfinite(tick) or tick <= 0.0:
        raise ValueError("tick_seconds must be finite and positive")
    if not all(isfinite(value) and value >= 0.0 for value in offered + previous):
        raise ValueError("offered rate and backlog must be finite and non-negative")
    if not all(isfinite(value) and value > 0.0 for value in capacity):
        raise ValueError("capacity must be finite and positive")

    demand = tuple(
        arrival + backlog / tick
        for arrival, backlog in zip(offered, previous)
    )
    completed = tuple(min(required, cap) for required, cap in zip(demand, capacity))
    backlog = tuple(
        max(0.0, old + (arrival - done) * tick)
        for old, arrival, done in zip(previous, offered, completed)
    )
    residual = tuple(
        abs((old + arrival * tick) - (new + done * tick))
        for old, arrival, new, done in zip(previous, offered, backlog, completed)
    )
    congestion = tuple(
        max(0.0, required - cap) / cap
        for required, cap in zip(demand, capacity)
    )
    queue_pressure = tuple(
        new / (cap * tick) for new, cap in zip(backlog, capacity)
    )
    return {
        "demand_rps": demand,
        "completed_rps": completed,
        "backlog_next": backlog,
        "mass_balance_residual": residual,
        "congestion_ratio": congestion,
        "queue_pressure": queue_pressure,
    }


def validate_physical_joint_transition(
    *,
    current_physical_pods,
    startup_count,
    downscale_services,
    drain_supported_services,
    pod_budget,
):
    """Fail closed before mutation/RNG when drain or transient budget is unknown."""
    current = int(current_physical_pods)
    startups = int(startup_count)
    budget = int(pod_budget)
    if min(current, startups, budget) < 0:
        raise ValueError("pod counts and budget must be non-negative")
    unsupported = sorted(
        set(downscale_services) - set(drain_supported_services)
    )
    if unsupported:
        return {
            "allowed": False,
            "reason": "downscale_draining_unsupported",
            "unsupported_services": unsupported,
            "transient_physical_pods": current,
        }
    transient = current + startups
    if transient > budget:
        return {
            "allowed": False,
            "reason": "transient_physical_budget_exceeded",
            "unsupported_services": [],
            "transient_physical_pods": transient,
        }
    return {
        "allowed": True,
        "reason": "supported",
        "unsupported_services": [],
        "transient_physical_pods": transient,
    }

