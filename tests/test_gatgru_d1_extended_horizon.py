import json
import unittest

import torch

from research.train_gatgru_d1_candidates import CHECKPOINT, ROOT
from gatgru_inference import GATGRUPredictor
from research.train_gatgru_d1_extended_horizon import (
    HORIZON_STEPS,
    _build_extended_transfer_model,
)


class ExtendedHorizonTests(unittest.TestCase):
    def test_extended_head_copies_frozen_outputs_and_adds_six_steps(self):
        graph = json.loads(
            (ROOT / "configs" / "gatgru" / "graph_metadata.json").read_text(
                encoding="utf-8"
            )
        )
        predictor = GATGRUPredictor(
            CHECKPOINT,
            edges_named=[tuple(edge) for edge in graph["edges"]],
            device="cpu",
        )
        extended = _build_extended_transfer_model(predictor)
        predictor.model.eval()
        extended.eval()
        node = torch.zeros(
            1, predictor.window, len(predictor.meta["services"]),
            len(predictor.meta["node_features"]),
        )
        edge = torch.zeros(
            1, predictor.window, len(graph["edges"]),
            len(predictor.meta["edge_features"]),
        )
        with torch.inference_mode():
            frozen = predictor.model(node, edge)
            output = extended(node, edge)
        self.assertEqual(output.shape[1], HORIZON_STEPS)
        self.assertEqual(HORIZON_STEPS, 12)
        torch.testing.assert_close(output[:, :predictor.horizon], frozen)
        self.assertTrue(torch.isfinite(output).all())


if __name__ == "__main__":
    unittest.main()
