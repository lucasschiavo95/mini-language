import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import mini_build


class ReleaseArtifactTests(unittest.TestCase):
    def test_tag_and_checksums(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            command = [sys.executable, "-m", "tools.build_release", "--output", str(root), "--tag"]
            wrong = subprocess.run([*command, "v0.0.0"], capture_output=True, text=True)
            self.assertNotEqual(wrong.returncode, 0)
            self.assertEqual(list(root.iterdir()), [])
            subprocess.run([*command, f"v{mini_build.VERSION}"], check=True)
            lines = (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            for line in lines:
                digest, name = line.split("  ", 1)
                self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), digest)
