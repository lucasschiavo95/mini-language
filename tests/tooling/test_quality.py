"""Reproducible generative tests and runtime regression tests."""
import contextlib
import io
import random
import unittest

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


def capture(code, **options):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        execute(code, **options)
    return output.getvalue()


def expression(rng, depth):
    if not depth or rng.random() < 0.3:
        n = rng.randrange(0, 20)
        return str(n), n
    left, a = expression(rng, depth - 1)
    right, b = expression(rng, depth - 1)
    op = rng.choice(("+", "-", "*"))
    value = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b}[op]()
    return f"({left} {op} {right})", value


class QualityTests(unittest.TestCase):
    def test_generated_arithmetic_and_optimizer(self):
        rng = random.Random(20261217)
        cases = [expression(rng, 4) for _ in range(250)]
        source = "\n".join(f"print({expr})" for expr, _ in cases)
        expected = "".join(f"{value}\n" for _, value in cases)
        for optimize in (False, True):
            self.assertEqual(capture(prepare(source, ".", typed=True, optimize=optimize)), expected)

    def test_generated_invalid_syntax(self):
        rng = random.Random(719)
        tokens = ["let", "fn", "return", "{", "}", "(", ")", "[", "]", ":", ",", "=", "+", "1", "x", "true"]
        for _ in range(300):
            source = " ".join(rng.choices(tokens, k=rng.randrange(1, 15)))
            try:
                parse_source(source)
            except ValueError:
                pass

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

    def test_limits_apply_to_range_and_total_work(self):
        with self.assertRaisesRegex(ValueError, "range excede"):
            execute(prepare("print(range(4))", ".", typed=True), limits=Limits(max_range=3))
        source = 'fn f(x: int) -> int { return x + 1 }; let t = spawn("f", 2); print(join_task(t))'
        with self.assertRaisesRegex(ValueError, "Limite de instruções"):
            execute(prepare(source, ".", typed=True), limits=Limits(max_steps=12))
        self.assertEqual(capture(prepare(source, ".", typed=True), limits=Limits(max_steps=100)), "3\n")

    def test_task_shutdown(self):
        from mini_runtime.runtime.limits import Budget
        from mini_runtime.runtime.tasks import Task
        from threading import Event

        started = Event()
        budget = Budget(Limits(max_tasks=1))

        def work(cancel):
            started.set()
            cancel.wait(2)
            return 1

        task = Task("int", work, budget)
        self.assertTrue(started.wait(2))
        with self.assertRaisesRegex(ValueError, "tarefas simultâneas"):
            Task("int", work, budget)
        budget.close()
        self.assertTrue(task.event.is_set())
        self.assertTrue(task.future.done())
        with self.assertRaisesRegex(ValueError, "cancelada"):
            task.join()

    def test_partial_type_unification(self):
        from mini_runtime.semantics.typesystem import merge_types
        self.assertEqual(merge_types("dict[string, ?]", "dict[?, int]"), "dict[string, int]")
        self.assertIsNone(merge_types("list[int]", "list[string]"))

    def test_depth_and_invalid_limits(self):
        source = "fn f(n: int) -> int { if n == 0 { return 0 }; return f(n - 1) }; print(f(8))"
        with self.assertRaisesRegex(ValueError, "Limite de chamadas"):
            execute(prepare(source, ".", typed=True), limits=Limits(max_depth=3))
        for options in ({"max_steps": 0}, {"max_depth": 201}, {"max_tasks": 0},
                        {"max_workers": 0}, {"max_range": 0}, {"shutdown_timeout": -1}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                Limits(**options)


if __name__ == "__main__":
    unittest.main()
