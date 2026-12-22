"""The ? operator."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check, diagnose


class PropagationTests(unittest.TestCase):
    def test_propagation_and_bytecode(self):
        source = """
fn read_number(s: string) -> Result[int, string] {
    try {
        let n = result_context(parse_int(s), "número")?
        return Ok(n + 1)
    } finally { print("fim") }
}
print(read_number("41"))
print(read_number("erro"))
"""
        nodes = parse_source(source)
        check(nodes)
        code = Compiler().program(nodes)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.mbc"
            save(path, code, typed=True)
            for program in (code, load(path)):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    execute(program)
                self.assertIn("Ok(42)", output.getvalue())
                self.assertIn("Err(número:", output.getvalue())
                self.assertEqual(output.getvalue().count("fim"), 2)

    def test_propagation_requires_matching_result(self):
        errors = diagnose(parse_source('fn f() -> int { return parse_int("1")? }'))
        self.assertTrue(errors)
