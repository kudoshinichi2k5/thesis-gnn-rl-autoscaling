import json
import tempfile
import unittest
from pathlib import Path

from past_arrival_counter import PastArrivalCounter


class PastArrivalCounterTests(unittest.TestCase):
    def test_records_only_emitted_past_events(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "past_arrivals.jsonl"
            counter = PastArrivalCounter(path, clock=lambda: 10.0)
            self.assertEqual(counter.record_emitted(3, timestamp=10), 3)
            self.assertEqual(counter.record_emitted(2, timestamp=20), 5)
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual([r["delta_emitted"] for r in rows], [3, 2])
            self.assertTrue(all(r["unit"] == "exogenous_arrival_events" for r in rows))

    def test_time_must_be_monotonic(self):
        with tempfile.TemporaryDirectory() as t:
            c = PastArrivalCounter(Path(t) / "a.jsonl")
            c.record_emitted(timestamp=2)
            with self.assertRaisesRegex(ValueError, "monotonic"):
                c.record_emitted(timestamp=1)


if __name__ == "__main__":
    unittest.main()
