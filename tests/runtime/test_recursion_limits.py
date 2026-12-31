import sys
import unittest

from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare
from tests.support import output


class RecursionLimitTests(unittest.TestCase):
    def test_nested_try_reports_mini_error(self):
        source = """fn f(n: int) -> int {
  try { try { try { try { if n == 0 { return 0 }
  return f(n - 1) } finally { } } finally { } } finally { } } finally { }
}
print(f(190))"""
        try:
            self.assertEqual(output(prepare(source, ".", typed=True)), ["0"])
        except ValueError as error:
            self.assertIn("Limite de chamadas atingido", str(error))

    def test_deep_json_returns_error(self):
        source = """let s = "["
for i in range(18) { s = s + s }
print(unwrap_err(json_parse(s)))"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["JSON excede a profundidade máxima"])

    def test_index_error_is_localized(self):
        with self.assertRaisesRegex(ValueError, "Índice fora do intervalo"):
            execute(prepare("let xs = [1]; print(xs[5])", ".", typed=True))

    def test_deep_calls(self):
        source = "fn g(n: int) -> int { if n == 0 { return 0 }; return 1 + g(n - 1) }; print(g(2500))"
        if sys.version_info >= (3, 11):
            self.assertEqual(output(prepare(source, ".", typed=True)), ["2500"])
        with self.assertRaisesRegex(ValueError, "Limite de chamadas atingido"):
            output(prepare("fn f(n: int) -> int { return f(n + 1) }; print(f(0))", ".", typed=True))

    def test_deep_data(self):
        source = """struct No { v: int, resto: Option[No] }
fn monta(n: int) -> Option[No] {
    let l: Option[No] = Nothing()
    for i in range(n) { l = Some(No(i, l)) }
    return l
}
let a = monta(20000)
print(a == monta(20000)); print(a == monta(19999)); print(a); print(a in [monta(3), a])
let d: dict[string, Option[No]] = {}
d["a"] = a
match a { Some(n) { try { n.resto = a } catch e { print(e) } } Nothing { } }"""
        self.assertEqual(output(prepare(source, ".", typed=True)), [
            "true", "false", "".join(f"Some(No(v={i}, resto=" for i in reversed(range(20000))) + "Nothing" + "))" * 20000, "true",
            "Linha 11, coluna 27: Coleções cíclicas não são permitidas"])

    def test_deep_source(self):
        branches = "".join(f" else if n == {i} {{ return {i} }}" for i in range(1, 150 if sys.version_info < (3, 11) else 240))
        source = f"fn f(n: int) -> int {{ if n == 0 {{ return 0 }}{branches} else {{ return -1 }} }}; print(f(140))"
        self.assertEqual(output(prepare(source, ".", typed=True)), ["140"])
        for source, message in {"(" * 200 + "1" + ")" * 200: "profundidade máxima", " + ".join(["1"] * 3000): "profundidade máxima"}.items():
            with self.assertRaisesRegex(ValueError, message):
                prepare(f"print({source})", ".", typed=True)


class EarlyExitTests(unittest.TestCase):
    def test_finally_can_replace_error_and_return(self):
        source = """fn f() -> int { try { assert(false); return 1 } finally { return 2 } }
fn g() -> int { for i in range(3) { try { return i } finally { if i < 2 { continue } } }; return 9 }
print(f()); print(g())"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["2", "2"])
