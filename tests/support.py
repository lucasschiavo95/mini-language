"""Helpers shared by the tests."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.formatter import format_source
from mini_runtime.frontend.optimizer import fold
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare


def capture(code, **options):
    """Execute compiled code and return what it printed."""
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        execute(code, **options)
    return stream.getvalue()


def output(code, limits=None):
    """Execute compiled code and return the printed lines."""
    return capture(code, limits=limits).splitlines()


def compile_typed(source, optimize=False):
    nodes = parse_source(source)
    check(nodes)
    return Compiler().program(fold(nodes) if optimize else nodes)


def run(source, typed=False):
    """Run source code and return the printed lines, checking types only when asked."""
    return output(compile_typed(source) if typed else Compiler().program(parse_source(source)))


def run_typed(source, limits=None):
    return output(compile_typed(source), limits)


def frame(message):
    """Encode a message of the LSP and DAP protocols."""
    body = json.dumps(message).encode()
    return f"Content-Length: {len(body)}\r\n\r\n".encode() + body


class MiniTestCase(unittest.TestCase):
    """A test with a folder of its own that runs programs in every mode of the VM."""

    PREFIX = ""  # Declarations that the programs of the class use.

    @property
    def folder(self):
        """A temporary folder, created when the test first uses it."""
        if not hasattr(self, "_folder"):
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            self._folder = Path(directory.name).resolve()
        return self._folder

    def write(self, name, source):
        """Write a module or another file to the folder and return its path."""
        path = self.folder / (name if "." in name else f"{name}.mini")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def assert_output(self, source, expected, prefix=None):
        """Check what a program prints with and without types and optimization, from a file and after formatting."""
        source = (self.PREFIX if prefix is None else prefix) + source
        for typed in (True, False):
            for optimize in (False, True):
                with self.subTest(source=source, typed=typed, optimize=optimize):
                    code = prepare(source, self.folder, typed=typed, optimize=optimize)
                    self.assertEqual(output(code), expected)
                    save(self.folder / "program.mbc", code)
                    self.assertEqual(output(load(self.folder / "program.mbc")), expected)
        with self.subTest(source=source, mode="formatted"):
            self.assertEqual(output(prepare(format_source(source), self.folder, typed=True)), expected)

    def assert_refused(self, cases, typed=True, prefix=None):
        """Check the error of each program."""
        prefix = self.PREFIX if prefix is None else prefix
        for source, message in cases.items():
            with self.subTest(source=source, typed=typed), self.assertRaisesRegex(ValueError, message):
                output(prepare(prefix + source, self.folder, typed=typed))
