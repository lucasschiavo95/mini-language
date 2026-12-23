"""Default values of parameters and fields."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.semantics.checker import check, diagnose
from mini_runtime.tooling.runner import prepare
from tests.support import output, run_typed


class DefaultTests(unittest.TestCase):
    def assert_output(self, source, expected, folder="."):
        for optimize in (False, True):
            with self.subTest(optimize=optimize):
                self.assertEqual(output(prepare(source, folder, typed=True, optimize=optimize)), expected)

    def assert_refused(self, cases, action=check):
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                action(parse_source(source))

    def test_missing_arguments_take_the_default(self):
        source = """
fn f(a: int, b: int = 2 * 5, c: string = "fim") -> string { return $"{a} {b} {c}" }
print(f(1)); print(f(1, 3)); print(f(1, 3, "x")); print(f(1, c: "y")); print(f(c: "z", a: 4)); print(f(f2()))
fn f2(n: int = -7) -> int { return n }
"""
        expected = ["1 10 fim", "1 3 fim", "1 3 x", "1 10 y", "4 10 z", "-7 10 fim"]
        self.assert_output(source, expected)
        self.assertEqual(output(Compiler().program(parse_source(source))), expected)

    def test_untyped_parameters(self):
        self.assertEqual(output(Compiler().program(parse_source("fn f(a = 1, b = [a2.B]) { print(a); print(b) }; "
                                                                "enum a2 { B }; f(); f(b: 0)"))), ["1", "[B]", "1", "0"])

    def test_each_call_creates_the_value(self):
        self.assert_output("""
struct P { x: int }
fn f(xs: list[int] = [], p: P = P(1)) -> int { append(xs, 1); p.x += 1; return len(xs) + p.x }
print(f()); print(f()); for i in range(2) { print(f([5, 5])) }
""", ["3", "3", "5", "5"])

    def test_generic_functions(self):
        self.assert_output('fn f[T](x: T, xs: list[T] = []) -> int { return len(xs) }; print(f(1)); print(f("a", ["b"]))',
                           ["0", "1"])
        self.assert_refused({"fn f[T](x: T = 1) { }": "esperado T, recebido int"})

    def test_defaults_of_a_module(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "m.mini").write_text(
                "struct P { x: int }\nenum E { A; B(p: P) }\nfn f(p: P = P(3), e: E = E.B(P(4))) { print(p); print(e) }\n"
                "fn g() { f(e: E.A) }", encoding="utf-8")
            self.assert_output("import m\nstruct P { y: int }\nm.f()\nm.f(m.P(1))\nm.g()\n"
                               "fn h(p: m.P = m.P(9), e: m.E = m.E.A) { m.f(p, e) }\nh()",
                               ["P(x=3)", "B(p=P(x=4))", "P(x=1)", "B(p=P(x=4))", "P(x=3)", "A", "P(x=9)", "A"], directory)

    def test_declaration_errors(self):
        cases = {
            "fn f(a: int = 1, b: int) { }": "b precisa de um valor padrão",
            "let x = 1; fn f(a: int = x) { }": "não pode usar variáveis: x; declare x com const",
            "fn f(a: int, b: int = a) { }": "não pode usar variáveis: a",
            "fn g() -> int { return 1 }; fn f(a: int = g()) { }": "não pode chamar funções: g",
            "fn f(a: int = len([1])) { }": "não pode chamar funções: len",
            "fn f(a: int = Ok(1)?) { }": r"não pode usar \?",
        }
        self.assert_refused(cases)
        self.assert_refused(cases, action=lambda nodes: Compiler().program(nodes))
        self.assert_refused({
            'fn f(a: int = "x") { }': "Linha 1, coluna 15: esperado int, recebido string",
            'fn f(xs: list[int] = ["x"]) { }': "esperado int, recebido string",
            "fn f(a: int = 1.5) { }": "esperado int, recebido float",
        })

    def test_constants(self):
        source = """
