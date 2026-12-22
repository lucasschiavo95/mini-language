"""Standard library functions and their errors."""
import json
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.stdlib import call
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import compile_typed, output, run, run_typed


class StandardLibraryTests(unittest.TestCase):
    def test_strings(self):
        self.assertEqual(run('let nome: string = "Ana"; print("Olá " + nome); print(nome[0])', True),
                         ["Olá Ana", "A"])
        self.assertEqual(run(r'print("a\nb")'), ["a", "b"])

    def test_lists(self):
        source = "let xs: list[int] = [2, 4]; print(xs[1]); print(len(xs))"
        self.assertEqual(run(source, True), ["4", "2"])
        self.assertEqual(run("let xs: list[list[int]] = [[], [3]]; print(xs[1][0])", True), ["3"])
        self.assertEqual(run("let xs: list[int] = []; print(len(xs))", True), ["0"])

    def test_logical_short_circuit(self):
        self.assertEqual(run("print(false and 1 / 0 > 0.0); print(true or 1 / 0 > 0.0); print(not false)", True),
                         ["false", "true", "true"])
        self.assertEqual(run("print(true or desconhecida)"), ["true"])

    def test_builtins(self):
        self.assertEqual(run('print(len("abc")); print(sqrt(9)); print(abs(-4))', True), ["3", "3.0", "4"])

    def test_static_errors(self):
        for source in ('let x: string = 1', 'let xs = [1, "a"]', 'print([1][false])',
                       'print(1 and true)', 'print(sqrt("x"))', 'let xs = []',
                       'let xs: list[int] = [true]', 'print("a" + 1)'):
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, "Linha 1, coluna"):
                    run(source, True)

    def test_runtime_errors_have_location(self):
        for source in ("print([1][4])", "print(sqrt(-1))", "print(1 / 0)", "print(true + 1)",
                       "let xs: list[int] = [false]"):
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, "Linha 1, coluna"):
                    run(source)

    def test_json(self):
        literal = json.dumps('{"n": 4}')
        source = (f'let r: Result[json, string] = json_parse({literal}); '
                  'let n: Option[int] = json_as_int(unwrap(json_get(unwrap(r), "n"))); '
                  'print(value_or(n, 0))')
        self.assertEqual(run_typed(source), ["4"])
        self.assertEqual(run_typed('print(is_ok(json_parse("invalid")))'), ["false"])

    def test_files_and_network_errors(self):
        self.assertEqual(run_typed('print(is_ok(http_get("file:///no")))'), ["false"])
        self.assertEqual(run_typed('print(is_ok(http_get("http://127.0.0.1:1/a b")))', Limits(policy=None)), ["false"])
        with tempfile.TemporaryDirectory() as tmp:
            path = json.dumps(str(Path(tmp) / "texto.txt"))
            policy = Policy(read=(tmp,), write=(tmp,))
            self.assertEqual(run_typed(f'write_text({path}, "oi"); print(unwrap(try_read_text({path})))',
                                 Limits(policy=policy)), ["oi"])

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

    def test_trace_and_dates(self):
        source = "fn f(x: int) -> float { return 1 / x }; print(f(0))"
        with self.assertRaisesRegex(ValueError, "em f"):
            output(compile_typed(source))
        source = 'print(unwrap(date_add_days("2026-01-01", 1)))'
        self.assertEqual(output(compile_typed(source)), ["2026-01-02T00:00:00+00:00"])

    def test_frozen_snapshot_and_thaw(self):
        source = """
let xs: list[list[int]] = [[1, 2]]
let snapshot: Frozen[list[list[int]]] = freeze(xs)
xs[0][0] = 9
print(snapshot[0][0])
let copy: list[list[int]] = thaw(snapshot)
copy[0][0] = 8
print(snapshot[0][0])
for row in snapshot { print(row[1]) }
"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["1", "1", "2"])
        with self.assertRaises(ValueError):
            check(parse_source("let f = freeze([1]); f[0] = 2"))
