"""Interactive sessions."""
import contextlib
import io
import unittest
from unittest.mock import patch

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.repl import interact


class ReplTests(unittest.TestCase):
    def test_repl_state(self):
        state = {}
        execute(Compiler().program(parse_source("let x = 4; fn dobro(n) { return n * 2 }")), state=state)
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            execute(Compiler().program(parse_source("print(dobro(x))")), state=state)
        self.assertEqual(stream.getvalue().strip(), "8")

    def test_errors_point_to_their_own_entry(self):
        output = io.StringIO()
        lines = ["let x = 1", "fn inverso(n: int) -> float { return 1 / n }", "print(ausente)",
                 "print(inverso(0))", "print([1][4])", ":quit"]
        with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
            interact(typed=True)
        text = output.getvalue()
        self.assertIn("Erro: Linha 1, coluna 7: variável não declarada: ausente\n  print(ausente)\n        ^", text)
        self.assertIn("<entrada 2>: Linha 1, coluna 38: divisão por zero", text)
        self.assertIn("Erro: Linha 1, coluna 7: Índice fora do intervalo\n  print([1][4])", text)

    def test_function_values_keep_their_state(self):
        output = io.StringIO()
        lines = ["let base = 10", "let f = fn(x: int) => x + base", "f(1)", "let g = fn(x: int) { print(x) }", "g(3)",
                 "let fs = [f]", "fs[0](5)", "map([1], f)", "f", "[g][0](9)", ":quit"]
        with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
            interact(typed=True)
        self.assertEqual(output.getvalue().splitlines()[1:], ["11", "3", "15", "[11]", "fn", "9"])

    def test_defaults_use_constants_of_earlier_entries(self):
        lines = ["const N = 5", "fn f(a: int = N * 2) -> int { return a }", "f()", "struct P { x: int = N }", "P()", ":quit"]
        for typed in (True, False):
            output = io.StringIO()
            with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
                interact(typed=typed)
            self.assertEqual(output.getvalue().splitlines()[1:], ["10", "P(x=5)"])

    def test_methods_show_only_what_they_return(self):
        lines = ["struct P { x: int; fn soma(p, n: int = 1) -> int { p.x += n; return p.x }; fn zera(p) { p.x = 0 } }", "let p = P(3)",
                 "p.soma()", "p.soma(n: 4)", "p.zera()", "p", ":quit"]
        for typed in (True, False):
            output = io.StringIO()
            with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
                interact(typed=typed)
            self.assertEqual(output.getvalue().splitlines()[1:], ["4", "8", "P(x=0)"])

    def test_entry_continues_while_a_bracket_is_open(self):
        output = io.StringIO()
        lines = ["let xs = [", "1,", "2,", "]", "max(", "xs[0], xs[1]", ")", 'print($"({xs[0]}")', ":quit"]
        with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
            interact(typed=True)
        self.assertEqual(output.getvalue().splitlines()[1:], ["2", "(1"])

    def test_entry_continues_while_a_text_is_open(self):
        output = io.StringIO()
        lines = ['let a = """', "  x (", '  """', "a", 'print($"""', "  {1:3}", '  """)', ":quit"]
        with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
            interact(typed=True)
        self.assertEqual(output.getvalue().splitlines()[1:], ["x (", "  1"])

    def test_expressions_show_their_value(self):
        output = io.StringIO()
        lines = ["let xs = [1]", "xs", "append(xs, 2)", "len(xs) + 40", '"a" + "b"',
                 "fn oi(n: int) { print(n) }", "oi(7)",
                 "enum Cor { Azul; Verde }", "let c = Cor.Azul", "match c { Azul { print(1) } Verde { print(2) } }", "Cor.Verde", ":quit"]
        with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
            interact(typed=True)
        self.assertEqual(output.getvalue().splitlines()[1:], ["[1]", "42", "ab", "7", "1", "Verde"])

    def test_repl_state_reset_and_errors(self):
        output = io.StringIO()
        lines = [":help", "let x = 4", "print(x + 1)", "print(missing)",
                 ":reset", "print(42)", ":quit"]
        with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
            interact(typed=True)
        text = output.getvalue()
        self.assertIn("5\n", text)
        self.assertIn("Erro:", text)
        self.assertIn("Estado limpo", text)
        self.assertIn("42\n", text)
