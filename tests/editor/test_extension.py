from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class EditorExtensionTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requer Node.js")
    def test_extension_with_language_server(self):
        result = subprocess.run(["node", str(Path(__file__).with_name("editor_harness.js")), sys.executable, str(ROOT)],
                                capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "OK"), result.stderr)
