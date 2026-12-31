"""Integers written where a float is expected."""
import unittest

from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.tooling.runner import prepare
from tests.support import output, run_typed


class DecimalTests(unittest.TestCase):
    def assert_output(self, source, expected):
        self.assertEqual(output(prepare(source, ".", typed=True)), expected)

    def test_declared_types(self):
        self.assert_output("""let a: float = 1; let b: list[float] = [1, -2, 0.5]; let c: dict[string, float] = {"a": 1}
let d: Option[list[float]] = Some([1]); let e: Result[float, string] = Ok(2); let f: (float, int, Option[float]) = (1, 2, Some(3))
let g: list[float] = [1] + [2]; let h: float = if a > 0 { 1 } else { 2.5 }; let i: list[float] = [1 for x in [0]]
print(a); print(b); print(c); print(d); print(e); print(f); print(g); print(h); print(i); a = 3; b[0] = 4; print(a); print(b[0])""",
                           ["1.0", "[1.0, -2.0, 0.5]", "{'a': 1.0}", "Some([1.0])", "Ok(2.0)", "(1.0, 2, Some(3.0))", "[1.0, 2.0]", "1.0", "[1.0]", "3.0", "4.0"])

    def test_calls_fields_and_results(self):
        self.assert_output("""struct P { x: float = 1, n: int = 1
    fn mais(p, y: float = 2) -> float { return p.x + y } }
enum F { Raio(r: float) }
struct Caixa[T] { v: T }
fn meio(x: float = 1) -> float { return x / 2 }
fn um() -> Option[float] { return Some(1) }
fn par[T](a: T, b: T) -> list[T] { return [a, b] }
print(P()); print(P(2, 3).mais(4)); print(P().mais()); print(copy(P(), x: 5)); print(F.Raio(1)); print(meio()); print(meio(3)); print(um())
let c: Caixa[float] = Caixa(1); print(c); print(Caixa(1)); print(par(1.5, 1)); print(par(1, 2)); let f: fn(float) -> float = fn(x) => x * 2; print(f(1))""",
                           ["P(x=1.0, n=1)", "6.0", "3.0", "P(x=5.0, n=1)", "Raio(r=1.0)", "0.5", "1.5", "Some(1.0)", "Caixa(v=1.0)", "Caixa(v=1)",
                            "[1.5, 1.0]", "[1, 2]", "2.0"])

    def test_operators_and_builtins(self):
        self.assert_output("""let x = 2.5; let xs = [x]; x += 1; append(xs, 1); insert(xs, 0, 1)
print(x * 2); print(2 - x); print(x > 3); print(x == 3); print(1 in xs); print(xs); print(max(x, 4)); print(pow(2, 0.5)); print(floor(2))
print(value_or(parse_float("a"), 0)); print(-9223372036854775808 < x); print(max(1, 2)); print(1 / 2)""",
                           ["7.0", "-1.5", "true", "false", "true", "[1.0, 2.5, 1.0]", "4.0", "1.4142135623730951", "2", "0.0", "true", "2", "0.5"])

    def test_values_that_keep_their_type(self):
        different, wrong = "números de tipos diferentes", "esperado float, recebido int; use as_float"
        for source, message in {
            "let n = 1; print(n * 2.5)": different, "print(1 + 1 + 2.5)": different, "print(len([1]) == 1.0)": different,
            "let n = 1; let x: float = n": wrong, "let x: float = 1 + 1": wrong, "let n = 1; let x: list[float] = [n]": wrong,
            "let x: float = 9007199254740993": wrong, "print(9007199254740993 + 0.5)": different,
            "let x: float = 1" + "0" * 400: "64 bits", "let x: float = 1180591620717411303424": "64 bits", "print(max(1.5, 1180591620717411303424))": "64 bits",
            "const N = 1; print(N * 2.5)": different, "const N = 1; fn f(x: float = N) { print(x) }; f()": wrong,
            "const N = (1, 2); fn f(x: (float, int) = N) { print(x) }; f()": wrong,
            "const N: float = 1; fn f(x: int = N) { print(x) }; f()": "esperado int, recebido float",
            "let x: float = true": "recebido bool", 'let x: float = "1"': "use parse_float", "print([1, 2.5])": "tipos iguais",
            "print(2.5 & 1)": "& exige int, recebido float", "let x: int = 1.0": "esperado int, recebido float",
        }.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                run_typed(source)

    def test_constants_in_defaults(self):
        self.assert_output("""type Preco = float
const N = -1; const M: Preco = -1; const T: (float, Option[Preco]) = (1, Some(2))
fn f(a: int = N, b: float = M, c: float = 1, d: int = 1, t: (float, Option[float]) = T) { print((a, b, c, d, t)) }
f(); f(d: 2); print(N); print(M); print(T)""",
                           ["(-1, -1.0, 1.0, 1, (1.0, Some(2.0)))", "(-1, -1.0, 1.0, 2, (1.0, Some(2.0)))", "-1", "-1.0", "(1.0, Some(2.0))"])


if __name__ == "__main__":
    unittest.main()
