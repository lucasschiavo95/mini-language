"""Regression tests for shared type rules and safe optimization."""
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.optimizer import fold
from mini_runtime.runtime.builtin_runtime import builtin_call
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.builtin_catalog import CORE_ARITIES
from mini_runtime.semantics.builtin_signatures import builtin_type
from mini_runtime.semantics.checker import check
from mini_runtime.semantics.typesystem import AUTOMATION, BUILTINS, SCRIPT_NAMES
from mini_runtime.tooling.runner import prepare
from tests.tooling.test_toolchain import output


class QualityPriorityTests(unittest.TestCase):
    def test_builtin_catalog_covers_core(self):
        special = {"spawn", "parallel_map", "join_task", "cancel_task"}
        self.assertEqual(set(CORE_ARITIES), BUILTINS - AUTOMATION - SCRIPT_NAMES - special)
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

    def test_invalid_dictionary_key_annotation(self):
        for key in ("float", "list[int]", "Option[string]"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(parse_source(f"let d: dict[{key}, int] = {{}}"))

    def test_unreachable_code_is_removed_after_typecheck(self):
        source = """
fn f() -> int {
    try { return 4; print(99) } finally { print(2) }
    print(88)
}
print(f())
"""
        nodes = parse_source(source)
        check(nodes)
        optimized = fold(nodes)
        self.assertEqual(len(optimized[0].body), 2)
        self.assertEqual(len(optimized[0].body[0].body), 1)
        self.assertEqual(output(prepare(source, ".", typed=True, optimize=True)), ["2", "4"])

    def test_runtime_value_limits(self):
        cases = [
            ('let s = "abcd"; print(s + s)', Limits(max_string_length=6)),
            ("let n = 15; print(n * n)", Limits(max_int_bits=6)),
            ("let xs = [1, 2]; append(xs, 3)", Limits(max_collection_items=2)),
            ('let d = {"a": 1}; d["b"] = 2', Limits(max_collection_items=1)),
        ]
        for source, limits in cases:
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "Limite de tamanho"):
                execute(prepare(source, ".", typed=True), limits=limits)
