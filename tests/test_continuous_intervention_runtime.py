import importlib.util
import json
import shlex
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


ROOT = Path(__file__).resolve().parents[1]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RUNNER = load(ROOT / "load-testing" / "continuous_intervention.py", "runtime_runner")
SMOKE = load(ROOT / "load-testing" / "instrumentation_smoke.py", "runtime_smoke")
CAPTURE = load(ROOT / "load-testing" / "continuous_capture.py", "runtime_capture")
ORIGINAL_CAPTURE = CAPTURE.capture


NAMES = [
    "frontend", "cartservice", "currencyservice", "productcatalogservice",
    "recommendationservice", "redis-cart", "adservice", "checkoutservice",
    "emailservice", "paymentservice", "shippingservice",
]


class Process:
    def __init__(self):
        self.done = False
        self.returncode = 0

    def poll(self):
        return self.returncode if self.done else None


class Live:
    def __init__(self, clock, partial_initialization=False, stop_fails=False):
        self.clock = clock
        self.partial_initialization = partial_initialization
        self.stop_fails = stop_fails
        self.restores = 0
        self.releases = 0
        self.current = self.make_inventory(1)

    def make_inventory(self, frontend):
        deployments = {}
        for name in NAMES:
            count = frontend if name == "frontend" else 1
            deployments[name] = {
                "uid": name, "resource_version": "1",
                "template_sha256": name, "ownership_sha256": name,
                "desired": count, "ready": count, "physical": count,
                "pending": 0, "terminating": 0,
                "pod_uids": [f"{name}-{index}" for index in range(count)],
            }
        return {
            "observed_epoch": 1000 + self.clock[0], "context": "ctx",
            "namespace": "online-boutique", "deployments": deployments,
            "physical_total": sum(row["physical"] for row in deployments.values()),
            "hpa_count": 0, "competing_scalers": [],
        }

    def cluster_inventory(self, _args):
        self.clock[0] += 0.7
        self.current["observed_epoch"] = 1000 + self.clock[0]
        return deepcopy(self.current)

    def transition_admission(self, *_args):
        return True

    def admission(self, *_args):
        return True

    def scale_frontend(self, _args, _plan, _snapshot, target, _audit):
        row = self.current["deployments"]["frontend"]
        row["desired"] = target
        if self.partial_initialization and target == 2:
            row.update(ready=1, physical=2, pending=1, terminating=0,
                       pod_uids=["frontend-0", "frontend-1"])
        else:
            row.update(ready=target, physical=target, pending=0, terminating=0,
                       pod_uids=[f"frontend-{index}" for index in range(target)])
        self.current["physical_total"] = sum(
            item["physical"] for item in self.current["deployments"].values()
        )

    def kubectl_base(self, _args):
        return ["kubectl"]

    def ssh_base(self, _args):
        return ["ssh", "loadgen"]

    def clock_bound(self, _args):
        return (0.0, 0.0, 0.0)

    def remote_abort(self, _args, _remote):
        if self.stop_fails:
            raise RuntimeError("stop verification failed")

    def append_audit(self, path, event, **fields):
        with Path(path).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"event": event, **fields}) + "\n")

    def restore_all(self, _args, _plan, snapshot, _audit):
        self.restores += 1
        self.current = deepcopy(snapshot)
        self.clock[0] += 1
        self.current["observed_epoch"] = 1000 + self.clock[0]
        self.current["fresh_after_epoch"] = self.current["observed_epoch"]
        return deepcopy(self.current)

    def release_executor_lock(self, *_args):
        self.releases += 1

    def pod_objects(self):
        rows = []
        for name, deployment in self.current["deployments"].items():
            for uid in deployment["pod_uids"]:
                rows.append({
                    "metadata": {
                        "name": uid, "uid": uid,
                        "ownerReferences": [{"kind": "ReplicaSet", "name": name + "-rs"}],
                        "creationTimestamp": "2026-11-20T00:00:00Z",
                    },
                    "spec": {"nodeName": "worker"},
                    "status": {
                        "phase": "Running",
                        "conditions": [{"type": "Ready", "status": "True"}],
                        "containerStatuses": [{
                            "name": name, "ready": True,
                            "state": {"running": {"startedAt": "2026-11-20T00:00:01Z"}},
                        }],
                    },
                })
        return rows


