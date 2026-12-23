"""Variables for the fields of a structure, as in let Point(x, y) = point."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import output

PREFIX = "struct P { x: int, y: int }; "


class StructureApartTests(unittest.TestCase):
    def assert_output(self, source, expected, folder="."):
        for options in ({"typed": True}, {"typed": True, "optimize": True}, {"typed": False}):
            with self.subTest(**options):
                self.assertEqual(output(prepare(source, folder, **options)), expected)

    def assert_refused(self, cases, action=check):
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                action(parse_source(PREFIX + source))

    def test_declarations(self):
        self.assert_output("""
struct Nota { nome: string, valor: int, extra: list[int] = [] }
let nota = Nota(valor: 9, nome: "Ana")
let Nota(nome, valor, extra) = nota
valor += 1; append(extra, valor)
print(nome); print(valor); print(nota)
const Nota(outro, _, _) = Nota("Bia", 7)
print(outro)
fn soma(a: Nota, b: Nota) -> int { let Nota(_, x, _) = a; let Nota(_, y, _) = b; return x + y }
print(soma(nota, nota))
print(if true { let Nota(_, z, _) = nota; z * 2 } else { 0 })
""", ["Ana", "10", "Nota(nome=Ana, valor=9, extra=[10])", "Bia", "18", "18"])

    def test_loops(self):
        self.assert_output("""
struct P { x: int, y: string }
let ps = [P(1, "a"), P(2, "b"), P(3, "c")]
for P(x, y) in ps { if x == 2 { continue }; print($"{x}{y}") }
for i, P(_, y) in ps { if i == 2 { break }; print($"{i}{y}") }
for k, P(x, _) in {"k": P(5, "")} { print($"{k}{x}") }
let fs: list[fn() -> int] = []
for P(x, _) in ps { append(fs, fn() => x * 10) }
for f in fs { print(f()) }
""", ["1a", "3c", "0a", "1b", "k5", "10", "20", "30"])

    def test_generic_structures_and_functions_in_fields(self):
        self.assert_output("""
struct Par[A, B] { a: A, b: B; fn troca(par) -> Par[B, A] { let Par(a, b) = par; return Par(b, a) } }
struct F { f: fn(int) -> int }
let Par(m, n) = Par(1.5, "z").troca()
print(m + "!"); print(n + 1.0)
let F(dobro) = F(fn(x: int) => x * 2)
print(dobro(4)); print(map([1, 2], dobro))
""", ["z!", "2.5", "8", "[2, 4]"])

    def test_structures_of_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "geo.mini").write_text(
                "struct P { x: int, y: int }\nfn soma(p: P) -> int { let P(x, y) = p; return x + y }", encoding="utf-8")
            self.assert_output("import geo\nimport geo as g\nstruct P { nome: string }\nlet geo.P(x, y) = geo.P(3, 4)\nlet P(n) = P(\"a\")\n"
                               "for g.P(a, _) in [g.P(x, y)] { print($\"{n}{a}{y}\") }\nprint(geo.soma(geo.P(x, y)))", ["a34", "7"], directory)

    def test_errors(self):
        cases = {
            "let P(a) = P(1, 2)": r"Linha 1, coluna 30: P tem 2 campos \(x, y\), mas há 1 nome; use _",
            "let P(a, b, c) = P(1, 2)": "mas há 3 nomes",
            "let P(a, b) = 5": "esperado P, recebido int",
            "struct Q { x: int, y: int }; let P(a, b) = Q(1, 2)": "esperado P, recebido Q",
            "enum E { A(n: int, m: int) }; let P(a, b) = E.A(1, 2)": "esperado P, recebido E",
            "enum E { A(n: int) }; let E.A(n) = E.A(1)": "E.A não é uma estrutura; .* use match",
            "let Some(v) = Some(1)": "Some não é uma estrutura; .* use match",
            "let P() = P(1, 2)": "ao menos um nome entre parênteses",
            "let P(a, a) = P(1, 2)": "já declarada: a",
            "for i, P(i, b) in [P(1, 2)] { }": "nome repetido no for: i",
            "for P(a, b) in [1] { }": "Linha 1, coluna 34: esperado P, recebido int",
            "for P(a, b), c in [P(1, 2)] { }": "esperado 'in'",
            "const P(a, b) = P(1, 2); a = 3": "constante não pode ser reatribuída: a",
            "let P(a, b): P = P(1, 2)": "esperado '='",
            "let ": "esperado identificador",
            "for ": "esperado identificador",
            "let P(": "esperado",
            "let m.P[int](a, b) = P(1, 2)": "escreva só o nome da estrutura",
        }
        self.assert_refused(cases)
        self.assert_refused(cases, action=lambda nodes: output(Compiler().program(nodes)))
        self.assert_refused({
            "let PP(a, b) = P(1, 2)": "PP não é uma estrutura; você quis dizer 'P'",
            "let P(a, b) = P(1, 2); let c: string = a": "esperado string, recebido int",
            "struct G[T] { xs: list[T] }; let G(xs) = G([])": "declare o tipo",
        })
