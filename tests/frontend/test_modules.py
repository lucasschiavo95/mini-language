"""Imports between modules."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.modules import link
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import output


def write(directory, modules):
    for name, source in modules.items():
        Path(directory, f"{name}.mini").write_text(source, encoding="utf-8")


class ModuleTests(unittest.TestCase):
    def test_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "base.mini").write_text("fn dobro(x: int) -> int { return x * 2 }", encoding="utf-8")
            (path / "extra.mini").write_text(
                "import base\nfn quatro(x: int) -> int { return base.dobro(base.dobro(x)) }", encoding="utf-8")
            nodes = link(parse_source("import extra\nprint(extra.quatro(3))"), path)
            check(nodes)
            self.assertEqual(output(Compiler().program(nodes)), ["12"])

    def test_module_errors_point_to_the_import(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "valor.mini").write_text("let x = 1", encoding="utf-8")
            for source, message in (("\nimport ausente", "Linha 2.*ausente.mini não encontrado"),
                                    ("\nimport valor", "valor.mini: Linha 1.*só pode conter.*use const x")):
                with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                    link(parse_source(source), path)

    def test_alias(self):
        self.assert_output({"base": "fn dobro(x: int) -> int { return x * 2 }\nstruct P { x: int }\nenum E { A(n: int); B }"}, """
import base as b
import base
import base as b
let p: b.P = base.P(b.dobro(2))
let base_ = [b.E.A(1), base.E.B]
print(p); print(base_); print(map([1, 2], b.dobro)); print(parallel_map("b.dobro", [3]))
match base_[0] { A(n) { print(n) } B { } }
""", ["P(x=4)", "[A(n=1), B]", "[2, 4]", "[6]", "1"])

    def test_alias_errors(self):
        self.assert_refused({"base": "fn f() { }\nenum E { A }", "outro": "fn g() { }"}, {
            "import base as b\nbase.f()": "para usar base.f, escreva import base",
            "import base as b\nlet e = base.E.A": "para usar base.E, escreva import base",
            "import base as b\nb.g()": "função não definida: base.g",
            "import base as b\nimport outro as b": "Linha 2.*b já é o nome de um módulo importado",
            "import base\nimport outro as base": "Linha 2.*base já é o nome de um módulo importado",
            "import base as b\nlet b = 1": "b já é o nome de um módulo importado",
            "import base as b\nenum b { X }": "b já é o nome de um módulo importado",
            "import base as": "esperado identificador",
            "import base as if": "esperado identificador",
        })
        self.assert_output({"base": "fn f() -> int { return 1 }\nenum E { A }"},
                           "import base as b\nenum base { X }\nprint(base.X); print(b.E.A); print(b.f())", ["X", "A", "1"])

    def test_constants(self):
        self.assert_output({
            "base": "const passo = 10\nconst limite: int = passo * 3\nfn soma(n: int) -> int { return n + passo }",
            "util": """import base as b
struct Ponto { x: int; y: int = 7 }
enum Cor { Azul; Verde(tom: int) }
const taxa = 2
const nomes = ["a", "b"]
const total = dobro(b.limite) + b.soma(taxa)
const origem = Ponto(1)
const cor: Cor = Cor.Verde(b.passo)
const triplo = fn(x: int) -> int => x * 3 + taxa
struct Op { f: fn(int) -> int }
const op = Op(triplo)
const tabela: dict[string, fn(int) -> int] = {"d": dobro}
fn dobro(n: int) -> int { return n * taxa }
fn sombra(taxa: int) -> int { let r = taxa; return r }
fn local() -> int { let total = 1; total += taxa; return total }
fn gera() -> fn(int) -> int { return fn(x: int) => x + taxa }
fn muda() { append(nomes, "c") }""",
        }, """import util as u
