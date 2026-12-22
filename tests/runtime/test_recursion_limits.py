import unittest

from mini_runtime.tooling.runner import prepare
from mini_runtime.runtime.vm import execute
from tests.tooling.test_toolchain import output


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
            self.assertIn("Limite de recursão atingido", str(error))

    def test_deep_json_returns_error(self):
        source = """let s = "["
for i in range(18) { s = s + s }
print(unwrap_err(json_parse(s)))"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["JSON excede a profundidade máxima"])

    def test_index_error_is_localized(self):
        with self.assertRaisesRegex(ValueError, "Índice fora do intervalo"):
            execute(prepare("let xs = [1]; print(xs[5])", ".", typed=True))


class EarlyExitTests(unittest.TestCase):
    def test_finally_can_replace_error_and_return(self):
        source = """fn f() -> int { try { assert(false); return 1 } finally { return 2 } }
fn g() -> int { for i in range(3) { try { return i } finally { if i < 2 { continue } } }; return 9 }
print(f()); print(g())"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["2", "2"])
