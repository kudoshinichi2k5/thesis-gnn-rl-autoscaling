import unittest

from research.ppo105d_v2.joint_action_admission import admit_joint_action


class AdmissionPureTests(unittest.TestCase):
    def test_budget_boundary_and_order_invariance(self):
        names = tuple(f"s{i}" for i in range(10))
        current = {s: 1 for s in names}
        request = {s: 1.0 for s in names}
        left = admit_joint_action([1] * 10, names, current, request,
                                  capacity_profile={"cpu_request_budget_cores": 12.0})
        right = admit_joint_action([1] * 10, tuple(reversed(names)), current, request,
                                   capacity_profile={"cpu_request_budget_cores": 12.0})
        self.assertEqual(sum(left["admitted_action"]), 2)
        self.assertEqual(left["projected_replicas"], right["projected_replicas"])

    def test_minimum_replica_is_never_violated(self):
        names = tuple(f"s{i}" for i in range(10))
        result = admit_joint_action([-1] * 10, names, {s: 1 for s in names},
                                    {s: 0.5 for s in names},
                                    capacity_profile={"cpu_request_budget_cores": 5.0})
        self.assertEqual(result["admitted_action"], [0] * 10)
        self.assertTrue(all(x["reason"] == "min_replicas" for x in result["decisions"]))


if __name__ == "__main__":
    unittest.main()
