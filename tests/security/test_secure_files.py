import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from mini_runtime.runtime.files.secure import open_scoped
from mini_runtime.runtime.io_runtime import copy_file_scoped, read_text_limited, write_text_scoped
from mini_runtime.runtime.policy.capabilities import Policy


class ScopedFileTests(unittest.TestCase):
    def test_resolved_paths_still_require_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            allowed = root / "allowed"
            allowed.mkdir()
            policy = Policy(write=(str(allowed),))
            for path in (root / "outside", allowed / ".." / "outside", Path("relative")):
                with self.assertRaises(ValueError):
                    open_scoped(path, "write", policy, resolved=True)
            self.assertFalse((root / "outside").exists())

    def test_read_write_and_same_file_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            policy = Policy(read=(directory,), write=(directory,))
            file = root / "data.txt"
            write_text_scoped(file, "ação", policy)
            self.assertEqual(read_text_limited(file, 10, policy), "ação")
            with self.assertRaises(ValueError):
                copy_file_scoped(file, file, policy)
            self.assertEqual(file.read_text(encoding="utf-8"), "ação")
            copy_file_scoped(file, root / "copy.txt", policy)
            self.assertEqual((root / "copy.txt").read_text(encoding="utf-8"), "ação")
            write_text_scoped(root / "ação😀.txt", "ok", policy)
            self.assertEqual(read_text_limited(root / "ação😀.txt", 10, policy), "ok")

    @unittest.skipUnless(os.name == "posix" and hasattr(os, "O_NOFOLLOW"), "requer openat")
    def test_substituted_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            allowed, outside = root / "allowed", root / "outside"
            allowed.mkdir()
            outside.mkdir()
            child = allowed / "child"
            child.mkdir()
            (outside / "data").write_text("secret", encoding="utf-8")
            policy = Policy(read=(str(allowed),), write=(str(allowed),))
            original = Policy.path

            def swap(instance, value, mode):
                result = original(instance, value, mode)
                child.rmdir()
                child.symlink_to(outside, target_is_directory=True)
                return result

            with patch.object(Policy, "path", swap):
                with self.assertRaises(OSError):
                    open_scoped(child / "data", "write", policy)
            self.assertEqual((outside / "data").read_text(encoding="utf-8"), "secret")

    @unittest.skipUnless(os.name == "nt", "requer handles do Windows")
    def test_handle_checked_before_truncation(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "data"
            file.write_text("original", encoding="utf-8")
            policy = Policy(write=(directory,))
            with patch("mini_runtime.runtime.files.secure._windows_final_path", return_value=Path(directory).parent / "outside"):
                with self.assertRaises(ValueError):
                    open_scoped(file, "write", policy)
            self.assertEqual(file.read_text(encoding="utf-8"), "original")

    @unittest.skipUnless(os.name == "nt", "requer handles do Windows")
    def test_directory_check_failure_prevents_creation(self):
        from mini_runtime.runtime.files import windows as windows_files
        with tempfile.TemporaryDirectory() as directory:
            child = Path(directory) / "child"
            child.mkdir()
            policy = Policy(write=(directory,))
            original = windows_files._check_reparse
            calls = 0

            def reject_child(kernel, handle):
                nonlocal calls
                calls += 1
                original(kernel, handle)
                if calls == 2:
                    raise ValueError("junction simulada")

            with patch.object(windows_files, "_check_reparse", reject_child):
                with self.assertRaises(ValueError):
                    open_scoped(child / "new.txt", "write", policy)
            self.assertFalse((child / "new.txt").exists())

    @unittest.skipUnless(os.name == "nt", "requer junctions do Windows")
    def test_substituted_directory_cannot_create_outside(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            allowed, outside = root / "allowed", root / "outside"
            allowed.mkdir()
            outside.mkdir()
            child = allowed / "child"
            child.mkdir()
            policy = Policy(write=(str(allowed),))
            original = Policy.path
            created = False

            def swap(instance, value, mode):
                nonlocal created
                result = original(instance, value, mode)
                child.rmdir()
                junction = subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(child), str(outside)],
                                          capture_output=True)
                if junction.returncode:
                    if os.environ.get("MINI_REQUIRE_JUNCTION_TEST") == "1":
                        self.fail("Não foi possível criar junction de teste")
                    self.skipTest("Não foi possível criar junction de teste")
                created = True
                return result

            try:
                with patch.object(Policy, "path", swap):
                    with self.assertRaises((ValueError, OSError)):
                        open_scoped(child / "new.txt", "write", policy)
                self.assertFalse((outside / "new.txt").exists())
            finally:
                if created:
                    os.rmdir(child)
