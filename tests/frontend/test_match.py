"""The match statement and else if."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.formatter import format_source
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import output, run


class MatchTests(unittest.TestCase):
    def assert_output(self, source, expected):
        """Run a program with and without optimization and in the untyped mode."""
        for optimize in (False, True):
            with self.subTest(optimize=optimize):
                self.assertEqual(output(prepare(source, ".", typed=True, optimize=optimize)), expected)
        with self.subTest("untyped"):
            self.assertEqual(output(Compiler().program(parse_source(source))), expected)

    def test_variants(self):
        source = """
fn show(r: Result[int, string]) -> string {
    match r { Ok(n) { return "ok" } Err(e) { return e } }
}
print(show(Ok(1))); print(show(Err("ruim")))
match get({"a": 7}, "a") { Nothing { print("vazio") } Some(x) { print(x) } }
match get({"a": 7}, "b") { Nothing() { print("vazio") } Some(x) { print(x) } }
match Some(1) { Some(x) { print(x) } else { print("outro") } }
"""
        self.assert_output(source, ["ok", "ruim", "7", "vazio", "1"])

    def test_constants(self):
        source = """
fn name(n: int) -> string { match n { -1 { return "menos um" } 0, 1 { return "pouco" } else { return "muito" } } }
print(name(-1)); print(name(1)); print(name(2))
match "b" { "a", "b" { print("letra") } else { print("outro") } }
match 1 > 2 { true { print("sim") } false { print("não") } }
match -9223372036854775808 { -9223372036854775808 { print("mínimo") } else { } }
"""
        self.assert_output(source, ["menos um", "pouco", "muito", "letra", "não", "mínimo"])

    def test_value_is_evaluated_once_and_bindings_are_local(self):
        source = """
fn next(xs: list[int]) -> int { append(xs, 0); return len(xs) }
let xs: list[int] = []
let x = "fora"
match next(xs) { 5 { } 4 { } 1 { print("um") } else { } }
match Some(3) { Some(x) { print(x) } Nothing { } }
print(len(xs)); print(x)
"""
        self.assert_output(source, ["um", "3", "1", "fora"])

    def test_conditions(self):
        source = """
