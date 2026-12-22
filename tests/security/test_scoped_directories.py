import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mini_runtime.runtime.files.directories import exists_scoped, list_scoped, make_scoped
from mini_runtime.runtime.policy.capabilities import Policy


class ScopedDirectoryTests(unittest.TestCase):
    def test_rejects_unscoped_and_ambiguous_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            allowed = root / "allowed"
            allowed.mkdir()
            for target in (root / "outside", allowed / ".." / "outside", Path("relative")):
                with self.subTest(target=target), self.assertRaises(ValueError):
                    make_scoped(target, (allowed,))
            with self.assertRaises(ValueError):
                list_scoped(Path("relative"))
            with self.assertRaises(ValueError):
                exists_scoped(allowed / ".." / "outside")
            self.assertFalse((root / "outside").exists())

    def test_create_list_and_query(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            policy = Policy(read=(directory,), write=(directory,))
            target = policy.path(root / "a" / "b", "write")
            make_scoped(target, policy.write)
            make_scoped(target, policy.write)
            self.assertEqual(list_scoped(target), [])
            (target / "ação.txt").write_text("ok", encoding="utf-8")
            self.assertEqual(list_scoped(target), ["ação.txt"])
            self.assertTrue(exists_scoped(target))
            self.assertFalse(exists_scoped(target, regular=True))
            self.assertTrue(exists_scoped(target / "ação.txt", regular=True))
            self.assertFalse(exists_scoped(target / "missing"))

    @unittest.skipUnless(os.name == "posix", "requer links POSIX")
    def test_substitution_cannot_list_or_create_outside(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            allowed, outside = root / "allowed", root / "outside"
            allowed.mkdir()
            outside.mkdir()
            child = allowed / "child"
            child.mkdir()
            policy = Policy(read=(str(allowed),), write=(str(allowed),))
            read = policy.path(child, "read")
            write = policy.path(child / "new", "write")
            child.rmdir()
            child.symlink_to(outside, target_is_directory=True)
            with self.assertRaises((OSError, ValueError)):
                list_scoped(read)
            with self.assertRaises((OSError, ValueError)):
                make_scoped(write, policy.write)
            self.assertFalse((outside / "new").exists())

    @unittest.skipUnless(os.name == "nt", "requer handles Windows")
    def test_rejected_directory_never_creates_child(self):
        from mini_runtime.runtime.files import windows_directories
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            child = root / "child"
            child.mkdir()
            original = windows_directories._relative

            def reject(kernel, nt, parent, name, *args, **kwargs):
                if name == "child":
                    raise ValueError("junction simulada")
                return original(kernel, nt, parent, name, *args, **kwargs)

            with patch.object(windows_directories, "_relative", reject):
                with self.assertRaises(ValueError):
                    make_scoped(child / "new", (str(root),))
            self.assertFalse((child / "new").exists())