enum Cor { Azul, Rgb(r: int) }
fn dobro(x: int) -> int { return x * 2 }
struct Tela { largura: int = MAX; cor: Cor = TOM; fn area(t, altura: int = MIN) -> int { let MIN = 1; return t.largura * altura + MIN } }
fn f(a: int = MIN, nome: string = NOME, op: fn(int) -> int = OP, xs: list[int] = [MIN, MAX], vazio: Option[int] = SEM) {
    append(xs, op(a)); print(nome); print(xs); print(vazio)
}
const MIN = 2
const MAX = MIN * 5
const NOME = $"até {MAX}"
const TOM = Cor.Rgb(MAX)
const OP = dobro
const SEM: Option[int] = Nothing()
fn g() { let MIN = 99; f(); f(); print(Tela()); print(Tela(3).area()) }
g()
"""
        expected = [*["até 10", "[2, 10, 4]", "Nothing"] * 2, "Tela(largura=10, cor=Rgb(r=10))", "7"]
        self.assert_output(source, expected)
        self.assertEqual(output(Compiler().program(parse_source(source))), expected)

    def test_constants_of_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "base.mini").write_text("const N = 3", encoding="utf-8")
            Path(directory, "m.mini").write_text(
                "import base\nconst N = base.N + 1\nstruct P { x: int = N, y: int = base.N }\nfn f(n: int = N) -> int { return n }",
                encoding="utf-8")
            self.assert_output("import m\nconst N = 100\nfn g(a: int = m.N, b: int = N) -> int { return a + b }\n"
                               "print(m.f()); print(m.P()); print(g())", ["4", "P(x=4, y=3)", "104"], directory)

    def test_constant_errors(self):
        cases = {
            "const X = [1]; fn f(a: list[int] = X) { }": "Linha 1, coluna 36: .*constante X, que tem uma lista",
            "struct P { x: int }; const X = Some(P(1)); fn f(a: Option[P] = X) { }": "constante X, que tem uma lista",
            "const X = len([1]); const Y = X; fn f(a: int = Y) { }": "constante X, que chama ou cria uma função",
            "const X = fn(x: int) => x; struct P { f: fn(int) -> int = X }": "constante X, que chama ou cria uma função",
            "let n = 1; const X = n; fn f(a: int = X) { }": "constante X, que usa a variável n",
            "const X = if true { let t = 1; t } else { 2 }; fn f(a: int = X) { }": "constante X, que usa a variável t",
            "const X = Y; const Y = X; fn f(a: int = X) { }": "constante X, que depende dela mesma",
            "const a = 1; fn f(a: int, b: int = a) { }": "não pode usar parâmetros: a",
            "if true { const X = 1 }; fn f(a: int = X) { }": "não pode usar variáveis: X",
            "const X = 1; fn f(a: int = X()) { }": "não pode chamar funções: X",
        }
        self.assert_refused(cases)
        self.assert_refused(cases, action=lambda nodes: Compiler().program(nodes))
        self.assert_refused({
            'const X = "a"; fn f(a: int = X) { }': "Linha 1, coluna 30: esperado int, recebido string",
            "const X: Option[int] = Nothing(); fn f(a: Option[string] = X) { }": r"esperado Option\[string\], recebido Option\[int\]",
            "enum E[T] { A(o: Option[T]) }; const X: E[int] = E.A(Nothing()); fn f(a: E[string] = X) { }":
                r"esperado E\[string\], recebido E\[int\]",
        })

    def test_large_constants_are_limited(self):
        doubled = 'const S0 = "a"; ' + "; ".join(f"const S{i} = S{i - 1} + S{i - 1}" for i in range(1, 60))
        self.assert_refused({doubled + "; fn f(a: string = S59) { }": "limite de nós"})
        chain = [f"const S{i} = S{i - 1} + 1" for i in range(1, 2000)] + ["const S0 = 1"]
        for order in (chain, chain[::-1]):
            self.assert_refused({"; ".join(order) + "; fn f(a: int = S1999) { }": "profundidade máxima"})

    def test_missing_type_is_the_only_problem(self):
        errors = diagnose(parse_source('fn f(a = "x") { }'))
        self.assertEqual(len(errors), 1)
        self.assertRegex(str(errors[0]), "tipo")

    def test_call_errors(self):
        self.assert_refused({"fn f(a: int, b: int, c: int = 3) { }; " + call: message for call, message in {
            "f()": "quantidade incorreta de argumentos em f; falta a e b",
            "f(1)": "; falta b",
            "f(1, c: 2)": "; falta b",
            "f(1, 2, 3, 4)": "argumentos em f$",
            "f(1, 2, d: 3)": "desconhecido: d",
            "f(1, d: 3)": "desconhecido: d",
            "f(1, 2, b: 3)": "repetido: b",
            'f(1, 2, "x")': "esperado int, recebido string",
        }.items()})

    def test_many_calls_of_a_large_default_are_limited(self):
        source = f"fn f(xs: list[int] = [{', '.join(['1'] * 2000)}]) {{ }}; " + "; ".join(["f()"] * 100)
        self.assert_refused({source: "valores padrão excedem o limite"})

    def test_fields(self):
        source = """
