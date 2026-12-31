"""Built-ins that arrived after version 2.9 and range with a step."""
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest import mock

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
        self.assert_fails({'replace("a", "", "b")': "exige um texto", "min(1 + 0, 2.0)": "mesmo tipo"})
        with self.assertRaisesRegex(ValueError, "tamanho de string"):
            output(compile_typed('print(replace("aaaa", "a", "bbbb"))'), limits=Limits(max_string_length=8))

    def test_insert_find_reverse_and_values(self):
        source = """
let xs = [2, 3]
insert(xs, 0, 1); insert(xs, len(xs), 9); insert(xs, -1, 8); print(xs)
print(reverse(xs)); print(reverse("ação")); print(find(xs, 8)); print(find(xs, 7)); print(find("ação", "ão")); print(find("a", ""))
print(values({"a": 1, "b": 2})); print(find([], 1)); print(find([[1], [2]], [2]))
"""
        expected = ["[1, 2, 3, 8, 9]", "[9, 8, 3, 2, 1]", "oãça", "Some(3)", "Nothing", "Some(2)", "Some(0)",
                    "[1, 2]", "Nothing", "Some(1)"]
        self.assertEqual(run_typed(source), expected)
        self.assertEqual(run(source), expected)
        self.assert_fails({
            "insert([1], 5, 2)": "posição 5 fora da lista de tamanho 1", "insert([1], -2, 2)": "posição -2 fora",
            'insert([1], 0, "a")': "elemento compatível", 'find([1], "a")': "exige lista e elemento",
            "reverse(1)": "exige lista ou string", "values([1])": "exige dicionário"})
        self.assert_fails({"insert([1], true, 2)": "insert exige", 'find("a", 1)': "duas strings", "reverse(1)": "exige lista",
                           "values([1])": "exige dicionário"}, run)
        cyclic = "struct N { all: list[N] }; let n = N([]); try { insert(n.all, 0, n) } catch e { print(len(n.all)) }"
        self.assertEqual(run_typed(cyclic), ["0"])
        with self.assertRaisesRegex(ValueError, "tamanho de coleção"):
            output(compile_typed("let xs = [1, 2]; insert(xs, 0, 3)"), limits=Limits(max_collection_items=2))

    def test_rounding(self):
        self.assertEqual(
            run_typed("print(round(2.5)); print(round(3.5)); print(round(-2.6)); print(floor(-2.1)); print(ceil(2.1)); "
                      "print(round(3.14159, 2)); print(round(1234.5, 0)); print(as_float(7) / 2.0)"),
            ["2", "4", "-3", "-3", "3", "3.14", "1234.0", "3.5"])
        self.assert_fails({"round(1 + 0)": "round exige float", "floor(1 + 0)": "floor", "as_float(1.0)": "as_float",
                           "round(1.0, 16)": "de 0 a 15 casas", "round(1.0, -1)": "de 0 a 15 casas", "floor(1.0e300)": "64 bits"})
        self.assert_fails({"round(1)": "round exige float", "ceil(1)": "ceil exige float", "as_float(true)": "as_float exige int",
                           "round()": "round exige float"}, run)

    def test_sum(self):
        source = ("let nada: list[float] = []; let f: fn(list[float]) -> float = sum; print(sum(nada)); print(f(nada)); "
                  "print(sum([1, 2])); print(sum([1.5, 2.0], 1.0)); print(sum([], 4)); print(sum([0.1] + [0.2, 0.3]))")
        self.assertEqual(run_typed(source), ["0.0", "0.0", "3", "4.5", "4", "0.6000000000000001"])
        self.assertEqual(run("print(sum([])); print(sum([1.5])); print(sum([1], 2))"), ["0", "1.5", "3"])
        errors = {"sum([1], 1.5)": "sum exige valor inicial do mesmo tipo", 'sum(["a"])': "sum exige lista de int ou float",
                  "sum(1)": "sum exige lista", "print(sum([9223372036854775807, 1, -1]))": "64 bits"}
        self.assert_fails(errors)
        self.assert_fails(dict.fromkeys(["sum([1], 1.5)", 'sum(["a"])', "sum(1)", "sum([1, 1.5])", "sum([true])"], "sum exige lista"), run)

    def test_any_and_all(self):
        source = "print(any([1, 0], fn(n) => 1 // n > 0)); print(all([0, 1], fn(n) { print(n); return n > 0 })); "
        source += "print(any([], fn(n: int) => true)); print(all([], fn(n: int) => false)); print(all([2, 3], fn(n) => n > 1))"
        self.assertEqual(run_typed(source), ["true", "0", "false", "false", "true", "true"])
        self.assert_fails({"any([1], fn(n) => n)": "esperado bool", "all([1])": "all exige lista e função", "any(1, fn(n: int) => true)": "any exige lista"})
        self.assert_fails({"any([1], fn(n) => n)": "any exige função que retorne bool"}, run)

    def test_read_line(self):
        source = "print(read_line()); let f = fn() => value_or(read_line(), \"fim\"); print(f()); print(f())"
        with mock.patch("sys.stdin", StringIO("um\n\n")):
            self.assertEqual(run_typed(source), ["Some(um)", "", "fim"])
        with mock.patch("sys.stdin", None):
            self.assertEqual(run_typed("print(read_line())"), ["Nothing"])
        for text, kept in (("abc\r\n", True), ("abc", True), ("abcd\n", False)):
            with self.subTest(text=text), mock.patch("sys.stdin", StringIO(text)):
                code = compile_typed("print(read_line())")
                if kept:
                    self.assertEqual(output(code, Limits(max_string_length=3)), ["Some(abc)"])
                else:
                    with self.assertRaisesRegex(ValueError, "tamanho de string"):
                        output(code, Limits(max_string_length=3))

    def test_read_line_from_another_program(self):
        source = 'print("nome?"); let nome = value_or(read_line(), ""); print($"oi, {nome}"); try { read_line() } catch e { print(e) }; print(read_line())'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "main.mini")
            path.write_text(source, encoding="utf-8")
            command = [sys.executable, "-m", "mini_runtime.cli", "run", str(path)]
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
                # The question arrives before the answer is sent.
                self.assertEqual(process.stdout.readline().strip(), b"nome?")
                rest, _ = process.communicate("Zoé\r\n".encode() + b"\xff\nfim", timeout=30)
        self.assertEqual(process.returncode, 0)
        lines = rest.splitlines()
        self.assertEqual((lines[0][:4], lines[2]), (b"oi, ", b"Some(fim)"))
        self.assertIn(b"read_line exige texto UTF-8", lines[1])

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

    def test_copy(self):
        source = """
struct P { x: int, xs: list[int]
    fn com(p, x: int) -> P { return copy(p, x: x) } }
struct C[T] { v: T, n: int }
let p = P(1, [1])
let q = copy(p, x: 2)
append(q.xs, 5)
print(p); print(q); print(p.com(9)); print(copy(C(Some(1), 2), v: Nothing()))
let d = {"a": 1}
let e = copy(d)
e["b"] = 2
print(d); print(map([[1], [2]], copy))
"""
        expected = ["P(x=1, xs=[1, 5])", "P(x=2, xs=[1, 5])", "P(x=9, xs=[1, 5])", "C(v=Nothing, n=2)", "{'a': 1}", "[[1], [2]]"]
        self.assertEqual(output(prepare(source, ".", typed=True)), expected)
        self.assertEqual(output(prepare(source, ".", typed=False)), expected)
        prefix = "struct P { x: int, xs: list[int] }; let p = P(1, []); "
        for call, message in {
            "copy(p, y: 1)": "campo y não existe em P", "copy(p, 1)": "copy exige o valor", "copy()": "copy exige o valor",
            "copy(5)": "copy exige", "copy([1], x: 1)": "copy", "copy(p, x: 1, x: 2)": "Argumento repetido: x",
            "copy(x: 1)": "copy exige o valor", "copy(p, x: true)": "int",
        }.items():
            for typed in (True, False):
                with self.subTest(call=call, typed=typed), self.assertRaisesRegex(ValueError, message):
                    output(prepare(prefix + f"print({call})", ".", typed=typed))
        self.assertEqual(output(prepare("fn copy(a: int, b: int) -> int { return a - b }; print(copy(b: 1, a: 3))", ".", typed=True)), ["2"])
