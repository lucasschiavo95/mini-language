"""Compound assignment, text interpolation, fields, membership and functions without a value."""
import unittest

from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.lexer import tokenize
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import output, run_typed


class SyntaxTests(unittest.TestCase):
    def assert_output(self, source, expected):
        """Run a program with and without optimization and in the untyped mode."""
        for optimize in (False, True):
            with self.subTest(optimize=optimize):
                self.assertEqual(output(prepare(source, ".", typed=True, optimize=optimize)), expected)
        with self.subTest("untyped"):
            self.assertEqual(output(Compiler().program(parse_source(source))), expected)

    def assert_refused(self, cases):
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                check(parse_source(source))

    def test_compound_assignment(self):
        source = """
struct P { x: int; ys: list[int] }
let n = 10
n += 5; n -= 1; n *= 3; n %= 5
let f = 3.0
f /= 2.0
let s = "a"
s += "b"
let p = P(1, [1, 2])
p.x += 4; p.ys[-1] *= 10
let d = {"k": [1]}
d["k"][0] += 1
print(n); print(f); print(s); print(p); print(d)
"""
        self.assert_output(source, ["2", "1.5", "ab", "P(x=5, ys=[1, 20])", "{'k': [2]}"])

    def test_target_is_evaluated_once(self):
        source = """
let calls = [0]
let xs = [1, 2]
fn position() -> int { calls[0] += 1; return 1 }
fn values() -> list[int] { calls[0] += 1; return xs }
values()[position()] += 5
print(calls); print(xs)
"""
        self.assert_output(source, ["[2]", "[1, 7]"])

    def test_invalid_assignment(self):
        self.assert_refused({
            "let x = 1; x += 1.0": "conversão explícita",
            "const x = 1; x += 1": "constante",
            "x += 1": "não declarada",
            "1 += 1": "exige variável, índice ou campo",
            "let x = 1; (x) = 2": "exige variável, índice ou campo",
            "struct P { x: int }; let p = P(1); p.x = 1.5": "esperado int, recebido float",
            "struct P { x: int }; let p = P(1); p.y = 1": "campo y não existe",
        })

    def test_fields_change_the_shared_value(self):
        source = """
struct Node { name: string; next: Option[Node] }
fn rename(n: Node) { n.name = "novo" }
let a = Node("a", Nothing())
let all = [a]
rename(all[0])
a.next = Some(Node("b", Nothing()))
print(all[0].name); print(is_some(a.next))
try { a.next = Some(a) } catch e { print("ciclo") }
print(unwrap(a.next).name)
"""
        self.assert_output(source, ["novo", "true", "ciclo", "b"])

    def test_interpolation(self):
        source = r"""
let name = "Ana"; let xs = [1, 2]; let d = {"k": 2.5}
print($"{name}: {len(xs)} {d["k"]} {true}")
print($"{{{xs[0] + 1}}} \"ok\" é {$"[{name}]"}")
print($"" + $"{7}")
"""
        self.assert_output(source, ["Ana: 2 2.5 true", '{2} "ok" é [Ana]', "7"])
        self.assert_refused({
            'print($"{[1]}")': "recebido list",
            'print($"{}")': "esperado valor",
            'print($"{1 2}")': "esperado '}'",
            'print($"a } b")': "use }} para escrever",
            'print($"{1")': "não terminada",
            'print($"a\n")': "não terminada",
            r'print($"\q")': "escape inválido",
        })

    def test_long_interpolation_stays_shallow(self):
        self.assertEqual(run_typed('let n = 1; print(len($"' + "{n}," * 3000 + '"))'), ["6000"])

    def test_names_inside_text_can_be_found(self):
        symbols = Symbols('let nome = "a"\nprint($"é {nome}!")\n')
        self.assertEqual([(token.line, token.col) for token in symbols.at((1, 5)).uses], [(1, 5), (2, 12)])

    def test_functions_without_a_value(self):
        source = """
fn show(n: int) {
    for i in range(3) {
        try { if i == n { return } } finally { print("fim") }
        print(i)
    }
}
show(1)
fn empty() { }
empty()
"""
        self.assert_output(source, ["fim", "0", "fim"])
        self.assert_refused({
            "fn f() { }; print(f())": "f não retorna valor",
            "fn f() { }; let x = f()": "f não retorna valor",
            "fn f() { return 1 }": "não declara retorno",
            "fn f() -> int { return }": "exige um valor int",
            "return": "fora de função",
            'fn f(n: int) { }; spawn("f", 1)': "exige função que retorne",
        })

    def test_membership(self):
        source = """
struct P { x: int }
print("b" in "abc"); print(2 in [1, 2]); print("k" in {"k": 1}); print(3 not in [1, 2]); print(not 1 in [1])
print(P(1) in [P(2), P(1)]); print(1 in []); print("a" in freeze(["a"])); print(1 in {1: 2} and true)
"""
        self.assert_output(source, ["true"] * 4 + ["false", "true", "false", "true", "true"])
        self.assert_refused({
            "print(1 in 2)": "exige string, lista ou dicionário",
            'print("a" in [1])': "não contém string",
            'print(1 in "a")': "não contém int",
        })

    def test_text_comparison(self):
        self.assert_output('print("a" < "b"); print("Z" >= "a"); print("é" > "z"); print("a" <= "a")',
                           ["true", "false", "true", "true"])

    def test_number_forms(self):
        self.assert_output("print(1_000_000); print(1e3); print(2.5E-1); print(-9_223_372_036_854_775_808)",
                           ["1000000", "1000.0", "0.25", "-9223372036854775808"])

    def test_hints_for_other_languages(self):
        for source, message in {"a && b": "use and", "a || b": "use or", "!a": "use not", "'a'": "aspas duplas"}.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                tokenize(source)
        self.assert_refused({
            "let xs = [1]; xs.append(2)": r"escreva append\(xs, ...\)",
            "print(Nothing)": r"escreva Nothing\(...\)",
        })
