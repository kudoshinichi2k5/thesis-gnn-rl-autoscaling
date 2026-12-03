import unittest

from research.fit_action_conditioned_dynamics import _replay_state_mismatches


class ReplayAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.simulated = {
            "frontend": 3,
            "cartservice": 2,
            "currencyservice": 2,
            "productcatalogservice": 2,
            "recommendationservice": 2,
        }

    def test_exact_recorded_vector_is_aligned(self):
        self.assertEqual(
            _replay_state_mismatches(self.simulated, dict(self.simulated)),
            {},
        )

    def test_prior_rejected_action_is_detected_before_next_action(self):
        source = dict(self.simulated, currencyservice=3)

        mismatches = _replay_state_mismatches(self.simulated, source)

        self.assertEqual(
            mismatches,
            {"currencyservice": {"simulator": 2, "recorded": 3}},
        )

    def test_incomplete_source_vector_fails_closed(self):
        source = dict(self.simulated)
        del source["recommendationservice"]

        mismatches = _replay_state_mismatches(self.simulated, source)

        self.assertEqual(
            mismatches["recommendationservice"],
            {"simulator": 2, "recorded": None},
        )


if __name__ == "__main__":
    unittest.main()
