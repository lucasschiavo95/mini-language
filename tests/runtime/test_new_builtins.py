"""fail, sort, slice, remove, replace, min, max and range with a step."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.runtime.limits import Limits
from mini_runtime.tooling.runner import prepare
from tests.support import compile_typed, output, run, run_typed


class NewBuiltinTests(unittest.TestCase):
    def assert_fails(self, cases, runner=run_typed):
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                runner(source)

    def test_fail(self):
        source = """
fn check(n: int) -> int { if n > 0 { return n } else { fail($"inválido: {n}") } }
fn never() -> int { fail("sempre") }
try { print(check(-1)) } catch e { print(e) }
try { try { never() } finally { print("fim") } } catch e { print(e) }
try { check(-2) } catch e { try { fail(e + "!") } catch f { print(f) } }
"""
        self.assertEqual(run_typed(source), ["inválido: -1", "fim", "sempre", "inválido: -2!"])
        self.assert_fails({'\n\nfail("texto")': "Linha 3, coluna 1: texto$", "fail(1)": "exige strings"})

    def test_collections(self):
        source = """
let xs = [3, 1, 2]
print(sort(xs)); print(xs); print(sort(["b", "é", "a", "Z"])); print(sort([2.5, -1.0]))
print(slice(xs, 1)); print(slice(xs, -2, -1)); print(slice("ação", 1, 9)); print(slice(xs, 2, 1))
print(remove(xs, -1)); print(xs)
let d = {"a": 1, "b": 2}
print(remove(d, "a")); print(d)
"""
        self.assertEqual(run_typed(source), [
            "[1, 2, 3]", "[3, 1, 2]", "['Z', 'a', 'b', 'é']", "[-1.0, 2.5]",
            "[1, 2]", "[1]", "ção", "[]", "2", "[3, 1]", "1", "{'b': 2}"])
        self.assert_fails({
            "sort([true])": "exige lista de int", "let x = remove([1], 5)": "fora do intervalo",
            'remove({"a": 1}, "b")': "Chave não encontrada: b", 'remove([1], "a")': "exige lista e índice",
            "slice(1, 2)": "exige lista ou string",
        })
        self.assert_fails({'sort([1, "a"])': "exige lista", "remove({1: 2}, true)": "não encontrada",
                           'remove([1], "a")': "exige int", "slice([1], 1.5)": "exige lista"}, run)

    def test_text_and_numbers(self):
        self.assertEqual(run_typed('print(replace("banana", "an", "-")); print(replace("a", "b", "c")); '
                                   "print(min(2, 1)); print(max(1.5, 2.5))"), ["b--a", "a", "1", "2.5"])
        self.assert_fails({'replace("a", "", "b")': "exige um texto", "min(1, 2.0)": "mesmo tipo"})
        with self.assertRaisesRegex(ValueError, "tamanho de string"):
            output(compile_typed('print(replace("aaaa", "a", "bbbb"))'), limits=Limits(max_string_length=8))

    def test_range_step(self):
        self.assertEqual(run_typed("print(range(0, 10, 4)); print(range(3, 0, -1)); print(range(0, 3, -1))"),
                         ["[0, 4, 8]", "[3, 2, 1]", "[]"])
        self.assert_fails({"range(0, 3, 0)": "diferente de zero", "range(1, 2, 3, 4)": "um a três"})

    def test_program_can_declare_the_same_name(self):
        source = "fn sort(x: int, y: int) -> int { return x - y }; struct slice { x: int }"
        self.assertEqual(run_typed(source + "; print(sort(y: 1, x: 5)); print(slice(2))"), ["4", "slice(x=2)"])

    def test_module_that_uses_a_replaced_name(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "util.mini").write_text(
                "fn first(xs: list[int]) -> int { return sort(xs)[0] }", encoding="utf-8")
            source = "import util\nprint(util.first([2, 1]))\n"
            self.assertEqual(output(prepare(source, directory, typed=True)), ["1"])
            with self.assertRaisesRegex(ValueError, "módulo util.mini usa a função sort"):
                prepare(source + "fn sort(x: int) -> int { return x }\n", directory, typed=True)
