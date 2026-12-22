"""Benchmark reports, comparison and permissions."""
import unittest

from mini_runtime.tooling.bench import run_benchmarks
from tools.bench_memory import regressions
from tools.bench_vm import percentile95
from tools.compare_benchmarks import compare


class BenchmarkTests(unittest.TestCase):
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

    def test_benchmarks_run_with_restricted_permissions(self):
        report = run_benchmarks(repeat=1)
        self.assertIn("file_io", report["workloads"])
        self.assertIn("process", report["workloads"])
