"""Terminal debugger."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mini_runtime.editor.debugger import Debugger
from mini_runtime.frontend.lexer import Token
from mini_runtime.frontend.matching import SUBJECT
from mini_runtime.runtime.environment import Environment


class DebuggerTests(unittest.TestCase):
    def test_debugger_next_skips_nested_calls_and_out_returns(self):
        debugger = Debugger("a\nb\nc")
        env = Environment()
        with patch("builtins.input", side_effect=["n", "out", "c"]) as inputs, \
                contextlib.redirect_stderr(io.StringIO()):
            debugger(Token("NAME", "a", 1, 1), "LOAD", env, 0, 1, 0)
            debugger(Token("NAME", "b", 2, 1), "LOAD", env, 1, 2, 0)
            self.assertEqual(inputs.call_count, 1)
            debugger(Token("NAME", "b", 2, 1), "LOAD", env, 0, 1, 1)
            debugger(Token("NAME", "c", 3, 1), "LOAD", env, 0, 1, 2)
        self.assertFalse(debugger.stepping)

    def test_debugger_manage_breakpoints(self):
        debugger = Debugger("print(1)\nprint(2)", breakpoints=(1,))
        output = io.StringIO()
        with patch("builtins.input", side_effect=["b 2", "b 99", "breaks", "d 1", "h", "c"]), \
                contextlib.redirect_stderr(output):
            debugger(Token("NAME", "print", 1, 1), "PRINT", Environment(), 0, 1, 0)
        self.assertEqual(debugger.breakpoints, {2})
        self.assertIn("1, 2", output.getvalue())
        self.assertIn("linha válida", output.getvalue())

    def test_terminal_debugger_inspection(self):
        env = Environment()
        env.declare("x", 4, "int")
        env.declare(SUBJECT, 5, "int")
        debugger = Debugger("print(x)", breakpoints=(1,))
        output = io.StringIO()
        with patch("builtins.input", side_effect=["vars", "p x", "p missing", "c"]), contextlib.redirect_stderr(output):
            debugger(Token("NAME", "print", 1, 1), "PRINT", env, 0, 1, 0)
        self.assertFalse(debugger.stepping)
        self.assertIn("x = 4", output.getvalue())
        self.assertNotIn("match", output.getvalue())
        self.assertIn("Variável não definida", output.getvalue())

    def test_debugger_cli(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "debug.mini"
            source.write_text("let x: int = 42\nprint(x)\n", encoding="utf-8")
            launcher = Path(__file__).resolve().parents[2] / "mini.py"
            result = subprocess.run([sys.executable, str(launcher), "debug", str(source), "--break", "2"],
                                    input="p x\nc\n", capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("42", result.stdout)
            self.assertIn("Mini linha 2", result.stderr)
