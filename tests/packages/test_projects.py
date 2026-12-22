"""Local projects and package integrity."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.cli import initialize, package_add
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.semantics.checker import check
from tests.support import output


class ProjectTests(unittest.TestCase):
    def test_local_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root / "projeto")
            source = root / "dobro.mini"
            source.write_text("fn f(x: int) -> int { return x * 2 }", encoding="utf-8")
            package_add(source, root / "projeto")
            nodes = link(parse_source("import dobro\nprint(dobro.f(4))"), root / "projeto")
            check(nodes)
            self.assertEqual(output(Compiler().program(nodes)), ["8"])

    def test_package_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root / "project")
            source = root / "mathmod.mini"
            source.write_text("fn f() -> int { return 1 }", encoding="utf-8")
            package_add(source, root / "project")
            installed = root / "project/mini_packages/mathmod/mathmod.mini"
            installed.write_text("fn f() -> int { return 2 }", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Hash"):
                link(parse_source("import mathmod"), root / "project")
