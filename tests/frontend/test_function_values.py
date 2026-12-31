"""Functions as values: names, anonymous functions, kept variables and the built-ins that receive them."""
import json
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import dump, load
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.semantics.checker import check
from tests.support import compile_typed, output, run, run_typed

DOUBLE = "fn d(x: int) -> int { return x * 2 }; "


class FunctionValueTests(unittest.TestCase):
    def check_cases(self, cases):
        """Run each program with and without types, and again from bytecode."""
        for source, expected in cases.items():
            with self.subTest(source=source), tempfile.TemporaryDirectory() as directory:
                self.assertEqual(run_typed(source), expected)
                self.assertEqual(run(source), expected)
                path = Path(directory) / "program.mbc"
                path.write_bytes(dump(compile_typed(source, optimize=True)))
                self.assertEqual(output(load(path)), expected)

    def refuse(self, cases):
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                run_typed(source)

    def test_named_functions(self):
        self.check_cases({
            DOUBLE + "let f = d; print(f(4)); print(f)": ["8", "fn d"],
            DOUBLE + "fn a(f: fn(int) -> int, n: int) -> int { return f(f(n)) }; print(a(d, 3))": ["12"],
            DOUBLE + "let xs = [d, fn(x: int) => x]; print(xs[0](2)); print(xs)": ["4", "[fn d, fn]"],
            "fn v(x: int) { print(x) }; let f: fn(int) = v; f(1)": ["1"],
            "fn id[T](x: T) -> T { return x }; let f: fn(string) -> string = id; print(f(\"a\")); print(map([1], id))": ["a", "[1]"],
            "fn new[T]() -> list[T] { return [] }; let f: fn() -> list[int] = new; print(f())": ["[]"],
        })

    def test_anonymous_functions(self):
        self.check_cases({
            "let f = fn(x: int) => x + 1; print(f(1))": ["2"],
            "let f = fn(x: int) -> string { if x > 0 { return \"+\" }; return \"-\" }; print(f(1) + f(-1))": ["+-"],
            "let f = fn(x: int) { if x > 0 { return Some(x) }; return Nothing() }; print(f(1)); print(f(0))": ["Some(1)", "Nothing"],
            "let f = fn(x: int) { if x > 0 { return }; print(x) }; f(1); f(0)": ["0"],
            "print(map([1, 2], fn(x) { let y = fn(z: int) { return $\"{z}\" }; return [y(x)] }))": ["[['1'], ['2']]"],
            "let f = fn(a: int) => fn(b: int) => a * 10 + b; print(f(1)(2))": ["12"],
            "let f = fn(x: int) => print(x); f(3)": ["3"],
            "let r: Result[fn(int) -> int, string] = Ok(fn(x) => x); print(unwrap(r)(5))": ["5"],
        })

    def test_types_come_from_the_context(self):
        self.check_cases({
            "struct S { f: fn(int) -> int }; let s = S(fn(x) => x + 1); s.f = fn(x) => x - 1; print(s.f(1))": ["0"],
            "enum E { A(f: fn(int) -> int) }; match E.A(fn(x) => -x) { A(f) { print(f(1)) } }": ["-1"],
            'let d: dict[string, fn(int) -> int] = {"a": fn(x) => x}; d["b"] = fn(x) => x * 3; print(d["b"](2))': ["6"],
            "let fs: list[fn(int) -> int] = []; append(fs, fn(x) => x * x); insert(fs, 0, fn(x) => x); print(fs[1](3))": ["9"],
            # The list gives the type even when the function comes first.
            "fn a[T, U](f: fn(T) -> U, xs: list[T]) -> U { return f(xs[0]) }; print(a(fn(s) => len(s), [\"abc\"]))": ["3"],
        })

    def test_kept_variables(self):
        self.check_cases({
            "fn add(n: int) -> fn(int) -> int { return fn(x) => x + n }; let a = add(1); let b = add(2); print(a(0)); print(b(0))":
                ["1", "2"],
            "let fs: list[fn() -> int] = []; for i in range(3) { append(fs, fn() => i) }; print(map(fs, fn(f) => f()))": ["[0, 1, 2]"],
            "let n = 0; let f = fn() { n += 1 }; f(); f(); print(n)": ["2"],
            "fn f() -> int { let xs = [1]; let g = fn() { append(xs, 2) }; g(); return len(xs) }; print(f())": ["2"],
            "fn f(a: int) -> int { let g = fn(x: int) => fn() => a + x; return g(1)() }; print(f(1))": ["2"],
            "let r = parse_int(\"7\"); match r { Ok(n) { let f = fn() => n; print(f()) } Err(e) { } }": ["7"],
        })
        self.refuse({
            "fn f() { let n = 0; let g = fn() => n; n = 1 }": "a função guarda o valor de n",
            "fn f() { let n = 0; let g = fn() { n += 1 } }": "a função guarda o valor de n",
            "fn f(n: int) { n -= 1; let g = fn() => fn() => n }": "a função guarda o valor de n",
            "fn f() { let g = fn(n: int) -> int { return g(n) } }": r"declare a função com fn g\(",
            "let g = fn(n: int) -> int { return g(n) }": r"declare a função com fn g\(",
            "fn f() { let g = fn(x: int) => x; let xs = [g]; append(xs, fn(y) => len(xs)) }; f()": "cíclicas",
        })

    def test_a_variable_hides_a_function_only_if_it_holds_one(self):
        self.check_cases({
            DOUBLE + "fn f(d: fn(int) -> int) -> int { return d(1) }; print(f(fn(x) => x))": ["1"],
            DOUBLE + "let d = 5; print(d(d))": ["10"],
            "let max = max(1, 2); print(max(max, 3))": ["3"],
        })

    def test_built_ins(self):
        self.check_cases({
            "print(map([\"a\"], upper))": ["['A']"],
            "let f: fn(int, int) -> int = max; print(f(1, 2)); let p: fn(string) -> bool = eprint": ["2"],
            "print(sort_by([\"bb\", \"a\", \"cc\"], fn(s) => len(s)))": ["['a', 'bb', 'cc']"],
            "print(reduce([1, 2, 3], \"\", fn(s, n) => $\"{s}{n}\"))": ["123"],
            "let xs = [1, 2]; print(map(xs, fn(x) { append(xs, x); return x })); print(xs)": ["[1, 2]", "[1, 2, 1, 2]"],
            "fn map(x: int) -> int { return x }; print(map(3))": ["3"],
        })
        self.refuse({
            "map([1], 1)": "map exige função que receba int",
            "map(1, fn(x) => x)": "map exige lista",
            "map([1])": "map exige lista e função",
            "map([1], fn(x) => print(x))": "retorne um valor",
            "filter([1], fn(x) => x)": "esperado bool",
            "sort_by([1], fn(x) => [x])": "sort_by exige função que retorne",
            "reduce([1], 0, fn(a, x) => \"a\")": "esperado int",
        })

    def test_refused_programs(self):
        self.refuse({
            "let f = fn(x) => x": "declare o tipo do parâmetro x",
            "let f = upper": "declare o tipo da função upper",
            "fn id[T](x: T) -> T { return x }; let f = id": "id é genérica",
            DOUBLE + "print(d == d)": "não podem ser comparadas",
            DOUBLE + "print([d] == [d])": "não podem ser comparadas",
            "struct S { f: fn() }; fn f(a: S, b: S) -> bool { return a != b }": "não podem ser comparadas",
            DOUBLE + "print(d in [d])": "não podem ser comparadas",
            DOUBLE + "find([d], d)": "não podem ser comparadas",
            "let f = fn(x: int) => x; f(\"a\")": "esperado int, recebido string",
            "let f = fn(x: int) => x; f(1, 2)": "espera 1 argumento, recebido 2",
            "let f = fn(x: int) => x; f(x: 1)": "argumentos nomeados",
            "let x = 1; x(1)": "x não é uma função, é int",
            "print([1][0](1))": "a chamada exige uma função, recebido int",
            "let f: fn(int) -> string = fn(x) => x": "esperado string, recebido int",
            "let f = fn(x: int) -> int { if x > 1 { return 1 } }": "precisa retornar em todos os caminhos",
            "let f = fn(x: int) { if x > 1 { return 1 } }": "precisa retornar em todos os caminhos",
            "let f = fn(x: int) { if x > 1 { return 1 }; return \"a\" }": "tipos diferentes: int e string",
            "let f = fn(x: int) { if x > 1 { return }; return 1 }": "tipos diferentes: sem valor e int",
            "fn a[T](f: fn(T)) { }; fn b(f: fn) { a(f) }": r"esperado '\('",
            "let f: fn(cor) = fn(x) { }": "tipo desconhecido: cor",
            "let f = fn(x: int = 1) => x": "não aceita valor padrão",
            "let f = fn(x: int, x: int) => x": "parâmetro duplicado",
            "while true { let f = fn() { break } }": "fora de laço",
            "fn f(g: fn(int) -> int = fn(x) => x) { }": "valor padrão não pode",
        })

    def test_untyped_errors(self):
        for source, message in {
            "let f = 1; f(1)": "não é uma função", "print([1][0](1))": "exige uma função",
            "let f = fn(x) => x; f()": "espera 1 argumento, recebeu 0", "let f = fn(x: int) => x; f(\"a\")": "exige int",
            "print((fn() => 1) == (fn() => 1))": "não podem ser comparadas", "map(1, 2)": "exige lista e função",
            "filter([1], fn(x) => x)": "retorne bool", "sort_by([1, 2], fn(x) => [x])": "retorne int, float ou string",
        }.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                run(source)

    def test_default_function(self):
        self.check_cases({
            DOUBLE + "fn f(n: int, g: fn(int) -> int = d) -> int { return g(n) }; print(f(2)); print(f(2, fn(x) => x))": ["4", "2"],
        })

    def test_modules_and_tasks(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "util.mini").write_text(
                "struct Rule { name: string; test: fn(int) -> bool }; fn d(x: int) -> int { return x * 2 }\n"
                "fn all(xs: list[int]) -> list[int] { return map(xs, d) }", encoding="utf-8")
            source = ("import util; fn local(r: util.Rule) -> bool { return r.test(1) }; let d = util.d; print(d(2)); print(d); "
                      "print(util.all([1])); print(map([3], util.d)); print(local(util.Rule(\"a\", fn(x) => x > 1))); "
                      "print(join_task(spawn(util.d, 4))); print(parallel_map(util.d, [1, 2]))")
            nodes = link(parse_source(source), directory)
            check(nodes)
            self.assertEqual(output(Compiler().program(nodes)), ["4", "fn d", "[2]", "[6]", "false", "8", "[2, 4]"])

    def test_changed_bytecode_is_refused(self):
        for instruction in (["LAMBDA", {"params": [], "result": None, "types": [], "code": {"instructions": [], "locations": []}}, 1],
                            ["CALL_VALUE", 0], ["DECLARE", "f", "fn(int"], ["DECLARE", "f", "fn"], ["DECLARE", "f", "fn()x"]):
            with self.subTest(instruction=instruction), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "bad.mbc"
                path.write_text(json.dumps({"format": "Mini", "version": 10, "code": {
                    "instructions": [instruction], "locations": [None]}}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load(path)


if __name__ == "__main__":
    unittest.main()
