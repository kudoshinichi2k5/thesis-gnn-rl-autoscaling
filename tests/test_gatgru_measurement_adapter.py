import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "modeling-common"))

from gatgru_measurement_adapter import (
    MeasurementBridgeConfig,
    MeasurementContractError,
    TwinMeasurementAdapter,
)


SERVICES = ("frontend", "cartservice")
EDGES = (("frontend", "cartservice"),)
NODE_FEATURES = ("rps_in", "rps_in_delta", "rps_per_replica", "cpu_cores", "replicas")
EDGE_FEATURES = ("call_rate", "call_ratio", "edge_latency_p95_ms")


def adapter():
    return TwinMeasurementAdapter(
        SERVICES, EDGES, NODE_FEATURES, EDGE_FEATURES,
        MeasurementBridgeConfig(c_op_global=0.2, p_hop=0.1),
    )


def test_operational_rates_are_bridged_once_and_non_rates_are_unchanged():
    node = np.ones((1, 1, 2, len(NODE_FEATURES)), dtype=np.float32)
    edge = np.ones((1, 1, 1, len(EDGE_FEATURES)), dtype=np.float32)
    converted, edge_converted = adapter().adapt(node, edge, source_units="operational_diagnostic")
    assert np.allclose(converted[0, 0, :, 0], [0.2, 0.1])
    assert np.allclose(converted[0, 0, :, 1], [0.2, 0.1])
    assert np.allclose(converted[0, 0, :, 2], [0.2, 0.1])
    assert np.allclose(converted[..., 3:], 1.0)
    assert edge_converted[0, 0, 0, 0] == pytest.approx(0.1)
    assert edge_converted[0, 0, 0, 1] == pytest.approx(0.5)
    assert np.allclose(edge_converted[..., 2], 1.0)


def test_sampled_d0_path_is_identity_and_never_rebridged():
    node = np.full((1, 1, 2, len(NODE_FEATURES)), 3.0, dtype=np.float32)
    edge = np.full((1, 1, 1, len(EDGE_FEATURES)), 4.0, dtype=np.float32)
    converted, edge_converted = adapter().adapt(node, edge, source_units="sampled")
    assert np.array_equal(converted, node)
    assert np.array_equal(edge_converted, edge)
    assert converted is not node


def test_explicit_sampled_path_prevents_a_second_bridge():
    node = np.ones((1, 1, 2, len(NODE_FEATURES)), dtype=np.float32)
    edge = np.ones((1, 1, 1, len(EDGE_FEATURES)), dtype=np.float32)
    first, first_edge = adapter().adapt(node, edge, source_units="operational_diagnostic")
    second, second_edge = adapter().adapt(first, first_edge, source_units="sampled")
    assert np.array_equal(second, first)
    assert np.array_equal(second_edge, first_edge)


def test_sampled_service_forecast_returns_operational_service_rps():
    sampled = np.ones((2, len(SERVICES)), dtype=np.float32)
    operational = adapter().sampled_service_rps_to_operational(sampled)
    assert np.allclose(operational, [[5.0, 10.0], [5.0, 10.0]])


def test_feature_order_mismatch_fails_closed():
    with pytest.raises(MeasurementContractError, match="feature order mismatch"):
        adapter().validate_feature_order(
            NODE_FEATURES[::-1], EDGE_FEATURES
        )


def test_unknown_feature_cannot_bypass_unit_contract():
    with pytest.raises(MeasurementContractError, match="unknown node feature"):
        TwinMeasurementAdapter(SERVICES, EDGES, ("mystery_rate",), EDGE_FEATURES)


@pytest.mark.parametrize(
    "node,edge",
    [
        (np.full((1, 1, 2, 5), np.nan), np.zeros((1, 1, 1, 3))),
        (np.zeros((1, 1, 2, 5)), np.full((1, 1, 1, 3), np.inf)),
    ],
)
def test_non_finite_measurements_fail_closed(node, edge):
    with pytest.raises(MeasurementContractError, match="NaN or Inf"):
        adapter().adapt(node, edge, source_units="sampled")


def test_shape_and_unit_contract_fail_closed():
    with pytest.raises(MeasurementContractError, match="feature axis"):
        TwinMeasurementAdapter(
            SERVICES, EDGES, NODE_FEATURES[:-1], EDGE_FEATURES
        ).adapt(
            np.zeros((1, 1, 2, 5)), np.zeros((1, 1, 1, 3)), source_units="sampled"
        )
    with pytest.raises(MeasurementContractError, match="source_units"):
        adapter().adapt(
            np.zeros((1, 1, 2, 5)), np.zeros((1, 1, 1, 3)), "unknown"
        )


def test_unsafe_operational_without_provenance_fails_closed():
    node = np.ones((1, 1, 2, len(NODE_FEATURES)), dtype=np.float32)
    edge = np.ones((1, 1, 1, len(EDGE_FEATURES)), dtype=np.float32)
    with pytest.raises(MeasurementContractError, match="source_units"):
        adapter().adapt(node, edge, source_units="operational")

def test_missing_sampling_evidence_never_uses_implicit_ten_percent():
    node = np.ones((1, 1, 2, len(NODE_FEATURES)), dtype=np.float32)
    edge = np.ones((1, 1, 1, len(EDGE_FEATURES)), dtype=np.float32)
    with pytest.raises(MeasurementContractError, match="explicit diagnostic factors"):
        TwinMeasurementAdapter(SERVICES, EDGES, NODE_FEATURES, EDGE_FEATURES).adapt(
            node, edge, source_units="operational_diagnostic")


def test_omitted_source_units_fails_closed():
    node = np.ones((1, 1, 2, len(NODE_FEATURES)), dtype=np.float32)
    edge = np.ones((1, 1, 1, len(EDGE_FEATURES)), dtype=np.float32)
    with pytest.raises(MeasurementContractError, match="source_units"):
        adapter().adapt(node, edge)
