import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mini_runtime.runtime.io_runtime import copy_file_scoped, read_text_limited, write_text_scoped
from mini_runtime.runtime.policy import Policy
from mini_runtime.runtime.secure_files import open_scoped


class ScopedFileTests(unittest.TestCase):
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
            with patch("mini_runtime.runtime.secure_files._windows_final_path", return_value=Path(directory).parent / "outside"):
                with self.assertRaises(ValueError):
                    open_scoped(file, "write", policy)
            self.assertEqual(file.read_text(encoding="utf-8"), "original")
