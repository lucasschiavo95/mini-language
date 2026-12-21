import unittest

from mini_runtime.runtime.stdlib.data import lexical_path


class PathQueryTests(unittest.TestCase):
    def check(self, cases, windows):
        for text, expected in cases.items():
            with self.subTest(path=text, windows=windows):
                path = lexical_path(text, windows)
                self.assertEqual((path.name, path.stem, path.suffix, path.is_absolute()), expected)

    def test_windows_drives_are_letters(self):
        # These rules must match path_drive_letter in the C backend on every Python version.
        self.check({
            "C:foo.txt": ("foo.txt", "foo", ".txt", False),
            "z:/a": ("a", "a", "", True),
            "C:\\dir\\file.txt": ("file.txt", "file", ".txt", True),
            "1:foo": ("1:foo", "1:foo", "", False),
            "1:/a": ("a", "a", "", False),
            "é:foo": ("é:foo", "é:foo", "", False),
            "::x.txt": ("::x.txt", "::x", ".txt", False),
            "": ("", "", "", False),
            ":": (":", ":", "", False),
            "//server/share/file.csv": ("file.csv", "file", ".csv", True),
        }, True)

    def test_posix_has_no_drives(self):
        self.check({
            "C:foo": ("C:foo", "C:foo", "", False),
            "1:/a": ("a", "a", "", False),
            "/a/b.txt": ("b.txt", "b", ".txt", True),
        }, False)


if __name__ == "__main__":
    unittest.main()
