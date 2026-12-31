"""Numeric rules and constant bindings."""
import random
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.runtime.numeric import arithmetic, INT_MAX, INT_MIN
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import output


class NumberAndConstantTests(unittest.TestCase):
    def test_constants_and_shadowing(self):
        source = """
const n: int = 2
if true {
    let n = 3
    n = 4
    print(n)
}
print(n)
"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["4", "2"])
        for source in ("const n = 1; n = 2", "const n = 1; if true { n = 2 }"):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "constante"):
                check(parse_source(source))

    def test_constant_bytecode_roundtrip_and_runtime_guard(self):
        code = prepare("const n = 1; print(n)", ".", typed=True)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.mbc"
            save(path, code)
            self.assertEqual(output(load(path)), ["1"])
        code = prepare("const n = 1; n = 2", ".", typed=False)
        with self.assertRaisesRegex(ValueError, "constante"):
            output(code)

    def test_numeric_boundaries(self):
        self.assertEqual(output(prepare("""
print(-9223372036854775808)
print(9223372036854775807)
try { print(9223372036854775807 + 1) } catch e { print("overflow") }
try { print(-(-9223372036854775808)) } catch e { print("overflow") }
try { print(1 / 0) } catch e { print("zero") }
""", ".", typed=True)), ["-9223372036854775808", "9223372036854775807", "overflow", "overflow", "zero"])
        for source in ("print(9223372036854775808)", "print(1 + 0 + 2.0)", "print(1 + 0 == 1.0)"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                check(parse_source(source))

    def test_generic_function_takes_literals(self):
        source = """
fn first[T](xs: list[T], other: T) -> T { return xs[0] }
fn size[T](d: dict[string, T]) -> int { return len(d) }
print(first([4, 5], 0)); print(first(["a"], "b")); print(size({"a": 1}))
"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["4", "a", "1"])
        with self.assertRaisesRegex(ValueError, "esperado int, recebido string"):
            check(parse_source('fn f[T](x: T, xs: list[T]) -> T { return x }; print(f(1, ["a"]))'))

    def test_remainder_follows_the_divisor(self):
        cases = {"-7 % 3": "2", "7 % -3": "-2", "-7 % -3": "-1", "2 + 7 * 5 % 4": "5", "-7.5 % 2.0": "0.5",
                 "-9223372036854775808 % -1": "0", "(0 - 1) % 5": "4"}
        for optimize in (False, True):
            for expression, expected in cases.items():
                with self.subTest(expression=expression, optimize=optimize):
                    self.assertEqual(output(prepare(f"print({expression})", ".", typed=True, optimize=optimize)),
                                     [expected])
        for expression in ("7 % 0", "7.0 % 0.0"):
            with self.subTest(expression=expression), self.assertRaisesRegex(ValueError, "divisão por zero"):
                output(prepare(f"print({expression})", ".", typed=True))
        for expression in ("(7 + 0) % 2.0", '"a" % 2', "true % 2"):
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                check(parse_source(f"print({expression})"))

    def test_conversion_overflow_is_result(self):
        self.assertEqual(output(prepare('print(is_ok(to_int("9223372036854775808")))', ".", typed=True)), ["false"])

    def test_integer_arithmetic_properties(self):
        rng = random.Random(42)
        values = [INT_MIN, INT_MAX, -1, 0, 1] + [rng.randrange(INT_MIN, INT_MAX) for _ in range(50)]
        for a in values:
            for b in values:
                for op, expected in (("ADD", a + b), ("SUB", a - b), ("MUL", a * b)):
                    if INT_MIN <= expected <= INT_MAX:
                        self.assertEqual(arithmetic(op, a, b), expected)
                    else:
                        with self.assertRaises(ValueError):
                            arithmetic(op, a, b)
