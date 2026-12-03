import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "load-testing"))
from continuous_capture import capture  # noqa: E402


def fixture(arm="UP_1_TO_2", total=11):
    names = ["frontend", "cartservice", "currencyservice", "productcatalogservice",
             "recommendationservice", "redis-cart", "adservice", "checkoutservice",
             "emailservice", "paymentservice", "shippingservice"]
    initial = 2 if arm in ("HOLD_2", "DOWN_2_TO_1") else 1
    states = {
        name: {"uid": name, "template_sha256": name, "ownership_sha256": name,
               "resource_version": "1", "desired": initial if name == "frontend" else 1,
               "ready": initial if name == "frontend" else 1,
               "physical": initial if name == "frontend" else 1,
               "pending": 0, "terminating": 0}
        for name in names
    }
    extra = max(0, total - sum(item["physical"] for item in states.values()))
    for field in ("desired", "ready", "physical"):
        states["adservice"][field] += extra
    inventory = {"deployments": states, "physical_total": sum(x["physical"] for x in states.values()),
                 "hpa_count": 0, "competing_scalers": []}
    registration = {"service": "frontend", "arm": arm, "scenario": "mmpp", "seed": 7,
                    "trace_identity": "a" * 64, "duration_sec": 6, "planned_sec": 2,
                    "poll_sec": 1, "max_lateness_sec": 0.1, "max_observation_age_sec": 3,
                    "max_clock_error_sec": 0.1}
    marker = {"trace_start_epoch": 1000, "scenario": "mmpp", "seed": 7,
              "trace_sha256": "a" * 64}
    return inventory, registration, marker


def run_capture(arm="UP_1_TO_2", total=11, health=None, action=None, lost_at=999,
                remote_alive=None, wall_jump=0, mutate_on_inspect=None):
    inv, registration, marker = fixture(arm, total)
    original = copy.deepcopy(inv)
    clock = [1000.0]
    wall = [1000.0]
    journal, actions = [], []
    inspections = [0]

    class Process:
        def poll(self):
            return None if clock[0] < 1000 + lost_at else 1

    def apply(service, target, deployment):
        actions.append((clock[0], service, target))
        if action:
            return action(service, target, deployment)
        old = inv["deployments"][service]
        old["desired"] = target
        if target > old["ready"]:
            old["pending"] = 1
            old["physical"] += 1
            inv["physical_total"] += 1
        else:
            old["terminating"] = 1
            old["ready"] -= 1
        return {"status": "ACCEPTED"}

    def sleep(seconds):
        clock[0] += seconds
        wall[0] += seconds
        if clock[0] == 1001:
            wall[0] += wall_jump

    def inspect():
        inspections[0] += 1
        if mutate_on_inspect:
            mutate_on_inspect(inspections[0], inv)
        current = copy.deepcopy(inv)
        current["observed_epoch"] = wall[0]
        return current, {"pods": [], "observed_epoch": wall[0]}

    capture(
        process=Process(), marker=marker, registration=registration, snapshot=original,
        inspect=inspect,
        validate_physical=lambda inventory, lifecycle: inventory["physical_total"],
        check_health=health or (lambda: {"status": "PASS", "observed_epoch": wall[0]}),
        apply_scale=apply,
        emit=lambda entry: journal.append(copy.deepcopy(entry)),
        clock_measurement=(0, 0, 0), remote_alive=remote_alive or (lambda: True),
        clock=lambda: wall[0], monotonic=lambda: clock[0], sleep=sleep,
    )
    return actions, journal


def test_scale_occurs_with_driver_active_without_waiting_for_ready():
    actions, journal = run_capture()
    assert actions == [(1002, "frontend", 2)]
    assert any(e["kind"] == "INVENTORY" and e["epoch"] > 1002
               and e["inventory"]["deployments"]["frontend"]["pending"] == 1 for e in journal)
    assert any(e["kind"] == "ACTION_DESIRED_OBSERVED" for e in journal)
    assert journal[-1]["kind"] == "WINDOW_COMPLETED"


def test_hold_does_not_scale_and_downscale_is_recorded():
    actions, journal = run_capture("HOLD_1")
    assert actions == []
    assert any(e["kind"] == "ACTION_HOLD" and e["evidence"]["status"] == "HOLD"
               for e in journal)
    actions, _ = run_capture("DOWN_2_TO_1")
    assert actions == [(1002, "frontend", 1)]


def test_budget_stale_health_failure_and_process_loss_fail_closed():
    with pytest.raises(RuntimeError, match="physical Pod budget"):
        run_capture(total=17)
    with pytest.raises(RuntimeError, match="stale"):
        run_capture(health=lambda: (_ for _ in ()).throw(RuntimeError("stale telemetry")))
    with pytest.raises(RuntimeError, match="stale observation"):
        run_capture(health=lambda: {"status": "PASS", "observed_epoch": 0})
    with pytest.raises(RuntimeError, match="did not pass"):
        run_capture(health=lambda: {"status": "UNKNOWN", "observed_epoch": 1000})
    with pytest.raises(RuntimeError, match="workload process lost"):
        run_capture(lost_at=1)
    with pytest.raises(RuntimeError, match="workload process lost"):
        run_capture(lost_at=3)
    with pytest.raises(RuntimeError, match="rejected"):
        run_capture(action=lambda *args: {"status": "REJECTED"})
    with pytest.raises(RuntimeError, match="API error"):
        run_capture(action=lambda *args: (_ for _ in ()).throw(RuntimeError("API error")))


def test_remote_identity_loss_and_clock_jump_stop_before_scaling():
    with pytest.raises(RuntimeError, match="workload process lost"):
        run_capture(remote_alive=lambda: False)
    with pytest.raises(RuntimeError, match="clock changed"):
        run_capture(wall_jump=1)


def test_health_sequence_regression_aborts():
    sequence = iter((2, 1))
    with pytest.raises(RuntimeError, match="sequence regressed"):
        run_capture(health=lambda: {"status": "PASS", "observed_epoch": 1000,
                                    "sequence": next(sequence)})


def test_immediate_pre_action_inventory_is_rechecked():
    def mutate(count, inventory):
        if count == 4:
            inventory["deployments"]["adservice"]["desired"] += 1

    with pytest.raises(RuntimeError, match="unexpected desired replicas"):
        run_capture(mutate_on_inspect=mutate)


def test_shared_preflight_reads_registry_from_repository():
    spec = importlib.util.spec_from_file_location(
        "instrumentation_smoke", ROOT / "load-testing" / "instrumentation_smoke.py"
    )
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)
    observed = []

    def read_registry(path):
        observed.append(path)
        return json.loads(path.read_text(encoding="utf-8"))

    probe = SimpleNamespace(probe_new_pilot_dependencies=lambda *_: {
        key: {"status": "PASS"}
        for key in ("locust", "jaeger", "clock", "instrumentation", "prometheus")
    })
    live = SimpleNamespace(
        _load_preflight_probe=lambda: probe,
        load_coordinator=lambda: SimpleNamespace(read_json=read_registry),
        probe_sync_manifest=lambda *_: {"status": "PASS"},
    )
    args = SimpleNamespace(
        loadgen_target="loadgen", observability_target="observability", k3s_target="app",
        ssh_key="key", remote_dir="remote", kube_context="context", namespace="namespace",
    )
    plan = {"derived_budget_sec_before_overhead": 10, "timing": {"recovery_sec": 1},
            "safety": {"max_clock_error_sec": 0.1}}
    smoke._shared_preflight_capabilities(args, plan, live)
    assert observed == [ROOT / "research" / "p2" / "cross_scenario_registry_v3.json"]
