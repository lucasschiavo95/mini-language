"""Loops with two names, slices and integer division."""
import unittest

from mini_runtime.bytecode.format import decode, encode
from mini_runtime.bytecode.verifier import verify
from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check
from tests.support import output, run, run_typed


class PairTests(unittest.TestCase):
    def assert_refused(self, cases):
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                check(parse_source(source))

    def assert_output(self, source, expected):
        self.assertEqual(run_typed(source), expected)
        self.assertEqual(output(Compiler().program(parse_source(source))), expected)

    def test_loops_with_two_names(self):
        self.assert_output("""
let d = {"a": 1, "b": 2}
for k, v in d { d["c"] = 9; print($"{k}{v}") }
for i, x in ["p", "q", "r"] { if i == 0 { continue }; if i == 2 { break }; print($"{i}{x}") }
for i, c in "çã" { print($"{i}{c}") }
for k, v in freeze({"x": [7]}) { print(v[0]) }
for i, v in freeze([5]) { i += v; print(i) }
fn key(d: dict[string, int], n: int) -> string { for k, v in d { try { if v == n { return k } } finally { print("f") } }; return "" }
print(key(d, 2))
""", ["a1", "b2", "1q", "0ç", "1ã", "7", "5", "f", "f", "b"])

    def test_loops_with_lists_of_names(self):
        self.assert_output("""
let xs = [["Ana", "9"], ["Bia", "7"]]
for [nome, nota] in xs { print($"{nome} {nota}") }
for i, [_, nota] in xs { print($"{i} {nota}") }
for k, [
    a,
    b
] in {"x": [1, 2], "y": [3, 4]} { if a == 1 { continue }; for [a] in [[b]] { print($"{k} {a}") }; a = 0; print(a + b) }
let fs: list[fn() -> int] = []
for [a, b] in freeze([[1, 2], [3, 4]]) { append(fs, fn() => a * b) }
for f in fs { print(f()) }
fn find(xs: list[list[int]]) -> int { for [a, b] in xs { if a == b { return a } }; return -1 }
print(find([[1, 2], [5, 5]]))
""", ["Ana 9", "Bia 7", "0 9", "1 7", "y 4", "4", "2", "12", "5"])

    def test_errors_of_loops_with_lists_of_names(self):
        self.assert_refused({
            "for [a, b] in [1] { }": r"Linha 1, coluna 5: atribuir a \[a, b\] exige lista, recebido int",
            "for [a, a] in [[1, 2]] { }": "Linha 1, coluna 9: nome repetido no for: a",
            "for i, [i, b] in [[1, 2]] { }": "Linha 1, coluna 9: nome repetido no for: i",
            "for [] in [[1]] { }": "ao menos um nome",
            "for [a], b in [[1]] { }": "esperado 'in'",
            "for [a] in [[]] { }": "declare o tipo da coleção",
            "for [a] in [[1]] { let a = 2 }": "variável já declarada: a",
            "enum E { A }; for [E] in [[1]] { }": "E já é o nome de um enum",
            "for [a] in [[1]] { }; print(a)": "variável não declarada: a",
        })
        with self.assertRaisesRegex(ValueError, "Linha 1, coluna 8: tamanho de lista incompatível: esperado 2, recebido 1"):
            run_typed("for i, [a, b] in [[1]] { }")

    def test_names_in_lists_can_be_found(self):
        symbols = Symbols("let xs = [[1, 2]]\nfor i, [a, _] in xs { print(a + i) }\nfor [i] in [[1]] { print(i) }\n")
        self.assertEqual([(t.line, t.col) for t in symbols.at((2, 9)).uses], [(2, 9), (2, 29)])
        self.assertEqual([(t.line, t.col) for t in symbols.at((2, 5)).uses], [(2, 5), (2, 33)])

    def test_loop_errors(self):
        self.assert_refused({
            "for a, a in [1] { }": "Linha 1, coluna 8: nome repetido no for: a",
            "for a, b in 5 { }": "for exige lista",
            "for a, b in {} { }": "declare o tipo da coleção",
            'for k, v in {"a": 1} { print(k + v) }': r"\+ não aceita string e int",
            "for a, b in [1] { }; print(b)": "variável não declarada: b",
            "enum E { A }; for a, E in [1] { }": "E já é o nome de um enum",
        })

    def test_names_can_be_found(self):
        symbols = Symbols('for k, v in {"a": 1} {\n    print(v)\n    print(k)\n}\n')
        self.assertEqual([(t.line, t.col) for t in symbols.at((1, 8)).uses], [(1, 8), (2, 11)])
        self.assertEqual([(t.line, t.col) for t in symbols.at((3, 11)).uses], [(1, 5), (3, 11)])

    def test_invalid_bytecode(self):
        with self.assertRaisesRegex(ValueError, "iterador ausente"):
            verify([("ITER_VALUE",), ("POP",)])
        for op in ("ITER_INIT", "ITER_PAIRS"):
            code = [["LIST", 0], [op], ["ITER_VALUE"], ["POP"], ["ITER_END"]]
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, "Iterador sem par"):
                execute(verify(decode({"instructions": code, "locations": [None] * len(code)})))

    def test_bytecode_round_trip(self):
        code = Compiler().program(parse_source("for i, x in [3, 4, 5][1:] { print(x // 2 + i) }"))
        self.assertEqual(output(verify(decode(encode(code)))), ["2", "3"])


