import importlib.util
import sys
import unittest
from pathlib import Path

# Add modeling-common to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "modeling-common"))

HAS_TORCH_STACK = all(importlib.util.find_spec(name) is not None
                       for name in ("numpy", "pandas", "torch"))


@unittest.skipUnless(HAS_TORCH_STACK, "numpy/pandas/torch are unavailable")
class SharedTwoHeadGATGRUTests(unittest.TestCase):
    def test_two_heads_shapes_and_static_graph_ablation(self):
        import torch
        from forecast_data import STATIC_EDGES, SERVICES
        from forecast_torch import SharedTwoHeadGATGRU, shared_two_head_loss

        torch.manual_seed(7)
        dense = SharedTwoHeadGATGRU(
            n_nodes=11, n_feat=3, horizon=6, edges=STATIC_EDGES,
            services=SERVICES, use_edge_features=False,
        )
        X = torch.randn(2, 18, 11, 3)
        demand, cpu = dense(X)
        self.assertEqual(tuple(demand.shape), (2, 6, 1))
        self.assertEqual(tuple(cpu.shape), (2, 6, 11, 1))
        total, parts = shared_two_head_loss(
            demand, cpu, torch.zeros_like(demand), torch.zeros_like(cpu)
        )
        self.assertEqual(tuple(total.shape), ())
        self.assertEqual(set(parts), {"demand", "cpu"})

        ablated = SharedTwoHeadGATGRU(
            n_nodes=11, n_feat=3, horizon=6, edges=[],
            services=SERVICES, use_edge_features=False,
        )
        demand_ablation, cpu_ablation = ablated(X)
        self.assertEqual(tuple(demand_ablation.shape), (2, 6, 1))
        self.assertEqual(tuple(cpu_ablation.shape), (2, 6, 11, 1))
        with self.assertRaisesRegex(ValueError, "dynamic edge"):
            dense(X, torch.zeros(2, 18, 15, 1))

    def test_global_target_is_not_repeated_in_loss_contract(self):
        from shared_feature_contract import GLOBAL_TARGETS, NODE_TARGETS, TARGETS
        self.assertEqual(GLOBAL_TARGETS, ("exogenous_arrival_rps",))
        self.assertEqual(NODE_TARGETS, ("cpu_cores",))
        self.assertEqual(TARGETS, GLOBAL_TARGETS + NODE_TARGETS)


if __name__ == "__main__":
    unittest.main()
