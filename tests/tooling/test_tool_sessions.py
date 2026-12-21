import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mini_runtime.frontend.lexer import Token
from mini_runtime.runtime.runtime_values import Environment
from mini_runtime.tooling.dap import Adapter
from mini_runtime.tooling.debugger import Debugger
from mini_runtime.tooling import lsp
from mini_runtime.tooling.repl import interact


class ToolSessionTests(unittest.TestCase):
    def test_debugger_next_skips_nested_calls_and_out_returns(self):
        debugger = Debugger("a\nb\nc")
        env = Environment()
        with patch("builtins.input", side_effect=["n", "out", "c"]) as inputs, \
                contextlib.redirect_stderr(io.StringIO()):
            debugger(Token("NAME", "a", 1, 1), "LOAD", env, 0, 1, 0)
            debugger(Token("NAME", "b", 2, 1), "LOAD", env, 1, 2, 0)
            self.assertEqual(inputs.call_count, 1)
            debugger(Token("NAME", "b", 2, 1), "LOAD", env, 0, 1, 1)
            debugger(Token("NAME", "c", 3, 1), "LOAD", env, 0, 1, 2)
        self.assertFalse(debugger.stepping)

    def test_debugger_manage_breakpoints(self):
        debugger = Debugger("print(1)\nprint(2)", breakpoints=(1,))
        output = io.StringIO()
        with patch("builtins.input", side_effect=["b 2", "b 99", "breaks", "d 1", "h", "c"]), \
                contextlib.redirect_stderr(output):
            debugger(Token("NAME", "print", 1, 1), "PRINT", Environment(), 0, 1, 0)
        self.assertEqual(debugger.breakpoints, {2})
        self.assertIn("1, 2", output.getvalue())
        self.assertIn("linha válida", output.getvalue())

    def test_repl_state_reset_and_errors(self):
        output = io.StringIO()
        lines = [":help", "let x = 4", "print(x + 1)", "print(missing)",
                 ":reset", "print(42)", ":quit"]
        with patch("builtins.input", side_effect=lines), contextlib.redirect_stdout(output):
            interact(typed=True)
        text = output.getvalue()
        self.assertIn("5\n", text)
        self.assertIn("Erro:", text)
        self.assertIn("Estado limpo", text)
        self.assertIn("42\n", text)

    def test_terminal_debugger_inspection(self):
        env = Environment()
        env.declare("x", 4, "int")
        debugger = Debugger("print(x)", breakpoints=(1,))
        output = io.StringIO()
        with patch("builtins.input", side_effect=["vars", "p x", "p missing", "c"]), contextlib.redirect_stderr(output):
            debugger(Token("NAME", "print", 1, 1), "PRINT", env, 0, 1, 0)
        self.assertFalse(debugger.stepping)
        self.assertIn("x = 4", output.getvalue())
        self.assertIn("Variável não definida", output.getvalue())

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

    def test_lsp_session_completion_rename_and_close(self):
        with tempfile.TemporaryDirectory() as directory:
            uri = (Path(directory) / "main.mini").as_uri()
            source = "let value: int = 1\nprint(value)\n"
            document = {"uri": uri}
            position = {"line": 1, "character": 7}
            messages = [
                {"id": 1, "method": "initialize"},
                {"method": "textDocument/didOpen", "params": {"textDocument": {**document, "text": source}}},
                {"id": 2, "method": "textDocument/completion", "params": {"textDocument": document, "position": position}},
                {"id": 3, "method": "textDocument/rename", "params": {"textDocument": document, "position": position, "newName": "other"}},
                {"method": "textDocument/didClose", "params": {"textDocument": document}},
                {"method": "exit"},
            ]
            with patch.object(lsp, "receive", side_effect=messages), patch.object(lsp, "send") as send:
                lsp.serve()
            responses = {call.args[0]["id"]: call.args[0] for call in send.call_args_list if "id" in call.args[0]}
            self.assertIn("value", [item["label"] for item in responses[2]["result"]])
            key = lsp.path_for(uri).resolve().as_uri()
            self.assertEqual(len(responses[3]["result"]["changes"][key]), 2)
