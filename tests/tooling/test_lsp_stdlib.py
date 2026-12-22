import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.semantics.checker import check
from tests.tooling.test_toolchain import output
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy


def run(source, limits=None):
    nodes = parse_source(source)
    check(nodes)
    return output(Compiler().program(nodes), limits)


def frame(message):
    body = json.dumps(message).encode("utf-8")
    return f"Content-Length: {len(body)}\r\n\r\n".encode() + body


class StandardLibraryTests(unittest.TestCase):
    def test_json(self):
        literal = json.dumps('{"n": 4}')
        source = (f'let r: Result[json, string] = json_parse({literal}); '
                  'let n: Option[int] = json_as_int(unwrap(json_get(unwrap(r), "n"))); '
                  'print(value_or(n, 0))')
        self.assertEqual(run(source), ["4"])
        self.assertEqual(run('print(is_ok(json_parse("invalid")))'), ["false"])

    def test_files_and_network_errors(self):
        self.assertEqual(run('print(is_ok(http_get("file:///no")))'), ["false"])
        self.assertEqual(run('print(is_ok(http_get("http://127.0.0.1:1/a b")))', Limits(policy=None)), ["false"])
        with tempfile.TemporaryDirectory() as tmp:
            path = json.dumps(str(Path(tmp) / "texto.txt"))
            policy = Policy(read=(tmp,), write=(tmp,))
            self.assertEqual(run(f'write_text({path}, "oi"); print(unwrap(try_read_text({path})))',
                                 Limits(policy=policy)), ["oi"])

    def test_lsp_initialize_and_diagnostics(self):
        launcher = Path(__file__).resolve().parents[2] / "mini.py"
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
                "textDocument": {"uri": "file:///tmp/teste.mini", "text": "let x: int = true"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "shutdown"},
            {"jsonrpc": "2.0", "method": "exit"},
        ]
        result = subprocess.run([sys.executable, str(launcher), "lsp"], input=b"".join(map(frame, messages)),
                                capture_output=True, timeout=10, check=True)
        self.assertIn(b"publishDiagnostics", result.stdout)
        self.assertIn(b"esperado int", result.stdout)
