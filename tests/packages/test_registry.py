"""Publishing, installing and signing packages."""
import importlib.util
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


class RegistryTests(unittest.TestCase):
    def test_package_dependencies_and_lock(self):
        from mini_runtime.cli import initialize
        from mini_runtime.packages.lock import verify
        from mini_runtime.packages.registry import handler, publish, install
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler(root / "registry", "token"))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                a, b = root / "a.mini", root / "b.mini"
                a.write_text("fn a() -> int { return 1 }", encoding="utf-8")
                b.write_text("import a; fn b() -> int { return a.a() }", encoding="utf-8")
                b.with_suffix(".mini.json").write_text('{"a":"1.0.0"}', encoding="utf-8")
                publish(base, a, "1.0.0", "token")
                publish(base, b, "1.0.0", "token")
                with self.assertRaises(HTTPError) as repeated:
                    publish(base, a, "1.0.0", "token")
                self.assertEqual(repeated.exception.code, 409)
                repeated.exception.close()
                self.assertEqual([p.name for p in (root / "registry" / "a").iterdir()], ["1.0.0"])
                project = root / "project"
                initialize(project)
                install(base, "b", "1.0.0", project, allow_unsigned=True)
                verify(project)
                execute(prepare("import b; print(b.b())", project, typed=True))
                lock = json.loads((project / "mini.lock").read_text(encoding="utf-8"))
                self.assertEqual(set(lock["dependencies"]), {"a", "b"})
                (project / "mini_packages" / "a" / "a.mini").unlink()
                with self.assertRaisesRegex(ValueError, "Hash"):
                    verify(project)
                from mini_runtime.packages.lock import sync
                sync(project)
                verify(project)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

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
