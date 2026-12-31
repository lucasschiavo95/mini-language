"""Warnings about code that runs, but probably not as its author wanted."""
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.semantics.checker import check

FUNCTIONS = """struct P { n: int
    fn salvar(p) -> Result[int, string] { return Ok(p.n) }
}
fn f() -> Result[int, string] { return Ok(1) }
fn h[T](x: T) -> Result[T, string] { return Ok(x) }
"""


class WarningTests(unittest.TestCase):
    def warnings(self, source):
        return [str(item) for item in check(parse_source(FUNCTIONS + source))]

    def test_ignored(self):
        for source, message in {
            'delete_file("a")': "Linha 6, coluna 1: o resultado de delete_file é ignorado",
            "if true { f() }": "Linha 6, coluna 11: o resultado de f",
            "try { f() } catch e { print(e) }": "coluna 7: o resultado de f",
            "for i in range(2) { f() }": "resultado de f", "let g = fn() { f() }": "resultado de f",
            "match 1 { 1 { f() } else { } }": "resultado de f", "fn g() { f() }": "resultado de f",
            "P(1).salvar()": "resultado de salvar", "h(1)": "resultado de h", "let r = f(); r": "o resultado é ignorado",
            'map(["a"], delete_file)': "resultado de map é ignorado, e uma falha passaria em silêncio; confira cada um com for",
        }.items():
            with self.subTest(source=source):
                found = self.warnings(source)
                self.assertEqual(len(found), 1)
                self.assertIn(message, found[0])

    def test_used(self):
        for source in ("unwrap(f())", "let r = f()", "print(f())", "match f() { Ok(_) { } Err(e) { print(e) } }", "let _ = f(); let _ = f()",
                       "_ = f()", "let (a, _) = (1, f())", "fn g() -> Result[int, string] { f()?; return f() }", "if is_ok(f()) { print(1) }",
                       "let xs = [1]; append(xs, 2); remove(xs, 0)", "let r = if true { f() } else { f() }", 'if let Ok(n) = f() { print(n) }'):
            with self.subTest(source=source):
                self.assertEqual(self.warnings(source), [])

    def test_name_that_keeps_nothing(self):
        for source, message in {"let _ = 1; print(_)": "variável não declarada: _; _ não guarda o valor",
                                "fn g() { }; let _ = g()": "não retorna valor", "let _ = ausente": "não declarada",
                                "let x = if true { let _ = 1 } else { 2 }": "termina com um valor"}.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                self.warnings(source)

    def test_code_that_never_runs(self):
        for source, message in {
            "fn g() -> int { return 1; print(2) }": "Linha 6, coluna 27: este comando nunca é executado",
            "while true { break; print(1) }": "coluna 21: este comando", "for i in [1] { continue; print(1) }": "este comando",
            'fail("x"); print(1)': "este comando", "fn main() { }": "main nunca é chamada",
            "struct A { a: A }": "nenhum valor de A pode existir", "struct B { c: C }; struct C { b: B }": "nenhum valor de",
        }.items():
            with self.subTest(source=source):
                self.assertRegex("\n".join(self.warnings(source)), message)
        for source in ("fn g(n: int) -> int { if n > 0 { return 1 } else { fail(\"x\") }; return 2 }", "fn main() { }; main()",
                       "struct A { a: Option[A] }", "struct A { a: list[A] }", "let main = 1; print(main)",
                       "fn main() { }; let f = main; f()"):
            with self.subTest(source=source):
                self.assertEqual(self.warnings(source), [])

    def test_variables_that_nothing_reads(self):
        for source in ("fn g() { let sobra = 1 }", "fn g() { const sobra = 1 }", "fn g() { let sobra = 1; sobra = 2 }",
                       "let g = fn() { let sobra = 1 }", "if true { let sobra = 1 }"):
            with self.subTest(source=source):
                self.assertRegex("\n".join(self.warnings(source)), "sobra nunca é usada")
        for source in ("let sobra = 1", "fn g() { let a = 1; print(a) }", "fn g() { let _ = 1 }", "fn g(a: int) { }",
                       "fn g() { let (a, b) = (1, 2); print(a) }", "fn g() { let a = 1; let f = fn() => a; print(f()) }",
                       "for i in range(3) { }", 'fn g() { let a = 1; print($"{a}") }'):
            with self.subTest(source=source):
                self.assertEqual(self.warnings(source), [])


if __name__ == "__main__":
    unittest.main()
