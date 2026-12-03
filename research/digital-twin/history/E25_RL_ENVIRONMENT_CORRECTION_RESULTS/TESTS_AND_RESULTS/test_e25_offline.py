import json,unittest
from pathlib import Path
class E25Offline(unittest.TestCase):
 def setUp(self): self.r=Path(__file__).resolve().parents[1]/'E25_RL_ENVIRONMENT_CORRECTION_RESULTS'
 def test_fixture(self):
  x=json.loads((self.r/'MATCHED_VALIDATION/decision.json').read_text()); self.assertEqual(x['fixture_reproduction'],'PASS'); self.assertTrue(x['fixture_equal_observation_alias'])
 def test_no_promotion(self):
  x=json.loads((self.r/'MATCHED_VALIDATION/decision.json').read_text()); self.assertEqual(x['candidate_status'],'NO_PROMOTION')
 def test_inventory(self):
  x=json.loads((self.r/'NATIVE_WORKLOAD_DIAGNOSTICS/inventory_summary.json').read_text()); self.assertEqual(x['capacity_scenarios'],9); self.assertEqual(x['initial_replica_modes'],2)
