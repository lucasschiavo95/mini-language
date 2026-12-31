"""Joining lists with + and assignments to [a, b]."""
import unittest

from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.runtime.limits import Limits
from mini_runtime.semantics.checker import check, diagnose
from tests.support import MiniTestCase, compile_typed, output


class ListTests(MiniTestCase):
    def test_join(self):
        self.assert_output("""let a = [1]; let b = a; a += [2] + []; print(a); print(b)
let vazia: list[string] = [] + []; print(vazia + ["x"]); print([Nothing()] + [Some(1)])
let xs = [[1], [2]]; xs[0] += [9]; print(xs); let y = xs + xs; append(y[0], 3); print(xs[0]); print(len(y))
fn soma(x: list[int] = [1] + [2]) -> int { return reduce(x, 0, fn(p, q) => p + q) }
print(soma([1] + [2] + [3]) + soma())""",
                           ["[1, 2]", "[1]", "['x']", "[Nothing, Some(1)]", "[[1, 9], [2]]", "[1, 9, 3]", "4", "9"])

    def test_join_checks_functions_against_the_expected_type(self):
        self.assert_output("""fn d(x: int) -> int { return x * 2 }
let fs: list[fn(int) -> int] = [d] + [fn(x) => x + 1]
fs += [fn(x) => x - 1]
print(map(fs, fn(f) => f(10)))""", ["[20, 11, 9]"])

    def test_smallest_and_largest(self):
        self.assert_output("""print(min([3, 1, 2])); print(max([3.5, 1.0])); print(max(["b", "ã", "z"])); print(min("b", "a"))
print(max(2, 5)); print(reduce([4, 9, 2], 0, max)); print(map([[1, 5], [2]], fn(x) => max(x)))""",
                           ["1", "3.5", "ã", "a", "5", "9", "[5, 2]"])
        kinds = "exige uma lista ou dois valores do mesmo tipo, que pode ser int, float ou string"
        self.assert_refused({"min([true])": kinds, "max(1, 2.0)": kinds, "min(1)": kinds, "min(1, 2, 3)": kinds, "min()": kinds,
                             "let v: list[int] = []; max(v)": "max exige uma lista com elementos"})
        self.assert_refused({"min([true])": kinds, "max([1, 2.0])": kinds, "min(1)": kinds, "min([])": "com elementos"}, typed=False)

    def test_repeat_unique_and_count(self):
        self.assert_output("""let v: list[string] = []
print(repeat("ab", 3)); print(repeat("a", -1) + "|" + repeat("", 9000000000)); print(repeat([1, 2], 2)); print(repeat(v, 9))
let m = repeat([[0]], 2); append(m[0], 1); print(m)
print(unique([3, 1, 3, 2, 1])); print(unique(["b", "a", "b"])); print(unique([1.5, 0.0, -0.0])); print(unique(v))
print(count([1, 2, 3], fn(x) => x % 2 == 1)); print(count(v, fn(s) => true)); print(map([[1, 1], [2]], unique))""",
                           ["ababab", "|", "[1, 2, 1, 2]", "[]", "[[0, 1], [0, 1]]", "[3, 1, 2]", "['b', 'a']", "[1.5, 0.0]", "[]",
                            "2", "0", "[[1], [2]]"])
        self.assert_refused({
            "repeat(3, 3)": "repeat exige lista ou string e a quantidade de vezes", 'repeat("a", 1.0)': "repeat exige",
            'repeat("ab", 9000000000)': "Limite de tamanho de string", "repeat([1], 9000000)": "Limite de tamanho de coleção",
            "unique([[1]])": "unique exige lista de int, float ou string", "count([1])": "count exige lista e função",
            "count([1], fn(x) => x)": "esperado bool",
        })
        self.assert_refused({"unique([1, 2.0])": "unique exige", "count([1], fn(x) => x)": "count exige função que retorne bool"}, typed=False)

    def test_character_codes(self):
        self.assert_output("""for c in ["a", "é", "€", "😀"] { print(char_code(c)); assert(char_from_code(char_code(c)) == c) }
print(char_from_code(65)); print(map(["a", "b"], char_code))""", ["97", "233", "8364", "128512", "A", "[97, 98]"])
        one, valid = "char_code exige um texto com um só caractere", "char_from_code exige um código Unicode, de 1 a 1114111"
        self.assert_refused({'char_code("")': one, 'char_code("ab")': one, **{
            f"char_from_code({code})": valid for code in (0, -1, 55296, 57343, 1114112)}})

    def test_program_may_declare_the_new_names(self):
        self.assert_output("fn count(n: int) -> int { return n }; fn repeat() { print(3) }; let unique = 5\n"
                           "repeat(); print(count(2) + unique)", ["3", "7"])

    def test_join_errors(self):
        self.assert_refused({
            "print([1] + 2)": r"\+ não aceita list\[int\] e int; use \[valor\] para juntar um elemento",
            "print([1] + freeze([1]))": r"\+ não aceita list\[int\] e Frozen\[list\[int\]\]$",
            'print("a" + ["b"])': r"\+ não aceita string e list\[string\]$",
            'print([1] + ["a"])': "exige tipos iguais",
            'let a: list[int] = [1] + ["a"]': "coluna 27: esperado int, recebido string",
            "let a: list[int] = 1 + 2": "esperado list",
            "let a = [] + []": "declare o tipo da coleção",
            "print([1] - [1])": "- não aceita",
        })
        self.assert_refused({"print([1] + 2)": "duas listas para juntar", "print([1] * 2)": "duas listas para juntar",
                             "print({1: 1} + {1: 1})": "duas listas para juntar"}, typed=False)
        with self.assertRaisesRegex(ValueError, "Limite de tamanho de coleção"):
            output(compile_typed("let a = [1, 2, 3]; print(a + a)"), Limits(max_collection_items=5))

    def test_unpacking(self):
        self.assert_output("""struct P { a: int; xs: list[int] }
fn par(a: int) -> list[int] { print("chamada"); return [a, a + 1] }
let [a, b] = par(1); print(a + b)
[a, b] = [b, a]; print([a, b])
let p = P(0, [0, 0])
[p.a, p.xs[p.a], _, a] = [1, 7, 8, 9]; print(p.a); print(p.xs); print(a)
let xs = [1, 2, 3]; [xs[1], xs[0]] = xs[0:2]; print(xs)
const [_, _, c,] = xs; print(c)
let [f, g]: list[fn(int) -> int] = [fn(x) => x + 1, fn(x) => x * 5]; print(f(1) + g(1))
for i in range(2) { let [a, m] = [i, 10]; let h = fn() => a + m; print(h()) }
print(a)
let [u, v] = freeze([4, 5]); print(u * v)
[
    a,
    b
] = par(
    5)
print([a, b])
let _ = 3; let _ = "a"; [_] = [4]; _ = 5; print(6)""",
                           ["chamada", "3", "[2, 1]", "1", "[0, 7]", "9", "[2, 1, 3]", "3", "7", "10", "11", "9", "20",
                            "chamada", "[5, 6]", "6"])

    def test_unpacking_errors(self):
        self.assert_refused({
            "let [] = [1]": "ao menos um nome", "[] = [1]": "atribuição exige variável",
            "let [a, 1] = [1, 2]": "esperado identificador", "let [a: int] = [1]": r"esperado ',' ou '\]'",
            "let a = 1; [a, 2] = [1, 2]": "coluna 16: atribuição exige variável",
            "let a = 1; [[a]] = [[1]]": "coluna 13: atribuição exige variável",
            "let a = 1; [a] += [1]": "atribuição exige variável",
            "let [a, b]: int = [1, 2]": r"coluna 13: o tipo depois de \[a, b\] é o da lista inteira",
            "let [a, b] = [1]": "coluna 14: tamanho de lista incompatível: esperado 2, recebido 1",
            "let xs = [1]; let [a, b] = xs": "coluna 15: tamanho de lista incompatível: esperado 2, recebido 1",
            'let [a, b] = "ab"': r"atribuir a \[a, b\] exige lista, recebido string",
            "let [a, b] = {1: 2}": "exige lista, recebido dict",
            "let [a, a] = [1, 2]": "coluna 9: variável já declarada: a",
            "let [a]: list[Nada] = [1]": "Nada",
            'let [a]: list[string] = [1]': "esperado string, recebido int",
            "let [a] = [[]]": "coluna 6: declare o tipo da coleção",
            "const [a, b] = [1, 2]; [b] = [3]": "constante não pode ser reatribuída: b",
            "[a] = [1]": "use let para declarar a",
            'let a = "x"; [a] = [1]': "coluna 15: esperado string, recebido int",
            "fn f() { let a = 1; let g = fn() => a; [a] = [2] }": "guarda o valor de a",
        })
        self.assert_refused({'let [a, b] = "ab"': "exige lista", "let [a, b] = freeze({1: 1, 2: 2})": "exige lista",
                             'let [a]: list[int] = ["x"]': "'a' exige int, recebeu string"}, typed=False)

    def test_a_wrong_size_changes_nothing(self):
        self.assert_output('let a = 1; let xs = [5, 6]; try { [a] = xs } catch e { print(e) }; print(a)',
                           ["Linha 1, coluna 35: tamanho de lista incompatível: esperado 1, recebido 2", "1"])

    def test_errors_of_later_statements_are_still_reported(self):
        messages = [str(error) for error in diagnose(parse_source("let [a, b] = [1, 2]\n[a, b] = [true, 1]\nprint(c)"))]
        self.assertEqual(len(messages), 2)

    def test_modules(self):
        def load(module, program):
            nodes = link(parse_source(program), ".", {"m.mini": module})
            check(nodes)
            return output(Compiler().program(nodes))
        module = "struct P { x: int }\nfn f() -> int { let [a, b]: list[P] = [P(1), P(2)]\n [a, b] = [b, a]\n return a.x }"
        self.assertEqual(load(module, "import m\nlet a = 5\nprint(m.f() + a)"), ["7"])
        with self.assertRaisesRegex(ValueError, "declare cada constante com seu próprio const"):
            load("const [A, B] = [1, 2]", "import m\nprint(m.A)")

    def test_editor(self):
        symbols = Symbols("struct P { x: int }\nlet [a, _, b] = f()\n[b, a.x] = [a, 1]\nprint(b.x)\nfn f() -> list[P] { return [] }")
        found = {symbol.name: symbol for symbol in symbols.all}
        self.assertEqual(found["b"].type_name, "P")
        self.assertEqual([(token.line, token.col) for token in found["b"].uses], [(2, 12), (3, 2), (4, 7)])
        self.assertEqual(len(found["x"].uses), 3)
        self.assertNotIn("_", found)


if __name__ == "__main__":
    unittest.main()
