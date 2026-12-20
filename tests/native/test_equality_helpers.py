import unittest

from mini_runtime.tooling.native import ctype, unbox
from mini_runtime.tooling.native_equality import EqualityHelpers


class EqualityHelperTests(unittest.TestCase):
    def test_nested_types_generate_helpers(self):
        helpers = EqualityHelpers({"Point": {"x": "int", "label": "string"}}, ctype, unbox)
        for kind in ("list[Point]", "dict[string, list[int]]", "Option[int]", "Result[int, string]", "Frozen[list[int]]"):
            self.assertIn("mini_equal_", helpers.compare(kind, "a", "b", "NULL"))
        code = "\n".join(helpers.emit())
        for fragment in ("dict_find", "strcmp", "f_x", "f_label", "invalid variant", "cyclic comparison"):
            self.assertIn(fragment, code)

    def test_incomplete_and_unknown_types_fail(self):
        helpers = EqualityHelpers({}, ctype, unbox)
        with self.assertRaises(ValueError):
            helpers.compare("?", "a", "b", "NULL")
        helpers.compare("Unknown", "a", "b", "NULL")
        with self.assertRaises(ValueError):
            helpers.emit()
