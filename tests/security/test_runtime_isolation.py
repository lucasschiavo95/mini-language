"""Regression tests for isolated task arguments."""
import unittest

from mini_runtime.tooling.runner import prepare
from tests.tooling.test_toolchain import output


class RuntimeIsolationTests(unittest.TestCase):
    def test_parallel_map_copies_mutable_arguments(self):
        source = """
fn mutate(xs: list[int]) -> int {
    append(xs, 9)
    return len(xs)
}
let xs: list[int] = [1]
print(parallel_map("mutate", [xs, xs]))
print(xs)
"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["[2, 2]", "[1]"])
