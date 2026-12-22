import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from mini_runtime.runtime.builtin_runtime import builtin_call
from mini_runtime.runtime.files.atomic import replace_file, write_atomic
from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.runtime.policy.capabilities import Policy


class FileReplacementTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    @unittest.skipUnless(os.name == "posix", "requer permissões POSIX")
    def test_permissions(self):
        previous = os.umask(0o027)
        self.addCleanup(os.umask, previous)
        for restricted in (False, True):
            for mode in (0o644, 0o600, 0o755, None):
                with self.subTest(restricted=restricted, mode=mode):
                    target = self.root / f"{restricted}-{mode}"
                    if mode is not None:
                        target.write_text("antes", encoding="utf-8")
                        target.chmod(mode)
                    write_atomic(target, "depois", restricted=restricted)
                    self.assertEqual(target.read_text(encoding="utf-8"), "depois")
                    self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640 if mode is None else mode)

    def test_failure_keeps_file_and_removes_temporary(self):
        target = self.root / "dados.txt"
        target.write_text("antes", encoding="utf-8")
        with patch("mini_runtime.runtime.files.atomic.os.replace", side_effect=OSError("falha")):
            with self.assertRaises(OSError):
                replace_file(target, b"depois")
        self.assertEqual(target.read_text(encoding="utf-8"), "antes")
        self.assertEqual(list(self.root.iterdir()), [target])

    def link(self, name, target):
        path = self.root / name
        try:
            path.symlink_to(target)
        except OSError as error:
            self.skipTest(f"Link simbólico indisponível: {error}")
        return path

    def test_link_keeps_pointing_to_the_file(self):
        target = self.root / "dados.txt"
        target.write_text("antes", encoding="utf-8")
        link = self.link("link.txt", target)
        replace_file(link, b"depois")
        self.assertTrue(link.is_symlink())
        self.assertEqual(target.read_text(encoding="utf-8"), "depois")

    def test_links_in_a_cycle_are_reported(self):
        link = self.link("ciclo", self.root / "ciclo")
        policy = Policy(read=(str(self.root),), write=(str(self.root),))
        context = {"_budget": Budget(Limits(policy=policy))}
        self.assertEqual(builtin_call("try_read_text", [str(link)], context).tag, "Err")

    def test_line_endings_are_preserved(self):
        for policy in (None, Policy(write=(str(self.root),))):
            target = self.root / "linhas.txt"
            context = {"_budget": Budget(Limits(policy=policy))}
            builtin_call("write_text", [str(target), "a\nb\r\n"], context)
            self.assertEqual(target.read_bytes(), b"a\nb\r\n")
