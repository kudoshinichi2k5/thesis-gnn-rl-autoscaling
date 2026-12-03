import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "modeling-common"))

from gatgru_runtime_contract import (  # noqa: E402
    NODE_FEATURES,
    TARGETS,
    RuntimeObservationContractError,
    build_runtime_bin,
)


class LegacyRuntimeContractTests(unittest.TestCase):
    def test_legacy_synthetic_entrypoint_is_removed(self):
        with self.assertRaisesRegex(RuntimeObservationContractError, "legacy synthetic"):
            build_runtime_bin({}, {}, services=(), edges=())

    def test_compatibility_exports_are_shared_contract(self):
        self.assertEqual(NODE_FEATURES, ("client_operation_rps", "cpu_cores", "replicas"))
        self.assertEqual(TARGETS, ("client_operation_rps", "cpu_cores"))


if __name__ == "__main__":
    unittest.main()
