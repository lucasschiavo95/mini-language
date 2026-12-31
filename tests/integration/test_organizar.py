"""The example that sorts the files of a folder, with a policy and compiled to C."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.native.generator import build, emit_c

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples/automacao/organizar.mini"
FILES = {"a.txt": "1", "b.PDF": "2", "sem": "3", "ação.txt": "4", "txt/a.txt": "antigo"}


class OrganizeTests(unittest.TestCase):
    def check_folder(self, command):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory).resolve() / "baixados"
            (folder / "txt").mkdir(parents=True)
            for name, text in FILES.items():
                (folder / name).write_text(text, encoding="utf-8")
            result = subprocess.run([*command(folder), str(folder)], capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
            self.assertEqual((result.returncode, result.stdout.strip()), (0, "Arquivos movidos: 3"), result.stderr)
            self.assertIn("O destino já existe", result.stderr)
            found = {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8") for path in folder.rglob("*") if path.is_file()}
            self.assertEqual(found, {"a.txt": "1", "txt/a.txt": "antigo", "pdf/b.PDF": "2", "outros/sem": "3", "txt/ação.txt": "4"})

    def test_with_a_policy(self):
        def command(folder):
            policy = folder.parent / "politica.json"
            policy.write_text(json.dumps({"read": [str(folder)], "write": [str(folder)]}), encoding="utf-8")
            return [sys.executable, str(ROOT / "mini.py"), "--policy", str(policy), "run", str(EXAMPLE), "--"]
        self.check_folder(command)

    @unittest.skipUnless(any(shutil.which(name) for name in ("clang", "gcc", "cc", "cl")), "compilador C indisponível")
    def test_native(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "organizar.exe"
            build(emit_c(parse_source(EXAMPLE.read_text(encoding="utf-8"))), executable)
            self.check_folder(lambda folder: [str(executable)])


if __name__ == "__main__":
    unittest.main()
