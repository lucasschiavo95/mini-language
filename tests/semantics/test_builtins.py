"""Catalog, signatures and argument errors of builtins."""
import unittest

from mini_runtime.runtime.builtin_runtime import builtin_call
from mini_runtime.semantics.builtin_catalog import COMPARE, COPY, CORE_ARITIES, FORMAT, FUNCTIONAL, JSON_READ, JSON_VALUE
from mini_runtime.semantics.builtin_signatures import builtin_type
from mini_runtime.semantics.typesystem import AUTOMATION, BUILTINS, SCRIPT_NAMES


class BuiltinTests(unittest.TestCase):
    def test_builtin_catalog_covers_core(self):
        special = {"spawn", "parallel_map", "join_task", "cancel_task"}
        self.assertEqual(set(CORE_ARITIES) - {FORMAT, COMPARE, JSON_READ, JSON_VALUE}, BUILTINS - AUTOMATION - SCRIPT_NAMES - special - set(FUNCTIONAL) - {COPY})
        for name, arity in CORE_ARITIES.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    builtin_type(name, ["int"] * (arity + 1))
                with self.assertRaises(ValueError):
                    builtin_call(name, [1] * (arity + 1))

    def test_untyped_calls_report_mini_errors(self):
        for name in sorted(SCRIPT_NAMES - {"append"}):
            for values in ([], [3], [3, 4], [None, ["a"], 1]):
                with self.subTest(name=name, values=values):
                    try:
                        builtin_call(name, values)
                    except ValueError as error:
                        self.assertNotIn("unpack", str(error))
