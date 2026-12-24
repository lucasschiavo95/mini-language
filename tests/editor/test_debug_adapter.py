"""DAP adapter."""
import io
import json
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from mini_runtime.editor.dap import Adapter
from mini_runtime.frontend.lexer import Token
from mini_runtime.runtime.environment import Environment


class DebugAdapterTests(unittest.TestCase):
    def test_launch_breakpoint_variables_and_step(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "program.mini"
            path.write_text("let x: int = 1\nx = x + 2\nprint(value_or(read_line(), $\"{x}\"))\n", encoding="utf-8")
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

    def test_dap_inspection_and_commands(self):
        output = io.BytesIO()
        adapter = Adapter(io.BytesIO(), output)
        adapter.program = Path("session.mini").resolve()
        env = Environment()
        env.declare("items", [1, 2], "list[int]")
        adapter.mode = "continue"
        adapter.trace(Token("NAME", "let", 1, 1), "DECLARE", env, 0, 1, 0)

        def request(seq, command, **arguments):
            adapter.handle({"seq": seq, "command": command, "arguments": arguments})
        request(1, "initialize")
        request(2, "stackTrace", threadId=1)
        request(3, "scopes", frameId=1)
        reference = next(k for k, v in adapter.values.items() if v is env)
        request(4, "variables", variablesReference=reference)
        request(5, "evaluate", frameId=1, expression="items")
        request(6, "continue", threadId=1)
        request(7, "disconnect")
        stream = Adapter(io.BytesIO(output.getvalue()), io.BytesIO())
        messages = []
        while (message := stream.receive()) is not None:
            messages.append(message)
        responses = {m["request_seq"]: m for m in messages if m["type"] == "response"}
        self.assertEqual(responses[2]["body"]["totalFrames"], 1)
        self.assertEqual(responses[4]["body"]["variables"][0]["name"], "items")
        self.assertEqual(responses[5]["body"]["result"], "[1, 2]")
        self.assertTrue(adapter.abort)
