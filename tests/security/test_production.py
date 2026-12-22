"""Regression tests for Mini 1.2."""
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


class ProductionTests(unittest.TestCase):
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

    def test_diagnostic_source_and_suggestion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "mathmod.mini"
            module.write_text("fn f() -> int { let total = 2; return totla }", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "total") as error:
                prepare("import mathmod; print(mathmod.f())", root, typed=True)
            import os
            self.assertIn(os.path.normcase(str(module.resolve())), os.path.normcase(str(error.exception)))

    def test_nested_alias_incremental_validation(self):
        source = 'struct Box { items: list[int] }; let b = Box([1]); let x = b.items; append(x, "bad")'
        from mini_runtime.frontend.compiler import Compiler, parse_source
        with self.assertRaisesRegex(ValueError, "exige list"):
            execute(Compiler().program(parse_source(source)))


if __name__ == "__main__":
    unittest.main()
