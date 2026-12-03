import unittest
import test_pilot_accounting
import test_e46_r1_executor

suite = unittest.TestSuite()
suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(test_pilot_accounting))
suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(test_e46_r1_executor))
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
