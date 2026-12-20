from types import SimpleNamespace
from threading import Event
import time
import unittest
from unittest.mock import patch

from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.runtime_tasks import TaskRuntime


class TaskCancellationTests(unittest.TestCase):
    def test_parallel_map_cancels_running_work_on_error(self):
        budget = SimpleNamespace(limits=Limits(max_workers=2))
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
        budget = SimpleNamespace(limits=Limits(max_workers=2))
        runtime = TaskRuntime(None, {"work": SimpleNamespace(params=[1])}, {}, {}, [], budget, 0, None)
        with patch.object(runtime, "_invoke", side_effect=lambda target, item, *args: item * 2):
            self.assertEqual(runtime.parallel_map(["work", [3, 1, 2]], None), [6, 2, 4])
