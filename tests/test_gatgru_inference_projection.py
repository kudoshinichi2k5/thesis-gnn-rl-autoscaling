import numpy as np
import pytest

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))

from gatgru_inference_projection import (
    SCHEMA,
    project_nonnegative,
)


def test_projection_preserves_raw_outputs_and_returns_separate_nonnegative_values():
    raw = np.array([[[[-0.2, 0.1], [1.0, -0.01]]]], dtype=np.float32)
    original = raw.copy()

    result = project_nonnegative(raw, ["rps_in", "cpu_cores"])

    assert result["schema"] == SCHEMA
    np.testing.assert_array_equal(result["raw_predictions"], original)
    np.testing.assert_array_equal(raw, original)
    np.testing.assert_array_equal(
        result["projected_predictions"],
        np.array([[[[0.0, 0.1], [1.0, 0.0]]]], dtype=np.float32),
    )


def test_projection_rejects_unknown_targets_and_nonfinite_values():
    with pytest.raises(ValueError, match="target order"):
        project_nonnegative(np.zeros((1, 1, 1, 2)), ["rps_in", "latency"])
    with pytest.raises(ValueError, match="NaN or Inf"):
        project_nonnegative(np.array([[[[np.nan, 0.0]]]]), ["rps_in", "cpu_cores"])
