import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mini_runtime.runtime.files.atomic import write_atomic
from mini_runtime.runtime.policy.capabilities import Policy, check_builtin


class AtomicFileSecurityTests(unittest.TestCase):
    def test_failed_flush_preserves_destination_and_removes_temporary(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            target = root / "data.txt"
            target.write_text("original", encoding="utf-8")
            with patch("mini_runtime.runtime.files.atomic.os.fsync", side_effect=OSError("falha")):
                with self.assertRaises(OSError):
                    write_atomic(target, "novo", restricted=True)
            self.assertEqual(target.read_text(encoding="utf-8"), "original")
            self.assertEqual(list(root.iterdir()), [target])

    def test_concurrent_writes_are_complete(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            target = root / "data.txt"
            values = [str(i) * 10000 for i in range(8)]

            def write(value):
                try:
                    write_atomic(target, value, restricted=True)
                    return True
                except OSError:
                    # Windows can reject replacement while another handle is open.
                    return False

            with ThreadPoolExecutor(max_workers=4) as pool:
                successes = list(pool.map(write, values))
            self.assertTrue(any(successes))
            self.assertIn(target.read_text(encoding="utf-8"), values)
            self.assertEqual(list(root.iterdir()), [target])

    def test_policy_rejects_link_outside_write_root(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            allowed = root / "allowed"
            allowed.mkdir()
            outside = root / "outside.txt"
            outside.write_text("original", encoding="utf-8")
            link = allowed / "link.txt"
            try:
                link.symlink_to(outside)
            except OSError as error:
                self.skipTest(f"Link simbólico indisponível: {error}")
            with self.assertRaises(ValueError):
                check_builtin("write_text_atomic", [str(link), "novo"], Policy(write=(str(allowed),)))
            self.assertEqual(outside.read_text(encoding="utf-8"), "original")

    def test_substituted_directory_cannot_write_outside(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            allowed, outside = root / "allowed", root / "outside"
            child = allowed / "child"
            child.mkdir(parents=True)
            outside.mkdir()
            policy = Policy(write=(str(allowed),))
            resolved = policy.path(child / "data.txt", "write")
            child.rmdir()
            if os.name == "nt":
                result = subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(child), str(outside)],
                                        capture_output=True)
                if result.returncode:
                    if os.environ.get("MINI_REQUIRE_JUNCTION_TEST") == "1":
                        self.fail("Não foi possível criar junction de teste")
                    self.skipTest("Junction indisponível")
            else:
                child.symlink_to(outside, target_is_directory=True)
            try:
                with self.assertRaises((OSError, ValueError)):
                    write_atomic(resolved, "novo", restricted=True)
                self.assertEqual(list(outside.iterdir()), [])
            finally:
                if os.name == "nt":
                    os.rmdir(child)
                else:
                    child.unlink()
