import contextlib
import io
import json
import unittest

from mini_runtime.bytecode.format import decode, encode
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


def output(source, typed=True, optimize=True, **options):
    result = io.StringIO()
    with contextlib.redirect_stdout(result):
        execute(decode(json.loads(json.dumps(encode(prepare(source, ".", typed=typed, optimize=optimize))))), **options)
    return result.getvalue().splitlines()


class CollectionLoops(unittest.TestCase):
    def check(self, source, *expected):
        for typed, optimize in ((True, True), (True, False), (False, True)):
            with self.subTest(source=source, typed=typed, optimize=optimize):
                self.assertEqual(output(source, typed, optimize), list(expected))

    def refuse(self, source, message, untyped=False):
        for typed in (True, False) if untyped else (True,):
            with self.subTest(source=source, typed=typed), self.assertRaisesRegex(ValueError, message):
                prepare(source, ".", typed=typed)

    def test_values_and_conditions(self):
        self.check("print([x * x for x in range(4)])", "[0, 1, 4, 9]")
        self.check("print([x for x in range(20) if x % 2 == 0 if x % 3 == 0])", "[0, 6, 12, 18]")
        self.check("print([x for x in range(3) if x > 5])", "[]")
        self.check("print([\n    x\n    for x in [1, 2]\n\n    if x > 1\n])", "[2]")

    def test_every_form_of_for(self):
        self.check('print([(i, c) for i, c in "aé"]); print([v for k, v in {"a": 1, "b": 2} if k != "a"])', "[(0, 'a'), (1, 'é')]", "[2]")
        self.check("print([a + b for (a, b) in zip([1, 2], [3, 4])]); print([a - b for [a, b] in [[5, 1]]])", "[4, 6]", "[4]")
        self.check("struct P { x: int; y: int }; print([y for i, P(_, y) in [P(1, 2), P(3, 4)] if i > 0])", "[4]")

    def test_nested(self):
        self.check("print([(x, y) for x in range(3) for y in range(x) if x + y > 1])", "[(2, 0), (2, 1)]")
        self.check("print([[x * y for y in range(2)] for x in range(3)])", "[[0, 0], [0, 1], [0, 2]]")
        self.check("print([x for x in [y + 1 for y in [1, 2]]])", "[2, 3]")

    def test_names_stay_inside(self):
        self.check("let x = 5; let ys = [x for x in range(x - 3)]; print(x); print(ys)", "5", "[0, 1]")
        self.check("print([f(10) for f in [fn(y: int) => x * y for x in [1, 2]]])", "[10, 20]")
        self.refuse("let ys = [x for x in [1]]; print(x)", "variável não declarada: x")

    def test_context_gives_the_type(self):
        self.check("let xs: list[list[Option[int]]] = [[Nothing() for _ in [1]] for _ in range(2)]; print(xs)", "[[Nothing], [Nothing]]")
        self.check("fn f(xs: list[fn(int) -> int]) -> int { return xs[0](4) }; print(f([fn(a) => a + x for x in [1]]))", "5")
        self.refuse("let xs = [[] for x in [1]]", "declare o tipo da coleção")
        self.refuse('let xs: list[string] = [x for x in [1]]', "esperado string, recebido int")

    def test_leaving_the_function(self):
        self.check('fn f(xs: list[string]) -> Result[list[int], string] { for _ in [1, 2] { return Ok([parse_int(x)? for x in xs]) }; '
                   'return Err("") }; print(f(["1", "2"])); print(not is_ok(f(["1", "b", "3"]))); print(f(["7"]))', "Ok([1, 2])", "true", "Ok([7])")
        self.check('try { print([10 // d for d in [5, 0]]) } catch e { print("erro") }', "erro")
        self.check("a: for i in range(2) { let xs = [if y > 0 { b: for z in [1] { break b }; y } else { 0 } for y in range(2)]; "
                   "if i == 0 { continue a }; print(xs) }", "[0, 1]")

    def test_dictionaries(self):
        self.check('print({c: i for i, c in "aba"}); print({v: k for k, v in {"a": 1, "b": 2}})', "{'a': 2, 'b': 1}", "{1: 'a', 2: 'b'}")
        self.check("print({x: [y for y in range(x)] for x in range(3) if x != 1}); print({\n    x: 1\n    for x in [2]\n})", "{0: [], 2: [0, 1]}", "{2: 1}")
        self.check('fn f(xs: list[string]) -> Option[dict[string, int]] { return Some({x: ok(x)? for x in xs}) }; '
                   'fn ok(x: string) -> Option[int] { return if x == "" { Nothing() } else { Some(len(x)) } }; print(f(["a", "bb"])); print(f(["a", ""]))',
                   "Some({'a': 1, 'bb': 2})", "Nothing")
        self.check("let d: dict[string, Option[int]] = {k: Nothing() for k in \"ab\"}; print(d)", "{'a': Nothing, 'b': Nothing}")
        self.refuse("let d = {x: [] for x in [1]}", "declare o tipo da coleção")
        self.refuse("let d = {[x]: 1 for x in [1]}", "chaves de dicionário devem ser")
        self.refuse("let d: dict[string, int] = {x: 1 for x in [1]}", "esperado string, recebido int")
        self.refuse("let d = {x for x in [1]}", r"use set\(\[x for x in xs\]\)", True)
        self.refuse("let d = {x: 1 for x in [1], 2: 3}", "esperado '}'", True)
        with self.assertRaisesRegex(ValueError, "chave"):
            output('print({if x > 0 { x } else { "a" }: 1 for x in range(2)})', False)

    def test_limit(self):
        for typed in (True, False):
            with self.assertRaisesRegex(ValueError, "[Ll]imite"):
                output("print([1 for a in range(10) for b in range(10)])", typed, limits=Limits(max_collection_items=50))
            with self.assertRaisesRegex(ValueError, "[Ll]imite"):
                output("print({a * 10 + b: 1 for a in range(10) for b in range(10)})", typed, limits=Limits(max_collection_items=50))

    def test_refusals(self):
        self.refuse("let a = [x for x in 5]", "for exige lista")
        self.refuse("let a = [x for x in [1] if x]", "esperado bool")
        self.refuse("let a = [x, 2 for x in [1]]", "esperado ',' ou ']'", True)
        self.refuse("let a = [x for x in [1], 2]", "esperado ']'", True)
        self.refuse("let a = [x for x, x in [1]]", "nome repetido", True)
        self.refuse("print(sum(x for x in [1]))", r"entre colchetes, como em \[x \* 2 for x in xs\]", True)
        self.refuse("a: for i in [1] { let xs = [if true { break a } else { 1 } for x in [1]] }", "break não pode sair", True)
        self.refuse("fn f(xs: list[int] = [x for x in [1]]) { }; f()", "valor padrão")
        self.refuse("const a = [x for x in [1]]; fn f(n: list[int] = a) { }; f()", "tem uma lista", True)


if __name__ == "__main__":
    unittest.main()
