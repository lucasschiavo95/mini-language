"""Enum declarations, values, cases and their errors."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.bytecode.optimizer import optimize_code
from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import output, run_typed

SHAPES = "enum Forma { Circulo(raio: float), Retangulo(largura: float, altura: float), Ponto }\n"
TREE = "enum Arvore { Folha(valor: int); No(esquerda: Arvore, direita: Arvore) }\n"


class EnumTests(unittest.TestCase):
    def assert_output(self, source, expected):
        code = Compiler().program(parse_source(source))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "enum.mbc"
            save(path, optimize_code(code))
            programs = {"untyped": code, "file": load(path), "typed": prepare(source, ".", typed=True, optimize=True)}
            for mode, program in programs.items():
                with self.subTest(mode=mode):
                    self.assertEqual(output(program), expected)

    def assert_refused(self, cases, prefix="", action=check):
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                action(parse_source(prefix + source))

    def test_values(self):
        self.assert_output(SHAPES + """
let r = Forma.Retangulo(altura: 2.0, largura: 1.0)
print(r); print(Forma.Ponto); print([Forma.Circulo(1.5), Forma.Ponto()]); print(Some(Forma.Ponto))
print(r == Forma.Retangulo(1.0, 2.0)); print(r == Forma.Ponto); print(Forma.Ponto in [r, Forma.Ponto])
""", ["Retangulo(largura=1.0, altura=2.0)", "Ponto", "[Circulo(raio=1.5), Ponto]", "Some(Ponto)", "true", "false", "true"])

    def test_match(self):
        self.assert_output(SHAPES + """
fn nome(f: Forma) -> string {
    match f {
        Circulo(r) { return $"círculo {r}" }
        Retangulo(_, a) { return $"altura {a}" }
        Ponto { return "ponto" }
    }
}
fn plana(f: Forma) -> bool { match f { Circulo, Retangulo { return true } else { return false } } }
for f in [Forma.Circulo(1.0), Forma.Retangulo(2.0, 3.0), Forma.Ponto] { print(nome(f)); print(plana(f)) }
""", ["círculo 1.0", "true", "altura 3.0", "true", "ponto", "false"])

    def test_recursive_values(self):
        self.assert_output(TREE + """
fn soma(a: Arvore) -> int { match a { Folha(v) { return v } No(e, d) { return soma(e) + soma(d) } } }
let a = Arvore.No(Arvore.Folha(1), Arvore.No(Arvore.Folha(2), Arvore.Folha(3)))
print(soma(a)); print(a == a); print(a)
""", ["6", "true", "No(esquerda=Folha(valor=1), direita=No(esquerda=Folha(valor=2), direita=Folha(valor=3)))"])

    def test_enum_inside_other_types(self):
        self.assert_output("""
enum Cor { Azul; Verde }
struct Carro { cor: Cor }
let carro = Carro(Cor.Azul)
carro.cor = Cor.Verde
let vistos: dict[string, Cor] = {"a": Cor.Azul}
vistos["b"] = carro.cor
fn repete[T](x: T) -> list[T] { return [x, x] }
print(carro); print(vistos); print(repete(Cor.Azul)); print(join_task(spawn("copia", Cor.Verde)))
fn copia(c: Cor) -> Cor { return c }
""", ["Carro(cor=Verde)", "{'a': Azul, 'b': Verde}", "[Azul, Azul]", "Verde"])

    def test_a_value_cannot_hold_itself(self):
        self.assert_output("""
