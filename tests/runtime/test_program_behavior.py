import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from mini_runtime.runtime.builtin_runtime import builtin_call
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.repl import interact
from mini_runtime.tooling.runner import prepare

ROOT = Path(__file__).resolve().parents[2]


def run(source):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        execute(prepare(source, ".", typed=True))
    return output.getvalue()


def mini(*arguments, **options):
    return subprocess.run([sys.executable, str(ROOT / "mini.py"), *map(str, arguments)],
                          capture_output=True, text=True, encoding="utf-8", timeout=60,
                          env={**os.environ, "PYTHONUTF8": "1"}, **options)


class ProgramBehaviorTests(unittest.TestCase):
    def test_child_process_does_not_read_the_input(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "filho.mini"
            script.write_text("print(len(unwrap(run_process(args()))))", encoding="utf-8")
            result = mini("--unsafe", "run", script, "--", sys.executable, "-c",
                          "import sys; sys.stdout.write(sys.stdin.read())", input="segredo")
        self.assertEqual((result.stdout.strip(), result.stderr), ("0", ""))

    def test_exit_in_a_task_ends_the_program(self):
        function = "fn sair(n: int) -> int { exit(n); return n }; "
        for call in ('join_task(spawn("sair", 3))', 'parallel_map("sair", [3])'):
            with self.subTest(call=call), self.assertRaises(SystemExit) as stop:
                run(f"{function} print({call})")
            self.assertEqual(stop.exception.code, 3)
        # The result of a task that nobody joins is ignored.
        self.assertEqual(run(function + 'let t = spawn("sair", 3); print("fim")'), "fim\n")

    def test_finally_runs_when_a_task_exits(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit):
            execute(prepare('fn sair(n: int) -> int { exit(n); return n }; '
                            'try { print(join_task(spawn("sair", 3))) } catch e { print("erro") } '
                            'finally { print("limpeza") }', ".", typed=True))
        self.assertEqual(output.getvalue(), "limpeza\n")

    def test_deep_recursion_summarizes_the_stack(self):
        with self.assertRaises(ValueError) as caught:
            run("fn f(n: int) -> int { return f(n) }; print(f(1))")
        lines = str(caught.exception).splitlines()
        self.assertEqual(len(lines), 17)
        self.assertRegex(lines[11], r"\d{3,4} chamadas omitidas")

    def test_short_stack_is_complete(self):
        with self.assertRaises(ValueError) as caught:
            run("fn f(n: int) -> float { if n == 0 { return 1 / 0 }; return f(n - 1) }; print(f(13))")
        self.assertNotIn("omitidas", str(caught.exception))
        self.assertEqual(len(str(caught.exception).splitlines()), 15)

    def test_number_parsing_matches_conversions(self):
        for text in ("1_000", "٣", "", "abc", "9" * 5000, "9223372036854775808"):
            for kind in ("int", "float"):
                with self.subTest(text=text[:20], kind=kind):
                    self.assertEqual(builtin_call(f"parse_{kind}", [text]), builtin_call(f"to_{kind}", [text]))
        self.assertEqual(builtin_call("parse_int", [" -7 "]).value, -7)
        self.assertEqual(builtin_call("parse_int", ["9" * 5000]).value, "inteiro fora do intervalo de 64 bits")

    def test_json_rejects_numbers_outside_float(self):
        self.assertEqual(builtin_call("json_parse", ["[1e999]"]).tag, "Err")
        self.assertEqual(builtin_call("json_parse", ["1.5e3"]).value.value, 1500.0)

    def test_output_never_replaces_the_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "programa.mini"
            source.write_text("print(1)", encoding="utf-8")
            for command in (["build", source, "-o", source], ["build", source, "-o", source.parent / "." / source.name]):
                result = mini(*command)
                self.assertEqual(result.returncode, 1)
                self.assertIn("código fonte", result.stderr)
            self.assertEqual(source.read_text(encoding="utf-8"), "print(1)")

    def test_repl_survives_interruption(self):
        output = io.StringIO()
        lines = iter(["let x = 4", "print(1)", "print(x)", ":quit"])
        calls = []

        def run_or_interrupt(*args, **options):
            calls.append(args)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return execute(*args, **options)

        with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output), \
                patch("mini_runtime.tooling.repl.execute", side_effect=run_or_interrupt):
            interact(typed=True)
        self.assertIn("Interrompido", output.getvalue())
        self.assertIn("4\n", output.getvalue())
