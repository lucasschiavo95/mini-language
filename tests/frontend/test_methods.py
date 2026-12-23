"""Methods of structures and enums."""
import tempfile
import time
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import dump, load
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.formatter import format_source
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import output

ACCOUNT = """
struct Conta {
    dono: string
    saldo: int = 0
    fn mais(conta, valor: int = 1, nota: string = "x") -> Conta { conta.saldo += valor; print(nota); return conta }
    regra: fn(int) -> int = dobro
    fn ver(conta) -> string { return $"{conta.dono}={conta.saldo}" }
    fn nada(conta) { conta.saldo = 0 }
    fn aplicar[T](conta, f: fn(int) -> T, xs: list[T] = []) -> list[T] { append(xs, f(conta.saldo)); return xs }
}
enum Cor { Verde; fn nome(cor) -> string { return match cor { Verde { "verde" } Azul(tom) { $"azul {tom}" } } }, Azul(tom: int) }
fn dobro(n: int) -> int { return n * 2 }
let c = Conta("Ana")
"""


class MethodTests(unittest.TestCase):
    def assert_output(self, source, expected, folder="."):
        """Check the output with and without types and optimization."""
        for typed, optimize in ((True, False), (True, True), (False, False), (False, True)):
            with self.subTest(typed=typed, optimize=optimize):
                code = prepare(source, folder, typed=typed, optimize=optimize)
                self.assertEqual(output(code), expected)
                if typed:
                    self.assertNotIn("METHOD", str(code))

    def assert_refused(self, cases, typed=True, prefix=ACCOUNT):
        for source, message in cases.items():
            with self.subTest(source=source, typed=typed), self.assertRaisesRegex(ValueError, message):
                output(prepare(prefix + source, ".", typed=typed))

    def test_calls(self):
        cases = {
            "print(c.mais(2, \"a\").mais().ver())": ["a", "x", "Ana=3"],
            "c.mais(nota: \"b\", valor: 4); print(c.ver())": ["b", "Ana=4"],
            "c.mais(3, nota: \"d\"); c.nada(); print(c.ver())": ["d", "Ana=0"],
            "print(c.aplicar(fn(n) => n + 1)); print(c.aplicar(fn(n) => $\"{n}\", [\"q\"]))": ["[1]", "['q', '0']"],
            "print(c.regra(4)); print(Conta(\"B\", 2).ver())": ["8", "B=2"],
            "let cs = [c, Conta(\"B\")]; print(map(cs, fn(q) => q.ver())); print(cs[1].ver())": ["['Ana=0', 'B=0']", "B=0"],
            "print(Cor.Verde.nome()); print(Cor.Azul(2).nome()); let k = Cor.Azul(3); print(k.nome())": ["verde", "azul 2", "azul 3"],
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assert_output(ACCOUNT + source, expected)

    def test_each_type_has_its_own_names(self):
        self.assert_output("""
struct A { n: int; fn f(a, x: int = 1) -> int { return a.n + x } }
struct B { n: int; fn f(b, y: int = 5, x: int = 2) -> int { return b.n * y * x } }
struct C { f: fn(int) -> int }
fn neg(n: int) -> int { return -n }
fn f(n: int) -> int { return n }
print(A(1).f()); print(B(2).f()); print(B(2).f(x: 1)); print(A(1).f(x: 7)); print(C(neg).f(3)); print(f(9))
""", ["2", "20", "10", "8", "-3", "9"])

    def test_order_of_evaluation(self):
        source = """
struct A { n: int; f: fn(int) -> int; fn m(a, x: int, y: int = 4) -> int { return a.n * 100 + x * 10 + y } }
struct B { m: fn(int) -> int }
fn diga(n: int) -> int { print(n); return n }
fn novo(n: int) -> A { print("novo"); return A(n, diga) }
fn troca(b: B) -> int { b.m = fn(n: int) => 0; return 5 }
print(novo(1).m(y: diga(2), x: diga(3)))
let b = B(diga); print(b.m(troca(b)))
"""
        self.assert_output(source, ["novo", "2", "3", "132", "5", "5"])

    def test_defaults_are_created_by_each_call(self):
        self.assert_output("struct A { n: int; fn f(a, xs: list[int] = []) -> int { append(xs, a.n); return len(xs) } }\n"
                           "let a = A(1); print(a.f()); print(a.f()); print(a.f([1, 2]))", ["1", "1", "3"])

    def test_methods_of_a_module(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "m.mini").write_text(
                "struct P { x: int; fn mais(p, n: int = 1) -> P { p.x += n; return p } }\n"
                "enum E { A, B(n: int); fn nome(e) -> string { return if e == E.A { \"a\" } else { \"b\" } } }\n"
                "const ZERO = P(0)\nfn novo() -> P { return P(5).mais() }\n", encoding="utf-8")
            self.assert_output("import m as k\nstruct m { x: int; fn novo(a) -> int { return a.x }; fn mais(a) -> int { return 0 } }\n"
                               "print(k.novo().mais(2)); print(k.ZERO.mais().mais(n: 3)); print(k.E.A.nome() + k.E.B(1).nome())\n"
                               "print(m(8).novo() + m(1).mais()); let ps: list[k.P] = [k.P(1)]; print(ps[0].mais().x)",
                               ["P(x=8)", "P(x=4)", "ab", "8", "2"], directory)
            for typed in (True, False):
                for source, message in {"m.P.mais(m.P(1))": r"mais é um método; escreva valor\.mais",
                                        'spawn("m.P.mais", m.P(1))': "mais é um método"}.items():
                    with self.subTest(source=source, typed=typed), self.assertRaisesRegex(ValueError, message):
                        prepare("import m\n" + source, directory, typed=typed)

    def test_declaration_errors(self):
        cases = {
            "struct A { x: int; fn x(a) { } }": "A já tem x",
            "struct A { fn x(a) { }; x: int }": "A já tem x",
            "struct A { fn f(a) { }; fn f(a) { } }": "A já tem f",
            "enum A { B; fn B(a) { } }": "A já tem B",
            "enum A { fn b(a) { } }": "ao menos uma variante",
            "struct A { x: int; fn f() { } }": r"primeiro parâmetro, sem tipo.*como em fn f\(a\)",
            "struct A { x: int; fn f(a: A) { } }": "escreva só o nome",
            "struct A { x: int; fn f(a = 1) { } }": "escreva só o nome",
        }
        for typed in (True, False):
            self.assert_refused(cases, typed, prefix="")
        self.assert_refused({"struct A { x: int; fn f(a, b) { } }": "declare o tipo",
                             "struct A { x: int; fn f(a) -> int { } }": r"a função A\.f precisa retornar"}, prefix="")

    def test_call_errors(self):
        cases = {
            "c.maiss()": r"Linha 14, coluna 3: Conta não tem o método maiss; você quis dizer 'mais'",
            "c.saldos()": "você quis dizer 'saldo'",
            "c.dobro()": r"escreva dobro\(c, \.\.\.\)",
            "\"a\".len()": r"string não tem o método len; escreva len\(valor, \.\.\.\)",
            "c.mais(1, \"a\", 2)": r"quantidade incorreta de argumentos em Conta\.mais",
            "c.aplicar()": "falta f",
            "c.mais(\"a\")": "esperado int, recebido string",
            "print(c.nada())": r"Conta\.nada não retorna valor",
            "let f = c.mais": "mais é um método de Conta",
            "print(Cor.Verde.nome)": "nome é um método de Cor",
        }
        self.assert_refused(cases)
        both = {
            "c.mais(quanto: 1)": "Argumento desconhecido: quanto",
            "c.mais(conta: c)": "Argumento desconhecido: conta",
            "c.mais(1, valor: 1)": "Argumento repetido",
            "c.regra(n: 1)": "(?i)argumentos nomeados exigem",
            "Conta.mais(c)": "mais é um método",
            "c.saldo()": "função",
            "c.saldo.ver()": "int não tem o método ver",
        }
        for typed in (True, False):
            self.assert_refused(both, typed)

    def test_error_shows_the_method(self):
        source = "struct A { n: int; fn f(a) -> int { return a.g() }; fn g(a) -> int { return a.n // 0 } }\nprint(A(1).f())"
        for typed in (True, False):
            with self.subTest(typed=typed), self.assertRaisesRegex(ValueError, r"(?s)em A\.g .*em A\.f "):
                output(prepare(source, ".", typed=typed))

    def test_bytecode_without_types(self):
        code = Compiler().program(parse_source(ACCOUNT + "print(c.mais(nota: \"b\").ver())"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "x.mbc")
            path.write_bytes(dump(code))
            self.assertEqual(output(load(path)), ["b", "Ana=1"])

    def test_long_chains_are_checked_in_linear_time(self):
        start = time.perf_counter()
        check(parse_source("struct A { fn f(a) -> A { return a }; g: fn(int) -> A }\nfn n(x: int) -> A { return A(n) }\n"
                           f"let a = n(1); a{'.f()' * 40}; a{'.g(1)' * 40}"))
        self.assertLess(time.perf_counter() - start, 5)

    def test_formatter(self):
        source = "struct A {\nn: int\n\nfn f(a) -> int {\nreturn a.n\n}\n}\n"
        self.assertEqual(format_source(source), "struct A {\n    n: int\n\n    fn f(a) -> int {\n        return a.n\n    }\n}\n")


if __name__ == "__main__":
    unittest.main()