import util
import base
let taxa = 100
const total = 5
print($"{u.taxa} {util.taxa} {taxa} {total} {u.total} {base.limite}")
u.muda(); print(util.nomes); u.nomes[0] = "z"; print(u.nomes[0])
print(u.origem.x + u.origem.y); u.origem.x = 4; u.origem.x += 1; print(util.origem)
print(u.cor); print(u.cor == u.Cor.Verde(10))
print(u.triplo(5)); print(u.op.f(1)); print(u.tabela["d"](8)); print(map([1, 2], u.triplo))
let somar = u.gera()
print($"{u.sombra(9)} {u.local()} {somar(1)}")
let dobra = fn() => u.taxa * 2
print(dobra()); print(join_task(spawn(u.dobro, 3)))
match u.cor { Verde(t) { print(t) } Azul { } }
for n in u.nomes { print(n) }
""", ["2 2 100 5 72 30", "['a', 'b', 'c']", "z", "8", "Ponto(x=5, y=7)", "Verde(tom=10)", "true", "17", "5", "16", "[5, 8]", "9 3 3",
      "4", "6", "10", "z", "b", "c"])

    def test_constants_run_once_and_in_order(self):
        self.assert_output({
            "a": 'fn diz(x: int) -> int { print($"a{x}"); return x }\nconst um = diz(1)',
            "b": "import a\nconst dois = a.diz(a.um + 1)",
            "c": "import a\nimport b\nconst tres = a.diz(b.dois + 1)",
        }, "print(0)\nimport c\nimport a\nimport b\nprint(c.tres + a.um + b.dois)", ["a1", "a2", "a3", "0", "6"])

    def test_constant_errors(self):
        self.assert_refused({"base": "const taxa = 2\nconst p = [1]\nstruct P { x: int }\nfn f() { }\nconst g = fn(a: int) -> int => a"}, {
            "import base as b\nb.taxa = 3": "Linha 2, coluna 1: b.taxa pertence ao módulo b e não pode ser alterado",
            "import base\nbase.taxa += 3": "base.taxa pertence ao módulo base",
            "import base\nbase.f += 3": "base.f pertence ao módulo base",
            "import base\nprint(base.tax)": "não declarada: base.tax; você quis dizer 'base.taxa'",
            "import base\nprint(base.P)": r"é uma estrutura, escreva base.P\(x\)",
            "import base\nprint(base.taxa(1))": "base.taxa não é uma função, é int",
            "import base\nprint(base.g(a: 1))": "argumentos nomeados exigem",
            "import base\nlet t: string = base.taxa": "esperado string, recebido int",
            "import base\nfn f(x: int = base.taxa) { }": "valor padrão não pode usar variáveis: base.taxa",
            "import base as b\nprint(base.taxa)": "para usar base.taxa, escreva import base",
        })
        for source, message in {
            "const a = 1; const a = 2": "variável já declarada: a",
            "const a = 1; fn a() { }": "função duplicada ou reservada: a",
            "struct a { x: int }; const a = 1": "nome repetido no módulo: a",
            "const a = 1; fn f() { a = 2 }": "constante não pode ser reatribuída: a",
            "const a = b; const b = 1": "variável não declarada: b",
            "const total = 1; fn f() -> int { return totla }": "não declarada: totla; você quis dizer 'total'",
            "fn dobro() { }; fn f() { dobrr() }": "não definida: dobrr; você quis dizer 'dobro'",
            "struct P { x: int }; fn f() -> P { return 1 }": "esperado P, recebido int",
            "const a: string = 1": "esperado string, recebido int",
            "let y = 1": "use const y = ...",
            "print(1)": "só pode conter funções, estruturas, enums, constantes e importações$",
        }.items():
            with self.subTest(source=source):
                self.assert_refused({"ruim": source}, {"import ruim": f"ruim.mini: Linha 1.*{message}"})

    def test_module_does_not_see_the_program(self):
        program = "import ruim\nlet x = 5\nlet y = [1]\nfn raiz(a: int) -> int { return a }\nenum Cor { A(n: int); B }\nstruct S { a: int }"
        for source, message in {
            "fn f() -> int { return x }": "variável não declarada: x$",
            "fn f() { x = 9 }": "use let para declarar x$",
            "fn f() { x += 9 }": "variável não declarada: x$",
            "fn f() { y[0] = 9 }": "variável não declarada: y$",
            "fn f() { raiz(1) }": "função não definida: raiz$",
            "fn f() { print(map([1], raiz)) }": "variável não declarada: raiz$",
            "fn f() { spawn(\"raiz\", 1) }": "spawn exige função Mini",
            "fn f() { print(Cor.A(1)) }": "nome não declarado: Cor.A",
            "fn f() { print(Cor.B) }": "variável não declarada: Cor$",
            "fn f() { print(S(1)) }": "função não definida: S$",
            "fn f(a: S) { }": "tipo desconhecido: S$",
            "fn f(a: list[S]) { }": "tipo desconhecido: ",
            "fn f() { let g = fn(a: S) => 1 }": "tipo desconhecido: S$",
        }.items():
            with self.subTest(source=source):
                self.assert_refused({"ruim": source}, {program: message})
        self.assert_output({"util": "fn f() -> int { x = 9; x += 1; return x }"},
                           "import util\nlet x = 5\nprint(util.f()); print(x)", ["10", "5"], typed=False)

    def assert_output(self, modules, source, expected, typed=True):
        with tempfile.TemporaryDirectory() as directory:
            write(directory, modules)
            programs = {"untyped": Compiler().program(link(parse_source(source), directory))}
            if typed:
                programs["typed"] = prepare(source, directory, typed=True)
                programs["optimized"] = prepare(source, directory, typed=True, optimize=True)
                save(Path(directory, "p.mbc"), programs["optimized"])
                programs["file"] = load(Path(directory, "p.mbc"))
            for mode, code in programs.items():
                with self.subTest(mode=mode):
                    self.assertEqual(output(code), expected)

    def assert_refused(self, modules, cases):
        with tempfile.TemporaryDirectory() as directory:
            write(directory, modules)
            for source, message in cases.items():
                with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                    prepare(source, directory, typed=True)

    def test_circular_import(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "a.mini").write_text("import b", encoding="utf-8")
            (path / "b.mini").write_text("import a", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "circular"):
                link(parse_source("import a"), path)
