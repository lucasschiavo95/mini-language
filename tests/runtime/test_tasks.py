"""Tasks, parallel maps and cancellation."""
import time
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.runtime.runtime_tasks import TaskRuntime
from mini_runtime.runtime.tasks import Task
from mini_runtime.tooling.runner import prepare
from tests.support import compile_typed, output


class TaskTests(unittest.TestCase):
    def test_printed_task_shows_its_type(self):
        source = 'fn f(n: int) -> int { return n }; let t = spawn("f", 1); print(t); print([t]); print(join_task(t))'
        self.assertEqual(output(compile_typed(source)), ["Task[int]", "[Task[int]]", "1"])

    def test_tasks(self):
        source = ('fn dobro(x: int) -> int { return x * 2 }; '
                  'let tarefa: Task[int] = spawn("dobro", 21); print(join_task(tarefa))')
        self.assertEqual(output(compile_typed(source)), ["42"])
        task = Task("int", lambda event: event.wait(5))
        self.assertTrue(task.cancel())
        with self.assertRaisesRegex(ValueError, "cancelada"):
            task.join()

    def test_task_shutdown(self):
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

    def test_parallel_map_cancels_running_work_on_error(self):
        budget = Budget(Limits(max_workers=2))
        runtime = TaskRuntime(None, {"work": SimpleNamespace(params=[1])}, {}, {}, [], budget, 0, None)
        stopped = []
        started = Event()

        def invoke(target, item, token, snapshot, cancellation):
            if item == 0:
                if not started.wait(2):
                    raise AssertionError("Worker não iniciou")
                raise ValueError("falha")
            started.set()
            deadline = time.monotonic() + 3
            while not cancellation.is_set() and time.monotonic() < deadline:
                time.sleep(0.01)
            stopped.append(cancellation.is_set())
            return item

        with patch.object(runtime, "_invoke", invoke):
            with self.assertRaisesRegex(ValueError, "falha"):
                runtime.parallel_map(["work", [0, 1, 2]], None)
        self.assertTrue(stopped)
        self.assertTrue(all(stopped))

    def test_parallel_map_preserves_order(self):
        budget = Budget(Limits(max_workers=2))
        runtime = TaskRuntime(None, {"work": SimpleNamespace(params=[1])}, {}, {}, [], budget, 0, None)
        with patch.object(runtime, "_invoke", side_effect=lambda target, item, *args: item * 2):
            self.assertEqual(runtime.parallel_map(["work", [3, 1, 2]], None), [6, 2, 4])

    def test_cancel_running_task_releases_slot(self):
        budget = Budget(Limits(max_tasks=1))
        started = Event()

        def work(cancel):
            started.set()
            if not cancel.wait(3):
                raise ValueError("cancelamento não recebido")
            return 42

        task = Task("int", work, budget)
        self.assertTrue(started.wait(3))
        self.assertTrue(task.cancel())
        with self.assertRaisesRegex(ValueError, "cancelada"):
            task.future.result(timeout=3)
        budget.close()
        self.assertFalse(task.cancel())
        self.assertTrue(budget.slots.acquire(timeout=3))
        budget.slots.release()

    def test_parallel_map_copies_mutable_arguments(self):
        source = """
fn mutate(xs: list[int]) -> int {
    append(xs, 9)
    return len(xs)
}
let xs: list[int] = [1]
print(parallel_map("mutate", [xs, xs]))
print(xs)
"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["[2, 2]", "[1]"])