enum Forma { Circulo(raio: float), Ponto }
fn nome(f: Forma, limite: float) -> string {
    return match f {
        Circulo(r) if r > limite and any([r], fn(x) => x == r) { let y = r * 2.0; $"grande {y}" }
        Circulo(_) { "pequeno" }
        Ponto { "ponto" }
    }
}
print(nome(Forma.Circulo(5.0), 1.0)); print(nome(Forma.Circulo(1.0), 1.0)); print(nome(Forma.Ponto, 1.0))
let n = "fora"
for i in range(5) {
    match i { 1, 2 if i == 2 { continue } 3 if true { break } 1, 2, 3 { print("um") } else { print(i) } }
}
match Some(4) { Some(n) if n > 9 { print("não") } Some(n) if 8 // n == 2 { print(n) } else { print("outro") } }
print(n)
"""
        self.assert_output(source, ["grande 10.0", "pequeno", "ponto", "0", "um", "4", "fora"])

    def test_condition_runs_only_when_the_value_fits(self):
        source = """
fn testa(n: int) -> bool { print($"testa {n}"); return n > 1 }
match Some(1) { Nothing if testa(9) { } Some(n) if testa(n) { } Some(n) if testa(n + 1) { print("aqui") } Some(_) { } Nothing { } }
"""
        self.assert_output(source, ["testa 1", "testa 2", "aqui"])

    def test_condition_errors(self):
        cases = {
            "match Some(1) { Some(n) if n > 1 { } Nothing { } }": "match incompleto: falta Some sem condição",
            "enum E { A, B }; match E.A { A if true { } }": "falta A sem condição e B",
            "match 1 { 1 if true { } }": "falta else",
            "match 1 { 1 { } 1 if true { } else { } }": "caso repetido: 1",
            "match 1 { 1, 1 if true { } else { } }": "caso repetido: 1",
            "match 1 { 1 { } else if true { } }": "else não aceita condição",
            "match 1 { 1 if 2 { } else { } }": "esperado bool, recebido int",
            "match Some(1) { Some(n) if m > 1 { } else { } }": "variável não declarada: m",
            "match Some(1) { Some(n) if n > 1 { } else { print(n) } }": "variável não declarada: n",
        }
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                prepare(source, ".", typed=True)

    def test_loops_and_finally(self):
        source = """
for i in range(6) {
    match i % 3 {
        0 { continue }
        1 { try { match i { 4 { break } else { print(i) } } } finally { print("fim") } }
        else { print("dois") }
    }
}
"""
        self.assert_output(source, ["1", "fim", "dois", "fim"])

    def test_many_cases(self):
        cases = " ".join(f"{n}, {n + 1000} {{ print({n}) }}" for n in range(500))
        values = ", ".join(str(n) for n in range(2000, 4000))
        self.assert_output(f"match 1499 {{ {cases} {values} {{ }} else {{ }} }}", ["499"])

    def test_invalid_cases(self):
        cases = {
            'match parse_int("1") { Ok(x) { } }': "falta Err",
            "match Some(1) { Nothing { } }": "falta Some",
            "match true { true { } }": "falta false",
            "match 5 { 1 { } }": "falta else",
            "match 5 { }": "ao menos um caso",
            "match 5 { 1 { } 1 { } else { } }": "caso repetido: 1",
            'match 5 { 1 { } "a" { } else { } }': "mesmo tipo",
            "match 5 { else { } 1 { } }": "último caso",
            "match 5 { 1.5 { } else { } }": "apenas int, string e bool",
            "match 5 { x { } }": "os casos são de um enum",
            "match 5 { Some(x) { } Nothing { } }": "exigem Option, recebido int",
            "match Nothing() { Some(x) { } Nothing { } }": "declare o tipo",
            "fn f(n: int) -> int { match n { 1 { return 1 } else { } } }": "todos os caminhos",
        }
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                check(parse_source(source))

    def test_match_is_still_a_valid_name(self):
        source = """
let match = 3
match = match + 1
fn twice(match: int) -> int { return match * 2 }
print(twice(match))
match match { 4 { print("quatro") } else { } }
match (match)
{
    4 { print("quatro") }
    else { }
}
"""
        self.assert_output(source, ["8", "quatro", "quatro"])
        self.assertEqual(run("fn match(x: int) -> int { print(x); return x }; match(3)", typed=True), ["3"])

    def test_else_if(self):
        source = """fn sign(n: int) -> int {
    if n < 0 {
        return -1
    } else if n == 0 {
        return 0
    }
    else if n < 10 {
        return 1
    } else {
        return 2
    }
}
print(sign(-5))
print(sign(0))
print(sign(5))
print(sign(50))
"""
        self.assertEqual(format_source(source), source)
        self.assert_output(source, ["-1", "0", "1", "2"])

    def test_cases_inside_cases(self):
        source = """
enum Cor { Azul, Mista(a: int, b: int) }
struct Ponto { x: int, y: Option[Cor] }
fn f(p: Ponto) -> string {
    return match p {
        Ponto(0, Nothing) { "vazio" }
        Ponto(x, Some(Azul)) { $"azul {x}" }
        Ponto(x, Some(Mista(a, 5))) if a == x { $"igual {a}" }
        Ponto(_, Some(Mista(1..3, b))) { $"faixa {b}" }
        Ponto(_, Nothing), Ponto(_, Some(Mista)) { "resto" }
    }
}
for p in [Ponto(0, Nothing()), Ponto(1, Nothing()), Ponto(2, Some(Cor.Azul)), Ponto(9, Some(Cor.Mista(9, 5))),
          Ponto(0, Some(Cor.Mista(3, 5))), Ponto(0, Some(Cor.Mista(4, 5)))] { print(f(p)) }
"""
        self.assert_output(source, ["vazio", "resto", "azul 2", "igual 9", "faixa 5", "resto"])

    def test_options_with_the_same_names(self):
        source = """
enum Op { Saque(valor: int), Envio(para: string, valor: int), Nada }
fn f(op: Option[Op]) -> string {
    return match op {
        Some(Saque(v)), Some(Envio(_, v)) if v > 9 { $"muito {v}" }
        Some(Saque(v)), Some(Envio("ana", v)) { let g = fn() => v + 1; $"{g()}" }
        Some(Envio), Some(Nada), Nothing { "outro" }
    }
}
for op in [Some(Op.Saque(10)), Some(Op.Envio("bia", 11)), Some(Op.Saque(1)), Some(Op.Envio("ana", 2)), Some(Op.Envio("bia", 3)), Nothing()] {
    print(f(op))
}
"""
        self.assert_output(source, ["muito 10", "muito 11", "2", "3", "outro", "outro"])

    def test_structure_and_variant_with_the_same_name(self):
        source = """
struct Ponto { x: int, y: int }
enum Forma { Ponto(p: Ponto), Nada }
match Forma.Ponto(Ponto(1, 2)) { Ponto(Ponto(x, y)) { print(x + y) } Nada { } }
"""
        self.assert_output(source, ["3"])

    def test_a_type_inside_itself(self):
        source = """
enum Lista { Fim, No(valor: int, resto: Lista) }
fn soma(l: Lista) -> int { return match l { Fim { 0 } No(a, No(b, r)) { a + b + soma(r) } No(a, Fim) { a } } }
print(soma(Lista.No(1, Lista.No(2, Lista.No(3, Lista.Fim)))))
"""
        self.assert_output(source, ["6"])

    def test_missing_and_unreachable_cases(self):
        prefix = "enum Cor { Azul, Verde, Mista(a: bool, b: bool) }; struct P { x: int, cor: Cor }; let c = Some(Cor.Azul); let p = P(1, Cor.Azul); "
        for source, message in {
            "match c { Some(Azul) { } Nothing { } }": "falta Some\\(Verde\\)",
            "match c { Some(Azul), Some(Verde) { } Nothing { } }": "falta Some\\(Mista\\)",
            "match c { Some(Azul), Some(Verde), Some(Mista(true, _)), Some(Mista(_, true)) { } Nothing { } }":
                "falta Some\\(Mista\\(false, false\\)\\)",
            "match p { P(1, _) { } P(_, Azul) { } }": "falta P\\(_, Verde\\)",
            "match c { Some(x) { } Some(Azul) { } Nothing { } }": "Some\\(Azul\\) nunca é escolhido",
            "match 5 { 1..3 { } 4..6 { } 2..5 { } else { } }": "2..5 nunca é escolhido",
            "match 5 { 1, 2 { } 1..2 { } else { } }": "1..2 nunca é escolhido",
            "match 5 { 1..3 { } 1..3 { } else { } }": "caso repetido: 1..3",
            "match 5 { 3..1 { } else { } }": "está vazia",
            'match "a" { "a".."b" { } else { } }': "exige dois valores int",
            "match c { Some(Roxo(1)) { } else { } }": "Roxo",
            "match p { P(a) { } }": "os campos são: x, cor",
            'match p { P("a", _) { } else { } }': "exigem string, recebido int",
            "match c { Some(1) { } else { } }": "exigem int, recebido Cor",
            "match c { Some(x), Nothing { } }": "x não está em todas",
            "match p { P(x, _), P(_, x) { } }": "x tem tipos diferentes nas opções: int e Cor",
            "match c { Some(Mista(a, _)), Some(Mista(_, b)) { } else { } }": "não está em todas",
            "match 5 { _ { } }": "use else",
            "match p { Cor.Azul { } else { } }": "sem Cor",
        }.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                check(parse_source(prefix + source))

    def test_many_combinations(self):
        ranges = " ".join(f"{n * 10}..{n * 10 + 5} {{ }}" for n in range(3000))
        with self.assertRaisesRegex(SourceError, "casos demais"):
            check(parse_source(f"match 5 {{ {ranges} else {{ }} }}"))
        fields = ", ".join(f"c{n}: bool" for n in range(40))
        cases = " ".join(f"P({', '.join('true' if n in (i, i + 20) else '_' for n in range(40))}) {{ }}" for i in range(20))
        check(parse_source(f"struct P {{ {fields} }}; fn f(p: P) {{ match p {{ {cases} P {{ }} }} }}"))

    def test_shapes_of_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "geo.mini").write_text(
                "struct Ponto { x: int, y: int }\nenum Forma { Circulo(p: Ponto, r: int), Nada }\n"
                "fn eixo(p: Ponto) -> bool { return match p { Ponto(0, _), Ponto(_, 0) { true } Ponto { false } } }\n",
                encoding="utf-8")
            source = """import geo as g
match Some(g.Forma.Circulo(g.Ponto(0, 4), 2)) {
    Some(Circulo(g.Ponto(0, y), r)) { print(y + r) }
    Some(Circulo), Some(Nada), Nothing { }
}
print(g.eixo(g.Ponto(1, 0)))
"""
            self.assertEqual(output(prepare(source, directory, typed=True)), ["6", "true"])
            with self.assertRaisesRegex(SourceError, "esperado geo.Ponto|Ponto"):
                prepare(source.replace("g.Ponto(0, y)", "Ponto(0, y)"), directory, typed=True)

    def test_endless_loop_at_the_end_of_a_function(self):
        self.assert_output("""
fn f(n: int) -> int { while true { for i in range(2) { break }; n += 1; if n > 3 { return n } } }
print(f(0))
""", ["4"])
        with self.assertRaisesRegex(SourceError, "todos os caminhos"):
            check(parse_source("fn f() -> int { while true { if true { break } } }"))
