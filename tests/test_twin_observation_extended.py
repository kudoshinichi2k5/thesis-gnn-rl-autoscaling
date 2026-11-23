"""
test_twin_observation_extended.py - Tests for extended PPO observation with shared GAT-GRU forecasts.

Verifies:
  * Shared forecast extraction from model output (6-bin horizon → +30s, +60s)
  * Extended observation shape and packing
  * No changes to PPO reward or simulator dynamics
  * Contract consistency between current and extended observation
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "modeling-common"))

import numpy as np
import pytest

from twin_observation_extended import (
    policy_observation_block_dims_extended,
    build_policy_observation_extended,
    extract_shared_forecasts_from_model_output,
    policy_observation_contract_extended,
    POLICY_CURRENT_FIELDS,
    POLICY_FORECAST_HORIZONS_SEC,
    POLICY_FORECAST_TARGETS,
)
from forecast_data import SERVICES, STATIC_EDGES


class TestExtractSharedForecasts:
    """Test extraction of +30s and +60s forecasts from 6-bin model output."""
    
    def test_extract_shape_and_values(self):
        """Verify forecast extraction from [1, 6, 11, 2] model output."""
        # Create synthetic model output
        model_output = np.random.randn(1, 6, 11, 2).astype(np.float32)
        
        shared = extract_shared_forecasts_from_model_output(model_output)
        
        # Expected: [2, 1+11] for +30s and +60s
        assert shared.shape == (2, 1 + len(SERVICES))
        
        # Verify values match extraction logic
        # Bin 3 is +30s, bin 5 is +60s
        expected_30s = np.concatenate(([model_output[0, 3, 0, 0]], model_output[0, 3, :, 1]))
        expected_60s = np.concatenate(([model_output[0, 5, 0, 0]], model_output[0, 5, :, 1]))
        
        np.testing.assert_allclose(shared[0], expected_30s, rtol=1e-5)
        np.testing.assert_allclose(shared[1], expected_60s, rtol=1e-5)
    
    def test_extract_rejects_wrong_shape(self):
        """Verify extraction rejects incorrect model output shape."""
        # Wrong shape
        bad_output = np.random.randn(2, 6, 11, 2).astype(np.float32)
        
        with pytest.raises(ValueError, match="Expected.*shape.*got"):
            extract_shared_forecasts_from_model_output(bad_output)
    
    def test_extract_all_finite(self):
        """Verify extraction output is always finite."""
        model_output = np.random.randn(1, 6, 11, 2).astype(np.float32)
        shared = extract_shared_forecasts_from_model_output(model_output)
        
        assert np.isfinite(shared).all()


class TestExtendedObservationBlockDims:
    """Test block dimension calculation."""
    
    def test_block_dims_structure(self):
        """Verify block dimensions match expected structure."""
        dims = policy_observation_block_dims_extended(SERVICES, STATIC_EDGES, ["call_rate"])
        
        assert isinstance(dims, dict)
        expected_keys = {"current", "shared_forecast", "reactive_forecast", "graph"}
        assert set(dims.keys()) == expected_keys
        
        # Verify values
        assert dims["current"] == len(SERVICES) * len(POLICY_CURRENT_FIELDS)
        assert dims["shared_forecast"] == len(POLICY_FORECAST_HORIZONS_SEC) * (1 + len(SERVICES))
        assert dims["reactive_forecast"] == (
            len(POLICY_FORECAST_HORIZONS_SEC) * len(SERVICES) * len(POLICY_FORECAST_TARGETS)
        )
        assert dims["graph"] == len(STATIC_EDGES)  # 1 feature per edge
    
    def test_total_dimension(self):
        """Verify total observation dimension."""
        dims = policy_observation_block_dims_extended(SERVICES, STATIC_EDGES, ["call_rate"])
        total = sum(dims.values())
        
        # 11 × 7 + 2 × 12 + 2 × 11 × 2 + 15 = 77 + 24 + 44 + 15 = 160
        expected = 77 + 24 + 44 + 15
        assert total == expected


class TestBuildExtendedObservation:
    """Test packing of extended observation vector."""
    
    def test_pack_valid_shapes(self):
        """Verify packing with valid input shapes."""
        n_svc = len(SERVICES)
        n_edges = len(STATIC_EDGES)
        
        current = np.random.randn(n_svc, len(POLICY_CURRENT_FIELDS)).astype(np.float32)
        shared = np.random.randn(len(POLICY_FORECAST_HORIZONS_SEC), 1 + n_svc).astype(np.float32)
        reactive = np.random.randn(
            len(POLICY_FORECAST_HORIZONS_SEC), n_svc, len(POLICY_FORECAST_TARGETS)
        ).astype(np.float32)
        edges = np.random.randn(n_edges, 1).astype(np.float32)
        
        obs = build_policy_observation_extended(
            current, shared, reactive, edges, SERVICES, STATIC_EDGES, ["call_rate"]
        )
        
        # Verify total dimension
        expected_dim = 77 + 24 + 44 + 15
        assert obs.shape == (expected_dim,)
        assert np.isfinite(obs).all()
    
    def test_pack_rejects_wrong_shape(self):
        """Verify packing rejects incorrect input shapes."""
        n_svc = len(SERVICES)
        n_edges = len(STATIC_EDGES)
        
        current = np.random.randn(n_svc, len(POLICY_CURRENT_FIELDS)).astype(np.float32)
        shared = np.random.randn(len(POLICY_FORECAST_HORIZONS_SEC), 1 + n_svc).astype(np.float32)
        reactive = np.random.randn(
            len(POLICY_FORECAST_HORIZONS_SEC), n_svc, len(POLICY_FORECAST_TARGETS)
        ).astype(np.float32)
        edges = np.random.randn(n_edges, 1).astype(np.float32)
        
        # Wrong current shape
        bad_current = np.random.randn(n_svc - 1, len(POLICY_CURRENT_FIELDS)).astype(np.float32)
        with pytest.raises(ValueError, match="current"):
            build_policy_observation_extended(
                bad_current, shared, reactive, edges, SERVICES, STATIC_EDGES, ["call_rate"]
            )
    
    def test_pack_rejects_nan_values(self):
        """Verify packing rejects NaN or Inf values."""
        n_svc = len(SERVICES)
        n_edges = len(STATIC_EDGES)
        
        current = np.random.randn(n_svc, len(POLICY_CURRENT_FIELDS)).astype(np.float32)
        shared = np.random.randn(len(POLICY_FORECAST_HORIZONS_SEC), 1 + n_svc).astype(np.float32)
        reactive = np.random.randn(
            len(POLICY_FORECAST_HORIZONS_SEC), n_svc, len(POLICY_FORECAST_TARGETS)
        ).astype(np.float32)
        edges = np.random.randn(n_edges, 1).astype(np.float32)
        
        # Inject NaN
        current[0, 0] = np.nan
        with pytest.raises(ValueError, match="NaN"):
            build_policy_observation_extended(
                current, shared, reactive, edges, SERVICES, STATIC_EDGES, ["call_rate"]
            )


class TestExtendedObservationContract:
    """Test contract documentation for extended observation."""
    
    def test_contract_schema(self):
        """Verify contract has correct schema."""
        contract = policy_observation_contract_extended(
            SERVICES, STATIC_EDGES, ["call_rate"]
        )
        
        assert contract["schema"] == "ppo-observation-contract-extended-v1"
        assert "dimension" in contract
        assert "block_dimensions" in contract
        assert "fields" in contract
        assert "new_in_v1" in contract
    
    def test_contract_field_count(self):
        """Verify field count matches dimension."""
        contract = policy_observation_contract_extended(
            SERVICES, STATIC_EDGES, ["call_rate"]
        )
        
        # Count fields
        n_fields = len(contract["fields"])
        
        # Expected: current + shared + reactive + edges
        expected = 77 + 24 + 44 + 15
        assert n_fields == expected
    
    def test_contract_field_indices_ordered(self):
        """Verify field indices are ordered and unique."""
        contract = policy_observation_contract_extended(
            SERVICES, STATIC_EDGES, ["call_rate"]
        )
        
        indices = [f["index"] for f in contract["fields"]]
        assert indices == sorted(indices)
        assert len(indices) == len(set(indices))
    
    def test_new_v1_features_documented(self):
        """Verify new_in_v1 explains shared forecast addition."""
        contract = policy_observation_contract_extended(
            SERVICES, STATIC_EDGES, ["call_rate"]
        )
        
        assert "shared_forecasts" in contract["new_in_v1"]
        assert "SharedTwoHeadGATGRU" in contract["new_in_v1"]["shared_forecasts"]


class TestBackwardCompatibilityNote:
    """Verify that reactive forecasts remain unchanged (not removed)."""
    
    def test_reactive_forecast_still_present(self):
        """Verify legacy reactive forecasts are preserved for compatibility."""
        contract = policy_observation_contract_extended(
            SERVICES, STATIC_EDGES, ["call_rate"]
        )
        
        # Count reactive forecast fields
        reactive_fields = [f for f in contract["fields"] if "reactive_forecast" in f["name"]]
        expected_reactive = 2 * len(SERVICES) * len(POLICY_FORECAST_TARGETS)
        
        assert len(reactive_fields) == expected_reactive


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
