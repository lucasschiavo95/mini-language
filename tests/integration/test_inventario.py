import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class InventoryIntegrationTests(unittest.TestCase):
    def test_inventory_respects_permissions_and_skips_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "entrada"
            source.mkdir()
            (source / "ação.txt").write_text("a", encoding="utf-8")
            (source / "b.txt").write_text("b", encoding="utf-8")
            (source / "pasta").mkdir()
            target = root / "inventario.txt"
            policy = root / "policy.json"
            policy.write_text(json.dumps({"read": [str(source)], "write": [str(target)]}), encoding="utf-8")
            command = [sys.executable, str(ROOT / "mini.py")]
            script = str(ROOT / "examples/integracao/inventario.mini")
            denied = subprocess.run([*command, "run", script, "--", str(source), str(target)], capture_output=True, text=True)
            self.assertNotEqual(denied.returncode, 0)
            self.assertFalse(target.exists())
            result = subprocess.run([*command, "--policy", str(policy), "run", script, "--", str(source), str(target)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(set(target.read_text(encoding="utf-8").splitlines()), {"ação.txt", "b.txt"})
