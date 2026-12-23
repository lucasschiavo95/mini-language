"""The short paths of the VM give the same results and errors as the general ones."""
import unittest
from unittest.mock import patch

from mini_runtime.bytecode.format import decode_function
from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.runtime.operations import BINARY, direct, execute_binary
from mini_runtime.runtime.vm import execute
from tests.support import compile_typed, output, run

MAX = 2**63 - 1
VALUES = [0, 1, -1, 3, -7, 255, 256, 2**62, MAX, -MAX, -MAX - 1, 0.0, -0.0, 1.5, -2.5, 1e308, 5e-324, "", "ab", "é", True, []]


class DirectOperationTests(unittest.TestCase):
    def test_direct_results_match_the_general_path(self):
        found = 0
        for op in BINARY:
            for left in VALUES:
                for right in VALUES:
                    result = direct(op, [left, right], MAX, 100)
                    if result is not None:
                        found += 1
                        with self.subTest(op=op, left=left, right=right):
                            self.assertEqual(repr(result), repr(execute_binary(op, left, right)))
        self.assertGreater(found, 500)

    def test_direct_leaves_what_needs_an_error_to_the_general_path(self):
        for op, left, right in (("ADD", MAX, 1), ("MUL", 2**62, 2), ("SUB", -MAX, 2), ("MUL", 1e308, 10.0), ("MOD", 1, 0),
                                ("MOD", 1.0, 0.0), ("ADD", 1, 1.0), ("ADD", "a", 1), ("DIV", 1, 0), ("LT", True, False), ("ADD", "a" * 60, "b" * 60)):
            with self.subTest(op=op, left=left, right=right):
                self.assertIsNone(direct(op, [left, right], MAX, 100))

    def test_limits_apply_to_direct_results(self):
        for source, limits, message in (
                ("let a = 200; print(a + 100)", Limits(max_int_bits=8), "Linha 1, coluna 20: Limite de tamanho de inteiro"),
                ("let a = 1; print(300)", Limits(max_int_bits=8), "coluna 18: Limite de tamanho de inteiro"),
                (f"let a = {MAX}; print(a + 1)", None, "fora do intervalo de 64 bits"),
                ('let a = "abc"; print(a + a)', Limits(max_string_length=5), "Limite de tamanho de string"),
                ("while true { }", Limits(max_steps=50), "Limite de instruções")):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                output(compile_typed(source), limits)
        self.assertEqual(run(f"print(-{MAX} - 1); print(7 % -3); print(-7.5 % 2.0)"), [str(-MAX - 1), "-2", "0.5"])

    def test_every_instruction_counts(self):
        code = compile_typed("let i = 0; while i < 10 { i += 1 }")
        steps = []
        for local in (True, False):
            budget = Budget(Limits(), local=local)
            execute(code, budget=budget)
            steps.append(budget.steps)
        self.assertEqual(steps[0], steps[1])
        self.assertGreater(steps[0], 100)

    def test_a_scalar_like_another_of_the_collection_needs_no_search(self):
        source = 'let xs: list[int] = [1]; append(xs, 2); xs[0] = 5; insert(xs, 0, 4); let d = {"a": 1}; d["a"] = 2; print(xs); print(d)'
        code = compile_typed(source)
        with patch("mini_runtime.runtime.collections_ops.validate_update", side_effect=AssertionError):
            self.assertEqual(output(code), ["[4, 5, 2]", "{'a': 2}"])
        for change in ('append(b, "x")', 'b[0] = "x"', 'insert(b, 0, "x")'):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "lista exige"):
                run(f"let xs: list[int] = [1, 2]; let b = xs; {change}")

    def test_the_error_shows_the_types_of_a_mixed_list(self):
        with self.assertRaisesRegex(ValueError, r"'a' exige list\[int\], recebeu lista com elementos int e string$"):
            run('let a: list[int] = [1, "x", 2]')

    def test_bytecode_with_a_repeated_parameter_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Parâmetros inválidos"):
            decode_function({"params": [["a", None], ["a", None]], "result": None, "code": {"instructions": [], "locations": []}})


if __name__ == "__main__":
    unittest.main()
