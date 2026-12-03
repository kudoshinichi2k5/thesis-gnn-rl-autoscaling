import importlib.util
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "continuous_intervention_entrypoint",
    ROOT / "load-testing" / "continuous_intervention.py",
)
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)
REGISTRATION = ROOT / "load-testing" / "continuous-intervention-frontend-v5.json"


def inventory():
    return {
        "observed_epoch": 1000.0,
        "context": "ctx",
        "namespace": "online-boutique",
        "physical_total": 1,
        "hpa_count": 0,
        "competing_scalers": [],
        "deployments": {
            "frontend": {
                "uid": "frontend-deployment", "resource_version": "1",
                "template_sha256": "template", "ownership_sha256": "owner",
                "desired": 1, "ready": 1, "physical": 1,
                "pending": 0, "terminating": 0, "pod_uids": ["pod-1"],
            },
        },
    }


class FakeLive:
    def __init__(self, fail_restore=False):
        self.fail_restore = fail_restore
        self.releases = 0
        self.restores = 0

    def kubectl_base(self, _args):
        return ["kubectl"]

    def cluster_inventory(self, _args):
        return deepcopy(inventory())

    def admission(self, *_args, **_kwargs):
        return True

    def restore_all(self, *_args, **_kwargs):
        self.restores += 1
        if self.fail_restore:
            raise RuntimeError("restore failed")
        value = inventory()
        value["fresh_after_epoch"] = 1001.0
        return value

    def release_executor_lock(self, *_args, **_kwargs):
        self.releases += 1


class FakeSmoke:
    @staticmethod
    def lifecycle_snapshot(_args, _live, state):
        return {
            "observed_epoch": state["observed_epoch"],
            "pods": [{"uid": "pod-1"}],
            "endpoint_slices": [],
        }

    @staticmethod
    def _assert_physical_inventory(state, _lifecycle):
        return state["physical_total"]


def argv(output, mode="--execute"):
    values = [
        "--registration", str(REGISTRATION), mode,
        "--output", str(output), "--kube-context", "ctx",
        "--loadgen-target", "loadgen", "--observability-target", "obs",
        "--k3s-target", "app", "--ssh-key", "key",
    ]
    if mode == "--execute":
        values.append("--approve-live")
    return values


def modules(live):
    return {"live": live, "smoke": FakeSmoke(), "capture": SimpleNamespace()}


def passing_preflight(*_args):
    return {"status": "PASS", "registration_sha256": "a" * 64}


def successful_arm(
    _args, registration, arm, _snapshot, output, _modules, _audit,
    workload_state=None,
):
    directory = output / registration["arms"][arm]
    directory.mkdir()
    return {"arm": arm, "journal": f"{registration['arms'][arm]}.execution.jsonl"}


def test_actual_entrypoint_completes_all_four_arms_and_releases_lock(tmp_path):
    live = FakeLive()
    output = tmp_path / "pilot"
    with patch.object(RUNNER, "preflight", side_effect=passing_preflight), \
         patch.object(RUNNER, "run_arm", side_effect=successful_arm), \
         patch.object(RUNNER.subprocess, "run"):
        assert RUNNER.main(argv(output), modules(live)) == 0
    manifest = json.loads((output / "execution_manifest.json").read_text())
    assert manifest["status"] == "COMPLETE_RESTORED"
    assert [row["arm"] for row in manifest["arms"]] == list(RUNNER.ARM_STATES)
    assert live.restores == 1
    assert live.releases == 1
    assert output.with_suffix(".zip").is_file()


@pytest.mark.parametrize("cause", [
    RuntimeError("scale command rejected"),
    RUNNER.UnknownScaleOutcome("command outcome unknown"),
    RuntimeError("remote workload lost"),
])
def test_actual_entrypoint_restores_after_rejected_uncertain_or_lost_arm(tmp_path, cause):
    live = FakeLive()
    output = tmp_path / (cause.__class__.__name__ + "-pilot")
    failure = RUNNER.ArmFailureRestorable(cause)
    with patch.object(RUNNER, "preflight", side_effect=passing_preflight), \
         patch.object(RUNNER, "run_arm", side_effect=failure), \
         patch.object(RUNNER.subprocess, "run"):
        with pytest.raises(type(cause), match=str(cause)):
            RUNNER.main(argv(output), modules(live))
    manifest = json.loads((output / "execution_manifest.json").read_text())
    assert manifest["status"] == "FAILED_RESTORED"
    assert live.restores == 1
    assert live.releases == 1


def test_actual_entrypoint_retains_lock_when_recovery_fails(tmp_path):
    live = FakeLive(fail_restore=True)
    output = tmp_path / "failed-recovery"
    with patch.object(RUNNER, "preflight", side_effect=passing_preflight), \
         patch.object(RUNNER, "run_arm", side_effect=successful_arm), \
         patch.object(RUNNER.subprocess, "run"):
        with pytest.raises(RuntimeError, match="restoration not verified"):
            RUNNER.main(argv(output), modules(live))
    manifest = json.loads((output / "execution_manifest.json").read_text())
    assert manifest["status"] == "MANUAL_RECOVERY_REQUIRED"
    assert manifest["lock_retained"] is True
    assert live.restores == 1
    assert live.releases == 0


def test_unknown_scale_timeout_is_reconciled_only_from_fresh_desired_state():
    registration = json.loads(REGISTRATION.read_text())
    state = inventory()
    snapshot = inventory()
    plan = RUNNER.execution_plan(registration)
    live = FakeLive()
    live.transition_admission = lambda *_args: True
    reconciled = inventory()
    reconciled["deployments"]["frontend"]["desired"] = 2
    live.cluster_inventory = lambda _args: reconciled
    with patch.object(RUNNER.subprocess, "run", side_effect=RUNNER.subprocess.TimeoutExpired("kubectl", 30)):
        result = RUNNER.apply_scale(
            SimpleNamespace(), live, plan, snapshot, registration,
            "frontend", 2, state["deployments"]["frontend"],
        )
    assert result["status"] == "ACCEPTED"
    assert result["reconciled"] is True
