"""If and match used as values."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.formatter import format_source
from mini_runtime.semantics.checker import diagnose
from mini_runtime.tooling.runner import prepare
from tests.support import compile_typed, output, run


class BlockValueTests(unittest.TestCase):
    def assert_output(self, source, expected):
        """Run a program typed, optimized, formatted and in the untyped mode."""
        for mode, code in (("typed", compile_typed(source)), ("optimized", prepare(source, ".", typed=True, optimize=True)),
                           ("formatted", compile_typed(format_source(source))), ("untyped", Compiler().program(parse_source(source)))):
            with self.subTest(mode=mode, source=source):
                self.assertEqual(output(code), expected)

    def assert_error(self, source, message):
        with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
            run(source, typed=True)

    def test_if(self):
        self.assert_output('''
let n = 4
let a = if n > 3 { "alto" } else { "baixo" }
let b = if n < 3 { 1 } else if n < 5 { 2 } else { 3 }
print(a); print(b)
print(1 + if n > 3 { 10 } else { 20 } * 2)
print([if n > 3 { 1 } else { 2 }, 3]); print($"<{if n > 3 { "sim" } else { "não" }}>")
n = if n > 3
{
    let dobro = n * 2
    dobro + 1
}
else { 0 }
print(n)
''', ["alto", "2", "21", "[1, 3]", "<sim>", "9"])

    def test_match(self):
        self.assert_output('''
enum Cor { Verde, Azul(tom: int) }
fn nome(c: Cor) -> string { return match c { Verde { "verde" } Azul(t) { let d = t * 2; $"azul {d}" } } }
print(nome(Cor.Verde)); print(nome(Cor.Azul(3)))
let xs = map(["1", "x", "30"], fn(s: string) => match parse_int(s) { Ok(n) { if n > 9 { 9 } else { n } } Err(e) { -1 } })
print(xs)
print(match xs[0] { 1, 2 { "pouco" } else { "muito" } })
''', ["verde", "azul 6", "[1, -1, 9]", "pouco"])

    def test_only_the_chosen_block_runs_and_in_order(self):
        self.assert_output('''
fn log(x: int) -> int { print(x); return x }
print(log(1) + if log(2) > 1 { log(3) } else { log(4) } * log(5))
print(false and if log(8) > 0 { true } else { false })
let i = 0
while if i < 3 { i < 2 } else { false } { i += 1 }
print(i)
''', ["1", "2", "3", "5", "16", "false", "2"])

    def test_blocks_keep_their_loops_errors_and_names(self):
        self.assert_output('''
let total = if true {
    let t = 0
    for i in range(6) { if i == 1 { continue }; if i == 4 { break }; t += i }
    try { fail("x") } catch e { t += len(e) }
    t
} else { 0 }
print(total)
for i in range(3) {
    try { print(10 + if i == 1 { fail("um") } else { i }) } catch e { print(e) }
}
fn soma(r: Result[int, string]) -> Result[int, string] { let v = 1 + if true { r? } else { 0 }; return Ok(v) }
print(soma(Ok(4))); print(soma(Err("nada")))
''', ["6", "10", "um", "12", "Ok(5)", "Err(nada)"])
        self.assert_error("let a = if true { let z = 1; z } else { 2 }; print(z)", "variável não declarada: z")

    def test_types_come_from_every_block(self):
        self.assert_output('''
let a: Option[int] = if false { Some(1) } else { Nothing() }
let b = if true { [] } else { [1] }
append(b, 2)
let f = if true { fn(x: int) => x + 1 } else { fn(x: int) => x }
let c = if a == a { 5 } else { fail("não") }
print(a); print(b); print(f(1)); print(c)
''', ["Nothing", "[2]", "2", "5"])
        for source, message in (
                ('let a = if true { 1 } else { "x" }', "coluna 30: os blocos do if dão tipos diferentes: int e string"),
                ('let a = match 1 { 1 { 1 } 2 { if true { 1.0 } else { 2.0 } } else { 3 } }', "blocos do .* tipos diferentes: int e float"),
                ('let a: int = if true { "x" } else { "y" }', "esperado int, recebido string"),
                ('let a = if 1 { 2 } else { 3 }', "esperado bool, recebido int"),
                ('let a = if true { fail("x") } else { fail("y") }', "nenhum bloco do if dá um valor"),
                ('fn g() { }; let a = if true { g() } else { 1 }', "g não retorna valor")):
            self.assert_error(source, message)

    def test_blocks_without_a_value_are_refused(self):
        for source, message in (
                ("let a = if true { 1 }", "coluna 9: um if usado como valor precisa de else"),
                ("let a = if true { 1 } else if false { 2 }", "coluna 28: um if usado como valor precisa de else"),
                ("let a = if true { } else { 1 }", "cada bloco de um if usado como valor termina com um valor"),
                ("let a = if true { let b = 1 } else { 1 }", "coluna 19: cada bloco de um if"),
                ("let a = match 1 { 1 { print(1) } else { 1 } }", "cada bloco de um match"),
                ("let a = match 3 { 1 { 2 } }", "match incompleto: falta else"),
                ("fn f() -> int { let a = if true { return 1 } else { 2 }; return a }", "return não pode sair"),
                ("while true { let a = if true { break; 1 } else { 2 } }", "break não pode sair"),
                ("while true { let a = 1 + match 1 { 1 { if true { continue }; 1 } else { 2 } } }", "continue não pode sair")):
            self.assert_error(source, message)

    def test_every_error_is_found(self):
        errors = [str(error) for error in diagnose(parse_source("let a = if true { b } else { 1 }\nlet c = d"))]
        self.assertEqual([error.split(": ")[-1] for error in errors], ["b", "d"])

    def test_match_with_a_subject_in_brackets(self):
        self.assert_output('''
let a = 5
let xs = [1, 2]
match (a + 1) % 4 { 2 { print("dois") } else { print("outro") } }
match (xs)[0] { 1 { print("um") } else { } }
match [3, 4][1] { 4 { print("quatro") } else { } }
print(match (a + 1) % 4 { 2 { "dois" } else { "outro" } })
let b = match [a][0]
{ 5 { "cinco" } else { "" } }
print(b)
''', ["dois", "um", "quatro", "dois", "cinco"])

    def test_match_is_still_a_name(self):
        self.assert_output('''
let match = [1, 2]
match[0] = 5
match[1] += if true { 1 } else { 2 }
if match[0] > 3 { print("a") }
if match == [5, 3] { print("b") }
for x in match { print(x) }
print(if match[0] in {1: 2} { 1 } else { 2 }); print(match[0]); print([match])
''', ["a", "b", "5", "3", "2", "5", "[[5, 3]]"])
        self.assert_output('''
fn match(x: int) -> bool { return x > 1 }
if match(2) { print("f") }
let b = match(3)
print(b); print(match(1) or b)
while match(1) { }
''', ["f", "true", "true"])

    def test_a_function_without_a_name_is_not_a_statement(self):
        self.assert_error("fn(x: int) => x", "esperado identificador")
        self.assert_error("if true { fn(x: int) => x }", "função sem nome")

    def test_nesting_has_a_limit(self):
        for start, end in (("if true { ", " } else { 0 }"), ("match (", ") { 1 { 1 } else { 0 } }"), ("if ", " { true } else { false }")):
            with self.subTest(start=start), self.assertRaisesRegex(ValueError, "profundidade"):
                run("let a = " + start * 3000 + "1" + end * 3000)
        self.assertEqual(run("print(if false { 1 }" + " else if false { 2 }" * 50 + " else { 3 })", typed=True), ["3"])

    def test_modules_and_editor(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "m.mini").write_text("const LIMITE = 3\nfn maior(x: int) -> int { return if x > LIMITE { x } else { LIMITE } }\n", encoding="utf-8")
            source = "import m\nlet a = if m.maior(1) == m.LIMITE { m.maior(9) } else { 0 }\nprint(a)"
            self.assertEqual(output(prepare(source, root, typed=True)), ["9"])
        symbols = Symbols("struct P { nome: string }\nlet p = if true { P(\"a\") } else { P(\"b\") }\nprint(p.nome)")
        self.assertEqual([symbol.type_name for symbol in symbols.all if symbol.name == "p"], ["P"])


if __name__ == "__main__":
    unittest.main()
