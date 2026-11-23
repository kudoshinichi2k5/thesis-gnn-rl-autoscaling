import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODELING = ROOT / "modeling-common"
sys.path.insert(0, str(MODELING))

from factual_replay_validation import (
    REPRESENTATIVE_EXECUTIONS,
    authorize_replay_executions,
    bounded_scale_action,
    resolve_duplicate_campaigns,
    resolve_verified_module_root,
    run_replay_validation,
)
from control_oriented_simulator import SERVICES as CONTROL_SIM_SERVICES, ServiceSpec
from request_queue_simulator import RequestQueueSimulator


def test_replay_package_contains_existing_simulator_and_control_module():
    package = ROOT / "research" / "kaggle_packages" / "d1_train_only_v4_replay.zip"
    assert package.is_file()
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read("package_manifest.json"))
        assert manifest["schema"] == "kaggle-d1-train-only-package-v4-replay"
        assert manifest["dataset_policy"]["sealed_test_payloads_included"] is False
        assert manifest["dataset_policy"]["ppo_training_payloads_included"] is False
        for name in (
            "modeling-common/request_queue_simulator.py",
            "modeling-common/boutique_request_paths.py",
            "modeling-common/session_workload.py",
            "modeling-common/control_oriented_simulator.py",
            "modeling-common/factual_replay_validation.py",
        ):
            assert name in archive.namelist()


def test_replay_nominal_executes_four_families_without_fitting():
    package = ROOT / "research" / "kaggle_packages" / "d1_train_only_v4_replay.zip"
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(package) as archive:
            archive.extractall(root)
        campaign = root / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
        nominal = {
            "cpu_demand_core_seconds_per_invocation": {
                service: (0.0005 if service == "redis-cart" else 0.001)
                for service in (
                    "frontend", "adservice", "cartservice", "checkoutservice",
                    "currencyservice", "emailservice", "paymentservice",
                    "productcatalogservice", "recommendationservice", "redis-cart",
                    "shippingservice",
                )
            },
            "service_evidence": {
                service: {"cpu_limit_cores_observed_median": 1.0}
                for service in (
                    "frontend", "adservice", "cartservice", "checkoutservice",
                    "currencyservice", "emailservice", "paymentservice",
                    "productcatalogservice", "recommendationservice", "redis-cart",
                    "shippingservice",
                )
            },
        }
        report = run_replay_validation(campaign, nominal)
        assert report["sealed_test_accessed"] is False
        assert report["action_causal_claim"] is False
        assert len(report["executions"]) == 4
        assert set(REPRESENTATIVE_EXECUTIONS) == {
            row["scenario"] for row in report["executions"]
        }
        for row in report["executions"]:
            for variant in row["variants"].values():
                assert variant["request_accounting"]["conserved"]


def test_duplicate_campaign_accept_and_conflict_reject(tmp_path):
    campaign_name = "digital-twin-calibration-v2-official-v6-2-rsync"
    first = tmp_path / "copy-a" / campaign_name
    second = tmp_path / "copy-b" / campaign_name
    first.mkdir(parents=True)
    second.mkdir(parents=True)
    for campaign in (first, second):
        execution = campaign / "294e916740b8975d3498"
        execution.mkdir()
        (execution / "meta.json").write_text('{"scenario":"pareto"}')
        (execution / "node_metrics.csv").write_text("timestamp,service\n")
    assert resolve_duplicate_campaigns(tmp_path) in (first, second)
    (second / "294e916740b8975d3498" / "meta.json").write_text('{"scenario":"nhpp"}')
    try:
        resolve_duplicate_campaigns(tmp_path)
    except ValueError as exc:
        assert "conflicting D1 campaign" in str(exc)
    else:
        raise AssertionError("conflicting campaign copies must fail")


def test_multiple_module_versions_and_replica_bounds():
    tmp = ROOT / "tmp-module-version-smoke"
    tmp.mkdir(exist_ok=True)
    try:
        module_a = tmp / "a"
        module_b = tmp / "b"
        module_a.mkdir(exist_ok=True)
        module_b.mkdir(exist_ok=True)
        for root in (module_a, module_b):
            for name in (
                "request_queue_simulator.py", "boutique_request_paths.py",
                "session_workload.py", "control_oriented_simulator.py",
                "request_queue_gym.py", "factual_replay_validation.py",
            ):
                (root / name).write_text(name)
        (module_b / "request_queue_simulator.py").write_text("different")
        try:
            resolve_verified_module_root(tmp)
        except ValueError as exc:
            assert "conflicting packaged simulator" in str(exc)
        else:
            raise AssertionError("conflicting module versions must fail")
    finally:
        shutil.rmtree(tmp)

    assert bounded_scale_action("frontend", 1, 2, 1, 4) == 1
    assert bounded_scale_action("frontend", 2, 1, 1, 4) == -1
    assert bounded_scale_action("redis-cart", 1, 1, 1, 1) == 0
    for target in (0, 5):
        try:
            bounded_scale_action("frontend", 2, target, 1, 4)
        except ValueError:
            pass
        else:
            raise AssertionError("out-of-range target must fail")
    try:
        bounded_scale_action("frontend", 1, 3, 1, 4)
    except ValueError:
        pass
    else:
        raise AssertionError("multi-replica interval change must fail")


def test_authorization_operation_and_cancellation_accounting():
    try:
        authorize_replay_executions([
            "1dd565e9b789d6b6cb22",
            "f44a52f17e188be177d9",
            "8928a94fc5d7b48f95e7",
        ])
    except PermissionError:
        pass
    else:
        raise AssertionError("missing authorized Pareto execution must fail")

    authorized = dict(REPRESENTATIVE_EXECUTIONS)
    assert set(authorize_replay_executions(authorized.values())) == set(authorized)

    from factual_replay_validation import _operation_from_endpoint
    assert _operation_from_endpoint("GET /") == "browse"
    assert _operation_from_endpoint("POST /cart/checkout") == "checkout"
    from factual_replay_validation import relative_epoch
    assert relative_epoch(1794210147.913388, 1794210117.913388) == 30.0

    services = CONTROL_SIM_SERVICES
    sim = RequestQueueSimulator(
        specs={service: ServiceSpec(0.1, 1.0) for service in services},
        demand_core_seconds=dict.fromkeys(services, 10.0),
        effective_capacity_cores=dict.fromkeys(services, 0.25),
        startup_seconds=dict.fromkeys(services, 0.0),
        drain_seconds=dict.fromkeys(services, 1.0),
        initial_replicas=dict.fromkeys(services, 1),
        min_replicas=dict.fromkeys(services, 1),
        max_replicas={service: 1 if service == "redis-cart" else 3 for service in services},
        tick_seconds=1.0,
        queue_limits=1,
    )
    sim.schedule(0.0, (("frontend",),))
    sim.advance(1)
    snapshot = sim.snapshot()
    assert snapshot["offered_requests"] == (
        snapshot["requests"]["completed"]
        + snapshot["requests"]["cancelled"]
        + snapshot["rejected_requests"]
        + snapshot["unfinished_requests"]
    )


def test_notebook_smoke_contract_and_duplicate_resolution():
    notebook_path = ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    replay_source = "\n".join(
        "".join(cell.get("source", []))
        for cell in notebook["cells"]
        if "factual-replay" in str(cell.get("id", ""))
    )
    assert "resolve_duplicate_campaigns" in replay_source
    assert "resolve_verified_module_root" in replay_source
    assert "len(campaign_candidates)" not in replay_source
    assert "len(module_candidates)" not in replay_source
    assert "authorized_ids" in replay_source
