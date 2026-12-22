import tempfile
import unittest
import os
import shutil
import subprocess
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.bytecode import load, save
from mini_runtime.tooling.native import build, emit_c
from mini_runtime.tooling.workspace import Workspace, apply_changes
from tests.tooling.test_toolchain import output


class ExtensionTests(unittest.TestCase):
    def test_exceptions_and_roundtrip(self):
        nodes = parse_source('fn f() -> int { try { return 7 } finally { print("fim") } }; '
                             'try { print(1 / 0) } catch e { print("erro") } finally { print("fim") }; print(f())')
        check(nodes)
        code = Compiler().program(nodes)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.mbc"
            save(path, code)
            self.assertEqual(output(load(path)), ["erro", "fim", "fim", "7"])

    def test_loop_exits_run_finally(self):
        source = 'for n in range(4) { try { if n == 1 { continue }; if n == 2 { break }; print(n) } finally { print(9) } }; print(8)'
        nodes = parse_source(source)
        check(nodes)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "loop.mbc"
            save(path, Compiler().program(nodes))
            self.assertEqual(output(load(path)), ["0", "9", "9", "9", "8"])

    def test_nested_loop_exit(self):
        nodes = parse_source('while true { try { try { break } finally { print(1) } } finally { print(2) } }; print(3)')
        check(nodes)
        self.assertEqual(output(Compiler().program(nodes)), ["1", "2", "3"])

    def test_native_list_struct(self):
        c = emit_c(parse_source('struct P { n: int }; let ps = [P(n: 3), P(n: 4)]; '
                                'for p in ps { print(p.n) }'))
        self.assertIn("new_P(", c)
        self.assertIn("list_new(", c)
        self.assertIn("->f_n", c)

    def test_native_dict_and_extern(self):
        c = emit_c(parse_source('extern fn soma(a: int) -> int from "lib" as "soma"; '
                                'let d = {"a": 1}; d["b"] = soma(2); print(d["b"]); '
                                'let xs = [1]; append(xs, 2)'))
        self.assertIn("dict_put(", c)
        self.assertIn("dict_get(", c)
        self.assertIn("mini_symbol(", c)
        self.assertIn("list_append(", c)

    @unittest.skipUnless(any(shutil.which(c) for c in ("clang", "gcc", "cc", "cl")), "compilador C indisponível")
    def test_native_executable(self):
        c = emit_c(parse_source('struct P { n: int }; let ps = [P(n: 3), P(n: 4)]; '
                                'for p in ps { print(p.n) }'))
        with tempfile.TemporaryDirectory() as d:
            executable = Path(d) / ("test.exe" if os.name == "nt" else "test")
            build(c, executable)
            result = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.splitlines(), ["3", "4"])

    def test_workspace_and_edits(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            a, b = root / "a.mini", root / "b.mini"
            a.write_text("fn f() -> int { return 1 }", encoding="utf-8")
            b.write_text("import a\nprint(a.f())", encoding="utf-8")
            resolved = Workspace().resolve(b, b.read_text(), (2, 9), {})
            self.assertEqual(resolved.path, a)
            self.assertEqual(len(resolved.uses), 2)
        self.assertEqual(apply_changes("😀a", [{"range": {"start": {"line": 0, "character": 2},
            "end": {"line": 0, "character": 3}}, "text": "b"}]), "😀b")

    def test_cross_file_parameter(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            a, b = root / "a.mini", root / "b.mini"
            a.write_text("fn soma(x: int) -> int { return x }", encoding="utf-8")
            b.write_text("import a\nprint(a.soma(x: 3))", encoding="utf-8")
            source = a.read_text(encoding="utf-8")
            result = Workspace().resolve(a, source, (1, 9), {})
            self.assertEqual([p for p, _ in result.uses].count(b), 1)
            result = Workspace().resolve(b, b.read_text(encoding="utf-8"), (2, 14), {})
            self.assertEqual(result.path, a)

    def test_struct_symbols(self):
        from mini_runtime.tooling.symbols import Symbols
        source = 'struct P { n: int }; let p: P = P(n: 3); print(p.n)'
        index = Symbols(source)
        owner = index.root.names["P"]
        field = index.members[owner]["n"]
        self.assertEqual(len(owner.uses), 3)
        self.assertEqual(len(field.uses), 3)
