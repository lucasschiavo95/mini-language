import unittest

from tools.compare_benchmarks import compare
from tools.bench_vm import percentile95


class BenchmarkComparisonTests(unittest.TestCase):
    def test_percentile_and_warmup_compatibility(self):
        self.assertEqual(percentile95([4, 1, 3, 2]), 4)
        self.assertEqual(percentile95(list(range(1, 101))), 95)
        report = {"python": "3.11", "platform": "test", "repeat": 3,
                  "warmup": 1, "workloads": {}}
        with self.assertRaises(ValueError):
            compare(report, {**report, "warmup": 2})

    def test_changes_and_environment_validation(self):
        before = {"python": "3.11", "platform": "test", "repeat": 3,
                  "workloads": {"loop": {"compile_ms_median": 2, "run_ms_median": 10}}}
        after = {**before, "workloads": {"loop": {"compile_ms_median": 2, "run_ms_median": 8}}}
        self.assertEqual(compare(before, after)["loop"]["run_ms_median"]["change_percent"], -20)
        with self.assertRaises(ValueError):
            compare(before, {**after, "platform": "other"})
