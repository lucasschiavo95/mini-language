import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.bytecode import load


class CompatibilityTests(unittest.TestCase):
    def test_real_mini_1_2_bytecode(self):
        fixture = Path(__file__).resolve().parents[1] / "fixtures/bytecode/mini-1.2.0.mbc"
        self.assertEqual(json.loads(fixture.read_text(encoding="utf-8"))["version"], 2)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            execute(load(fixture))
        self.assertEqual(output.getvalue().strip(), "42")

    def test_supported_bytecode_versions(self):
        # Minimal synthetic files in the common subset of versions 1–3.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.mbc"
            for version in (1, 2, 3):
                with self.subTest(version=version):
                    path.write_text(json.dumps({
                        "format": "Mini", "version": version,
                        "code": {"instructions": [["PUSH", 42], ["PRINT"]],
                                 "locations": [None, None]},
                    }), encoding="utf-8")
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        execute(load(path))
                    self.assertEqual(output.getvalue().strip(), "42")

    def test_unknown_version_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "future.mbc"
            path.write_text(json.dumps({"format": "Mini", "version": 999}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "versão"):
                load(path)
