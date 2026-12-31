"""The translation of hot loops and functions does the same as the interpreter."""
import contextlib
import io
import threading
import time
import unittest
from unittest import mock

from mini_runtime.runtime import hot_code
from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare
from tests.support import capture
from tools.fuzz_loops import fuzz, run

NEVER = 1 << 60


class HotCodeTests(unittest.TestCase):
    def results(self, source, limits=None):
        """Run a program in the interpreter and in the translation, and return the result with how many parts were translated."""
        code = prepare(source, ".", typed=True, optimize=True)
        limits = limits or Limits()
        expected = run(code, NEVER, limits)
        with mock.patch.object(hot_code.HotCode, "translate", autospec=True, side_effect=hot_code.HotCode.translate) as translate:
            found = run(code, 1, limits)
        self.assertEqual(found[:2], expected[:2])
        self.assertEqual(found[2], expected[2])  # They charge the same instructions.
        return found[0].splitlines(), found[1], translate.call_count

    def test_translated_programs_give_the_same_result(self):
        cases = {
            "let t = 0; for i in range(10) { if i % 2 == 0 { continue }; if i > 7 { break }; t += i }; print(t)": ["16"],
            "a: for i in range(5) { for j in range(5) { if j == 2 { continue a }; if i == 3 { break a }; print(i * 10 + j) } }": ["0", "1", "10", "11", "20", "21"],
            'let d = {"a": 1}; for c in "abca" { d[c] = value_or(get(d, c), 0) + 1 }; for k, v in d { print($"{k}{v}") }': ["a3", "b1", "c1"],
            "let xs = [3, 1, 2]; for i in range(2) { for j in range(2) { if xs[j] > xs[j + 1] { (xs[j], xs[j + 1]) = (xs[j + 1], xs[j]) } } }; print(xs)": ["[1, 2, 3]"],
            "fn fib(n: int) -> int { if n < 2 { return n }; return fib(n - 1) + fib(n - 2) }; print(fib(12))": ["144"],
            "let n = 0; fn more() { n += 1 }; while n < 5 { more() }; print(n)": ["5"],
            "struct P { x: int, y: float }; let ps = [P(i, 0.5) for i in range(3)]; for p in ps { p.x += 1; p.y *= 2.0 }; print(ps)":
                ["[P(x=1, y=1.0), P(x=2, y=1.0), P(x=3, y=1.0)]"],
            "fn first(xs: list[int]) -> Option[int] { for x in xs { if x > 1 { return Some(x) } }; return Nothing() }; print(first([1, 2])); print(first([]))":
                ["Some(2)", "Nothing"],
            'fn all(xs: list[string]) -> Result[int, string] { let t = 0; for x in xs { t += to_int(x)? }; return Ok(t) }; print(all(["1", "2"])); print(is_ok(all(["1", "x"])))':
                ["Ok(3)", "false"],
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                lines, error, translated = self.results(source)
                self.assertEqual((lines, error), (expected, None))
                self.assertGreater(translated, 0)

    def test_errors_have_the_same_text_and_place(self):
        for source in ("let xs = [1, 2]\nfor i in range(5) {\n    print(xs[i])\n}",
                       "let n = 1\nwhile true {\n    n = n * 3\n}",
                       "fn f(n: int) -> int {\n    return 10 // n\n}\nfor i in [2, 1, 0] {\n    print(f(i))\n}",
                       'for t in ["a", "b"] {\n    if t == "b" { fail("fim") }\n    print(t)\n}',
                       "fn f(n: int) -> int { return f(n + 1) }\nprint(f(0))",
                       "let h = fn(x: int) => 1 // x\nfor i in [1, 0] {\n    print(h(i))\n}"):
            with self.subTest(source=source):
                _, error, translated = self.results(source)
                self.assertRegex(error, r"^Linha \d+, coluna \d+: ")
                self.assertGreater(translated, 0)

    def test_an_error_keeps_what_the_loop_changed(self):
        source = "let t = 0; try { for i in range(9) { t += i; if i == 4 { fail(\"x\") } } } catch e { print(e) }; print(t)"
        self.assertEqual(self.results(source)[0], ["x", "10"])

    def test_try_statements(self):
        cases = {
            "let t = 0; for i in range(6) { try { t += 6 // (i % 2) } catch e { t += 1 } }; print(t)": ["21"],
            'for i in range(3) { try { if i == 1 { fail("um") }; print(i) } catch e { print(e) } finally { print("fim") } }': ["0", "fim", "um", "fim", "2", "fim"],
            "for i in range(2) { try { print([1][i]) } catch e { print(e) } }": ["1", "Linha 1, coluna 33: Índice fora do intervalo"],
            "fn f(n: int) -> int { for i in range(9) { try { if i == n { return i * 10 } } finally { print(i) } }; return -1 }; print(f(1))": ["0", "1", "10"],
            "a: for i in range(4) { for j in range(3) { try { try { if j == 1 { continue a }; if i == 2 { break a } } finally { print(i * 10 + j) } } catch e { print(e) } } }":
                ["0", "1", "10", "11", "20"],
            # The error in the finally cancels the continue of the outer loop.
            'a: for i in range(2) { for j in range(3) { try { try { continue a } finally { fail("x") } } catch e { print(j) } }; print("depois") }':
                ["0", "1", "2", "depois"] * 2,
            'fn g(n: int) -> int { if n == 0 { fail("fundo") }; return g(n - 1) }; for i in range(2) { try { print(g(i)) } catch e { print(e) } }': ["fundo", "fundo"],
            'for i in range(2) { try { try { fail("a") } catch e { fail(e + "b") } } catch e { print(e) } }': ["ab", "ab"],
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                code = prepare(source, ".", typed=True, optimize=True)
                with mock.patch.object(hot_code, "Refused", KeyboardInterrupt):  # Nothing may stay in the interpreter.
                    found = run(code, 1, Limits())
                self.assertEqual((found[0].splitlines(), found[1]), (expected, None))
                self.assertEqual(run(code, NEVER, Limits())[0], found[0])

    def test_catch_does_not_get_around_the_limits(self):
        for source in ("while true { try { while true { } } catch e { } }", 'while true { try { fail("x") } catch e { print(1) } }',
                       "fn f() { try { while true { } } finally { print(2) } }; f()"):
            with self.subTest(source=source):
                code, limits = prepare(source, ".", typed=True, optimize=True), Limits(max_steps=3000)
                (expected, *_), (found, error, steps) = run(code, NEVER, limits), run(code, 1, limits)
                self.assertRegex(error, "Limite de instruções")
                self.assertEqual(steps, 3000)
                self.assertLessEqual(abs(len(found) - len(expected)), 2)

    def test_an_early_exit_in_finally_stays_in_the_interpreter(self):
        source = 'for i in range(3) { try { fail("x") } finally { print(i); if i < 2 { continue }; break } }; print("fim")'
        self.assertEqual(self.results(source)[0], ["0", "1", "2", "fim"])

    def test_a_function_receives_a_version_for_each_type(self):
        source = ('fn last[T](xs: list[T]) -> T { let y = xs[0]; for x in xs { y = x }; return y }; '
                  'for i in range(3) { print(last([1, i])); print(last(["a", "b"])); print(last([0.5])); print(last([true])); print(last([[i]])) }')
        self.assertEqual(self.results(source)[0], [line for i in range(3) for line in (str(i), "b", "0.5", "true", f"[{i}]")])

    def test_limits_stop_a_translated_code(self):
        for source, limits, text in (
                ("while true { }", Limits(max_steps=5000), "Limite de instruções"),
                ("fn f(n: int) -> int { while true { n = n ^ 1 }; return n }; print(f(1))", Limits(max_steps=5000), "Limite de instruções"),
                ("fn f(n: int) -> int { return f(n) + 1 }; print(f(1))", Limits(max_depth=20), "Limite de chamadas"),
                ("let xs = [0]; while true { append(xs, 1) }", Limits(max_collection_items=50), "Limite de tamanho de coleção"),
                ('let s = "a"; while true { s += s }', Limits(max_string_length=100), "Limite de tamanho de texto|string"),
                ("let n = 1; while true { n += n }", Limits(max_int_bits=16), "tamanho de inteiro")):
            with self.subTest(source=source):
                code = prepare(source, ".", typed=True, optimize=True)
                _, error, steps = run(code, 1, limits)
                self.assertRegex(error, text)
                self.assertLessEqual(steps, limits.max_steps)
                if "instruções" not in text:
                    self.assertEqual(error, run(code, NEVER, limits)[1])

    def test_tasks_share_the_instructions(self):
        source = ('fn f(n: int) -> int { let t = 0; for i in range(n) { t += 1 }; return t }; '
                  'let a = spawn("f", 3000); let b = spawn("f", 3000); print(join_task(a)); print(join_task(b))')
        code = prepare(source, ".", typed=True, optimize=True)
        self.assertEqual(run(code, 1, Limits(max_steps=100_000))[:2], ("3000\n3000\n", None))
        self.assertRegex(run(code, 1, Limits(max_steps=20_000))[1], "Limite de instruções")

    def test_a_translated_loop_notices_that_it_was_cancelled(self):
        code, event, errors = prepare("while true { }", ".", typed=True, optimize=True), threading.Event(), []

        def work():
            try:
                execute(code, cancel_event=event, budget=Budget(Limits(max_steps=None)))
            except ValueError as error:
                errors.append(str(error))

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        time.sleep(0.05)
        event.set()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertRegex(errors[0], "Tarefa cancelada")

    def test_the_debugger_and_the_dynamic_mode_use_the_interpreter(self):
        source = "let t = 0; for i in range(5) { t += i }; print(t)"
        with mock.patch.object(hot_code, "HOT", 1), mock.patch.object(hot_code.HotCode, "translate", side_effect=AssertionError):
            self.assertEqual(capture(prepare(source, ".")), "10\n")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                execute(prepare(source, ".", typed=True), trace=lambda *_: None)
            self.assertEqual(output.getvalue(), "10\n")

    def test_a_million_turns_fit_in_the_default_limits(self):
        source = "let t = 0; for i in range(1000000) { if i % 3 == 0 { t += i } }; print(t)"
        self.assertEqual(capture(prepare(source, ".", typed=True, optimize=True)), "166666833333\n")

    def test_random_programs(self):
        result = fuzz(80, 7)
        self.assertLess(result["refused"] + result["failed"], 60)


if __name__ == "__main__":
    unittest.main()
