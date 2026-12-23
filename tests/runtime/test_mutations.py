"""Collection updates through aliases, cycles and rollback."""
import unittest
from unittest.mock import patch

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.collections_ops import set_index
from mini_runtime.runtime.vm import execute


class MutationTests(unittest.TestCase):
    def test_nested_alias_constraint_and_rollback(self):
        state = {}
        source = 'let xs: list[list[int]] = [[1]]; let alias = xs[0]; append(alias, "bad")'
        with self.assertRaisesRegex(ValueError, "lista exige"):
            execute(Compiler().program(parse_source(source)), state=state)
        self.assertEqual(state["globals"].values["xs"], [[1]])

    def test_indirect_cycle_is_rolled_back(self):
        state = {}
        source = 'let xs = []; let ys = [xs]; append(xs, ys)'
        with self.assertRaisesRegex(ValueError, "cíclicas"):
            execute(Compiler().program(parse_source(source)), state=state)
        self.assertEqual(state["globals"].values["xs"], [])

    def test_valid_shared_collection(self):
        state = {}
        source = 'let xs: list[list[int]] = [[1]]; let item = [2]; xs[0] = item; append(item, 3)'
        execute(Compiler().program(parse_source(source)), state=state)
        self.assertEqual(state["globals"].values["xs"], [[2, 3]])

    def test_rejected_dictionary_updates_restore_and_raise(self):
        for key in ("existing", "new"):
            with self.subTest(key=key):
                target = {"existing": 1}
                stack = [target, key, [2]]
                with patch("mini_runtime.runtime.collections_ops.validate_update",
                           side_effect=ValueError("limite")):
                    with self.assertRaisesRegex(ValueError, "limite"):
                        set_index((), stack, [], 10)
                self.assertEqual(target, {"existing": 1})

    def test_alias_in_caller_frame_is_checked(self):
        source = 'fn bad(x) { append(x, "oops") }; fn outer() { let xs: list[int] = [1]; bad(xs) }; outer()'
        with self.assertRaisesRegex(ValueError, "exige list"):
            execute(Compiler().program(parse_source(source)))

    def test_nested_record_field_is_checked(self):
        source = 'struct Box { items: list[int] }; let b = Box([1]); let alias = b.items; append(alias, "oops")'
        with self.assertRaisesRegex(ValueError, "exige list"):
            execute(Compiler().program(parse_source(source)))

    def test_cycle_rejected_and_mutation_rolled_back(self):
        state = {}
        with self.assertRaisesRegex(ValueError, "cíclicas"):
            execute(Compiler().program(parse_source("let xs = []; append(xs, xs)")), state=state)
        self.assertEqual(state["globals"].values["xs"], [])

    def test_nested_alias_incremental_validation(self):
        source = 'struct Box { items: list[int] }; let b = Box([1]); let x = b.items; append(x, "bad")'
        with self.assertRaisesRegex(ValueError, "exige list"):
            execute(Compiler().program(parse_source(source)))
