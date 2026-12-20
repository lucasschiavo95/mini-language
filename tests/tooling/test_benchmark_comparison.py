import unittest

from tools.compare_benchmarks import compare


class BenchmarkComparisonTests(unittest.TestCase):
    def test_changes_and_environment_validation(self):
        before = {"python": "3.11", "platform": "test", "repeat": 3,
                  "workloads": {"loop": {"compile_ms_median": 2, "run_ms_median": 10}}}
        after = {**before, "workloads": {"loop": {"compile_ms_median": 2, "run_ms_median": 8}}}
        self.assertEqual(compare(before, after)["loop"]["run_ms_median"]["change_percent"], -20)
        with self.assertRaises(ValueError):
            compare(before, {**after, "platform": "other"})
