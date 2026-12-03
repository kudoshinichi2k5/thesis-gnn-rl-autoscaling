"""Fail-closed lifecycle-aware readiness checks for simulator/controller tests."""


def validate_scale_action(action_time_sec: float, probe_initial_delay_sec: float = 60.0) -> None:
    """Legacy guard: validate a *lifecycle-relative* probe delay, not wall time."""
    if action_time_sec < 0 or probe_initial_delay_sec < 0:
        raise ValueError("times must be non-negative")
    if action_time_sec < probe_initial_delay_sec:
        raise ValueError("readiness-probe floor not satisfied")


def validate_lifecycle(*, action_time_sec: float, container_start_sec: float,
                       ready_sec: float | None, probe_initial_delay_sec: float = 60.0) -> None:
    """Check lifecycle ordering and the probe floor after container start.

    ``ready_sec`` may be None when readiness is censored; a single observed
    action-to-Ready value must never be treated as a fitted service delay.
    """
    values = (action_time_sec, container_start_sec, probe_initial_delay_sec)
    if any(v < 0 for v in values):
        raise ValueError("lifecycle times must be non-negative")
    if container_start_sec < action_time_sec:
        raise ValueError("container start precedes capacity action")
    if ready_sec is not None:
        if ready_sec < container_start_sec:
            raise ValueError("Ready precedes container start")
        if ready_sec - container_start_sec < probe_initial_delay_sec:
            raise ValueError("Ready precedes readiness-probe floor")
