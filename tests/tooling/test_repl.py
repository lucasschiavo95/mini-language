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
