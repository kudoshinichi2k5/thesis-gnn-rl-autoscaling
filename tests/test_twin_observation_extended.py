import sys
from pathlib import Path
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1] / "modeling-common"))
from twin_observation_extended import (
    OBS_DIM, extract_shared_forecasts_from_model_output,
    build_policy_observation_extended, policy_observation_contract_extended,
)


class TwoHeadBridgeTests(unittest.TestCase):
    def test_30_and_60_are_bin_2_and_5(self):
        demand = np.arange(6, dtype=np.float32).reshape(1, 6, 1)
        cpu = np.repeat(demand.reshape(1, 6, 1, 1), 11, axis=2)
        block = extract_shared_forecasts_from_model_output((demand, cpu))
        self.assertEqual(block.shape, (2, 12))
        self.assertEqual(float(block[0, 0]), 2.0)
        self.assertEqual(float(block[1, 0]), 5.0)

    def test_legacy_tensor_and_extra_blocks_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "two-head tuple"):
            extract_shared_forecasts_from_model_output(np.ones((1, 6, 11, 2), np.float32))
        with self.assertRaisesRegex(ValueError, "Legacy"):
            build_policy_observation_extended(np.ones(65), np.ones((2, 12)), "edge")

    def test_exact_89d_and_metadata(self):
        obs = build_policy_observation_extended(np.ones(65), np.ones((2, 12)))
        self.assertEqual(obs.shape, (OBS_DIM,))
        self.assertEqual(policy_observation_contract_extended()["dimension"], 89)

    def test_missing_or_negative_forecast_fails_closed(self):
        demand = np.ones((1, 6, 1), np.float32)
        cpu = np.ones((1, 6, 11, 1), np.float32)
        demand[0, 0, 0] = np.nan
        with self.assertRaisesRegex(ValueError, "NaN"):
            extract_shared_forecasts_from_model_output((demand, cpu))
        demand[0, 0, 0] = 1
        cpu[0, 0, 0, 0] = -1
        with self.assertRaisesRegex(ValueError, "negative"):
            extract_shared_forecasts_from_model_output((demand, cpu))


if __name__ == "__main__":
    unittest.main()
