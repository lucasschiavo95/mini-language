"""Imports between modules."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.semantics.checker import check
from tests.support import output


class ModuleTests(unittest.TestCase):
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
