"""Isolated Mini task execution and parallel mapping."""
from copy import deepcopy
from threading import Event

from mini_runtime.frontend.compiler import Code
from mini_runtime.lazy import LazyModule
from mini_runtime.runtime.tasks import Task
from mini_runtime.semantics.typesystem import bind_type, complete_bindings, substitute, value_type

concurrency = LazyModule("concurrent.futures")


class _CombinedCancellation:
    def __init__(self, parent):
        self.parent = parent
        self.local = Event()

    def is_set(self):
        return self.local.is_set() or bool(self.parent and self.parent.is_set())

    def cancel(self):
        self.local.set()


class TaskRuntime:
    def __init__(self, globals_, functions, structures, externals, argv, budget, depth, cancel_event):
        self.state = {"globals": globals_, "functions": functions, "structures": structures,
                      "externals": externals, "argv": argv}
        self.budget = budget
        self.depth = depth
        self.cancel_event = cancel_event

    def _invoke(self, target, value, token, snapshot, cancel_event):
        from mini_runtime.runtime.vm import execute

        fragment = Code()
        fragment.extend([("PUSH", value), ("CALL", target, 1), ("DECLARE", "$result", None)])
        fragment.locations.extend([token] * 3)
        execute(fragment, state=snapshot, budget=self.budget,
                task_depth=self.depth + 1, cancel_event=cancel_event)
        return snapshot["globals"].values["$result"]

    def _function(self, action, name):
        function = self.state["functions"].get(name)
        if function is None or len(function.params) != 1:
            raise ValueError(f"{action} exige função Mini com um parâmetro")
        return function

    def _snapshot(self, value):
        """Copy the globals and the argument so a task cannot change the caller's data."""
        globals_, value = deepcopy((self.state["globals"], value))
        shared = {name: dict(self.state[name]) for name in ("functions", "structures", "externals")}
        return {**shared, "globals": globals_, "argv": list(self.state["argv"])}, value

    def spawn(self, values, token):
        if len(values) != 2 or type(values[0]) is not str:
            raise ValueError("spawn exige função Mini com um parâmetro")
        target, value = values
        fn = self._function("spawn", target)
        if self.depth >= 2:
            raise ValueError("Limite de profundidade de tarefas atingido")
        bindings = {}
        if fn.params[0][1] and not bind_type(value_type(value), fn.params[0][1], fn.type_params, bindings):
            raise ValueError("Argumento incompatível com a tarefa")
        result_type = substitute(fn.result_type, complete_bindings(fn.type_params, bindings)) or "?"
        snapshot, value = self._snapshot(value)
        self.budget.share()
        return Task(result_type, lambda event: self._invoke(target, value, token, snapshot, event), self.budget)

    def parallel_map(self, values, token):
        if len(values) != 2 or type(values[0]) is not str or type(values[1]) is not list:
            raise ValueError("parallel_map exige nome de função e lista")
        target, items = values
        self._function("parallel_map", target)
        if self.depth >= 2 or len(items) > 256:
            raise ValueError("Limite de paralelismo atingido")
        if not items:
            return []

        cancellation = _CombinedCancellation(self.cancel_event)

        def worker(item):
            if cancellation.is_set():
                raise ValueError("Tarefa cancelada")
            snapshot, argument = self._snapshot(item)
            return self._invoke(target, argument, token, snapshot, cancellation)

        self.budget.share()
        pool = concurrency.ThreadPoolExecutor(max_workers=min(self.budget.limits.max_workers, len(items)))
        try:
            futures = [pool.submit(worker, item) for item in items]
            # Observe results and errors in input order.
            return [future.result() for future in futures]
        except BaseException:
            cancellation.cancel()
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)


def task_action(name, values):
    if len(values) != 1 or not isinstance(values[0], Task):
        raise ValueError(f"{name} exige Task")
    return values[0].join() if name == "join_task" else values[0].cancel()
