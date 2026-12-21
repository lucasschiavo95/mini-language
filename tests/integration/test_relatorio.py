import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ReportIntegrationTests(unittest.TestCase):
    def test_empty_and_unicode_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, target, policy = root / "entrada.txt", root / "saida.txt", root / "policy.json"
            policy.write_text(json.dumps({"read": [str(source)], "write": [str(target)]}), encoding="utf-8")
            for content, expected in (("  \n", ""), ("  João,á  \r\n\n李,20\n", "João | á\n李 | 20")):
                with self.subTest(content=content):
                    source.write_text(content, encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, str(ROOT / "mini.py"), "--policy", str(policy), "run",
                         str(ROOT / "examples/integracao/relatorio.mini"), "--", str(source), str(target)],
                        capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(target.read_text(encoding="utf-8"), expected)

    def test_report_with_scoped_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "entrada.txt"
            target = root / "saida.txt"
            policy = root / "policy.json"
            source.write_text("Ana,10\nBia,20\n", encoding="utf-8")
            policy.write_text(json.dumps({"read": [str(root)], "write": [str(target)]}), encoding="utf-8")
            command = [sys.executable, str(ROOT / "mini.py")]
            script = str(ROOT / "examples/integracao/relatorio.mini")
            denied = subprocess.run([*command, "run", script, "--", str(source), str(target)],
                                    capture_output=True, text=True)
            self.assertNotEqual(denied.returncode, 0)
            self.assertFalse(target.exists())
            result = subprocess.run([*command, "--policy", str(policy), "run", script,
                                     "--", str(source), str(target)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(target.read_text(encoding="utf-8"), "Ana | 10\nBia | 20")
