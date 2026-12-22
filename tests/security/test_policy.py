"""Permissions for files, processes, network and FFI."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


class PolicyTests(unittest.TestCase):
    def test_policy_files_environment_and_ffi(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "policy.json"
            config.write_text(json.dumps({"read": ["."], "write": ["out"], "env": ["HOME"]}), encoding="utf-8")
            policy = Policy.load(config)
            limits = Limits(policy=policy)
            allowed = root / "out" / "sample.txt"
            allowed.parent.mkdir()
            code = prepare('write_text(args()[0], "ok"); print(read_text(args()[0]))', root, typed=True)
            execute(code, limits=limits, state={"argv": [str(allowed)]})
            self.assertEqual(allowed.read_text(encoding="utf-8"), "ok")
            with self.assertRaisesRegex(ValueError, "Permissão"):
                execute(code, limits=limits, state={"argv": [str(root / "outside.txt")]})
            for source in ('print(env("SECRET"))', 'print(http_get("https://example.invalid"))',
                           'print(glob_files("*"))',
                           'extern fn f(s: string) -> int from "libc" as "strlen"; print(f("a"))'):
                with self.subTest(source=source), self.assertRaisesRegex(ValueError, "Permissão|indisponível"):
                    execute(prepare(source, root, typed=True), limits=limits)

    def test_process_allowlist_and_timeout(self):
        from mini_runtime.runtime.io_runtime import process
        allowed = Policy(commands=(sys.executable,), timeout=2)
        code, out, _ = process([sys.executable, "-c", "print(42)"], policy=allowed)
        self.assertEqual((code, out.strip()), (0, "42"))
        with self.assertRaisesRegex(ValueError, "Permissão"):
            process([sys.executable, "-c", "print(1)"], policy=Policy())
        with self.assertRaisesRegex(ValueError, "Tempo limite"):
            process([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2)

    def test_redirect_rechecked(self):
        from mini_runtime.runtime.policy.capabilities import CheckedRedirect
        from urllib.request import Request
        policy = Policy(hosts=("localhost",))
        with self.assertRaisesRegex(ValueError, "rede negada"):
            CheckedRedirect(policy).redirect_request(Request("http://localhost"), None, 302, "", {},
                                                      "http://example.invalid")

    def test_cli_denies_file_access_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data.txt"
            data.write_text("ok", encoding="utf-8")
            script = root / "test.mini"
            script.write_text('print(read_text("' + data.as_posix() + '"))', encoding="utf-8")
            launcher = Path(__file__).resolve().parents[2] / "mini.py"
            command = [sys.executable, str(launcher)]
            denied = subprocess.run([*command, "run", str(script)], capture_output=True, text=True)
            self.assertNotEqual(denied.returncode, 0)
            self.assertIn("Permissão", denied.stderr)
            allowed = subprocess.run([*command, "--unsafe", "run", str(script)], capture_output=True, text=True)
            self.assertEqual(allowed.returncode, 0, allowed.stderr)
            self.assertEqual(allowed.stdout.strip(), "ok")

    def test_source_and_bytecode_limits(self):
        from mini_runtime.bytecode.format import load
        with self.assertRaises(ValueError):
            parse_source("print(" + "(" * 500 + "1" + ")" * 500 + ")")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.mbc"
            path.write_bytes(b" " * 16_000_001)
            with self.assertRaisesRegex(ValueError, "16 MB"):
                load(path)

    def test_scoped_glob_rejects_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            allowed = root / "allowed"
            allowed.mkdir()
            (allowed / "a.txt").write_text("a", encoding="utf-8")
            policy = Policy(read=(str(allowed.resolve()),))
            self.assertEqual(len(policy.glob(str(allowed / "*.txt"))), 1)
            self.assertEqual(policy.glob(str(allowed / "ausente" / "*.txt")), [])
            with self.assertRaises(ValueError):
                policy.glob(str(root / "*.txt"))
            with self.assertRaises(ValueError):
                policy.glob(str(allowed / "**" / "*.txt"))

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

    def test_policy_does_not_load_http_on_startup(self):
        code = ("import sys; import mini_runtime.runtime.policy.capabilities; "
                "assert 'urllib.request' not in sys.modules")
        subprocess.run([sys.executable, "-c", code], check=True)
