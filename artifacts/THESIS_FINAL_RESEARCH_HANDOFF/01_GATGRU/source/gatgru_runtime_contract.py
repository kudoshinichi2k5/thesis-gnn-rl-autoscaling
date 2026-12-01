"""Compatibility imports for the shared D1 TRAIN/RL feature contract.

New code must import :mod:`shared_feature_contract` directly.  This module is
kept so older source packages use one canonical implementation instead of the
former synthetic 10-node/3-edge adapter.
"""
from shared_feature_contract import (  # noqa: F401
    EDGE_FEATURES,
    NODE_FEATURES,
    TARGETS,
    SharedFeatureAdapter,
    SharedFeatureContractError as RuntimeObservationContractError,
    rps_in_delta,
)


def feature_contract_status():
    return {
        name: {"status": "PASS", "reason": "shared measured contract"}
        for name in NODE_FEATURES
    } | {
        "graph_edges": {"status": "PASS", "reason": "static Online Boutique topology"},
    }


def build_runtime_bin(previous, current, *, services, edges, seconds=10.0):
    """Removed legacy entrypoint; use SharedFeatureAdapter with workload counts."""
    raise RuntimeObservationContractError(
        "legacy synthetic runtime adapter removed; use SharedFeatureAdapter.from_simulator_snapshots"
    )