def registration():
    value = json.loads(
        (ROOT / "load-testing" / "continuous-intervention-frontend-v2.json").read_text()
    )
    value.update({
        "duration_sec": 10, "planned_sec": 2, "stable_offset_sec": 3,
        "drain_sec": 120, "arm_initialization_stable_sec": 2,
        "ready_timeout_sec": 4, "poll_sec": 1,
        "max_lateness_sec": 3, "max_observation_age_sec": 5,
        "readiness_max_observation_gap_sec": 5,
        "readiness_max_observation_age_sec": 5,
        "readiness_max_probe_sec": 4,
    })
    return value


def args(output):
    return SimpleNamespace(
        approve_live=True, output=str(output), remote_results="/remote",
        namespace="online-boutique", kube_context="ctx", loadgen_target="loadgen",
        observability_target="obs", ssh_key="key", istio_status="UNAVAILABLE",
    )


def json_probe(live, clock, command):
    clock[0] += 0.3
    if "pods" in command:
        return {"items": live.pod_objects()}
    return {"items": []}


@pytest.mark.parametrize(("arm", "repeat", "initial"), [
    ("HOLD_1", 1, 1), ("UP_1_TO_2", 2, 1),
    ("HOLD_2", 3, 2), ("DOWN_2_TO_1", 4, 2),
])
def test_real_launch_profiles_contain_observed_vector_and_repeat(tmp_path, arm, repeat, initial):
    reg = registration()
    live = Live([0])
    options = args(tmp_path)
    options.remote_dir = "/fixture/loadgen"
    initialized = live.make_inventory(initial)
    with patch.object(RUNNER.subprocess, "Popen") as popen:
        _, profile = RUNNER.launch_remote(options, live, reg, arm, "/fixture/output", initialized)
    command = shlex.split(popen.call_args.args[0][-1])
    serialized = next(item for item in command if item.startswith("PROFILE_CELL_JSON=")).split("=", 1)[1]
    assert json.loads(serialized) == profile
    assert profile["repeat"] == repeat
    assert profile["replicas"]["frontend"] == initial
    assert profile["execution_id"]


