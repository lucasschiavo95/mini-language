"""Moving and deleting files, with and without a policy."""
import errno
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mini_runtime.runtime.files import moving
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.policy.denial import MODES
from tests.support import compile_typed, output


class MovingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        for name in ("livre", "livre/sub", "fora"):
            (self.root / name).mkdir()
        for name in ("livre/a", "livre/b", "livre/sub/b", "fora/s"):
            (self.root / name).write_text(name, encoding="utf-8")

    def run_with(self, call, *paths, policy=None):
        """Return what a call with paths of the folder gives, or the error that stops the program."""
        arguments = ", ".join(json.dumps(path if path in ("", ".") else str(self.root / path)) for path in paths)
        try:
            return output(compile_typed(f"print({call}({arguments}))"), Limits(policy=policy))[0]
        except ValueError as error:
            return str(error)

    def files(self):
        return {path.relative_to(self.root).as_posix(): path.read_text(encoding="utf-8") for path in self.root.rglob("*") if path.is_file()}

    def policy(self, read=("livre",), write=("livre",)):
        return Policy(read=tuple(str(self.root / name) for name in read), write=tuple(str(self.root / name) for name in write))

    def test_move_and_delete(self):
        for policy in (None, self.policy()):
            with self.subTest(policy=bool(policy)):
                before = self.files()
                self.assertEqual(self.run_with("move_file", "livre/a", "livre/sub", policy=policy), "Ok(True)")
                self.assertEqual(self.run_with("move_file", "livre/sub/a", "livre/ação 😀", policy=policy), "Ok(True)")
                self.assertEqual(self.files(), {"livre/ação 😀" if name == "livre/a" else name: text for name, text in before.items()})
                self.assertEqual(self.run_with("move_file", "livre/ação 😀", "livre/a", policy=policy), "Ok(True)")
                self.assertEqual(self.files(), before)
                (self.root / "livre/c").write_text("c", encoding="utf-8")
                self.assertEqual(self.run_with("delete_file", "livre/c", policy=policy), "Ok(True)")
                self.assertEqual(self.files(), before)

    def test_failures_change_nothing(self):
        before = self.files()
        for policy in (None, self.policy()):
            for call, paths, message in (
                ("move_file", ("livre/a", "livre/b"), "O destino já existe"), ("move_file", ("livre/b", "livre/sub"), "O destino já existe"),
                ("move_file", ("livre/sub", "livre/x"), "É uma pasta"), ("move_file", ("livre/nada", "livre/x"), "Err("),
                ("move_file", ("livre/a", "livre/nada/x"), "Err("), ("delete_file", ("livre/sub",), "É uma pasta"),
                ("delete_file", ("livre",), "É uma pasta"), ("delete_file", ("livre/nada",), "Err("), ("delete_file", (".",), "")):
                with self.subTest(policy=bool(policy), call=call, paths=paths):
                    result = self.run_with(call, *paths, policy=policy)
                    self.assertIn(message, result)
                    self.assertNotIn("Ok", result)
                    self.assertEqual(self.files(), before)

    def test_policy(self):
        before = self.files()
        for policy, call, paths, mode in (
            (self.policy(), "delete_file", ("fora/s",), "write"), (self.policy(), "delete_file", ("livre/../fora/s",), "write"),
            (self.policy(), "move_file", ("fora/s", "livre/s"), "read"), (self.policy(), "move_file", ("livre/a", "fora/a"), "write"),
            (self.policy(read=("livre", "fora")), "move_file", ("fora/s", "livre/s"), "write"),
            (self.policy(read=()), "move_file", ("livre/a", "livre/x"), "read"), (self.policy(write=()), "delete_file", ("livre/a",), "write"),
            (Policy(), "delete_file", ("livre/a",), "write")):
            with self.subTest(call=call, paths=paths):
                self.assertIn(f"Permissão de {MODES[mode]} negada", self.run_with(call, *paths, policy=policy))
                self.assertEqual(self.files(), before)

    @unittest.skipUnless(os.name == "posix", "requer links POSIX")
    def test_links(self):
        for name, target in (("livre/elo", "../fora/s"), ("livre/pasta", "../fora")):
            (self.root / name).symlink_to(target)
        before = self.files()
        policy = self.policy()
        self.assertIn("Permissão de escrita negada", self.run_with("delete_file", "livre/pasta/s", policy=policy))
        self.assertIn("Permissão de escrita negada", self.run_with("move_file", "livre/a", "livre/pasta/a", policy=policy))
        for call, paths in (("delete_file", ("livre/elo",)), ("move_file", ("livre/elo", "livre/x")), ("move_file", ("livre/a", "livre/elo"))):
            self.assertIn("Err(", self.run_with(call, *paths, policy=policy))
        self.assertEqual(self.files(), before)
        # Without a policy, only the link moves and disappears.
        self.assertEqual(self.run_with("move_file", "livre/elo", "livre/novo"), "Ok(True)")
        self.assertTrue((self.root / "livre/novo").is_symlink())
        for name in ("livre/novo", "livre/pasta"):
            self.assertEqual(self.run_with("delete_file", name), "Ok(True)")
        self.assertEqual((self.root / "fora/s").read_text(encoding="utf-8"), "fora/s")

    @unittest.skipUnless(os.name == "posix", "requer openat")
    def test_replaced_folder_is_refused(self):
        policy = self.policy()
        inside, target = policy.entry(self.root / "livre/sub/b", "read", "write"), policy.entry(self.root / "livre/a2", "write")
        (self.root / "livre/sub").rename(self.root / "livre/antiga")
        (self.root / "livre/sub").symlink_to(self.root / "fora", target_is_directory=True)
        (self.root / "fora/b").write_text("fora", encoding="utf-8")
        with self.assertRaises((OSError, ValueError)):
            moving.delete_scoped(inside)
        with self.assertRaises((OSError, ValueError)):
            moving.move_scoped(inside, target, policy)
        self.assertEqual((self.root / "fora/b").read_text(encoding="utf-8"), "fora")

    def test_another_disk(self):
        """A rename that the system refuses becomes a copy, which leaves one file whatever happens."""
        refused = OSError(errno.EXDEV, "outro disco")
        rename = "mini_runtime.runtime.files.windows_directories.move_entry" if os.name == "nt" else "os.rename"
        before = self.files()
        moved = {"livre/x" if name == "livre/a" else name: text for name, text in before.items()}
        for policy, place in ((None, "os.rename"), (self.policy(), rename)):
            with self.subTest(policy=bool(policy)), mock.patch(place, side_effect=refused):
                self.assertEqual(self.run_with("move_file", "livre/a", "livre/x", policy=policy), "Ok(True)")
                self.assertEqual(self.files(), moved)
                self.assertEqual(self.run_with("move_file", "livre/x", "livre/a", policy=policy), "Ok(True)")
                self.assertEqual(self.files(), before)
        unlink = os.unlink

        def keep_original(path, **options):
            if os.fspath(path) == str(self.root / "livre/a"):
                raise OSError(errno.EIO, "falha")
            unlink(path, **options)
        with mock.patch("os.rename", side_effect=refused), mock.patch("os.unlink", keep_original):
            self.assertIn("O disco falhou", self.run_with("move_file", "livre/a", "livre/x"))
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
