import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class BackupIntegrationTests(unittest.TestCase):
    def test_backup_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, target = root / "entrada", root / "saida"
            source.mkdir()
            target.mkdir()
            (source / "ação.txt").write_text("novo", encoding="utf-8")
            (source / "existente.txt").write_text("origem", encoding="utf-8")
            (target / "existente.txt").write_text("preservado", encoding="utf-8")
            (source / "ignorar.csv").write_text("x", encoding="utf-8")
            policy = root / "policy.json"
            policy.write_text(json.dumps({"read": [str(source), str(target)], "write": [str(target)]}),
                              encoding="utf-8")
            result = subprocess.run([sys.executable, str(ROOT / "mini.py"), "--policy", str(policy),
                                     "run", str(ROOT / "examples/automacao/backup.mini"),
                                     "--", str(source), str(target)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((target / "ação.txt").read_text(encoding="utf-8"), "novo")
            self.assertEqual((target / "existente.txt").read_text(encoding="utf-8"), "preservado")
            self.assertFalse((target / "ignorar.csv").exists())
