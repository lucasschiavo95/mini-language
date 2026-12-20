import unittest

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare
from tests.tooling.test_toolchain import output


class ScalarUpdateTests(unittest.TestCase):
    def test_indexed_updates(self):
        code = prepare("let xs = range(1500); for n in range(1500) { xs[n] = n + 1 }; print(xs[1499])",
                       ".", typed=True)
        self.assertEqual(output(code), ["1500"])

    def test_nested_alias_and_rollback(self):
        state = {}
        source = 'let xs: list[list[int]] = [[1]]; let alias = xs[0]; alias[0] = "bad"'
        with self.assertRaisesRegex(ValueError, "lista exige"):
            execute(Compiler().program(parse_source(source)), state=state)
        self.assertEqual(state["globals"].values["xs"], [[1]])

    def test_empty_typed_dictionary_and_key(self):
        for assignment in ('d[1] = 2', 'd["a"] = "bad"'):
            state = {}
            with self.subTest(assignment=assignment), self.assertRaisesRegex(ValueError, "dicionário exige"):
                execute(Compiler().program(parse_source("let d: dict[string, int] = {}; " + assignment)), state=state)
            self.assertEqual(state["globals"].values["d"], {})
