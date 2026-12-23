"""Type parameters of structures and enums."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import dump, load
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.formatter import format_source
from mini_runtime.semantics.checker import check, diagnose
from mini_runtime.tooling.runner import prepare
from tests.support import output

TYPES = """
struct Pilha[T] {
    itens: list[T] = []
    fn mais(p, x: T) -> Pilha[T] { append(p.itens, x); return p }
    fn topo(p) -> Option[T] { if len(p.itens) == 0 { return Nothing() }; return Some(p.itens[-1]) }
    fn leva[U](p, f: fn(T) -> U) -> Pilha[U] { return Pilha(map(p.itens, f)) }
}
struct Par[A, B] { a: A, b: B; fn vira(p) -> Par[B, A] { return Par(p.b, p.a) } }
enum Arvore[T] {
    Folha
    No(esq: Arvore[T], valor: T, dir: Arvore[T])
    fn todos(a) -> list[T] { return match a { Folha { [] } No(e, v, d) { e.todos() + [v] + d.todos() } } }
}
struct Mapa[K] { d: dict[K, list[K]] = {} }
struct Regra[T] { f: fn(T) -> bool }
fn nova[T]() -> Pilha[T] { return Pilha() }
fn uma[T](x: T) -> Pilha[T] { return nova().mais(x) }
"""


class GenericTypeTests(unittest.TestCase):
    def assert_output(self, source, expected, folder=".", prefix=TYPES):
        """Check the output with and without types and optimization."""
        for typed, optimize in ((True, False), (True, True), (False, False), (False, True)):
            with self.subTest(source=source, typed=typed, optimize=optimize):
                self.assertEqual(output(prepare(prefix + source, folder, typed=typed, optimize=optimize)), expected)

    def assert_refused(self, cases, typed=True, prefix=TYPES):
        for source, message in cases.items():
            with self.subTest(source=source, typed=typed), self.assertRaisesRegex(ValueError, message):
                output(prepare(prefix + source, ".", typed=typed))

    def test_values(self):
        cases = {
            "let p: Pilha[int] = Pilha(); p.mais(1).mais(2); print(p); print(p.topo())": ["Pilha(itens=[1, 2])", "Some(2)"],
            "print(uma(\"a\").leva(fn(x) => len(x) + 1)); print(Pilha([1.5]).topo())": ["Pilha(itens=[2])", "Some(1.5)"],
            "print(Par(1, \"x\").vira()); let q = Par(b: true, a: [1]); q.a = []; print(q)": ["Par(a=x, b=1)", "Par(a=[], b=True)"],
            "let a = Arvore.No(Arvore.Folha, 3, Arvore.No(Arvore.Folha, 4, Arvore.Folha)); print(a.todos())": ["[3, 4]"],
            "let v: Arvore[string] = Arvore.Folha; print(v); print(v.todos())": ["Folha", "[]"],
            "let m: Mapa[string] = Mapa(); m.d[\"k\"] = [\"v\"]; print(m)": ["Mapa(d={'k': ['v']})"],
            "let r: Regra[int] = Regra(fn(x) => x > 1); print(map([1, 2], r.f)); print(r.f(3))": ["[False, True]", "true"],
            "let ps: list[Pilha[int]] = [Pilha(), nova(), uma(1)]; append(ps[0].itens, 5); print(ps)":
                ["[Pilha(itens=[5]), Pilha(itens=[]), Pilha(itens=[1])]"],
            "let p: Pilha[Par[int, Pilha[string]]] = Pilha([Par(1, Pilha())]); print(p.itens[0].b == Pilha())": ["true"],
            "let p: Pilha[int] = if 1 > 2 { Pilha([1]) } else { Pilha() }; print(p == nova()); print(p in [uma(1)])": ["true", "false"],
        }
        for source, expected in cases.items():
            self.assert_output(source, expected)

    def test_refused(self):
        self.assert_refused({
            "let p: Pilha = Pilha([1])": r"Pilha exige 1 tipo, como em Pilha\[int\]",
            "let p: Par[int] = Par(1, 2)": r"Par exige 2 tipos, como em Par\[int, int\]",
            "struct S { a: int }; let s: S[int] = S(1)": "S não recebe tipos",
            "let p = Pilha()": r"declare o tipo.*como em let p: Pilha\[int\]",
            "let p = Pilha[int]([1])": r"vêm dos valores ou da variável, como em let nome: Pilha\[...\] = Pilha\(...\)",
            "let p: Pilha[int] = Pilha([\"a\"])": "esperado int, recebido string",
            "let p = Pilha([1]); p.mais(\"a\")": "coluna 28: esperado int, recebido string",
            "let p = Pilha([1]); p.itens = [\"a\"]": "esperado int, recebido string",
            "print(Par(1, 2) == Par(1, \"a\"))": r"não é possível comparar Par\[int, int\] e Par\[int, string\]",
            "let r = Regra(fn(x) => true)": "declare o tipo do parâmetro x",
            "print(Regra(fn(x: int) => true) == Regra(fn(x: int) => true))": "funções não podem ser comparadas",
            "let m: Mapa[float] = Mapa()": r"Mapa\[float\] teria dict\[float, list\[float\]\], mas chaves",
            "fn f[T](x: T) -> dict[T, int] { return {} }; f(1.5)": "chaves de dicionário devem ser",
            "let a: Arvore[int] = Arvore.Folha; match a { Folha { print(1) } }": "match incompleto: falta No",
            "let a: Arvore[int] = Arvore.Folha; print(a.nada())": "Arvore não tem o método nada",
            "struct S[T, T] { a: T }": "parâmetro de tipo duplicado ou reservado",
            "struct S[Pilha] { a: Pilha }": "parâmetro de tipo duplicado ou reservado",
            "struct S[int] { a: int }": "parâmetro de tipo duplicado ou reservado",
            "struct S[T] { a: U }": "tipo desconhecido: U",
            "struct S[T] { a: T = 0 }": "esperado T, recebido int",
            "struct S[T] { a: T; fn f(s) -> T { return s.a + s.a } }": r"\+ não aceita T e T",
            "struct S[T] { a: T; fn f[T](s) -> T { return s.a } }": "S já tem o tipo T; o método pode usá-lo",
            "struct S[T] { a: Option[S[list[T]]] }": "S contém a si mesmo com tipos cada vez maiores",
            "struct S[T] { a: list[R[T, T]] }; enum R[A, B] { X, Y(s: S[Option[B]]) }": "contém a si mesmo com tipos",
        })

    def test_refused_without_types(self):
        self.assert_refused({
            "let p: Pilha[int] = Pilha([\"a\"])": r"'p' exige Pilha\[int\], recebeu Pilha\[string\]",
            "let p: Pilha[int] = Pilha(); append(p.itens, \"a\")": r"lista exige list\[int\]",
            "let p: Pilha[int] = Pilha(); p.itens = [\"a\"]": r"'itens' exige list\[int\]",
            "let p = Pilha([1]); append(p.itens, \"a\")": r"lista exige list\[int\]",
            "let p = Pilha(); append(p.itens, \"a\"); let q: Pilha[int] = p": r"'q' exige Pilha\[int\]",
            "struct S[T] { a: T, b: T }; S(1, \"x\")": "'b' exige int, recebeu string",
        }, typed=False)

    def test_defaults_with_other_arguments(self):
        self.assert_output("struct P[T] { x: Option[T] = Nothing(), xs: list[T] = [] }; struct Q[A, B] { a: A, b: B }\n"
                           "struct D { q: Q[P[int], P[string]] = Q(P(), P()) }\n"
                           "fn f(a: P[int] = P(), b: P[string] = P()) -> int { append(b.xs, \"z\"); print(b); return len(a.xs) }\n"
                           "let d = D(); d.q.b.x = Some(\"a\"); print(d.q.b); print(f()); print(f())",
                           ["P(x=Some(a), xs=[])", *["P(x=Nothing, xs=['z'])", "0"] * 2], prefix="")

        self.assert_output("fn id[T](x: T) -> T { return x }; struct R[T] { f: fn(T) -> T = id }; struct Q[A, B] { a: A, b: B }\n"
                           "struct D { q: Q[R[int], R[float]] = Q(R(), R()) }; let d = D(); print(d.q.a.f(3)); print(d.q.b.f(2.5))",
                           ["3", "2.5"], prefix="")

    def test_variable_with_the_name_of_a_type(self):
        self.assert_output("struct P[T] { x: T }; let P = [1, 2]; print(P[0]); print(P(3))", ["1", "P(x=3)"], prefix="")

    def test_same_type_with_other_arguments_can_repeat(self):
        self.assert_output("struct Lista[T] { valor: T, resto: Option[Lista[T]] = Nothing() }\n"
                           "struct Troca[A, B] { a: A, outra: Option[Troca[B, A]] = Nothing() }\n"
                           "print(Lista(1, Some(Lista(2)))); let t: Troca[int, string] = Troca(1, Some(Troca(\"x\"))); print(t)",
                           ["Lista(valor=1, resto=Some(Lista(valor=2, resto=Nothing)))",
                            "Troca(a=1, outra=Some(Troca(a=x, outra=Nothing)))"], prefix="")

    def test_deep_value_without_known_types(self):
        """A chain that never tells its type is checked without recursion."""
        self.assert_output("struct Elo[T] { v: Option[T] = Nothing(), prox: Option[Elo[T]] = Nothing() }\n"
                           "fn cadeia[T](n: int, fim: Elo[T]) -> Elo[T] { let e = fim; for i in range(n) { e = Elo(Nothing(), Some(e)) }; return e }\n"
                           "let e: Elo[int] = cadeia(3000, Elo()); print(e.v)", ["Nothing"], prefix="")

    def test_modules(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "m.mini").write_text(
                "struct Caixa[T] { v: T; fn com[U](c, u: U) -> Par[T, U] { return Par(c.v, u) } }\nstruct Par[A, B] { a: A, b: B }\n"
                "enum Talvez[T] { Sim(x: T), Nao; fn ou(t, p: T) -> T { return match t { Sim(x) { x } else { p } } } }\n"
                "const UM: Caixa[int] = Caixa(1)\n", encoding="utf-8")
            self.assert_output("import m\nlet c: m.Caixa[string] = m.Caixa(\"x\")\nprint(c.com(m.UM))\nlet t: m.Talvez[m.Caixa[int]] = m.Talvez.Nao\n"
                               "print(t.ou(m.UM)); print(m.Talvez.Sim(2).ou(1))",
                               ["Par(a=x, b=Caixa(v=1))", "Caixa(v=1)", "2"], folder, "")

    def test_bytecode(self):
        source = TYPES + "let p: Pilha[int] = Pilha(); print(p.mais(1)); print(Arvore.No(Arvore.Folha, 1, Arvore.Folha))"
        nodes = parse_source(source)
        check(nodes)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "p.mbc")
            path.write_bytes(dump(Compiler().program(nodes), True))
            self.assertEqual(output(load(path)), ["Pilha(itens=[1])", "No(esq=Folha, valor=1, dir=Folha)"])
            for old, new in (('["T"]', '["T", "T"]'), ('["T"]', '[1]'), ('list[T]', 'list[T, T]'), ('Arvore[T]', 'Arvore[T')):
                path.write_text(dump(Compiler().program(nodes), True).decode().replace(old, new), encoding="utf-8")
                with self.subTest(new=new), self.assertRaisesRegex(ValueError, "inválid"):
                    load(path)

    def test_formatter(self):
        self.assertEqual(format_source("struct P[T, U] {\na: T\nfn f(p) -> P[T, U] {\nreturn p\n}\n}\n"),
                         "struct P[T, U] {\n    a: T\n    fn f(p) -> P[T, U] {\n        return p\n    }\n}\n")

    def test_every_error_is_reported(self):
        errors = diagnose(parse_source("struct S[T] { a: U, b: dict }\nlet s: S = 1\nlet x: int = \"a\""))
        self.assertEqual([error.token.line for error in errors], [1, 1, 2, 3])


if __name__ == "__main__":
    unittest.main()
