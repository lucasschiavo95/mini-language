import contextlib
import io
import unittest

from mini_runtime.bytecode.format import decode, encode
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


def output(source, typed=True, optimize=True):
    result = io.StringIO()
    with contextlib.redirect_stdout(result):
        execute(decode(encode(prepare(source, ".", typed=typed, optimize=optimize))))
    return result.getvalue().split()


class LoopNames(unittest.TestCase):
    def check(self, source, expected):
        for typed, optimize in ((True, True), (True, False), (False, True)):
            with self.subTest(typed=typed, optimize=optimize):
                self.assertEqual(output(source, typed, optimize), expected.split())

    def refuse(self, source, message):
        for typed in (True, False):
            with self.subTest(source=source, typed=typed), self.assertRaisesRegex(ValueError, message):
                prepare(source, ".", typed=typed)

    def test_exits_from_inner_loops(self):
        self.check("a: for i in range(4) { for j in range(3) { if j == 1 { continue a }; if i == 2 { break a }; print(i * 10 + j) } }; "
                   'print("fim")', "0 10 fim")
        self.check('a: for k, v in {"x": 1, "y": 2} { let n = 0; while true { for c in "pq" { n += 1; if n == 3 { continue a }; '
                   'print(k + c) } } }', "xp xq yp yq")
        self.check("a: for i in range(3) { b: for j in range(3) { for k in range(3) { if k == 1 { continue b }; if j == 1 { continue a }; "
                   "print(i * 100 + j * 10 + k) } } }", "0 100 200")

    def test_nearest_loop_and_other_names(self):
        self.check("a: for i in range(3) { if i == 1 { break a }; print(i) }", "0")
        self.check("let a = 5; a: for i in range(3) { for j in [1] { break }; print(a + i) }", "5 6 7")
        self.check("a: for i in [1] { print(i) }; a: for i in [2] { let f = fn() { a: for j in [3] { break a } }; f(); print(i) }", "1 2")

    def test_while_let_and_match(self):
        self.check("let xs = [1, 2, 3]; a: while let Some(v) = if len(xs) > 0 { Some(remove(xs, 0)) } else { Nothing() } { "
                   "for i in range(5) { match i { 1 { continue a } else { if v == 3 { break a }; print(v) } } } }; print(len(xs))", "1 2 0")

    def test_try_and_finally(self):
        self.check('a: for i in range(3) { try { for j in range(3) { try { if i == 0 { continue a }; if i == 2 { break a }; break } '
                   'finally { print($"f{i}{j}") } }; print("p") } finally { print($"g{i}") }; print("q") }', "f00 g0 f10 p g1 q f20 g2")
        self.check('a: for i in range(2) { for j in range(2) { for k in range(2) { try { try { fail("e") } catch e { continue a } } '
                   'finally { print(i * 100 + j * 10 + k) } } } }', "0 100")
        # Leaving a finally replaces the exit under way.
        self.check('fn f() -> int { a: for i in range(3) { for j in [1, 2] { try { return i } finally { if i < 2 { continue a } } } }; return 9 }; '
                   'print(f())', "2")

    def test_endless_loops_know_their_own_breaks(self):
        self.check("fn f() -> int { let n = 0; a: while true { while true { n += 1; if n > 3 { return n } } } }; print(f())", "4")
        with self.assertRaisesRegex(ValueError, "precisa retornar"):
            prepare("fn f() -> int { a: while true { while true { break a } } }", ".", typed=True)

    def test_refusals(self):
        self.refuse("for i in [1] { break x }", "nenhum laço em volta deste break, na mesma função, tem o nome x")
        self.refuse("a: for i in [1] { let f = fn() { for j in [1] { continue a } } }", "nenhum laço em volta deste continue")
        self.refuse("a: for i in [1] { }; for i in [1] { break a }", "nenhum laço em volta")
        self.refuse("a: for i in [1] { a: while true { } }", "o laço de fora já tem o nome a")
        self.refuse("for i in [1] { for j in [1] { break 2 } }", "break usa o nome do laço")
        self.refuse("a: for i in [1] { let x = if true { for j in [1] { break a }; 1 } else { 2 } }", "break não pode sair de um if")
        self.refuse("a: print(1)", "esperada quebra de linha")


if __name__ == "__main__":
    unittest.main()
