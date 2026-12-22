"""Imports between modules."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.diagnostics import SourceError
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

    def test_module_errors_point_to_the_import(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "valor.mini").write_text("let x = 1", encoding="utf-8")
            for source, message in (("\nimport ausente", "Linha 2.*ausente.mini não encontrado"),
                                    ("\nimport valor", "Linha 2.*só pode conter funções")):
                with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                    link(parse_source(source), path)

    def test_circular_import(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "a.mini").write_text("import b", encoding="utf-8")
            (path / "b.mini").write_text("import a", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "circular"):
                link(parse_source("import a"), path)
