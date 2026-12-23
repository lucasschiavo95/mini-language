import importlib.util
import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
import tempfile
import threading
import unittest

from mini_runtime.packages.lock import package_path, verify
from mini_runtime.packages.project import initialize, package_add
from mini_runtime.packages.registry import PackageHandler, handler, install, publish


class QuietHandler(PackageHandler):
    def log_message(self, *args):
        pass


class PackageStorageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "projeto"
        initialize(self.project)

    def module(self, name, text):
        path = self.root / f"{name}.mini"
        path.write_text(text, encoding="utf-8")
        return path

    def serve(self):
        requests = type("Requests", (QuietHandler, handler(self.root / "registro", "token")), {})
        server = ThreadingHTTPServer(("127.0.0.1", 0), requests)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def test_add_keeps_other_manifest_fields_and_rejects_different_contents(self):
        source = self.module("util", "fn um() -> int { return 1 }")
        package_add(source, self.project)
        package_add(source, self.project)
        manifest = json.loads((self.project / "mini.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["name"], list(manifest["dependencies"])), ("projeto", ["util"]))
        verify(self.project)
        before = (self.project / "mini.json").read_bytes()
        source.write_text("fn um() -> int { return 2 }", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conteúdo diferente"):
            package_add(source, self.project)
        self.assertEqual((self.project / "mini.json").read_bytes(), before)
        verify(self.project)

    def test_publish_accepts_only_declarations(self):
        base = f"http://127.0.0.1:{self.serve()}"
        publish(base, self.module("util", "const um = 1\nstruct P { x: int }\nenum E { A }"), "1.0.0", "token")
        install(base, "util", "1.0.0", self.project, allow_unsigned=True)
        with self.assertRaises(HTTPError):
            publish(base, self.module("ruim", "print(1)"), "1.0.0", "token")

    def test_install_restores_missing_file_and_detects_changes(self):
        base = f"http://127.0.0.1:{self.serve()}"
        publish(base, self.module("util", "fn um() -> int { return 1 }"), "1.0.0", "token")
        first = install(base, "util", "1.0.0", self.project, allow_unsigned=True)
        manifest = (self.project / "mini.json").read_bytes()
        path = package_path(self.project, "util")
        path.unlink()
        self.assertEqual(install(base, "util", "1.0.0", self.project, allow_unsigned=True), first)
        verify(self.project)
        self.assertEqual((self.project / "mini.json").read_bytes(), manifest)
        path.write_text("fn um() -> int { return 3 }", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conteúdo diferente"):
            install(base, "util", "1.0.0", self.project, allow_unsigned=True)

    def test_registry_answers_non_ascii_credentials(self):
        connection = HTTPConnection("127.0.0.1", self.serve(), timeout=10)
        self.addCleanup(connection.close)
        connection.putrequest("PUT", "/packages/util/1.0.0")
        connection.putheader("Authorization", "Bearer á".encode("latin-1"))
        connection.putheader("Content-Length", "0")
        connection.endheaders()
        self.assertEqual(connection.getresponse().status, 403)

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "cryptography indisponível")
    def test_key_generation_never_replaces_files(self):
        from mini_runtime.packages.signatures import generate
        private, public = self.root / "privada.pem", self.root / "publica.pem"
        public.write_text("existente", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            generate(private, public)
        self.assertFalse(private.exists())
        self.assertEqual(public.read_text(encoding="utf-8"), "existente")