enum Plano { Gratis; Pago(valor: int) }
struct Endereco { rua: string = "rua"; numero: int = -1 }
struct Conta {
    dono: string
    saldo: int = 2 * 5, plano: Plano = Plano.Gratis
    endereco: Endereco = Endereco(numero: 7)
    tags: list[string] = []
}
let a = Conta("Ana"); let b = Conta("Bia", plano: Plano.Pago(3))
append(a.tags, "x"); a.endereco.numero += 1
print(a); print(b); print(Endereco()); print(Endereco() == Endereco("rua", -1))
fn f(c: Conta = Conta("padrão")) -> int { c.saldo += 1; return c.saldo }
print(f()); print(f()); print([Conta("x").saldo])
"""
        expected = ["Conta(dono=Ana, saldo=10, plano=Gratis, endereco=Endereco(rua=rua, numero=8), tags=['x'])",
                    "Conta(dono=Bia, saldo=10, plano=Pago(valor=3), endereco=Endereco(rua=rua, numero=7), tags=[])",
                    "Endereco(rua=rua, numero=-1)", "true", "11", "11", "[10]"]
        self.assert_output(source, expected)
        self.assertEqual(output(Compiler().program(parse_source(source))), expected)

    def test_recursive_structures(self):
        self.assert_output("struct No { valor: int = 1; proximo: Option[No] = Nothing() }; print(No()); print(No(2, Some(No())))",
                           ["No(valor=1, proximo=Nothing)", "No(valor=2, proximo=Some(No(valor=1, proximo=Nothing)))"])
        cases = {
            "struct A { a: Option[A] = Some(A()) }": "o valor padrão de a em A depende dele mesmo",
            "struct A { b: Option[B] = Some(B()) }; struct B { a: Option[A] = Some(A()) }": "depende dele mesmo",
        }
        self.assert_refused(cases)
        self.assert_refused(cases, action=lambda nodes: Compiler().program(nodes))

    def test_field_errors(self):
        self.assert_refused({
            "struct P { x: int = 1; y: int }": "y precisa de um valor padrão, como o campo anterior",
            'struct P { x: int = "a" }': "Linha 1, coluna 21: esperado int, recebido string",
            "let n = 1; struct P { x: int = n }": "não pode usar variáveis: n",
            "struct P { x: int = len([1]) }": "não pode chamar funções: len",
            "struct P { x: int; y: int; z: int = 1 }; print(P())": "P espera 3 campos; falta x e y",
            "struct P { x: int; y: int; z: int = 1 }; print(P(1, w: 2))": "desconhecido: w",
            "enum E { A(x: int = 1) }": "esperado ','",
        })

    def test_nested_defaults_are_limited(self):
        structs = "struct S0 { x: int = 1 }; " + "; ".join(
            f"struct S{i} {{ a: S{i - 1} = S{i - 1}(); b: S{i - 1} = S{i - 1}() }}" for i in range(1, 40))
        self.assert_refused({structs: "valores padrão excedem o limite de nós"})
        chain = "struct S0 { x: int = 1 }; " + "; ".join(f"struct S{i} {{ a: S{i - 1} = S{i - 1}() }}" for i in range(1, 2000))
        self.assert_refused({"; ".join(reversed(chain.split("; "))): "valores padrão excedem"})

    def test_fields_of_a_module(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "m.mini").write_text("struct P { x: int = 3 }\nstruct Q { p: P = P() }", encoding="utf-8")
            self.assert_output("import m\nstruct R { q: m.Q = m.Q() }\nprint(R())\nprint(m.Q(m.P(1)))",
                               ["R(q=Q(p=P(x=3)))", "Q(p=P(x=1))"], directory)

    def test_labels_in_the_default_of_a_field(self):
        symbols = Symbols("struct P { b: int }\nstruct Q { a: P = P(b: 1); b: int = 2 }\nprint(Q(b: 3).b)\n")
        self.assertEqual(sorted((t.line, t.col) for t in symbols.at((1, 12)).uses), [(1, 12), (2, 21)])
        self.assertEqual(sorted((t.line, t.col) for t in symbols.at((2, 28)).uses), [(2, 28), (3, 9), (3, 15)])

    def test_names_in_defaults_can_be_found(self):
        symbols = Symbols("struct P { x: int }\nfn f(a: P = P(x: 1), b: int = 2) -> int { return b }\nf(b: 3)\n")
        self.assertEqual([(t.line, t.col) for t in symbols.at((1, 8)).uses], [(1, 8), (2, 13), (2, 9)])
        self.assertEqual([(t.line, t.col) for t in symbols.at((3, 3)).uses], [(2, 22), (2, 50), (3, 3)])

    def test_constants_in_defaults_can_be_found(self):
        symbols = Symbols("const N = 1\nfn f(a: int = N + 1) -> int { let N = 2; return a + N }\nstruct P { x: int = N }\n")
        self.assertEqual(sorted((t.line, t.col) for t in symbols.at((1, 7)).uses), [(1, 7), (2, 15), (3, 21)])

    def test_failing_default_points_to_it(self):
        with self.assertRaisesRegex(ValueError, "Linha 1, coluna 15"):
            run_typed("fn f(a: int = 1 % 0) { }\nf()")
