"""Generics, collections, loops and the bundled examples."""
import random
import subprocess
import sys
import unittest
from pathlib import Path

from mini_runtime.cli import format_source
from mini_runtime.frontend.compiler import parse_source
from tests.support import compile_typed, output, run_typed


class LanguageTests(unittest.TestCase):
    def test_generics(self):
        source = """
fn id[T](x: T) -> T {
    let copia: T = x
    return copia
}
print(id(3))
print(id("oi"))
"""
        self.assertEqual(run_typed(source), ["3", "oi"])

    def test_generic_mismatch(self):
        with self.assertRaises(ValueError):
            run_typed("fn mesmo[T](a: T, b: T) -> T { return a }; print(mesmo(1, true))")

    def test_result_option(self):
        source = """
let r: Result[int, string] = parse_int("42")
print(unwrap(r))
print(is_ok(parse_int("abc")))
let vazio: Option[int] = Nothing()
print(value_or(vazio, 7))
"""
        self.assertEqual(run_typed(source), ["42", "false", "7"])

    def test_dict(self):
        self.assertEqual(run_typed('let d: dict[string, int] = {"a": 2}; print(d["a"]); print(value_or(get(d, "b"), 0))'),
                         ["2", "0"])
        with self.assertRaises(ValueError):
            run_typed('let d: dict[string, int] = {"a": true}')

    def test_formatter(self):
        source = "if true {\nprint(1)\n} else {\nprint(2)\n}\n"
        formatted = format_source(source)
        self.assertIn("    print(1)", formatted)
        self.assertEqual(formatted, format_source(formatted))

    def test_formatter_keeps_the_line_ending(self):
        for ending in ("\n", "\r\n"):
            with self.subTest(ending=ending):
                source = ending.join(("if true {", "print(1)", "}", ""))
                self.assertEqual(format_source(source), ending.join(("if true {", "    print(1)", "}", "")))

    def test_formatter_keeps_unicode_line_separators_in_strings(self):
        source = 'let s = "a\u2028b"\n'
        self.assertEqual(format_source(source), source)

    def test_examples_check(self):
        root = Path(__file__).resolve().parents[2]
        paths = [path for folder in ("automacao", "linguagem") for path in (root / "examples" / folder).glob("*.mini")]
        for path in sorted(paths):
            result = subprocess.run([sys.executable, str(root / "mini.py"), "check", str(path)],
                                    capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 0, f"{path}: {result.stderr}")

    def test_loops_mutation_named_arguments(self):
        source = """
fn mult(a: int, b: int) -> int { return a * b }
let xs: list[int] = []
for n in range(1, 8) {
    if n == 2 { continue }
    if n == 5 { break }
    append(xs, mult(b: 3, a: n))
}
let counts: dict[string, int] = {"total": 0}
counts["total"] = len(xs)
print(xs)
print(counts["total"])
"""
        self.assertEqual(output(compile_typed(source)), ["[3, 9, 12]", "3"])
        self.assertEqual(output(compile_typed(source, True)), ["[3, 9, 12]", "3"])

    def test_loop_scope_and_errors(self):
        source = """
let n: int = 0
while n < 5 {
    n = n + 1
    if n < 3 { continue }
    if n == 4 { break }
}
print(n)
"""
        self.assertEqual(output(compile_typed(source)), ["4"])
        for source in ("break", "continue", "for x in 1 { print(x) }",
                       "let xs: list[int] = [1]; xs[0] = true"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                compile_typed(source)

    def test_generated_invalid_syntax(self):
        rng = random.Random(719)
        tokens = ["let", "fn", "return", "{", "}", "(", ")", "[", "]", ":", ",", "=", "+", "1", "x", "true"]
        for _ in range(300):
            source = " ".join(rng.choices(tokens, k=rng.randrange(1, 15)))
            try:
                parse_source(source)
            except ValueError:
                pass
