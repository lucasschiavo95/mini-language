import json
import random
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy import Policy
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.bytecode import load
from mini_runtime.tooling.runner import prepare


class AdversarialTests(unittest.TestCase):
    def test_generated_invalid_control_flow(self):
        rng = random.Random(20261222)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "generated.mbc"
            for _ in range(100):
                instructions = rng.choice((
                    [["JUMP", -rng.randint(1, 100)]],
                    [["PUSH", True], ["JUMP_IF_FALSE", rng.randint(4, 100)]],
                    [["UNWIND", rng.randint(1, 100)]],
                    [["POP"]],
                ))
                path.write_text(json.dumps({
                    "format": "Mini", "version": 3,
                    "code": {"instructions": instructions, "locations": [None] * len(instructions)},
                }), encoding="utf-8")
                with self.subTest(instructions=instructions), self.assertRaises(ValueError):
                    load(path)

    def test_invalid_bytecode_is_rejected(self):
        cases = [
            [["PUSH", 1], ["JUMP", -1]],
            [["PUSH", True], ["JUMP_IF_FALSE", 3], ["PUSH", 1]],
            [["LIST", 10**20]],
            [["UNWIND", 10**20]],
            [["CALL", "print", -1]],
            [["PUSH", {"unexpected": "object"}]],
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.mbc"
            for instructions in cases:
                with self.subTest(instructions=instructions):
                    path.write_text(json.dumps({
                        "format": "Mini", "version": 3,
                        "code": {"instructions": instructions, "locations": [None] * len(instructions)},
                    }), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load(path)

    def test_policy_rejects_parent_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            allowed = root / "allowed"
            allowed.mkdir()
            policy = Policy(read=(str(allowed),), write=(str(allowed),))
            self.assertEqual(policy.path(allowed / "ok", "read"), (allowed / "ok").resolve())
            for mode in ("read", "write"):
                with self.assertRaises(ValueError):
                    policy.path(allowed / ".." / "outside", mode)

    def test_limits_apply_to_text_helpers(self):
        limits = Limits(max_collection_items=2, max_string_length=8)
        code = prepare('print(is_ok(split_text("a,b,c", ",")))', ".", typed=True)
        import contextlib
        import io
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            execute(code, limits=limits)
        self.assertEqual(output.getvalue().strip(), "false")
        code = prepare('print(join_text(["12345", "6789"], ","))', ".", typed=True)
        with self.assertRaisesRegex(ValueError, "Limite"):
            execute(code, limits=limits)
