import contextlib
import io
import unittest

from mini_runtime.semantics.checker import check
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.vm import execute


def run(source, typed=False):
    nodes = parse_source(source)
    if typed:
        check(nodes)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        execute(Compiler().program(nodes))
    return output.getvalue().splitlines()


class MiniTests(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(run("print(2 + 3 * 4); print(-(2 + 3))"), ["14", "-5"])

    def test_loop_and_branch(self):
        source = """
let n: int = 0
while n < 3 {
    n = n + 1
}
if n == 3 { print(n) } else { print(0) }
"""
        self.assertEqual(run(source, True), ["3"])

    def test_functions_and_recursion(self):
        source = """
fn fat(n: int) -> int {
    if n <= 1 { return 1 } else { return n * fat(n - 1) }
}
print(fat(5))
"""
        self.assertEqual(run(source, True), ["120"])

    def test_static_type_error(self):
        with self.assertRaisesRegex(ValueError, "esperado int, recebido bool"):
            run("let x: int = 1; x = true", True)

    def test_static_return_and_arguments(self):
        with self.assertRaises(ValueError):
            run("fn f(x: int) -> int { return true }", True)
        with self.assertRaises(ValueError):
            run("fn f(x: int) -> int { return x }; print(f(false))", True)
        with self.assertRaises(ValueError):
            run("fn f(x: int) -> int { if x > 0 { return x } }", True)

    def test_dynamic_and_runtime_types(self):
        self.assertEqual(run("let x = 1; x = 2.5; print(x)"), ["2.5"])
        with self.assertRaises(ValueError):
            run("let x: int = 1; x = 2.5")
        with self.assertRaises(ValueError):
            run("let x = 1; x = 2.5", True)

    def test_scope(self):
        with self.assertRaises(ValueError):
            run("if true { let x = 1 }; print(x)", True)
        self.assertEqual(run("let x = 1; if true { let x = 2; print(x) }; print(x)", True), ["2", "1"])

    def test_errors(self):
        for source in ("print(1 / 0)", "print(@)", "print(x)", "return 1"):
            with self.subTest(source=source):
                with self.assertRaises((ValueError, ZeroDivisionError)):
                    run(source)

    def test_dynamic_function(self):
        self.assertEqual(run("fn dobro(x) { return x * 2 }; print(dobro(4))"), ["8"])


if __name__ == "__main__":
    unittest.main()

