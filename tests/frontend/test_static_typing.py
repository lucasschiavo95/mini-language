"""Regression tests for static inference and explicit conversions."""
from pathlib import Path
import tempfile
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.tooling.test_toolchain import output


class StaticTypingTests(unittest.TestCase):
    def run_mini(self, source, directory="."):
        return output(prepare(source, directory, typed=True))

    def test_dynamic_annotations_are_rejected(self):
        for source in (
            "let x: any = 1",
            'let xs: list[any] = [1, "two"]',
            "fn f(x: any) -> int { return 1 }",
            'let xs = [1, "two"]',
            'let n: int = "bad"',
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                check(parse_source(source))

    def test_safe_conversions(self):
        self.assertEqual(self.run_mini("""
let entrada = "42"
print(unwrap(to_int(entrada)))
print(is_ok(to_int("3.5")))
print(unwrap(to_float("1.25")))
print(is_ok(to_float("nan")))
print(unwrap(to_string(true)))
print(is_ok(to_int(true)))
"""), ["42", "false", "1.25", "false", "true", "false"])
        with self.assertRaises(ValueError):
            check(parse_source('print(to_int([1]))'))

    def test_contextual_collection_inference(self):
        self.assertEqual(self.run_mini("""
fn numbers() -> list[int] { return [] }
fn first(xs: list[int]) -> int { return xs[0] }
let xs: list[int] = []
xs = [4, 5]
print(first([3, 2]))
print(numbers())
print(xs)
"""), ["3", "[]", "[4, 5]"])

    def test_module_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "lib.mini").write_text(
                'fn convert(x: string) -> int { return unwrap(to_int(x)) }', encoding="utf-8")
            self.assertEqual(self.run_mini('import lib; print(lib.convert("8"))', directory), ["8"])
            with self.assertRaises(ValueError):
                self.run_mini('import lib; print(lib.convert(8))', directory)
