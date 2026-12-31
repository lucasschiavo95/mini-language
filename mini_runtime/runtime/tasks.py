"""Cooperative tasks with isolated Mini environments."""
from threading import BoundedSemaphore, Event, Thread

from mini_runtime.lazy import LazyModule

futures = LazyModule("concurrent.futures")

_SLOTS = BoundedSemaphore(32)


class Task:
    def __init__(self, result_type, work, budget=None):
        slots = budget.slots if budget else _SLOTS
        if not slots.acquire(blocking=False):
            raise ValueError("Limite de tarefas simultâneas atingido")
        self.result_type = result_type
        self.event = Event()
        self.future = futures.Future()
        try:
            if budget:
                budget.register(self)
        except BaseException:
            slots.release()
            raise

        def finish():
            slots.release()
            if budget:
                budget.discard(self)

        def run():
            try:
                result = work(self.event)
                if self.event.is_set():
                    raise ValueError("Tarefa cancelada")
                self.future.set_result(result)
            except SystemExit as stop:
                # exit() ends the program when the caller joins the task.
                self.future.set_exception(stop)
            except BaseException as error:
                self.future.set_exception(ValueError(str(error)))
            finally:
                finish()

        try:
            Thread(target=run, daemon=True, name="mini-task").start()
        except BaseException:
            finish()
            raise

    def __repr__(self):
        return f"Task[{self.result_type}]" if self.result_type else "Task"

    def __deepcopy__(self, memo):
        return self

    def join(self):
        return self.future.result()

    def cancel(self):
        if self.future.done():
            return False
        self.event.set()
        return True
