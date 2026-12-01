import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import live_read_only_collector as live


def valid_history():
    return {"node_history": np.zeros((18, 11, 10), np.float32),
            "edge_history": np.zeros((18, 15, 3), np.float32),
            "bin_end_epoch": [1_800_000_000 + 10 * i for i in range(18)],
            "missingness_validated": True,
            "provenance": "test-only", "report": {}}


def test_history_requires_exact_shapes_and_fresh_contiguous_times():
    x, e = live.validate_history_payload(valid_history(), now_epoch=1_800_000_180)
    assert x.shape == (18, 11, 10) and e.shape == (18, 15, 3)
    p = valid_history(); p["bin_end_epoch"][7] += 1
    with pytest.raises(live.CollectionBlocked, match="contiguous"):
        live.validate_history_payload(p, now_epoch=1_800_000_180)
    with pytest.raises(live.CollectionBlocked, match="stale"):
        live.validate_history_payload(valid_history(), now_epoch=1_800_001_000)


@pytest.mark.parametrize("field,value", [
    ("missingness_validated", False),
    ("edge_history", np.full((18, 15, 3), np.nan, np.float32)),
    ("node_history", np.zeros((17, 11, 10), np.float32)),
])
def test_missing_or_incompatible_history_fails_closed(field, value):
    p = valid_history(); p[field] = value
    with pytest.raises(live.CollectionBlocked):
        live.validate_history_payload(p, now_epoch=1_800_000_180)


@pytest.mark.parametrize("args", [
    ["scale", "deployment/frontend", "2"],
    ["patch", "deployment/frontend", "--patch", "{}"],
    ["get", "secrets", "-n", "default"],
])
def test_kubectl_boundary_rejects_non_read_inventory_verbs(args):
    with pytest.raises(ValueError):
        live.kubectl_read(args)


def test_pod_selector_and_cpu_quantity_parsing():
    assert live._matches({"matchLabels": {"app": "frontend"}}, {"app": "frontend"})
    assert not live._matches({"matchLabels": {"app": "frontend"}}, {"app": "other"})
    assert live._cpu_cores("150m") == pytest.approx(.15)
    assert live._cpu_cores("0.5") == pytest.approx(.5)
    assert live._cpu_cores("500u") == pytest.approx(.0005)


def test_cooldown_uses_events_and_rejects_future_or_missing_clock_evidence():
    assert live._cooldown_fraction(100, 55) == pytest.approx(.5)
    assert live._cooldown_fraction(200, 100) == 0
    with pytest.raises(live.CollectionBlocked, match="future"):
        live._cooldown_fraction(100, 101)
    with pytest.raises(live.CollectionBlocked, match="unavailable"):
        live._cooldown_fraction(100, None)


def test_three_torch_reference_policies_return_masked_nonexecuted_actions():
    fixture = json.loads((HERE / "reference" / "synthetic_snapshot.json").read_text())
    history = {"node_history": fixture["node_history"], "edge_history": fixture["edge_history"],
               "bin_end_epoch": [1_800_000_000 + 10 * i for i in range(18)],
               "missingness_validated": True, "provenance": "synthetic fixture only", "report": {}}
    contract = json.loads((HERE / "policy_representation.json").read_text())
    inv = {key: fixture[key] for key in ("desired", "ready", "physical", "cooldown")}
    inv["request_per_pod"] = fixture["request_per_pod"]
    inv["hpa_targets"] = []
    inv["resource_verification"] = "cpu_requests_and_pod_counts_only; node schedulability not established"
    out = live.infer_validated_snapshot(history, inv, backend="torch", now_epoch=1_800_000_180)
    assert out["source_quality"]["node_shape"] == [18, 11, 10]
    assert np.asarray(out["gatgru_reference_forecast_6x11x2_rps_cpu"]).shape == (6, 11, 2)
    assert out["policy_forecasts_30_60s"]["REACTIVE_PPO"] is None
    assert set(out["policy_forecasts_30_60s"]["PERSISTENCE_PPO"]) == set(live.CONTROLLED)
    assert {d["policy"] for d in out["decisions"]} == {"PREDICTIVE_PPO", "REACTIVE_PPO", "PERSISTENCE_PPO"}
    assert all(d["executed"] is False and d["action_mask"][d["action_id"]] for d in out["decisions"])


def test_snapshot_admission_fails_closed_on_unverified_resources():
    h = valid_history()
    inv = {k: [1] * 11 for k in ("desired", "ready", "physical", "request_per_pod", "cooldown")}
    inv["resource_verification"] = "unverified"
    with pytest.raises(live.CollectionBlocked, match="resource verification"):
        live.infer_validated_snapshot(h, inv, backend="torch", now_epoch=1_800_000_180)

