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
from tests.support import output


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
                stream = io.StringIO()
                with contextlib.redirect_stdout(stream):
                    execute(program)
                self.assertIn("Ok(42)", stream.getvalue())
                self.assertIn("Err(número:", stream.getvalue())
                self.assertEqual(stream.getvalue().count("fim"), 2)

    def test_option(self):
        source = """
fn segundo(d: dict[string, string], k: string) -> Option[int] {
    try { return Some(len(get(d, get(d, k)?)?)) } finally { print("fim") }
}
print(segundo({"a": "b", "b": "xyz"}, "a")); print(segundo({"a": "b"}, "a"))
let f = fn(o: Option[int]) -> Option[string] { let n = o?; return Some($"{n}") }
print(f(Some(1))); print(f(Nothing()))
"""
        nodes = parse_source(source)
        check(nodes)
        expected = ["fim", "Some(3)", "fim", "Nothing", "Some(1)", "Nothing"]
        self.assertEqual(output(Compiler().program(nodes)), expected)
        self.assertEqual(output(Compiler().program(parse_source(source))), expected)

    def test_option_and_result_do_not_mix(self):
        for source in ("fn f() -> int { return Some(1)? }", "fn f(o: Option[int]) -> Result[int, string] { return Ok(o?) }",
                       'fn f() -> Option[int] { return Some(parse_int("1")?) }', "fn f() -> Option[int] { return Some(1?) }"):
            with self.subTest(source=source):
                self.assertIn("? ", str(diagnose(parse_source(source))[0]))

    def test_propagation_requires_matching_result(self):
        errors = diagnose(parse_source('fn f() -> int { return parse_int("1")? }'))
        self.assertTrue(errors)
