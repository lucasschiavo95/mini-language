"""Type unification and annotations."""
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.semantics.checker import check


class TypeTests(unittest.TestCase):
    def test_partial_type_unification(self):
        from mini_runtime.semantics.typesystem import merge_types
        self.assertEqual(merge_types("dict[string, ?]", "dict[?, int]"), "dict[string, int]")
        self.assertIsNone(merge_types("list[int]", "list[string]"))

    def test_invalid_dictionary_key_annotation(self):
        for key in ("float", "list[int]", "Option[string]"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(parse_source(f"let d: dict[{key}, int] = {{}}"))
