import unittest
from unittest.mock import patch

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.runtime_values import only_scalars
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

    def test_untouched_collections_do_not_slow_updates(self):
        # Every update used to visit all the elements of the other live collections.
        source = """let outra: dict[string, list[int]] = {}
for i in range(1500) { outra[unwrap(to_string(i))] = [i] }
let xs: list[list[int]] = []
for i in range(1500) { append(xs, [i]); append(outra["7"], i) }
print(len(xs) + len(outra["7"]))"""
        visits = []
        with patch("mini_runtime.runtime.runtime_values.only_scalars",
                   side_effect=lambda values: visits.append(1) or only_scalars(values)):
            self.assertEqual(output(prepare(source, ".", typed=True)), ["3001"])
        self.assertLess(len(visits), 20_000)

    def test_wrong_key_is_rejected_when_value_fits(self):
        # An alias without annotation still has to respect the declared type.
        state = {}
        source = "let d: dict[string, dict[string, int]] = {}; let vazio = {}; d[\"a\"] = vazio; vazio[1] = 2"
        with self.assertRaisesRegex(ValueError, "dicionário exige"):
            execute(Compiler().program(parse_source(source)), state=state)
        self.assertEqual(state["globals"].values["d"], {"a": {}})
