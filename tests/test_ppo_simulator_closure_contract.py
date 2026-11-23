import inspect
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))

from build_ppo_simulator_closure_contract import build_contract  # noqa: E402
from twin_reward import compute_twin_reward  # noqa: E402


class PPOTwinClosureContractTests(unittest.TestCase):
    def test_maps_every_existing_observation_dimension_and_blocks_unsupported_reward(self):
        contract = build_contract()
        observation = contract["observation"]
        self.assertEqual(observation["dimension"], 100)
        self.assertEqual(observation["field_count"], 100)
        self.assertEqual(
            sorted(field["index"] for field in observation["fields"]),
            list(range(100)),
        )
        self.assertEqual(
            observation["block_dimensions"],
            {"current": 35, "future": 20, "graph": 45},
        )
        statuses = {field["simulator_status"] for field in observation["fields"]}
        self.assertIn("SIMULATED_LIFECYCLE", statuses)
        self.assertIn("UNSUPPORTED_COUNTERFACTUAL", statuses)
        self.assertIn(
            "NOT_AUTHORIZED",
            contract["status"],
        )
        self.assertFalse(contract["use_boundaries"]["PPO_training"])
        self.assertFalse(contract["use_boundaries"]["sealed_TEST_opened"])
        reward = {field["name"]: field["status"] for field in contract["reward"]["fields"]}
        mapped_reward_inputs = {
            name.split(".", 1)[0] if name.startswith("action_result.") else name
            for name in reward
        }
        self.assertEqual(mapped_reward_inputs, set(inspect.signature(
            compute_twin_reward
        ).parameters))
        self.assertEqual(reward["frontend_p95_ms"], "UNSUPPORTED_COUNTERFACTUAL")
        self.assertEqual(reward["anomaly_score"], "UNSUPPORTED_RUNTIME_SIGNAL")


if __name__ == "__main__":
    unittest.main()
