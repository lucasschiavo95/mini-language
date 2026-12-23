import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.native.generator import NativeEmitter


def equality(source=""):
    return NativeEmitter(parse_source(source)).equality


class EqualityHelperTests(unittest.TestCase):
    def test_nested_types_generate_helpers(self):
        helpers = equality("struct Point { x: int, label: string }; struct Box[T] { item: T }")
        for kind in ("list[Point]", "Box[int]", "dict[string, list[int]]", "Option[int]", "Result[int, string]", "Frozen[list[int]]"):
            self.assertIn("mini_equal_", helpers.compare(kind, "a", "b", "NULL"))
        code = "\n".join(helpers.emit())
        for fragment in ("dict_find", "strcmp", "f_x", "f_label", "f_item.i", "invalid variant", "cyclic comparison"):
            self.assertIn(fragment, code)

    def test_unknown_types(self):
        helpers = equality()
        self.assertEqual(helpers.compare("?", "a", "b", "NULL"), "true")
        helpers.compare("Unknown", "a", "b", "NULL")
        with self.assertRaises(ValueError):
            helpers.emit()