enum No { Lista(itens: list[No]); Fim }
let itens = [No.Fim]
try { append(itens, No.Lista(itens)) } catch e { print("ciclo") }
print(len(itens))
""", ["ciclo", "1"])

    def test_enum_is_still_a_valid_name(self):
        self.assert_output("let enum = 1; enum += 1; print(enum); print(enum in [2])", ["2", "true"])
        self.assertEqual(run_typed("fn enum(x: int) -> int { return x }; enum(1); print(enum(2))"), ["2"])

    def test_declaration_errors(self):
        self.assert_refused({
            "enum A { }": "ao menos uma variante",
            "enum A { X Y }": "separação de variantes",
            "enum A { X(int) }": "esperado ':'",
            "if true { enum A { X } }": "nível principal",
        })
        errors = {
            "enum A { X }; enum A { Y }": "enum duplicado: A",
            "enum A { X; X }": "duplicado: A.X",
            "enum A { X(a: int, a: int) }": "duplicado: A.X",
            "enum A { Some(a: int) }": "Some já é um caso de Option",
            "enum A { X }; let A = 1": "A já é o nome de um enum",
            "enum A { X }; fn f(A: int) { }": "A já é o nome de um enum",
            "enum A { X }; for A in [1] { }": "A já é o nome de um enum",
            "enum len { X }": "reservado",
        }
        self.assert_refused(errors)
        self.assert_refused(errors, action=lambda nodes: Compiler().program(nodes))
        self.assert_refused({
            "enum A { X(a: Coisa) }": "tipo desconhecido: Coisa",
            "enum A { X }; struct A { x: int }": "duplicada ou reservada: A",
            "enum A { X }; fn A() { }": "duplicada ou reservada: A",
            "enum int { X }": "reservado",
        })

    def test_value_errors(self):
        self.assert_refused({
            "print(Forma.Pontu)": "Forma não tem a variante Pontu; você quis dizer 'Ponto'",
            "print(Forma.Quadrado(1.0))": "Forma não tem a variante Quadrado",
            "print(Forma.Circulo)": r"escreva Forma.Circulo\(raio\)",
            "print(Forma)": "é um enum, escreva Forma.Circulo",
            "print(Forma(1.0))": "é um enum, escreva Forma.Circulo",
            "print(Forma.Circulo(1))": "esperado float, recebido int",
            "print(Forma.Circulo())": "espera 1 campos",
            "print(Forma.Circulo(x: 1.0))": "x",
            "let f = Forma.Circulo(1.0); print(f.raio)": "use match para ler",
            "let f = Forma.Circulo(1.0); f.raio = 2.0": "use match para ler",
            "print(Forma.Ponto == 1)": "não é possível comparar",
        }, prefix=SHAPES)

    def test_case_errors(self):
        errors = {
            "Ponto { }": "match incompleto: falta Circulo e Retangulo",
            "Quadrado { } else { }": "Quadrado",
            "Ponto { } Ponto { } else { }": "caso repetido: Ponto",
            "Retangulo(a) { } else { }": "os campos são: largura, altura",
            "Ponto(a) { } else { }": "os campos são: nenhum",
            "Ponto { } 1 { } else { }": "mesmo tipo",
            "Ponto { } Some(x) { } else { }": "mesmo tipo",
            "Forma.Ponto { } else { }": "sem Forma",
        }
        cases = {f"let f = Forma.Ponto; match f {{ {text} }}": message for text, message in errors.items()}
        self.assert_refused(cases, prefix=SHAPES)
        self.assert_refused(cases, prefix=SHAPES, action=lambda nodes: Compiler().program(nodes))
        self.assert_refused({
            "match 1 { Ponto { } else { } }": "os casos são de um enum, recebido int",
            "match Forma.Ponto { Some(x) { } Nothing { } }": "exigem Option",
            "match Forma.Ponto { Retangulo(a, a) { } else { } }": "variável já declarada: a",
        }, prefix=SHAPES)

    def test_wrong_values_without_types(self):
        for source, message in {
            "match 1 { Ponto { } else { } }": "exigem um valor de enum",
            "enum B { Outro }; match B.Outro { Ponto { } Retangulo { } Circulo(r) { } }": "incompatível com o caso Circulo",
            "print(Forma.Nada)": "não definida: Forma.Nada",
        }.items():
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, message):
                    output(Compiler().program(parse_source(SHAPES + source)))

    def test_enum_with_the_name_of_a_module(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "cor.mini").write_text("fn azul() -> int { return 1 }", encoding="utf-8")
            with self.assertRaisesRegex(SourceError, "cor já é o nome de um módulo"):
                prepare("import cor\nenum cor { azul }", directory, typed=True)
            self.assertEqual(output(prepare("import cor\nenum Cor { azul(n: int) }\nprint(Cor.azul(cor.azul()))",
                                            directory, typed=True)), ["azul(n=1)"])

    def test_names_can_be_found(self):
        source = ("enum Cor { Azul(tom: int); Verde }\n"
                  "let c: Cor = Cor.Azul(tom: 1)\n"
                  'let d = {"a": Cor.Verde}\n'
                  "match c { Azul(t) { print(t) } Verde { } }\n")
        symbols = Symbols(source)
        for position, expected in {
            (1, 6): [(1, 6), (2, 8), (2, 14), (3, 15)],
            (1, 12): [(1, 12), (2, 18), (4, 11)],
            (1, 17): [(1, 17), (2, 23)],
            (1, 28): [(1, 28), (3, 19), (4, 32)],
            (4, 16): [(4, 16), (4, 27)],
        }.items():
            with self.subTest(position=position):
                self.assertEqual(sorted((t.line, t.col) for t in symbols.at(position).uses), expected)

    def test_cases_of_two_possible_enums_are_not_renamed(self):
        symbols = Symbols("enum A { X; Y }; enum B { X; Y }\nmatch ([A.X][0]) { X { } Y { } }\n")
        self.assertTrue(symbols.at((1, 10)) in symbols.ambiguous)
