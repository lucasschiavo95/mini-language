"""Specification tests for numeric rules and constant bindings."""
from pathlib import Path
import random
import tempfile
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.semantics.checker import check
from mini_runtime.runtime.numeric import INT_MIN, INT_MAX, arithmetic
from mini_runtime.tooling.bytecode import load, save
from mini_runtime.tooling.runner import prepare
from tests.tooling.test_toolchain import output


class SafetyRulesTests(unittest.TestCase):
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
        for source in ("print(9223372036854775808)", "print(1 + 2.0)", "print(1 == 1.0)"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                check(parse_source(source))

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
