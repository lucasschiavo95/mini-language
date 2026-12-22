"""Regression tests for permissions, immutable snapshots and package signatures."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.tooling.test_toolchain import output


class SecurityPriorityTests(unittest.TestCase):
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
        from mini_runtime.runtime.policy.capabilities import Policy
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

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "cryptography indisponível")
    def test_signed_registry_and_tampering(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from mini_runtime.cli import initialize
        from mini_runtime.packages.lock import verify
        from mini_runtime.packages.registry import handler, install, publish
        from mini_runtime.packages.signatures import key_id
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            initialize(project)
            key = Ed25519PrivateKey.generate()
            private = root / "private.pem"
            private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
            public = project / "public.pem"
            public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                             serialization.PublicFormat.SubjectPublicKeyInfo))
            (project / "mini.trust.json").write_text(json.dumps({key_id(key.public_key()): "public.pem"}), encoding="utf-8")
            source = root / "example.mini"
            source.write_text("fn answer() -> int { return 42 }", encoding="utf-8")
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler(root / "registry", "token"))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                publish(url, source, "1.0.0", "token", private)
                install(url, "example", "1.0.0", project)
                verify(project)
                manifest = project / "mini.json"
                data = json.loads(manifest.read_text(encoding="utf-8"))
                data["dependencies"]["example"]["attestation"]["dependencies"]["evil"] = "1.0.0"
                manifest.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(ValueError):
                    verify(project)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
