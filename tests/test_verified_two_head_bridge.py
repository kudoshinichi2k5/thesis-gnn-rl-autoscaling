import json, sys, tempfile, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parents[1] / "modeling-common"))
from d1_causal_pipeline import CausalWindowError, CausalWindowLoader, D1Run
from verified_two_head_bridge import CampaignSplitGate


class BridgeContractTests(unittest.TestCase):
    def manifest(self, root):
        p = Path(root) / "campaign_order.json"
        p.write_text(json.dumps({"executions": [
            {"cell_id": "trn", "split": "train", "role": "study"},
            {"cell_id": "val", "split": "validation", "role": "study"},
            {"cell_id": "test", "split": "test", "role": "study"}]}))
        return p

    def test_manifest_blocks_test_and_empty_validation(self):
        with tempfile.TemporaryDirectory() as t:
            gate = CampaignSplitGate(self.manifest(t))
            with self.assertRaisesRegex(CausalWindowError, "not a campaign-authorized"):
                gate.assert_runs([D1Run("x", Path(t) / "test", 0, 1, "test")], "train")
            with self.assertRaisesRegex(CausalWindowError, "Missing independent"):
                gate.assert_runs([], "validation")

    def test_duplicate_manifest_id_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "campaign_order.json"
            p.write_text(json.dumps({"executions": [{"cell_id": "x", "split": "train", "role": "study"}, {"cell_id": "x", "split": "test", "role": "study"}]}))
            with self.assertRaisesRegex(CausalWindowError, "duplicated"):
                CampaignSplitGate(p)


if __name__ == "__main__":
    unittest.main()
