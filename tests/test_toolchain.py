import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mini_runtime.tooling.bytecode import load, save
from mini_runtime.semantics.checker import check
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.frontend.optimizer import fold
from mini_runtime.runtime.vm import execute


def output(code, limits=None):
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        execute(code, limits=limits)
    return stream.getvalue().splitlines()


class ToolchainTests(unittest.TestCase):
    def test_optimization(self):
        source = 'let x: int = 2 + 3 * 4; print(x); print(false and 1 / 0 > 0.0)'
        nodes = parse_source(source)
        check(nodes)
        original = Compiler().program(nodes)
        optimized = Compiler().program(fold(nodes))
        self.assertLess(len(optimized), len(original))
        self.assertEqual(output(original), output(optimized))

    def test_errors_preserved(self):
        nodes = fold(parse_source("print(1 / 0)"))
        with self.assertRaisesRegex(ValueError, "Linha 1, coluna"):
            output(Compiler().program(nodes))

    def test_bytecode_roundtrip(self):
        nodes = parse_source("fn dobro(x: int) -> int { return x * 2 }; print(dobro(7))")
        check(nodes)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "programa.mbc"
            save(path, Compiler().program(nodes), typed=True)
            self.assertEqual(output(load(path)), ["14"])

    def test_invalid_bytecode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.mbc"
            path.write_text('{"format":"Mini","version":999}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load(path)

    def test_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "base.mini").write_text("fn dobro(x: int) -> int { return x * 2 }", encoding="utf-8")
            (path / "extra.mini").write_text(
                "import base\nfn quatro(x: int) -> int { return base.dobro(base.dobro(x)) }", encoding="utf-8")
            nodes = link(parse_source("import extra\nprint(extra.quatro(3))"), path)
            check(nodes)
            self.assertEqual(output(Compiler().program(nodes)), ["12"])

    def test_circular_import(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "a.mini").write_text("import b", encoding="utf-8")
            (path / "b.mini").write_text("import a", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "circular"):
                link(parse_source("import a"), path)

    def test_repl_state(self):
        state = {}
        execute(Compiler().program(parse_source("let x = 4; fn dobro(n) { return n * 2 }")), state=state)
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            execute(Compiler().program(parse_source("print(dobro(x))")), state=state)
        self.assertEqual(stream.getvalue().strip(), "8")

    def test_cli_compiled_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            source = path / "programa.mini"
            binary = path / "programa.mbc"
            source.write_text("print(6 * 7)", encoding="utf-8")
            main = Path(__file__).resolve().parents[1] / "main.py"
            subprocess.run([sys.executable, str(main), "-f", str(source), "-o", str(binary),
                            "--typed", "--optimize"], check=True, capture_output=True)
            result = subprocess.run([sys.executable, str(main), "-f", str(binary)],
                                    check=True, capture_output=True, text=True)
            self.assertEqual(result.stdout.strip(), "42")

