"""Constant folding and removal of unreachable code."""
import random
import unittest

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.optimizer import fold
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import capture, output


def expression(rng, depth):
    if not depth or rng.random() < 0.3:
        n = rng.randrange(0, 20)
        return str(n), n
    left, a = expression(rng, depth - 1)
    right, b = expression(rng, depth - 1)
    op = rng.choice(("+", "-", "*", "%") if b else ("+", "-", "*"))
    value = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "%": lambda: a % b}[op]()
    return f"({left} {op} {right})", value


class OptimizerTests(unittest.TestCase):
    def test_optimization(self):
        source = 'let x: int = 2 + 3 * 4; print(x); print(false and 1 / 0 > 0.0)'
        nodes = parse_source(source)
        check(nodes)
        original = Compiler().program(nodes)
        optimized = Compiler().program(fold(nodes))
        self.assertLess(len(optimized), len(original))
        self.assertEqual(output(original), output(optimized))

    def test_errors_preserved(self):
        nodes = fold(parse_source("print(1 / 0)"))
        with self.assertRaisesRegex(ValueError, "Linha 1, coluna"):
            output(Compiler().program(nodes))

    def test_generated_arithmetic_and_optimizer(self):
        rng = random.Random(20261217)
        cases = [expression(rng, 4) for _ in range(250)]
        source = "\n".join(f"print({expr})" for expr, _ in cases)
        expected = "".join(f"{value}\n" for _, value in cases)
        for optimize in (False, True):
            self.assertEqual(capture(prepare(source, ".", typed=True, optimize=optimize)), expected)

    def test_unreachable_code_is_removed_after_typecheck(self):
        source = """
fn f() -> int {
    try { return 4; print(99) } finally { print(2) }
    print(88)
}
print(f())
"""
        nodes = parse_source(source)
        check(nodes)
        optimized = fold(nodes)
        self.assertEqual(len(optimized[0].body), 2)
        self.assertEqual(len(optimized[0].body[0].body), 1)
        self.assertEqual(output(prepare(source, ".", typed=True, optimize=True)), ["2", "4"])
