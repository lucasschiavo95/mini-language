"""Incremental compilation cache."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mini_runtime.tooling.runner import prepare
from tests.support import output


class CacheTests(unittest.TestCase):
    def test_unwritable_cache_does_not_prevent_compilation(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("mini_runtime.bytecode.cache.write_cached",
                       side_effect=PermissionError("read-only")):
                code = prepare("print(42)", directory, typed=True, cache_dir=Path(directory) / "cache")
            self.assertEqual(output(code), ["42"])

    def test_dependency_invalidation_and_corruption(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "cache"
            module = root / "lib.mini"
            module.write_text("fn f() -> int { return 1 }", encoding="utf-8")
            source = "import lib; print(lib.f())"
            self.assertEqual(output(prepare(source, root, typed=True, cache_dir=cache)), ["1"])
            with patch("mini_runtime.tooling.runner.check", side_effect=AssertionError("cache miss")):
                self.assertEqual(output(prepare(source, root, typed=True, cache_dir=cache)), ["1"])
            module.write_text("fn f() -> int { return 2 }", encoding="utf-8")
            self.assertEqual(output(prepare(source, root, typed=True, cache_dir=cache)), ["2"])
            for path in cache.glob("*.mbc"):
                path.write_text("invalid", encoding="utf-8")
            self.assertEqual(output(prepare(source, root, typed=True, cache_dir=cache)), ["2"])
