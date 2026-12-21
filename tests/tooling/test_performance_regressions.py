import unittest

from tools.bench_memory import regressions
from tools.compare_benchmarks import compare


class PerformanceRegressionTests(unittest.TestCase):
    def test_memory_threshold_and_environment(self):
        before = {"python": "3.12", "platform": "test", "repeat": 2,
                  "workloads": {"a": {"run_peak_bytes": 100}}}
        after = {**before, "workloads": {"a": {"run_peak_bytes": 125}}}
        self.assertEqual(len(regressions(before, after, 20)), 1)
        self.assertEqual(regressions(before, after, 25), [])
        with self.assertRaises(ValueError):
            regressions(before, {**after, "platform": "other"}, 20)

    def test_time_comparison(self):
        before = {"python": "3.12", "platform": "test", "repeat": 2, "warmup": 1,
                  "workloads": {"a": {"compile_ms_median": 10, "run_ms_median": 20}}}
        after = {**before, "workloads": {"a": {"compile_ms_median": 10, "run_ms_median": 25}}}
        self.assertEqual(compare(before, after)["a"]["run_ms_median"]["change_percent"], 25)
