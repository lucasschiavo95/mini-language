import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mini_runtime.runtime.limits import Limits
from mini_runtime.tooling.repl import interact

ROOT = Path(__file__).resolve().parents[2]


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, source):
        path = self.root / name
        path.write_text(source, encoding="utf-8")
        return path

    def mini(self, *arguments):
        return subprocess.run([sys.executable, str(ROOT / "mini.py"), *map(str, arguments)], cwd=self.root,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def test_exit_in_a_test_file_does_not_hide_later_failures(self):
        self.write("test_a.mini", "exit(0)")
        self.write("test_b.mini", "assert(false)")
        self.write("test_c.mini", "exit(3)")
        result = self.mini("test", self.root)
        self.assertEqual(result.returncode, 1)
        self.assertIn("1/3 arquivos passaram", result.stdout)
        self.assertIn("exit(3)", result.stdout)

    def test_run_accepts_compiled_program(self):
        source = self.write("programa.mini", "print(args()[0])")
        binary = self.root / "programa.mbc"
        self.assertEqual(self.mini("build", source, "-o", binary).returncode, 0)
        result = self.mini("run", binary, "--", "oi")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "oi"))

    def test_errors_show_the_source_line(self):
        result = self.mini("run", self.write("falha.mini", "let xs = [1]\nprint(xs[4])"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("print(xs[4])\n        ^^", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_program_exit_status_and_arguments(self):
        result = self.mini("run", self.write("sair.mini", "print(len(args())); exit(7)"), "--", "--max", "a")
        self.assertEqual((result.returncode, result.stdout.strip()), (7, "2"))

    def test_repl_gives_each_entry_its_own_budget(self):
        loop = "for i in range(20) { let x = i }"
        output = io.StringIO()
        with patch("builtins.input", side_effect=[loop, loop, loop, "print(42)", ":quit"]), \
                contextlib.redirect_stdout(output):
            interact(typed=True, limits=Limits(max_steps=200))
        self.assertNotIn("Erro", output.getvalue())
        self.assertIn("42", output.getvalue())
