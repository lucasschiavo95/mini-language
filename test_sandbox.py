"""Validate sandbox command construction without requiring Docker."""
import subprocess
import sys
import unittest
from pathlib import Path

from sandbox_run import docker_command, sandbox_flags

ROOT = Path(__file__).resolve().parent


class SandboxTests(unittest.TestCase):
    def test_restricted_command(self):
        cmd = docker_command(ROOT / "sandbox_examples/hello.mini", ["example"])
        self.assertIn("--read-only", cmd)
        self.assertEqual(cmd[cmd.index("--network") + 1], "none")
        self.assertIn("no-new-privileges:true", cmd)
        self.assertIn("type=bind,source=", " ".join(cmd))
        self.assertTrue(any(x.endswith("target=/input,readonly") for x in cmd))
        self.assertEqual(cmd[-2:], ["--", "example"])

    def test_invalid_script(self):
        with self.assertRaises(ValueError):
            docker_command(ROOT / "sandbox_run.py")

    def test_isolated_python_bootstrap(self):
        result = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "sandbox_entry.py"), "--version"],
                                capture_output=True, text=True, timeout=30, check=True)
        self.assertIn("Mini 1.2.0", result.stdout)


if __name__ == "__main__":
    unittest.main()

