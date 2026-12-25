import ctypes.util
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.packages.registry import handler, install, publish
from mini_runtime.semantics.checker import check
from tests.support import output
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute


def run(source, state=None):
    nodes = parse_source(source)
    check(nodes)
    return execute(Compiler().program(nodes), state=state, limits=Limits(policy=None))


class AutomationTests(unittest.TestCase):
    def test_paths_and_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            source = (f'let dir = {json.dumps(str(path))}; '
                      'let target = join_path(dir, "sub"); '
                      'assert(is_ok(make_dir(target))); assert(file_exists(target)); '
                      'assert(is_ok(list_dir(dir)))')
            run(source)

    def test_files_that_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "a.txt"
            source.write_bytes(b"ab\xff")
            name = json.dumps(str(source))
            code = Compiler().program(parse_source(f"print(try_read_text({name})); try {{\nread_text({name}) }} catch e {{ print(e) }}; "
                                                   f"print(file_exists({json.dumps(directory + '/' + 'n' * 300)}))"))
            message = "O arquivo não está em UTF-8"
            self.assertEqual(output(code, Limits(policy=None)), [f"Err({message})", f"Linha 2, coluna 1: {message}", "false"])

    def test_messages_of_copies_and_atomic_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).as_posix()
            Path(directory, "a").write_text("1", encoding="utf-8")
            code = Compiler().program(parse_source(f"""let r = {json.dumps(root)}
print(copy_file(r + "/a", r + "/a")); print(copy_file(r + "/a", r)); print(copy_file(r + "/a", r + "/nada/"))
print(write_text_atomic(r + "/nada/x", "2")); print(write_text_atomic(r, "2"))"""))
            same = "Err(Origem e destino são o mesmo arquivo)"
            self.assertEqual(output(code, Limits(policy=None)), [
                same, same, f"Err(A pasta de destino não existe: {root}/nada/)",
                f"Err([Errno 2] No such file or directory: '{root}/nada/x')", f"Err([Errno 21] Is a directory: '{root}')"])
            self.assertEqual([path.name for path in Path(directory).iterdir()], ["a"])

    def test_process(self):
        cmd = json.dumps([sys.executable, "-c", "print(42)"])
        nodes = parse_source(f'print(trim(unwrap(run_process({cmd}))))')
        check(nodes)
        self.assertEqual(output(Compiler().program(nodes), Limits(policy=None)), ["42"])

    def test_arguments(self):
        launcher = Path(__file__).resolve().parents[2] / "mini.py"
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "args.mini"
            source.write_text("print(args()[0])", encoding="utf-8")
            result = subprocess.run([sys.executable, str(launcher), "run", str(source), "--", "--nome"],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.strip(), "--nome")

    def test_parallel_map(self):
        source = 'fn dobro(x: int) -> int { return x * 2 }; print(parallel_map("dobro", [1, 2, 3]))'
        nodes = parse_source(source)
        check(nodes)
        self.assertEqual(output(Compiler().program(nodes)), ["[2, 4, 6]"])

    def test_ffi(self):
        library = ctypes.util.find_library("c")
        if not library and sys.platform == "win32":
            library = "msvcrt"
        if not library:
            self.skipTest("Biblioteca C não encontrada")
        source = f'extern fn tamanho(s: string) -> int from {json.dumps(library)} as "strlen"; print(tamanho("abc"))'
        nodes = parse_source(source)
        check(nodes)
        self.assertEqual(output(Compiler().program(nodes), Limits(policy=None)), ["3"])

    def test_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            try:
                server = ThreadingHTTPServer(("127.0.0.1", 0), handler(root / "registry", "test-token"))
            except OSError as error:
                self.skipTest(f"Loopback indisponível: {error}")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                source = root / "dobro.mini"
                source.write_text("fn f(x: int) -> int { return x * 2 }", encoding="utf-8")
                self.assertIn("sha256", publish(base, source, "1.0.0", "test-token"))
                from mini_runtime.cli import initialize
                initialize(root / "project")
                self.assertTrue(install(base, "dobro", "1.0.0", root / "project", allow_unsigned=True))
                self.assertTrue((root / "project/mini_packages/dobro/dobro.mini").exists())
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


class BackupExampleTests(unittest.TestCase):
    def test_backup_preserves_existing_files(self):
        launcher = Path(__file__).resolve().parents[2] / "mini.py"
        example = launcher.parent / "examples" / "automacao" / "backup.mini"
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "origem", Path(tmp) / "destino"
            source.mkdir()
            target.mkdir()
            (source / "a.txt").write_text("novo", encoding="utf-8")
            (source / "b.txt").write_text("b", encoding="utf-8")
            (target / "a.txt").write_text("antigo", encoding="utf-8")
            policy = Path(tmp) / "policy.json"
            policy.write_text(json.dumps({"read": [str(source), str(target)], "write": [str(target)]}), encoding="utf-8")
            subprocess.run([sys.executable, str(launcher), "--policy", str(policy), "run", str(example), "--", str(source), str(target)],
                           capture_output=True, text=True, check=True)
            self.assertEqual((target / "a.txt").read_text(encoding="utf-8"), "antigo")
            self.assertEqual((target / "b.txt").read_text(encoding="utf-8"), "b")
