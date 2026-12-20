import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.semantics.checker import check
from mini_runtime.cli import format_source, initialize, package_add
from mini_runtime.frontend.modules import link
from tests.tooling.test_toolchain import output


class LanguageTests(unittest.TestCase):
    def run_typed(self, source):
        nodes = parse_source(source)
        check(nodes)
        return output(Compiler().program(nodes))

    def test_generics(self):
        source = """
fn id[T](x: T) -> T {
    let copia: T = x
    return copia
}
print(id(3))
print(id("oi"))
"""
        self.assertEqual(self.run_typed(source), ["3", "oi"])

    def test_generic_mismatch(self):
        with self.assertRaises(ValueError):
            self.run_typed("fn mesmo[T](a: T, b: T) -> T { return a }; print(mesmo(1, true))")

    def test_result_option(self):
        source = """
let r: Result[int, string] = parse_int("42")
print(unwrap(r))
print(is_ok(parse_int("abc")))
let vazio: Option[int] = Nothing()
print(value_or(vazio, 7))
"""
        self.assertEqual(self.run_typed(source), ["42", "false", "7"])

    def test_dict(self):
        self.assertEqual(self.run_typed('let d: dict[string, int] = {"a": 2}; print(d["a"]); print(value_or(get(d, "b"), 0))'),
                         ["2", "0"])
        with self.assertRaises(ValueError):
            self.run_typed('let d: dict[string, int] = {"a": true}')

    def test_formatter(self):
        source = "if true {\nprint(1)\n} else {\nprint(2)\n}\n"
        formatted = format_source(source)
        self.assertIn("    print(1)", formatted)
        self.assertEqual(formatted, format_source(formatted))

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

    def test_automation_examples_check(self):
        root = Path(__file__).resolve().parents[2]
        for path in sorted((root / "examples" / "automacao").glob("*.mini")):
            result = subprocess.run([sys.executable, str(root / "mini.py"), "check", str(path)],
                                    capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 0, f"{path}: {result.stderr}")

