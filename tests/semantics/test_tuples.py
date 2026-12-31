"""Tuples: values, types, taking them apart, patterns, zip and errors."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import valid_type
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.typesystem import generic, split_type
from mini_runtime.tooling.runner import prepare
from tests.support import MiniTestCase, compile_typed, output


class TupleTests(MiniTestCase):
    def test_values_and_types(self):
        self.assert_output("""fn dividir(a: int, b: int) -> (int, int) { return (a // b, a % b) }
print(dividir(17, 5)); print(dividir(17, 5)[1]); let p = ("Ana", 30); print(p); print(p[0]); print(p[1] + 1)
let t: (string, list[int], Option[int]) = ("x", [], Nothing(),); append(t[1], 4); print(t); print(t == ("x", [4], Nothing()))
print((1, (2, ("a", true)))[1][1][0]); print({"k": (1.5, false)}); print(Some((1, "a"))); print([(1, 2)] == [(1, 3)])
print((1, 2) in [(1, 2)]); print(find([(1, 2), (3, 4)], (3, 4))); let c = copy(p); print(c == p); print((1 + 2) * 2)""",
                           ["(3, 2)", "2", "('Ana', 30)", "Ana", "31", "('x', [4], Nothing)", "true", "a", "{'k': (1.5, false)}",
                            "Some((1, 'a'))", "false", "true", "Some(1)", "true", "6"])

    def test_taking_apart(self):
        self.assert_output("""let (q, r) = (3, "b"); print(q); print(r); const (x, _) = (1, 2); print(x); let a = 1; let b = 2
(a, b) = (b, a); print(a * 10 + b); let l = [1, 2]; (l[0], l[1]) = (l[1], l[0]); print(l)
let (xs, n): (list[int], Option[int]) = ([], Nothing()); append(xs, 7); print(xs); print(n)
for (nome, i) in [("a", 1), ("b", 2)] { print($"{nome}{i}") }; for i, (_, v) in [("a", 1), ("b", 2)] { print(i * v) }""",
                           ["3", "b", "1", "21", "[2, 1]", "[7]", "Nothing", "a1", "b2", "0", "2"])

    def test_types_of_the_names(self):
        self.assert_output("""type Par = (int, list[int]); let (a, b): Par = (1, []); append(b, a); print(b)
fn g[T](v: list[T]) -> (T, list[T]) { let (x, y): (T, list[T]) = (v[0], []); append(y, x); return (x, y) }; print(g(["a"]))""",
                           ["[1]", "('a', ['a'])"])
        self.assert_refused({"type Q = (int, int); let (a, b): Q = (\"a\", 2)": "esperado int, recebido string",
                             "type P = list[int]; let (a, b): P = [1, 2]": r"para uma lista, use \[a, b\]"})

    def test_patterns(self):
        self.assert_output("""fn f(n: int, ok: bool) -> string { return match (n, ok) { (0, _) { "zero" } (1..9, true) { "poucos" }
(k, false) if k < 0 { $"menos {-k}" } (_, true) { "muitos" } (_, _) { "não" } } }
print(f(0, true)); print(f(4, true)); print(f(-3, false)); print(f(50, true)); print(f(50, false))
match (true, false) { (true, true) { print("a") } (true, false) { print("b") } (false, _) { print("c") } }
if let (1, Some(v)) = (1, Some("s")) { print(v) }; match ("x", (1, 2)) { (s, (a, 2)) { print(s); print(a) } else { } }""",
                           ["zero", "poucos", "menos 3", "muitos", "não", "b", "s", "x", "1"])

    def test_zip(self):
        self.assert_output("""let nomes = ["Ana", "Rui", "Bia"]; for (nome, nota) in zip(nomes, [7, 9]) { print($"{nome}: {nota}") }
print(zip(nomes, [1.5, 2.0, 3.0])); let v: list[int] = []; print(zip(v, nomes)); print(zip([[1]], [(1, 2)])[0][1][1])
let f: fn(list[int], list[string]) -> list[(int, string)] = zip; print(f([1], ["a"])); print(zip(zip([1], [2]), [3]))
print(sort_by(zip([1, 2], ["b", "a"]), fn(p) => p[1])); print(filter(zip([1, 2], nomes), fn(p) => p[0] == 2))""",
                           ["Ana: 7", "Rui: 9", "[('Ana', 1.5), ('Rui', 2.0), ('Bia', 3.0)]", "[]", "2", "[(1, 'a')]", "[((1, 2), 3)]",
                            "[(2, 'a'), (1, 'b')]", "[(2, 'Rui')]"])

    def test_names_that_the_program_already_uses(self):
        self.assert_output("fn zip(a: int) -> int { return a }; print(zip(3))", ["3"])
        self.assert_output("struct zip { a: int }; print(zip(3))", ["zip(a=3)"])
        self.assert_output("let zip = 4; print(zip)", ["4"])

    def test_generics_aliases_functions_and_tasks(self):
        self.assert_output("""type Ponto = (int, int); struct Caixa[T] { v: (T, int); f: fn((T, int)) -> T = primeiro }
fn primeiro[A, B](p: (A, B)) -> A { return p[0] }; fn troca[A, B](p: (A, B)) -> (B, A) { return (p[1], p[0]) }
fn soma(p: Ponto, d: Ponto = (1, 1)) -> Ponto { return (p[0] + d[0], p[1] + d[1]) }
fn junta(p: (Ponto, Ponto)) -> Ponto { let (a, b) = p; return soma(a, b) }
print(troca((1, "a"))); print(troca((("n", 2), [true]))); print(soma((1, 2))); print(soma((1, 2), d: (5, 5)))
print(reduce([(1, 2), (3, 4)], (0, 0), fn(a, b) => soma(a, b))); let c = Caixa(("x", 1)); print(c.v); print(c.f(c.v))
print(join_task(spawn("junta", ((1, 2), (3, 4))))); print(parallel_map("troca", [(1, 2)])); print(map([1, 2], fn(k) => (k, k * k)))""",
                           ["('a', 1)", "([true], ('n', 2))", "(2, 3)", "(6, 7)", "(4, 6)", "('x', 1)", "x", "(4, 6)", "[(2, 1)]",
                            "[(1, 1), (2, 4)]"])

    def test_constants_in_defaults(self):
        self.assert_output("""const ORIGEM = (0, 0); fn f(p: (int, int) = ORIGEM) -> int { return p[0] + p[1] }
struct S { p: (int, string) = (1, "z") }; print(f()); print(f((2, 3))); print(S().p[1]); print(S())""",
                           ["0", "5", "z", "S(p=(1, 'z'))"])
        self.assert_refused({"const c = (1, [2]); fn f(p: (int, list[int]) = c) { }": "tem uma lista",
                             "fn g() -> int { return 1 }; fn f(p: (int, int) = (g(), 1)) { }": "não pode chamar funções: g"})

    def test_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "geo.mini").write_text(
                "type Ponto = (int, int)\nstruct Caixa { canto: Ponto }\nconst ORIGEM = (0, 0)\n"
                "fn move(p: Ponto, d: Ponto = ORIGEM) -> (Ponto, Caixa) { let (x, y) = p; return ((x + d[0], y), Caixa(d)) }\n", encoding="utf-8")
            source = """import geo
let (p, c): (geo.Ponto, geo.Caixa) = geo.move((1, 2)); print(p); print(c); print(geo.ORIGEM[0]); print((1, 2, 3))
match geo.move((1, 2), d: (4, 5)) { ((x, _), geo.Caixa((_, y))) { print(x + y) } }"""
            self.assertEqual(output(prepare(source, directory, typed=True)), ["(1, 2)", "Caixa(canto=(0, 0))", "0", "(1, 2, 3)", "10"])

    def test_errors(self):
        self.assert_refused({
            "let t = (1, 2); t[0] = 3": "uma tupla não muda", "let t = (1, 2); t[0] += 3": "uma tupla não muda",
            "let t = (1, 2); print(t[2])": r"a posição em \(int, int\) é um número escrito no código, de 0 a 1",
            "let t = (1, 2); print(t[-1])": "é um número escrito no código", "let i = 0; let t = (1, 2); print(t[i])": "é um número escrito",
            "let t = (1, 2); print(t.0)": r"use nome\[0\]", "let t = (1, 2); print(t.x)": r"campo x não existe em \(int, int\)",
            "let t = (1, 2); t.a()": "uma tupla de 2 valores não tem o método a", "let t = (1,)": "de 2 a 8 valores",
            "let t = (1, 2, 3, 4, 5, 6, 7, 8, 9)": "para mais, use uma struct", "let t: (int) = 3": "de 2 a 8 valores",
            "let t: (int, string) = (1, 2)": "esperado string, recebido int",
            'let t: (int, string) = (1, "a", 3)': r"esperado \(int, string\), recebido \(int, string, int\)",
            "let (a, b) = (1, 2, 3)": r"esperado uma tupla de 2 valores, recebido \(int, int, int\)",
            "let (a, b) = [1, 2]": r"para uma lista, use \[a, b\]", "let [a, b] = (1, 2)": r"para uma tupla, use \(a, b\)",
            "let (a, a) = (1, 2)": "já declarada: a", "let (a, b): int = (1, 2)": r"como \(int, string\)", "(a, 1) = (1, 2)": "atribuição exige",
            "print((1, true) < (3, true))": "só têm ordem as tuplas de", 'print((1, 2) < (1, "a"))': "< não aceita",
            "print((1, 2) < (1, 2, 3))": "< não aceita", "sort([(1, true)])": "sort exige lista de", "sort([[(1, 2)]])": "sort exige lista de",
            "sort_by([1], fn(x) => (x, [x]))": r"tupla com eles, recebido \(int, list\[int\]\)", "min([(1, 2)], [(1, 3)])": "min exige uma lista",
            "fn f[T](a: T) -> list[(T, int)] { return sort([(a, 1)]) }": "sort exige lista de", "print((1, 2) + (3, 4))": r"\+ não aceita",
            'print((1, 2) == (1, "a"))': "não é possível comparar",
            "for (a, b) in [1, 2] { }": "esperado uma tupla de 2 valores, recebido int", "for x in (1, 2) { }": "for exige lista",
            "print(len((1, 2)))": "len exige", "let d = {(1, 2.5): 3}": "chaves de dicionário devem ser", "let d = set([(1, 2.5)])": "de um conjunto devem ser",
            "match (1, 2) { (1, _) { } }": "match incompleto", "match (1, true) { (_, true) { } }": r"falta \(_, false\)",
            "match (1, 2) { (1, _, _) { } else { } }": r"esperado uma tupla de 2 valores, recebido o caso \(1, _, _\)",
            "match 3 { (a, b) { } }": "os casos são de uma tupla de 2 valores, recebido int",
            "enum E { A, B }; match E.A { (a, b) { } }": r"E não tem o caso \(_, _\)", "json_stringify((1, 2))": "JSON",
            "let t = ([], 1)": r"let t: \(list\[int\], int\)", "zip([1])": "zip exige duas listas", "zip([1], 2)": "zip exige duas listas",
            "zip([1], set([2]))": r"use values\(conjunto\)", "fn f(a: tuple) { }": r"use \(tipo, tipo\)", "const T = (1, 2); T = (2, 3)": "constante",
            "type P = (int, int); P(1, 2)": r"outro nome para \(int, int\)",
        })

    def test_order(self):
        self.assert_output("""let p = [(2, "b"), (1, "z"), (2, "a"), (1, "é"), (1, "z")]; print(sort(p)); print(min(p)); print(max(p)); print(unique(p))
print(min((1, 2), (1, 1))); print((1, 2) < (1, 3)); print((1, 2) <= (1, 2)); print((2, 0) > (1, 9)); print((1, 2) >= (1, 3))
print(sort_by(["bb", "a", "aa", "c"], fn(s) => (-len(s), s))); print(sort_by(range(6), fn(i) => (i % 2, "x"))); print(p[0])
print(sort([((1, "b"), 2.0), ((1, "a"), 9.5), ((0, "z"), -0.5)])); let v: list[(int, string)] = []; print(sort(v)); print(unique(v))""",
                           ["[(1, 'z'), (1, 'z'), (1, 'é'), (2, 'a'), (2, 'b')]", "(1, 'z')", "(2, 'b')", "[(2, 'b'), (1, 'z'), (2, 'a'), (1, 'é')]",
                            "(1, 1)", "true", "true", "true", "false", "['aa', 'bb', 'a', 'c']", "[0, 2, 4, 1, 3, 5]", "(2, 'b')",
                            "[((0, 'z'), -0.5), ((1, 'a'), 9.5), ((1, 'b'), 2.0)]", "[]", "[]"])
        self.assert_refused({"let v: list[(int, int)] = []; max(v)": "max exige uma lista com elementos"})

    def test_keys(self):
        self.assert_output("""let d: dict[(int, string), int] = {}; d[(1, "a")] = 1; d[(1, "b")] = 2; d[(1, "a")] += 5; print(d)
print((1, "a") in d); print((2, "a") in d); print(get(d, (1, "b"))); print(remove(d, (1, "b"))); print(len(d))
let s = set([(1, true), (1, false), (1, true)]); print(s); print(add(s, (2, true))); for (a, b) in s { print(b) }
print({(i, (i, "x")): i for i in range(2)}); print(set([(1, 2)]) == set([(1, 2)]))
for (a, b), v in d { print($"{a}{b}{v}") }; for (a, _), [x, y] in {(1, 2): [3, 4]} { print(a + x + y) }; print([a + v for (a, _), v in d])""",
                           ["{(1, 'a'): 6, (1, 'b'): 2}", "true", "false", "Some(2)", "2", "1", "{(1, true), (1, false)}", "true",
                            "true", "false", "true", "{(0, (0, 'x')): 0, (1, (1, 'x')): 1}", "true", "1a6", "8", "[7]"])
        self.assert_refused({"let d: dict[(int, float), int] = {}": r"tupla deles, e não \(int, float\)", "set([(1, [2])])": r"e não \(int, list\[int\]\)",
                             'let d = {(1, 2): 1}; d[(1, "a")] = 2': r"esperado \(int, int\)", "let d = {(1, 2): 1}; json_stringify(d)": "os nomes precisam ser string",
                             "fn f[T](x: T) -> dict[(T, int), int] { return {} }; f(1.5)": "tupla deles",
                             "for (a, b), a in {(1, 2): 1} { }": "nome repetido no for: a", "for (a, b), (c, d), e in [1] { }": "esperado 'in'",
                             "let d = {(1, 2): 1}; print(d[(3, 4)])": r"Chave não encontrada: \(3, 4\)"})

    def test_keys_in_untyped_programs(self):
        # Python takes 1 and true, and so (1, 2) and (true, 2), for the same key.
        self.assert_refused({"let d = {(1, 2): 1}; d[(true, 2)] = 3": "Tipo de chave inválido", "let d = {(1, 2): 1, (true, 2): 3}": "mesmo tipo",
                             "let d = {(1, 2): 1}; print(d[(true, 2)])": "Tipo de chave inválido", "let d = {(1, 1.5): 1}": "mesmo tipo",
                             "let s = set([(1, 2), (true, 2)])": "todos string", "let s = set([(1, 2)]); add(s, (true, 2))": "todos string",
                             "let d = {(1, 2): 1}; d[(1, [2])] = 3": "Tipo de chave inválido"}, typed=False)
        self.assertEqual(output(prepare("let d = {(1, 2): 1}; print((true, 2) in d); print((true, 2) in set([(1, 2)])); print(get(d, (true, 2)))", ".")),
                         ["false", "false", "Nothing"])

    def test_untyped_programs(self):
        self.assert_refused({
            "let i = 2; print((1, 2)[i])": "de 0 a 1, recebido 2", "print((1, 2)[-1])": "recebido -1", "let t = (1, 2); t[0] = 3": "exige lista",
            "print((1, 2) < (1, true))": "Operação exige", 'sort([(1, 2), (1, "a")])': "sort exige lista", "sort([(1, 2), 3])": "sort exige lista",
            "sort([(1, 2), (1, 2, 3)])": "sort exige lista", 'print((1, 2) < (1, "a"))': "Operação exige", "sort_by([1], fn(x) => (x, true))": "sort_by exige",
            "let (a, b) = [1, 2]": "esperado uma tupla de 2 valores", "zip(1, [2])": "zip exige duas listas",
            "let t: (int, string) = (1, 2)": r"exige \(int, string\), recebeu \(int, int\)",
            'fn f(p: (int, int)) -> int { return p[0] }; f((1, "a"))': r"exige \(int, int\)",
        }, typed=False)
        source = 'let i = 1; let t = (1, "a"); print(t[i]); print((1, []) == (1, [2])); let (a, b) = t; print(zip([a, 2], [b]))'
        self.assertEqual(output(prepare(source, ".")), ["a", "false", "[(1, 'a')]"])

    def test_size_limit(self):
        source = "let a = [1, 2]; print(zip(a, a)); let b = [a, a]; print(zip(b, zip(b, b)))"
        for code in (compile_typed(source), Compiler().program(parse_source(source))):
            with self.assertRaisesRegex(ValueError, "Limite de tamanho"):
                execute(code, limits=Limits(max_collection_items=1))

    def test_type_names(self):
        self.assertEqual(split_type("(int, list[(int, fn(int) -> (int, int))])"), ("(2)", ("int", "list[(int, fn(int) -> (int, int))]")))
        self.assertEqual(generic("(2)", "int", "string"), "(int, string)")
        for name in ("(int, string)", "list[(int, (int, bool))]", "fn((int, int)) -> (int, int)", "dict[string, (int, int, int)]"):
            self.assertTrue(valid_type(name), name)
        for name in ("(int)", "()", "(int, )", "(int,int)", "(int, 3x)", "(int, int", "(a, b)c", "(9)"):
            self.assertFalse(valid_type(name), name)


if __name__ == "__main__":
    unittest.main()
