import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.stdlib import call
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check, diagnose


class AutomationExtensions(unittest.TestCase):
    def test_csv_and_options(self):
        rows = call("parse_csv", ['a,"b,c"\r\n1,"x""y"\r\n'])
        self.assertEqual(rows.value, [["a", "b,c"], ["1", 'x"y']])
        self.assertEqual(call("parse_csv", [call("format_csv", [rows.value])]).value, rows.value)
        self.assertEqual(call("parse_csv", ['"unclosed']).tag, "Err")
        self.assertEqual(call("parse_options", [["--input=a", "--output", "b"], ["input", "output"]]).value,
                         {"input": "a", "output": "b"})
        self.assertEqual(call("parse_options", [["--input", "a", "--input", "b"], ["input"]]).tag, "Err")
        self.assertTrue(call("has_flag", [["--help"], "--help"]))
        self.assertIn("--input", call("options_help", ["demo", ["input"]]))

    def test_atomic_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.txt"
            policy = Policy(read=(tmp,), write=(tmp,))
            source = 'print(write_text_atomic(args()[0], "novo"))'
            code = Compiler().program(parse_source(source))
            with contextlib.redirect_stdout(io.StringIO()):
                execute(code, state={"argv": [str(path)]}, limits=Limits(policy=policy))
            self.assertEqual(path.read_text(encoding="utf-8"), "novo")
            execute(Compiler().program(parse_source('write_text_atomic(args()[0], "substituído")')),
                    state={"argv": [str(path)]}, limits=Limits(policy=policy))
            self.assertEqual(path.read_text(encoding="utf-8"), "substituído")
            self.assertEqual(list(Path(tmp).iterdir()), [path])
            with self.assertRaises(ValueError):
                execute(code, state={"argv": [str(Path(tmp).parent / "blocked.txt")]}, limits=Limits(policy=policy))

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

    def test_multiple_diagnostics(self):
        source = 'let a: int = "x"\nlet b: bool = 4\n'
        errors = diagnose(parse_source(source))
        self.assertEqual(len(errors), 2)
        self.assertIn("parse_int", str(errors[0]))
        from mini_runtime.editor.lsp import diagnostics
        with tempfile.TemporaryDirectory() as tmp:
            uri = (Path(tmp) / "test.mini").resolve().as_uri()
            self.assertEqual(len(diagnostics(uri, source)), 2)

    def test_propagation_requires_matching_result(self):
        errors = diagnose(parse_source('fn f() -> int { return parse_int("1")? }'))
        self.assertTrue(errors)
