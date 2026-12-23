"""Structures and enums declared in modules."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import Linker, link
from mini_runtime.runtime.limits import Budget
from mini_runtime.tooling.repl import Session
from mini_runtime.tooling.runner import prepare
from tests.support import output

SHAPES = """
struct Ponto { x: int; y: int }
enum Forma { Circulo(centro: Ponto, raio: int); Vazia }
fn origem() -> Ponto { return Ponto(y: 0, x: 0) }
fn raio(f: Forma) -> int { match f { Circulo(_, r) { return r } Vazia { return 0 } } }
fn vazia() -> Forma { return Forma.Vazia }
"""


class ModuleTypeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.module("formas", SHAPES)

    def module(self, name, source):
        path = self.path / f"{name}.mini"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    def assert_output(self, source, expected):
        typed = prepare(source, self.path, typed=True, optimize=True)
        save(self.path / "program.mbc", typed)
        programs = {"typed": typed, "file": load(self.path / "program.mbc"),
                    "untyped": Compiler().program(link(parse_source(source), self.path))}
        for mode, code in programs.items():
            with self.subTest(mode=mode):
                self.assertEqual(output(code), expected)

    def assert_refused(self, cases):
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message) as caught:
                prepare(source, self.path, typed=True)
            self.assertNotIn("__m", str(caught.exception))

    def test_types_of_a_module(self):
        self.assert_output("""import formas
struct Ponto { nome: string }
let p: formas.Ponto = formas.Ponto(y: 2, x: 1)
p.x += 4
let todas: list[formas.Forma] = [formas.vazia()]
append(todas, formas.Forma.Circulo(p, raio: 3))
fn igual(a: formas.Forma, b: formas.Forma) -> bool { return a == b }
for f in todas { print(formas.raio(f)); print(f) }
match todas[1] { Circulo(c, _) { print(c.x) } Vazia { } }
print(igual(todas[0], formas.Forma.Vazia)); print(Ponto("a")); print(formas.origem() == formas.Ponto(0, 0))
fn repete[T](x: T) -> list[T] { return [x, x] }
print(repete(formas.Forma.Vazia))
""", ["0", "Vazia", "3", "Circulo(centro=Ponto(x=5, y=2), raio=3)", "5", "true", "Ponto(nome=a)", "true", "[Vazia, Vazia]"])

    def test_types_pass_through_modules(self):
        self.module("uso", "import formas\nstruct Caixa { forma: formas.Forma }\n"
                           "fn nova(r: int) -> Caixa { return Caixa(formas.Forma.Circulo(formas.origem(), r)) }")
        self.assert_output("import uso\nlet c = uso.nova(2)\nprint(c)\nprint(c.forma == uso.nova(2).forma)",
                           ["Caixa(forma=Circulo(centro=Ponto(x=0, y=0), raio=2))", "true"])
        self.assert_refused({
            "import uso\nlet f = formas.Forma.Vazia": "para usar formas.Forma, escreva import formas",
            "import uso\nlet f = formas.Ponto(1, 2)": "Linha 2.*para usar formas.Ponto, escreva import formas",
            "import uso\nlet f = formas.Forma.Circulo(1, 2)": "para usar formas.Forma, escreva import formas",
            "import uso\nfn f(p: list[formas.Ponto]) { }": "para usar formas.Ponto, escreva import formas",
        })

    def test_modules_with_the_same_name(self):
        self.module("mini_packages/pacote/pacote", "import formas\nfn f() -> formas.Ponto { return formas.Ponto(true) }")
        self.module("mini_packages/pacote/formas", "struct Ponto { z: bool }")
        nodes = link(parse_source("import formas"), self.path)
        self.assertEqual([node.name for node in nodes[:2]], ["formas.Ponto", "formas.Forma"])
        linker = Linker()
        linker.root = self.path
        linker.load("formas", self.path)
        linker.load("formas", self.path / "mini_packages" / "pacote")
        self.assertIn("formas_2.Ponto", linker.origins)

    def test_errors(self):
        self.assert_refused({
            "import formas\nprint(formas.Ponto(1))": "formas.Ponto espera 2 campos",
            "import formas\nlet p: formas.Ponta = 1": "tipo desconhecido: formas.Ponta; você quis dizer 'formas.Ponto'",
            "import formas\nprint(formas.Forma.Vasia)": "não tem a variante Vasia; você quis dizer 'Vazia'",
            "import formas\nprint(formas.Forma)": "formas.Forma é um enum, escreva formas.Forma.Circulo",
            "import formas\nprint(formas.Forma.Circulo)": r"escreva formas.Forma.Circulo\(centro, raio\)",
            "import formas\nmatch formas.vazia() { Vazia { } }": "incompleto: falta Circulo",
            "import formas\nlet formas = 1": "formas já é o nome de um módulo importado",
            "import formas\nenum formas { A }": "formas já é o nome de um módulo importado",
            "import formas\nstruct Ponto { x: int; y: int }\nlet p: Ponto = formas.origem()":
                "esperado Ponto, recebido formas.Ponto",
        })
        for source, message in {
            "struct A { x: B }": "tipo desconhecido: B",
            "struct list { x: int }": "duplicada ou reservada",
            "enum int { X }": "nome reservado",
            "struct A { x: int }; fn A() { }": "duplicada ou reservada: A",
            "struct A { x: int }; enum A { X }": "duplicada ou reservada",
            "struct A { x: int }; fn f[A](x: A) { }": "parâmetro de tipo",
            "enum A { X }; fn f() { let A = 1 }": "A já é o nome de um enum",
            "let x = 1": "só pode conter funções, estruturas, enums",
        }.items():
            with self.subTest(source=source):
                self.module("ruim", source)
                self.assert_refused({"import ruim": message})

    def test_variable_with_the_name_of_a_module_without_enums(self):
        self.module("soma", "struct Par { a: int }\nfn total(p: Par) -> int { return p.a }")
        self.assert_output("import soma\nlet soma = soma.Par(3)\nprint(soma.a)\nprint(soma.total(soma))", ["3", "3"])

    def test_struct_with_the_name_of_a_builtin_used_by_a_module(self):
        self.module("ordem", "fn f() -> list[int] { return sort([2, 1]) }")
        self.assert_refused({"import ordem\nstruct sort { x: int }": "ordem.mini usa a função sort"})

    def test_repl_evaluates_constants_once(self):
        self.module("util", 'const lista = [1]\nfn novo() -> int { print("novo"); return 2 }\nconst dois = novo()')
        previous = os.getcwd()
        os.chdir(self.path)
        stream = io.StringIO()
        try:
            for typed in (True, False):
                session = Session(typed, True, Budget())
                with contextlib.redirect_stdout(stream):
                    for entry in ("let a = 1", "import util as u", "append(u.lista, u.dois)", "import util", "util.lista", "a"):
                        session.run(entry)
        finally:
            os.chdir(previous)
        self.assertEqual(stream.getvalue(), "novo\n[1, 2]\n1\n" * 2)

    def test_repl_keeps_values_of_a_module(self):
        previous = os.getcwd()
        os.chdir(self.path)
        try:
            session = Session(True, True, Budget())
            for entry in ("import formas", "let p = formas.origem()", "p.x = 7"):
                session.run(entry)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                session.run("p == formas.Ponto(7, 0)")
            self.assertEqual(stream.getvalue(), "true\n")
        finally:
            os.chdir(previous)
