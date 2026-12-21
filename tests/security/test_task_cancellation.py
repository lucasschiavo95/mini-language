from threading import Event
import unittest

from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.runtime.tasks import Task


class TaskCancellationTests(unittest.TestCase):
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
