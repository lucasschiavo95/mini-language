import unittest

from mini_runtime.tooling.bench import run_benchmarks


class BenchmarkPermissionTests(unittest.TestCase):
    def test_benchmarks_run_with_restricted_permissions(self):
        report = run_benchmarks(repeat=1)
        self.assertIn("file_io", report["workloads"])
        self.assertIn("process", report["workloads"])


if __name__ == "__main__":
    unittest.main()
