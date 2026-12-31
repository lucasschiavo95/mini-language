"""Command line behavior."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mini_runtime.runtime.limits import Limits
from mini_runtime.tooling.repl import interact

ROOT = Path(__file__).resolve().parents[2]


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, source):
        path = self.root / name
        path.write_text(source, encoding="utf-8")
        return path

    def mini(self, *arguments, **options):
        return subprocess.run([sys.executable, str(ROOT / "mini.py"), *map(str, arguments)], cwd=self.root,
                              capture_output=True, text=True, timeout=60, **options)

    def test_output_escapes_characters_outside_its_encoding(self):
        program = self.write("emoji.mini", 'print("ação 😀"); print("fim")')
        result = self.mini("run", program, encoding="cp1252", env={**os.environ, "PYTHONIOENCODING": "cp1252"})
        self.assertEqual((result.returncode, result.stdout.splitlines()), (0, ["ação \\U0001f600", "fim"]))

    def test_warnings_do_not_stop_the_program(self):
        self.write("util.mini", 'fn f() -> Result[int, string] { return Err("x") }\nfn g() { f() }')
        program = self.write("a.mini", 'import util\nutil.f()\nutil.g()\nlet _ = util.f()\nprint("fim")')
        for command in ("run", "check"):
            result = self.mini(command, program, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            self.assertEqual((result.returncode, result.stdout), (0, "fim\n" if command == "run" else "Tipos verificados.\n"))
            self.assertEqual(result.stderr.count("Aviso: "), 2)
            self.assertIn("Linha 2, coluna 1: o resultado de util.f é ignorado", result.stderr)
            self.assertIn("util.mini: Linha 2, coluna 10: o resultado de f é ignorado", result.stderr)
        # A cached program would lose its warnings.
        for _ in range(2):
            result = self.mini("build", program, "-o", self.root / "a.mbc", "--incremental", encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            self.assertEqual((result.returncode, result.stderr.count("Aviso: ")), (0, 2))

    def test_exit_in_a_test_file_does_not_hide_later_failures(self):
        self.write("test_a.mini", "exit(0)")
        self.write("test_b.mini", "assert(false)")
        self.write("test_c.mini", "exit(3)")
        result = self.mini("test", self.root)
        self.assertEqual(result.returncode, 1)
        self.assertIn("1/3 testes passaram", result.stdout)
        self.assertIn("exit(3)", result.stdout)

    def test_run_accepts_compiled_program(self):
        source = self.write("programa.mini", "print(args()[0])")
        binary = self.root / "programa.mbc"
        self.assertEqual(self.mini("build", source, "-o", binary).returncode, 0)
        result = self.mini("run", binary, "--", "oi")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "oi"))

    def test_only_source_files_are_formatted_or_debugged(self):
        source = self.write("programa.mini", "print(42)")
        binary = self.root / "programa.mbc"
        self.assertEqual(self.mini("build", source, "-o", binary).returncode, 0)
        original = binary.read_bytes()
        for command in ("fmt", "debug"):
            with self.subTest(command=command):
                result = self.mini(command, binary)
                self.assertEqual(result.returncode, 1)
                self.assertIn("Informe o código fonte .mini", result.stderr)
        self.assertEqual(binary.read_bytes(), original)

    def test_format_leaves_formatted_and_invalid_files_untouched(self):
        for name, text, status in (("pronto.mini", b"let x = 1\n", 0), ("windows.mini", b"let x = 1\r\n", 0),
                                   ("invalido.mini", b"let x =\n", 1)):
            path = self.root / name
            path.write_bytes(text)
            before = path.stat().st_mtime_ns, path.read_bytes()
            self.assertEqual(self.mini("fmt", "--check", path).returncode, status)
            self.assertEqual(self.mini("fmt", path).returncode, status)
            self.assertEqual((path.stat().st_mtime_ns, path.read_bytes()), before)

    def test_bytecode_needs_its_extension(self):
        result = self.mini("build", self.write("programa.mini", "print(42)"), "-o", self.root / "programa.bin")
        self.assertEqual(result.returncode, 1)
        self.assertIn(".mbc", result.stderr)
        self.assertFalse((self.root / "programa.bin").exists())

    def test_c_backend_needs_unsafe(self):
        source, target = self.write("programa.mini", "print(42)"), self.root / "programa.c"
        self.write("politica.json", "{}")
        for options in ((), ("--policy", "politica.json")):
            with self.subTest(options=options):
                result = self.mini(*options, "build", source, "--emit-c", target)
                self.assertEqual(result.returncode, 1)
                self.assertIn("--unsafe", result.stderr)
                self.assertFalse(target.exists())
        self.assertEqual(self.mini("--unsafe", "build", source, "--emit-c", target).returncode, 0)
        self.assertIn("int main", target.read_text(encoding="utf-8"))

    def test_file_errors_are_explained(self):
        (self.root / "binario.mini").write_bytes(b"\xff\xfe")
        for name, message in (("nada.mini", "não encontrado: nada.mini"), (".", "não um diretório: ."),
                              ("binario.mini", "não está em UTF-8")):
            with self.subTest(name=name):
                result = self.mini("run", name, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Errno", result.stderr)

    def test_registry_has_its_own_help(self):
        result = self.mini("registry", "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("mini registry", result.stdout)
        self.assertIn("publish", result.stdout)
        environment = {key: value for key, value in os.environ.items() if key != "MINI_REGISTRY_TOKEN"}
        result = self.mini("registry", "serve", "--directory", ".", env=environment)
        self.assertEqual(result.returncode, 1)
        self.assertIn("MINI_REGISTRY_TOKEN", result.stderr)

    def test_errors_show_the_source_line(self):
        result = self.mini("run", self.write("falha.mini", "let xs = [1]\nprint(xs[4])"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("print(xs[4])\n        ^^", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_program_exit_status_and_arguments(self):
        result = self.mini("run", self.write("sair.mini", "print(len(args())); exit(7)"), "--", "--max", "a")
        self.assertEqual((result.returncode, result.stdout.strip()), (7, "2"))

    def test_repl_gives_each_entry_its_own_budget(self):
        loop = "for i in range(20) { let x = i }"
        output = io.StringIO()
        with patch("builtins.input", side_effect=[loop, loop, loop, "print(42)", ":quit"]), \
                contextlib.redirect_stdout(output):
            interact(typed=True, limits=Limits(max_steps=200))
        self.assertNotIn("Erro", output.getvalue())
        self.assertIn("42", output.getvalue())

    def test_options_that_cannot_be_together(self):
        source, compiled = self.write("a.mini", "print(1)"), self.root / "a.mbc"
        self.assertEqual(self.mini("build", source, "-o", compiled).returncode, 0)
        for arguments, message in {
            ("print(1)", "-f", source): "arquivo ou código",
            ("--repl", "--check"): "--repl deve ser usado sem",
            ("print(1)", "--check", "-o", compiled): "--output ou --check",
            ("print(1)", "--emit-c", "a.c", "--native", "a"): "--emit-c ou --native",
            ("--check",): "Informe um arquivo ou código",
            ("-f", compiled, "--check"): "use o código fonte",
            ("-f", source, "-o", source): "substituiria o código fonte",
            ("-f", source, "-o", "a.txt"): "arquivo .mbc",
        }.items():
            with self.subTest(arguments=arguments):
                result = subprocess.run([sys.executable, str(ROOT / "main.py"), *map(str, arguments)], cwd=self.root,
                                        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)

    def test_cli_compiled_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            source = path / "programa.mini"
            binary = path / "programa.mbc"
            source.write_text("print(6 * 7)", encoding="utf-8")
            main = Path(__file__).resolve().parents[2] / "main.py"
            subprocess.run([sys.executable, str(main), "-f", str(source), "-o", str(binary),
                            "--typed", "--optimize"], check=True, capture_output=True)
            result = subprocess.run([sys.executable, str(main), "-f", str(binary)],
                                    check=True, capture_output=True, text=True)
            self.assertEqual(result.stdout.strip(), "42")