def test_real_run_arm_and_readiness_complete_with_slow_external_probes(tmp_path):
    clock = [0.0]
    live = Live(clock)
    reg = registration()
    process = Process()
    modules = {"live": live, "smoke": SMOKE, "capture": CAPTURE}
    output = tmp_path / "pilot"
    output.mkdir()
    snapshot = deepcopy(live.current)

    def capture_fast(**kwargs):
        ORIGINAL_CAPTURE(
            **kwargs,
            clock=lambda: 1000 + clock[0],
            monotonic=lambda: clock[0],
            sleep=lambda seconds: clock.__setitem__(0, clock[0] + seconds),
        )
        process.done = True

    def kubectl_run(command, **_kwargs):
        if "scale" in command:
            live.scale_frontend(None, None, None, 2, None)
        return SimpleNamespace(returncode=0)

    def marker_now(*_args):
        return ({
            "trace_start_epoch": 1000 + clock[0], "scenario": reg["scenario"],
            "seed": reg["seed"], "trace_sha256": reg["trace_identity"],
        }, {"pgid": 1, "start_ticks": "1"})
    with patch.object(SMOKE, "_json", side_effect=lambda command: json_probe(live, clock, command)), \
         patch.object(SMOKE.time, "monotonic", side_effect=lambda: clock[0]), \
         patch.object(SMOKE.time, "time", side_effect=lambda: 1000 + clock[0]), \
         patch.object(SMOKE.time, "sleep", side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
         patch.object(RUNNER, "launch_remote", return_value=(process, {"arm": "UP_1_TO_2"})), \
         patch.object(RUNNER, "wait_driver_marker", side_effect=marker_now), \
         patch.object(RUNNER, "remote_process_alive", return_value=True), \
         patch.object(RUNNER, "online_health", side_effect=lambda *_: {"status": "PASS", "observed_epoch": 1000 + clock[0]}), \
         patch.object(CAPTURE, "capture", side_effect=capture_fast), \
         patch.object(RUNNER, "collect_arm", return_value={"arm": "UP_1_TO_2", "trace_start_epoch": 1000}), \
         patch.object(RUNNER.subprocess, "run", side_effect=kubectl_run):
        state = {"state": RUNNER.WORKLOAD_NOT_STARTED}
        result = RUNNER.run_arm(
            args(output), reg, "UP_1_TO_2", snapshot, output, modules,
            output / "audit.jsonl", workload_state=state,
        )

    self_journal = output / "arm-02-up-1-to-2.execution.jsonl"
    events = [json.loads(line) for line in self_journal.read_text().splitlines()]
    assert result["arm"] == "UP_1_TO_2"
    assert state["state"] == RUNNER.WORKLOAD_STOPPED_VERIFIED
    assert any(row["kind"] == "READINESS_OBSERVATION" for row in events)
    assert any(row["kind"] == "ACTION_COMMAND_ACCEPTED" for row in events)
    assert any(row["kind"] == "REMOTE_STOPPED_VERIFIED" for row in events)


def test_initialization_failure_before_launch_restores_and_releases_lock(tmp_path):
    clock = [0.0]
    live = Live(clock, partial_initialization=True)
    reg = registration()
    reg["order"] = ["HOLD_2"]
    output = tmp_path / "initialization-failure"
    modules = {"live": live, "smoke": SMOKE, "capture": CAPTURE}
    with patch.object(SMOKE, "_json", side_effect=lambda command: json_probe(live, clock, command)), \
         patch.object(SMOKE.time, "monotonic", side_effect=lambda: clock[0]), \
         patch.object(SMOKE.time, "time", side_effect=lambda: 1000 + clock[0]), \
         patch.object(SMOKE.time, "sleep", side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
         patch.object(RUNNER, "launch_remote") as launch, \
         patch.object(RUNNER.subprocess, "run"):
        with pytest.raises(RuntimeError, match="READY stability timeout"):
            RUNNER.execute(args(output), reg, modules, {"status": "PASS"})
    manifest = json.loads((output / "execution_manifest.json").read_text())
    assert not launch.called
    assert manifest["status"] == "FAILED_RESTORED"
    assert manifest["workload_state"]["state"] == RUNNER.WORKLOAD_NOT_STARTED
    assert manifest["phase_traceback"]
    assert live.restores == 1
    assert live.releases == 1
    journal = output / "arm-03-hold-2.execution.jsonl"
    assert "ARM_INITIALIZATION_FAILED" in journal.read_text()
    assert "READINESS_OBSERVATION" in journal.read_text()


@pytest.mark.parametrize("failure_mode", ["launch", "stop"])
def test_uncertain_launch_or_stop_retains_lock_and_withholds_restore(tmp_path, failure_mode):
    clock = [0.0]
    live = Live(clock, stop_fails=True)
    reg = registration()
    reg["order"] = ["HOLD_1"]
    output = tmp_path / failure_mode
    modules = {"live": live, "smoke": SMOKE, "capture": CAPTURE}
    process = Process()
    marker = {
        "trace_start_epoch": 1000, "scenario": reg["scenario"],
        "seed": reg["seed"], "trace_sha256": reg["trace_identity"],
    }
    launch_effect = OSError("launch uncertain") if failure_mode == "launch" else (process, {})
    capture_effect = RuntimeError("capture failed")
    with patch.object(SMOKE, "_json", side_effect=lambda command: json_probe(live, clock, command)), \
         patch.object(SMOKE.time, "monotonic", side_effect=lambda: clock[0]), \
         patch.object(SMOKE.time, "time", side_effect=lambda: 1000 + clock[0]), \
         patch.object(SMOKE.time, "sleep", side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
         patch.object(RUNNER, "launch_remote", side_effect=launch_effect if isinstance(launch_effect, Exception) else None, return_value=None if isinstance(launch_effect, Exception) else launch_effect), \
         patch.object(RUNNER, "wait_driver_marker", return_value=(marker, {"pgid": 1, "start_ticks": "1"})), \
         patch.object(CAPTURE, "capture", side_effect=capture_effect), \
         patch.object(RUNNER.subprocess, "run"):
        with pytest.raises(RuntimeError, match="restoration not verified"):
            RUNNER.execute(args(output), reg, modules, {"status": "PASS"})
    manifest = json.loads((output / "execution_manifest.json").read_text())
    assert manifest["status"] == "MANUAL_RECOVERY_REQUIRED"
    assert manifest["workload_state"]["state"] == RUNNER.WORKLOAD_STOP_UNCERTAIN
    assert live.restores == 0
    assert live.releases == 0
    assert manifest["phase_traceback"]
    assert manifest["restore_traceback"]
