"""Restricted, control-oriented simulator with no fabricated performance response.

The simulator advances explicitly supported Pod lifecycle and resource-accounting
state. It does not interpret observed throughput support as physical capacity and
does not predict latency, errors, or CPU consumption under counterfactual actions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Mapping


SERVICES = (
    "frontend",
    "adservice",
    "cartservice",
    "checkoutservice",
    "currencyservice",
    "emailservice",
    "paymentservice",
    "productcatalogservice",
    "recommendationservice",
    "redis-cart",
    "shippingservice",
)

CONTROLLED_SERVICES = (
    "frontend",
    "cartservice",
    "currencyservice",
    "productcatalogservice",
    "recommendationservice",
)

SERVICE_EDGES = (
    ("frontend", "productcatalogservice"),
    ("frontend", "currencyservice"),
    ("frontend", "cartservice"),
    ("frontend", "recommendationservice"),
    ("frontend", "shippingservice"),
    ("frontend", "checkoutservice"),
    ("frontend", "adservice"),
    ("recommendationservice", "productcatalogservice"),
    ("checkoutservice", "paymentservice"),
    ("checkoutservice", "productcatalogservice"),
    ("checkoutservice", "shippingservice"),
    ("checkoutservice", "emailservice"),
    ("checkoutservice", "currencyservice"),
    ("checkoutservice", "cartservice"),
    ("cartservice", "redis-cart"),
)

SERVICE_HOP_RATE_UNIT = "service_hop_request_starts_per_second"
FORECAST_RATE_UNIT = "sampled_server_spans_per_second"
MIN_STARTUP_EXECUTIONS = 3
WORKLOAD_RATE_UNITS = frozenset({
    SERVICE_HOP_RATE_UNIT,
    "sampled_server_spans_per_second",
})


class ContractError(ValueError):
    """Raised when an input does not satisfy the simulator contract."""


@dataclass(frozen=True)
class ServiceSpec:
    cpu_request_cores: float
    cpu_limit_cores: float

    def __post_init__(self) -> None:
        for name, value in (
            ("cpu_request_cores", self.cpu_request_cores),
            ("cpu_limit_cores", self.cpu_limit_cores),
        ):
            if isinstance(value, bool) or not math.isfinite(float(value)) or value <= 0:
                raise ContractError(f"{name} must be finite and positive")
        if self.cpu_request_cores > self.cpu_limit_cores:
            raise ContractError("CPU request cannot exceed CPU limit")


@dataclass
class ServiceState:
    desired: int
    ready: int
    starting_remaining_sec: list[float] = field(default_factory=list)
    terminating: int = 0

    @property
    def physical(self) -> int:
        return self.ready + len(self.starting_remaining_sec) + self.terminating


def _count(value: Any, label: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ContractError(f"{label} must be an integer >= {minimum}")
    return value


def _finite_nonnegative(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise ContractError(f"{label} must be finite and non-negative")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"{label} must be finite and non-negative") from exc
    if not math.isfinite(result) or result < 0:
        raise ContractError(f"{label} must be finite and non-negative")
    return result


def _validate_startup_support(support: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    if not isinstance(support, Mapping):
        raise ContractError("startup_support must be a mapping")
    normalized: dict[str, dict[str, Any]] = {}
    unknown = set(support) - set(CONTROLLED_SERVICES)
    if unknown:
        raise ContractError(f"startup_support has uncontrolled services: {sorted(unknown)}")
    for service, item in support.items():
        if service not in CONTROLLED_SERVICES or not isinstance(item, Mapping):
            raise ContractError(f"invalid startup support for {service}")
        upper = _finite_nonnegative(item.get("observed_upper_bound_sec"), f"{service} startup bound")
        observations = _count(item.get("observation_count"), f"{service} observation_count", 1)
        executions = _count(item.get("execution_count"), f"{service} execution_count", 1)
        evidence = item.get("evidence_role")
        if evidence != "D1_TRAIN":
            raise ContractError(f"{service} startup evidence must be D1_TRAIN")
        normalized[service] = {
            "observed_upper_bound_sec": upper,
            "observation_count": observations,
            "execution_count": executions,
            "evidence_role": evidence,
        }
    return normalized


class ControlOrientedSimulator:
    """Simulate supported lifecycle/resource transitions; performance stays explicit."""

    schema = "control-oriented-simulator-v1"

    def __init__(
        self,
        *,
        service_specs: Mapping[str, ServiceSpec],
        startup_support: Mapping[str, Mapping[str, Any]],
        initial_state: Mapping[str, Mapping[str, Any]],
        pod_budget: int = 17,
        max_controlled_replicas: int = 3,
        graph_edges: tuple[tuple[str, str], ...] = SERVICE_EDGES,
        min_startup_execution_count: int = MIN_STARTUP_EXECUTIONS,
        cooldown_ticks: int = 0,
    ) -> None:
        if set(service_specs) != set(SERVICES):
            raise ContractError("service_specs must define all eleven canonical services")
        if set(initial_state) != set(SERVICES):
            raise ContractError("initial_state must define all eleven canonical services")
        if tuple(tuple(edge) for edge in graph_edges) != SERVICE_EDGES:
            raise ContractError("graph_edges differ from the frozen service graph contract")
        self.pod_budget = _count(pod_budget, "pod_budget", 1)
        self.max_controlled_replicas = _count(
            max_controlled_replicas, "max_controlled_replicas", 1
        )
        self.min_startup_execution_count = _count(
            min_startup_execution_count, "min_startup_execution_count", 1
        )
        self.service_specs = dict(service_specs)
        self.startup_support = _validate_startup_support(startup_support)
        self.graph_edges = SERVICE_EDGES
        self.cooldown_duration_sec = 10 * _count(cooldown_ticks, "cooldown_ticks")
        self.cooldown_remaining_sec = {service: 0.0 for service in CONTROLLED_SERVICES}
        self.last_applied_delta = {service: 0 for service in CONTROLLED_SERVICES}
        self.time_sec = 0.0
        self.cumulative = {
            "pod_seconds": 0.0,
            "cpu_request_core_seconds": 0.0,
            "cpu_limit_core_seconds": 0.0,
        }
        self.state = {
            service: self._normalize_service_state(service, values)
            for service, values in initial_state.items()
        }
        self._validate_state()

    @staticmethod
    def _normalize_service_state(service: str, values: Mapping[str, Any]) -> ServiceState:
        if not isinstance(values, Mapping):
            raise ContractError(f"{service} initial state must be a mapping")
        required = {"desired", "ready", "starting_remaining_sec", "terminating"}
        if set(values) != required:
            raise ContractError(f"{service} initial state keys must be {sorted(required)}")
        starting_raw = values["starting_remaining_sec"]
        if not isinstance(starting_raw, list):
            raise ContractError(f"{service} starting_remaining_sec must be a list")
        starting = [
            _finite_nonnegative(value, f"{service} starting remaining time")
            for value in starting_raw
        ]
        state = ServiceState(
            desired=_count(values["desired"], f"{service} desired", 1),
            ready=_count(values["ready"], f"{service} ready"),
            starting_remaining_sec=starting,
            terminating=_count(values["terminating"], f"{service} terminating"),
        )
        if state.desired != state.ready + len(state.starting_remaining_sec):
            raise ContractError(
                f"{service} desired must equal ready plus starting replicas"
            )
        return state

    def _validate_state(self) -> None:
        physical = sum(state.physical for state in self.state.values())
        if physical > self.pod_budget:
            raise ContractError(
                f"initial physical Pods ({physical}) exceed budget ({self.pod_budget})"
            )
        for service in SERVICES:
            current = self.state[service]
            if service not in CONTROLLED_SERVICES and current.desired != 1:
                raise ContractError(f"non-controlled service {service} must remain at one replica")
            if service in CONTROLLED_SERVICES and current.desired > self.max_controlled_replicas:
                raise ContractError(
                    f"{service} desired replicas exceed max_controlled_replicas "
                    f"({self.max_controlled_replicas})"
                )

    def resource_ledger(self) -> dict[str, Any]:
        physical_by_service = {
            service: self.state[service].physical for service in SERVICES
        }
        cpu_requests = sum(
            physical_by_service[service] * self.service_specs[service].cpu_request_cores
            for service in SERVICES
        )
        cpu_limits = sum(
            physical_by_service[service] * self.service_specs[service].cpu_limit_cores
            for service in SERVICES
        )
        return {
            "physical_pods_by_service": physical_by_service,
            "physical_pods_total": sum(physical_by_service.values()),
            "ready_pods_by_service": {service: self.state[service].ready for service in SERVICES},
            "ready_pods_total": sum(self.state[service].ready for service in SERVICES),
            "cpu_request_cores": cpu_requests,
            "cpu_limit_cores": cpu_limits,
            "cpu_consumption": {
                "status": "UNSUPPORTED_COUNTERFACTUAL",
                "value_cores": None,
                "reason": "CPU usage is observed in factual telemetry but not identified under new actions.",
            },
            "cumulative": dict(self.cumulative),
        }

    def _normalize_workload(self, workload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(workload, Mapping):
            raise ContractError("workload must be a mapping")
        required = {"population_id", "rate_unit", "source", "service_rates_rps"}
        if set(workload) != required:
            raise ContractError(f"workload keys must be {sorted(required)}")
        if workload["rate_unit"] not in WORKLOAD_RATE_UNITS:
            raise ContractError(f"workload rate_unit must be one of {sorted(WORKLOAD_RATE_UNITS)}")
        population_id = workload["population_id"]
        if not isinstance(population_id, str) or not population_id.strip():
            raise ContractError("workload population_id must be a non-empty string")
        source = workload["source"]
        if not isinstance(source, str) or not source.strip():
            raise ContractError("workload source must be a non-empty string")
        rates = workload["service_rates_rps"]
        if not isinstance(rates, Mapping) or set(rates) != set(SERVICES):
            raise ContractError("service_rates_rps must explicitly contain all eleven services")
        return {
            "population_id": population_id,
            "rate_unit": workload["rate_unit"],
            "source": source,
            "service_rates_rps": {
                service: _finite_nonnegative(rates[service], f"{service} offered rate")
                for service in SERVICES
            },
            "graph_edges": [list(edge) for edge in self.graph_edges],
        }

    @staticmethod
    def _normalize_forecast(forecast: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if forecast is None:
            return None
        if not isinstance(forecast, Mapping) or set(forecast) != {
            "source",
            "rate_unit",
            "values_rps",
        }:
            raise ContractError("forecast requires source, rate_unit, and values_rps")
        if forecast["rate_unit"] != FORECAST_RATE_UNIT:
            raise ContractError(f"forecast rate_unit must be {FORECAST_RATE_UNIT}")
        if not isinstance(forecast["source"], str) or not forecast["source"].strip():
            raise ContractError("forecast source must be a non-empty string")
        values = forecast["values_rps"]
        if not isinstance(values, Mapping) or set(values) != set(SERVICES):
            raise ContractError("forecast values_rps must explicitly contain all services")
        return {
            "source": forecast["source"],
            "rate_unit": FORECAST_RATE_UNIT,
            "values_rps": {
                service: _finite_nonnegative(values[service], f"{service} forecast")
                for service in SERVICES
            },
            "used_for_transition": False,
            "conversion": "NONE_NATIVE_UNITS_RETAINED",
        }

    def _normalize_action(self, action: Mapping[str, Any] | None) -> dict[str, int]:
        if action is None:
            return {service: 0 for service in CONTROLLED_SERVICES}
        if not isinstance(action, Mapping) or set(action) - set(CONTROLLED_SERVICES):
            raise ContractError("action may contain only controlled services")
        normalized = {service: 0 for service in CONTROLLED_SERVICES}
        for service, delta in action.items():
            if isinstance(delta, bool) or not isinstance(delta, int) or delta not in (-1, 0, 1):
                raise ContractError(f"{service} action must be an integer in {{-1,0,1}}")
            normalized[service] = delta
        return normalized

    def _prepare_action(self, action: dict[str, int]) -> dict[str, Any]:
        nonzero = {service: delta for service, delta in action.items() if delta}
        if not nonzero:
            return {"status": "HOLD", "reason": "no replica change requested", "applied": {}}
        cooling = [service for service in nonzero if self.cooldown_remaining_sec[service] > 0]
        if cooling:
            return {
                "status": "BLOCKED",
                "reason": "replica cooldown has not elapsed",
                "blocked_services": sorted(cooling),
                "applied": {},
            }
        downs = [service for service, delta in nonzero.items() if delta < 0]
        if downs:
            return {
                "status": "BLOCKED",
                "reason": "traffic draining is unsupported; no downscale transition is simulated",
                "blocked_services": downs,
                "applied": {},
            }
        unsupported = [
            service for service in nonzero
            if service not in self.startup_support
            or self.startup_support[service]["execution_count"] < self.min_startup_execution_count
        ]
        if unsupported:
            return {
                "status": "BLOCKED",
                "reason": "insufficient independent TRAIN executions for startup support",
                "blocked_services": sorted(unsupported),
                "required_startup_execution_count": self.min_startup_execution_count,
                "applied": {},
            }
        at_limit = [
            service for service, delta in nonzero.items()
            if self.state[service].desired + delta > self.max_controlled_replicas
        ]
        if at_limit:
            return {
                "status": "BLOCKED",
                "reason": "controlled replica upper bound exceeded",
                "blocked_services": sorted(at_limit),
                "applied": {},
            }
        projected = sum(state.physical for state in self.state.values()) + len(nonzero)
        if projected > self.pod_budget:
            return {
                "status": "BLOCKED",
                "reason": "physical Pod budget exceeded during startup",
                "projected_physical_pods": projected,
                "pod_budget": self.pod_budget,
                "applied": {},
            }
        for service in nonzero:
            support = self.startup_support[service]
            self.state[service].desired += 1
            self.state[service].starting_remaining_sec.append(
                support["observed_upper_bound_sec"]
            )
        return {
            "status": "APPLIED",
            "reason": "bounded startup scenario based on observed D1 TRAIN upper bounds",
            "applied": dict(nonzero),
            "startup_evidence": {
                service: {
                    "observed_upper_bound_sec":
                        self.startup_support[service]["observed_upper_bound_sec"],
                    "observation_count": self.startup_support[service]["observation_count"],
                    "execution_count": self.startup_support[service]["execution_count"],
                    "interpretation": "observed upper bound, not an exact or population guarantee",
                }
                for service in nonzero
            },
        }

    def _advance(self, elapsed_sec: float) -> list[dict[str, Any]]:
        events = []
        for service in SERVICES:
            state = self.state[service]
            remaining = []
            became_ready = 0
            for timer in state.starting_remaining_sec:
                timer -= elapsed_sec
                if timer <= 0:
                    became_ready += 1
                else:
                    remaining.append(timer)
            if became_ready:
                state.ready += became_ready
                events.append({
                    "kind": "SIMULATED_READY_AT_OBSERVED_BOUND",
                    "service": service,
                    "replica_count": became_ready,
                    "observation_resolution_sec": elapsed_sec,
                    "timing_assumption": (
                        "deterministic scenario approximation using an observed "
                        "interval-censored first-Available bound; not a readiness guarantee"
                    ),
                })
            state.starting_remaining_sec = remaining
        self.time_sec += elapsed_sec
        return events

    def step(
        self,
        *,
        workload: Mapping[str, Any] | None,
        elapsed_sec: float,
        action: Mapping[str, Any] | None = None,
        forecast: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        duration = _finite_nonnegative(elapsed_sec, "elapsed_sec")
        if duration <= 0:
            raise ContractError("elapsed_sec must be positive")
        normalized_workload = None if workload is None else self._normalize_workload(workload)
        normalized_forecast = self._normalize_forecast(forecast)
        normalized_action = self._normalize_action(action)
        before = self.resource_ledger()
        action_result = self._prepare_action(normalized_action)
        applied = action_result["applied"]
        action_result["changes"] = len(applied)
        action_result["reversals"] = sum(
            self.last_applied_delta[service] * delta < 0
            for service, delta in applied.items()
        )
        action_result["blocked"] = (
            sum(delta != 0 for delta in normalized_action.values())
            if action_result["status"] == "BLOCKED" else 0
        )
        for service, delta in applied.items():
            self.last_applied_delta[service] = delta
            self.cooldown_remaining_sec[service] = self.cooldown_duration_sec
        after_action = self.resource_ledger()
        lifecycle_events = self._advance(duration)
        for service in CONTROLLED_SERVICES:
            self.cooldown_remaining_sec[service] = max(
                0.0, self.cooldown_remaining_sec[service] - duration
            )
        after = self.resource_ledger()
        if after["physical_pods_total"] > self.pod_budget:
            raise RuntimeError("internal invariant: physical Pod budget exceeded")
        self.cumulative["pod_seconds"] += after_action["physical_pods_total"] * duration
        self.cumulative["cpu_request_core_seconds"] += (
            after_action["cpu_request_cores"] * duration
        )
        self.cumulative["cpu_limit_core_seconds"] += (
            after_action["cpu_limit_cores"] * duration
        )
        after["cumulative"] = dict(self.cumulative)
        return {
            "schema": self.schema,
            "mode": "COUNTERFACTUAL_RESOURCE_LIFECYCLE_ONLY",
            "time_before_sec": self.time_sec - duration,
            "time_after_sec": self.time_sec,
            "workload": normalized_workload,
            "action_requested": normalized_action,
            "action_result": action_result,
            "action_history": {
                "last_applied_delta": dict(self.last_applied_delta),
                "cooldown_remaining_sec": dict(self.cooldown_remaining_sec),
                "cooldown_ticks": {
                    service: math.ceil(seconds / 10)
                    for service, seconds in self.cooldown_remaining_sec.items()
                },
                "cooldown_configured_ticks": self.cooldown_duration_sec // 10,
                "blocked_count_semantics": "all nonzero dimensions rejected by atomic action",
            },
            "lifecycle_events": lifecycle_events,
            "state": {
                service: {
                    "desired": state.desired,
                    "ready": state.ready,
                    "starting": len(state.starting_remaining_sec),
                    "starting_remaining_sec": list(state.starting_remaining_sec),
                    "terminating": state.terminating,
                    "physical": state.physical,
                }
                for service, state in self.state.items()
            },
            "resources_before": before,
            "resources_after_action": after_action,
            "resources_after_elapsed": after,
            "performance": {
                "status": "UNSUPPORTED",
                "client_operation_p95_ms": None,
                "server_span_p95_ms": None,
                "error_rate": None,
                "reason": (
                    "No action-conditioned latency/error response is identified; "
                    "observed throughput support is not physical capacity."
                ),
            },
            "forecast": normalized_forecast,
        }


def replay_factual(record: Mapping[str, Any]) -> dict[str, Any]:
    """Return one historical observation without applying a counterfactual action."""
    if not isinstance(record, Mapping) or set(record) != {"record_id", "observations"}:
        raise ContractError("factual replay requires record_id and observations only")
    record_id = record["record_id"]
    if not isinstance(record_id, str) or not record_id.strip():
        raise ContractError("factual record_id must be a non-empty string")
    if not isinstance(record["observations"], Mapping):
        raise ContractError("factual observations must be a mapping")
    return {
        "schema": ControlOrientedSimulator.schema,
        "mode": "FACTUAL_REPLAY_ONLY",
        "record_id": record_id,
        "observations": dict(record["observations"]),
        "counterfactual_action_applied": False,
    }
