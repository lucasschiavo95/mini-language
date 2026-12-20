import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from mini_runtime.tooling.bytecode import load, save
from mini_runtime.semantics.checker import check
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.frontend.optimizer import fold
from tests.tooling.test_toolchain import output


def compile_typed(source, optimize=False):
    nodes = parse_source(source)
    check(nodes)
    return Compiler().program(fold(nodes) if optimize else nodes)


class ReleaseTests(unittest.TestCase):
    def test_loops_mutation_named_arguments(self):
        source = """
fn mult(a: int, b: int) -> int { return a * b }
let xs: list[int] = []
for n in range(1, 8) {
    if n == 2 { continue }
    if n == 5 { break }
    append(xs, mult(b: 3, a: n))
}
let counts: dict[string, int] = {"total": 0}
counts["total"] = len(xs)
print(xs)
print(counts["total"])
"""
        self.assertEqual(output(compile_typed(source)), ["[3, 9, 12]", "3"])
        self.assertEqual(output(compile_typed(source, True)), ["[3, 9, 12]", "3"])

    def test_loop_scope_and_errors(self):
        source = """
let n: int = 0
while n < 5 {
    n = n + 1
    if n < 3 { continue }
    if n == 4 { break }
}
print(n)
"""
        self.assertEqual(output(compile_typed(source)), ["4"])
        for source in ("break", "continue", "for x in 1 { print(x) }",
                       "let xs: list[int] = [1]; xs[0] = true"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                compile_typed(source)

    def test_trace_and_dates(self):
        source = "fn f(x: int) -> float { return 1 / x }; print(f(0))"
        with self.assertRaisesRegex(ValueError, "em f"):
            output(compile_typed(source))
        source = 'print(unwrap(date_add_days("2026-01-01", 1)))'
        self.assertEqual(output(compile_typed(source)), ["2026-01-02T00:00:00+00:00"])

    def test_bytecode_v1_and_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.mbc"
            old = {"format": "Mini", "version": 1, "typed": True, "optimized": False,
                   "code": {"instructions": [["PUSH", 42], ["PRINT"]], "locations": [None, None]}}
            path.write_text(json.dumps(old), encoding="utf-8")
            self.assertEqual(output(load(path)), ["42"])
            new = Path(tmp) / "new.mbc"
            save(new, compile_typed("for n in range(2) { print(n) }"), typed=True)
            self.assertEqual(output(load(new)), ["0", "1"])

    def test_package_integrity(self):
        from mini_runtime.cli import initialize, package_add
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

    def test_native_generation(self):
        from mini_runtime.tooling.native import emit_c
        code = emit_c(parse_source("fn f(a: int, b: int) -> int { return a + b }; "
                                   "for n in range(3) { if n == 1 { continue }; print(f(b: n, a: 1)) }"))
        self.assertIn("for (volatile int64_t", code)
        self.assertIn("continue;", code)



    def test_tasks(self):
        source = ('fn dobro(x: int) -> int { return x * 2 }; '
                  'let tarefa: Task[int] = spawn("dobro", 21); print(join_task(tarefa))')
        self.assertEqual(output(compile_typed(source)), ["42"])
        from mini_runtime.runtime.tasks import Task
        task = Task("int", lambda event: event.wait(5))
        self.assertTrue(task.cancel())
        with self.assertRaisesRegex(ValueError, "cancelada"):
            task.join()

    def test_debugger_cli(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "debug.mini"
            source.write_text("let x: int = 42\nprint(x)\n", encoding="utf-8")
            launcher = Path(__file__).resolve().parents[2] / "mini.py"
            result = subprocess.run([sys.executable, str(launcher), "debug", str(source), "--break", "2"],
                                    input="p x\nc\n", capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("42", result.stdout)
            self.assertIn("Mini linha 2", result.stderr)

