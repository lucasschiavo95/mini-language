import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from mini_runtime.tooling.runner import prepare
from tests.tooling.test_toolchain import output


class IncrementalTests(unittest.TestCase):
    def test_unwritable_cache_does_not_prevent_compilation(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("mini_runtime.tooling.compilation_cache.write_cached",
                       side_effect=PermissionError("read-only")):
                code = prepare("print(42)", directory, typed=True, cache_dir=Path(directory) / "cache")
            self.assertEqual(output(code), ["42"])

    def test_dependency_invalidation_and_corruption(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "cache"
            module = root / "lib.mini"
            module.write_text("fn f() -> int { return 1 }", encoding="utf-8")
            source = "import lib; print(lib.f())"
            self.assertEqual(output(prepare(source, root, typed=True, cache_dir=cache)), ["1"])
            with patch("mini_runtime.tooling.runner.check", side_effect=AssertionError("cache miss")):
                self.assertEqual(output(prepare(source, root, typed=True, cache_dir=cache)), ["1"])
            module.write_text("fn f() -> int { return 2 }", encoding="utf-8")
            self.assertEqual(output(prepare(source, root, typed=True, cache_dir=cache)), ["2"])
            for path in cache.glob("*.mbc"):
                path.write_text("invalid", encoding="utf-8")
            self.assertEqual(output(prepare(source, root, typed=True, cache_dir=cache)), ["2"])


class DebugAdapterTests(unittest.TestCase):
    def test_launch_breakpoint_variables_and_step(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "program.mini"
            path.write_text("let x: int = 1\nx = x + 2\nprint(x)\n", encoding="utf-8")
            process = subprocess.Popen([sys.executable, "-m", "mini_runtime.cli", "debug-adapter"],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            messages = queue.Queue()

            def reader():
                try:
                    while True:
                        headers = {}
                        while True:
                            line = process.stdout.readline()
                            if not line:
                                return
                            if line == b"\r\n":
                                break
                            name, value = line.decode().split(":", 1)
                            headers[name.lower()] = value.strip()
                        messages.put(json.loads(process.stdout.read(int(headers["content-length"]))))
                except Exception as error:
                    messages.put(error)
            threading.Thread(target=reader, daemon=True).start()
            seq, saved = 0, []

            def wait_for(predicate):
                for i, message in enumerate(saved):
                    if predicate(message):
                        return saved.pop(i)
                while True:
                    message = messages.get(timeout=10)
                    if isinstance(message, Exception):
                        raise message
                    if predicate(message):
                        return message
                    saved.append(message)

            def request(command, arguments=None):
                nonlocal seq
                seq += 1
                body = json.dumps({"seq": seq, "type": "request", "command": command,
                                   "arguments": arguments or {}}).encode()
                process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
                process.stdin.flush()
                response = wait_for(lambda m: m.get("type") == "response" and m.get("request_seq") == seq)
                self.assertTrue(response["success"], response)
                return response.get("body", {})
            try:
                request("initialize")
                request("launch", {"program": str(path), "stopOnEntry": False})
                request("setBreakpoints", {"source": {"path": str(path)}, "breakpoints": [{"line": 2}]})
                request("configurationDone")
                wait_for(lambda m: m.get("event") == "stopped")
                frame = request("stackTrace", {"threadId": 1})["stackFrames"][0]
                self.assertEqual(frame["line"], 2)
                ref = request("scopes", {"frameId": frame["id"]})["scopes"][0]["variablesReference"]
                values = request("variables", {"variablesReference": ref})["variables"]
                self.assertEqual(values[0]["value"], "1")
                request("next", {"threadId": 1})
                wait_for(lambda m: m.get("event") == "stopped")
                request("continue", {"threadId": 1})
                wait_for(lambda m: m.get("event") == "terminated")
                request("disconnect")
            finally:
                process.kill()
                process.wait(timeout=10)
                for stream in (process.stdin, process.stdout, process.stderr):
                    stream.close()
