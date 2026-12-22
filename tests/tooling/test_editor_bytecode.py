"""Regression tests for bytecode verification and editor support."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import Code, compile_source
from mini_runtime.frontend.diagnostics import render
from mini_runtime.tooling.bytecode import load, save
from mini_runtime.tooling.lsp import diagnostics
from mini_runtime.tooling.symbols import Symbols, cursor_key
from mini_runtime.tooling.workspace import apply_changes


ROOT = Path(__file__).resolve().parents[2]


def frame(message):
    body = json.dumps(message).encode()
    return f"Content-Length: {len(body)}\r\n\r\n".encode() + body


def messages(data):
    stream = io.BytesIO(data)
    result = []
    while stream.tell() < len(data):
        headers = {}
        while True:
            line = stream.readline()
            if line == b"\r\n":
                break
            name, value = line.decode().split(":", 1)
            headers[name.lower()] = value.strip()
        result.append(json.loads(stream.read(int(headers["content-length"]))))
    return result


class BytecodeVerificationTests(unittest.TestCase):
    def test_compiled_control_flow_roundtrip(self):
        source = """
fn f(n: int) -> int {
    for i in range(n) {
        if i == 2 { return i }
        if i == 1 { continue }
    }
    return 0
}
let n = 0
while n < 4 {
    n = n + 1
    if n == 3 { break }
}
print(f(n))
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.mbc"
            save(path, compile_source(source))
            self.assertTrue(load(path))

    def test_reject_invalid_control_flow(self):
        cases = [
            [("POP",)],
            [("LEAVE",)],
            [("ITER_END",)],
            [("UNWIND", 1000000000)],
            [("PUSH", True), ("JUMP_IF_FALSE", 3), ("PUSH", 1)],
            [("RETURN",)],
            [("JUMP", 9)],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.mbc"
            for instructions in cases:
                with self.subTest(instructions=instructions):
                    code = Code()
                    code.extend(instructions)
                    code.locations = [None] * len(code)
                    save(path, code)
                    with self.assertRaises(ValueError):
                        load(path)


class EditorTests(unittest.TestCase):
    source = """let value: int = 1
fn f(value: int) -> int {
    if true {
        let value: int = 2
        print(value)
    }
    return value
}
print(value)
"""

    def test_scope_resolution_and_utf16(self):
        index = Symbols(self.source)
        lines = self.source.splitlines()

        def symbol(line):
            return index.at(cursor_key(self.source, {"line": line, "character": lines[line].rindex("value")}))
        self.assertEqual(symbol(4).token.line, 4)
        self.assertEqual(symbol(6).token.line, 2)
        self.assertEqual(symbol(8).token.line, 1)
        self.assertEqual(len(symbol(4).uses), 2)
        self.assertEqual(cursor_key('"😀" value', {"line": 0, "character": 5}), (1, 5))

    def test_named_argument_refers_to_parameter(self):
        source = "fn add(value: int) -> int { return value }\nprint(add(value: 3))"
        index = Symbols(source)
        parameter = index.at((1, 8))
        label = index.at((2, 11))
        self.assertIs(parameter, label)
        self.assertEqual(len(parameter.uses), 3)

    def test_imported_diagnostic_has_related_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "mod.mini"
            module.write_text("fn f() -> int { return missing }", encoding="utf-8")
            diagnostic = diagnostics((root / "main.mini").as_uri(), "import mod\nprint(mod.f())")[0]
            self.assertEqual(diagnostic["relatedInformation"][0]["location"]["uri"], module.resolve().as_uri())

    def test_lsp_rename_only_selected_scope(self):
        uri = (ROOT / "sample.mini").as_uri()
        lines = self.source.splitlines()
        position = {"line": 4, "character": lines[4].index("value")}
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
                "textDocument": {"uri": uri, "text": self.source}}},
            {"jsonrpc": "2.0", "id": 2, "method": "textDocument/rename", "params": {
                "textDocument": {"uri": uri}, "position": position, "newName": "inner"}},
            {"jsonrpc": "2.0", "id": 3, "method": "textDocument/definition", "params": {
                "textDocument": {"uri": uri}, "position": position}},
            {"jsonrpc": "2.0", "method": "exit"},
        ]
        result = subprocess.run([sys.executable, str(ROOT / "mini.py"), "lsp"],
                                input=b"".join(map(frame, requests)), capture_output=True, timeout=20, check=True)
        replies = {m["id"]: m for m in messages(result.stdout) if "id" in m}
        edits = replies[2]["result"]["changes"][uri]
        self.assertEqual({e["range"]["start"]["line"] for e in edits}, {3, 4})
        self.assertEqual(replies[3]["result"]["range"]["start"]["line"], 3)

    def test_wrong_value_keeps_annotated_name(self):
        errors = diagnostics("file:///tmp/x.mini", 'let n: int = "a"\nprint(n)\nlet m: int = n')
        self.assertEqual(len(errors), 1)
        self.assertIn("esperado int", errors[0]["message"])

    def test_unicode_line_separator_is_not_a_line_break(self):
        source = 'let s = "a\u2028b"\nlet n: int = s\n'
        self.assertEqual(diagnostics("file:///tmp/x.mini", source)[0]["range"],
                         {"start": {"line": 1, "character": 13}, "end": {"line": 1, "character": 14}})
        change = {"range": {"start": {"line": 1, "character": 4}, "end": {"line": 1, "character": 5}}, "text": "m"}
        self.assertEqual(apply_changes(source, [change]), source.replace("let n", "let m"))

    def test_diagnostic_span_and_render(self):
        source = 'let number: int = "wrong"'
        diagnostic = diagnostics((ROOT / "sample.mini").as_uri(), source)[0]
        self.assertGreater(diagnostic["range"]["end"]["character"], diagnostic["range"]["start"]["character"])
        from mini_runtime.tooling.runner import prepare
        with self.assertRaises(ValueError) as caught:
            prepare(source, ROOT, typed=True)
        self.assertIn("^", render(caught.exception, source))


if __name__ == "__main__":
    unittest.main()
