import unittest

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.vm import execute


class ComplexUpdateTests(unittest.TestCase):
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
