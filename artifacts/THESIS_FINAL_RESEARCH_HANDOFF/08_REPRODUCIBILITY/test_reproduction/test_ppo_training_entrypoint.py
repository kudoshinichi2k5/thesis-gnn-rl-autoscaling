import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "modeling-common"))
from ppo_training_entrypoint import verify_adapted_checkpoint


class PPOGateTests(unittest.TestCase):
    def test_checkpoint_bytes_and_scientific_gates_are_required(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "model.pt"; p.write_bytes(b"checkpoint")
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            with self.assertRaisesRegex(RuntimeError, "VALID"):
                verify_adapted_checkpoint(p, sha, {"closed_loop_89d_pass": True})
            self.assertEqual(verify_adapted_checkpoint(p, sha, {
                "valid_evaluation_pass": True, "closed_loop_89d_pass": True}), sha)
            with self.assertRaisesRegex(RuntimeError, "SHA256"):
                verify_adapted_checkpoint(p, "0" * 64, {
                    "valid_evaluation_pass": True, "closed_loop_89d_pass": True})


if __name__ == "__main__":
    unittest.main()