class SliceTests(unittest.TestCase):
    def test_slices(self):
        source = """
let xs = [1, 2, 3, 4]
print(xs[1:3]); print(xs[:2]); print(xs[-1:]); print(xs[:]); print(xs[3:1]); print(xs[:99]); print(xs[1:][0])
print("ação"[1:3]); print($"{"abc"[:2]}")
let copy = xs[:]; copy[0] = 9; print(xs[0])
"""
        expected = ["[2, 3]", "[1, 2]", "[4]", "[1, 2, 3, 4]", "[]", "[1, 2, 3, 4]", "2", "çã", "ab", "1"]
        self.assertEqual(run_typed(source), expected)
        self.assertEqual(run(source), expected)
        self.assertEqual(run_typed("fn slice(x: int) -> int { return x }; print([1, 2][:1]); print(slice(3))"), ["[1]", "3"])

    def test_slice_errors(self):
        for runner, source, message in (
                (run_typed, "print({1: 2}[0:1])", r"fatia exige lista ou string, recebido dict\[int, int\]"),
                (run_typed, 'print([1]["a":])', "esperado int, recebido string"),
                (run_typed, "let xs = [1]; xs[0:1] = [2]", "atribuição exige variável, índice ou campo"),
                (run_typed, "print([1][0:1:1])", r"esperado '\]'"),
                (run, "print({1: 2}[0:1])", "fatia exige lista ou string"),
                (run, "print([1][1.5:])", "fatia exige lista ou string")):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                runner(source)

    def test_integer_division(self):
        source = ("print(7 // 2); print(-7 // 2); print(7 // -2); let n = 17; n //= 5; print(n); print(2 + 9 // 2 * 3); "
                  "for a in [-7, 7] { for b in [-3, 3] { print(a // b * b + a % b == a) } }")
        self.assertEqual(run_typed(source), ["3", "-4", "-4", "3", "14", *["true"] * 4])
        for source, message in {
            "print(1 // 0)": "divisão por zero", "let m = -9223372036854775808; print(m // -1)": "64 bits",
            "print(1.0 // 2.0)": r"// exige int; use floor\(a / b\)", "print(1 // 2.0)": "conversão explícita",
        }.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                run_typed(source)
        with self.assertRaisesRegex(ValueError, "// exige int"):
            run("print(1.0 // 2.0)")
