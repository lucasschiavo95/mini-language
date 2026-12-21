"""Isolated Mini task execution and parallel mapping."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event

from mini_runtime.frontend.compiler import Code
from mini_runtime.runtime.tasks import Task
from mini_runtime.semantics.typesystem import bind_type, substitute, value_type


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

    def spawn(self, values, token):
        functions = self.state["functions"]
        if (len(values) != 2 or type(values[0]) is not str or values[0] not in functions
                or len(functions[values[0]].params) != 1):
            raise ValueError("spawn exige função Mini com um parâmetro")
        if self.depth >= 2:
            raise ValueError("Limite de profundidade de tarefas atingido")
        target, value = values
        fn = functions[target]
        bindings = {}
        if fn.params[0][1] and not bind_type(value_type(value), fn.params[0][1], fn.type_params, bindings):
            raise ValueError("Argumento incompatível com a tarefa")
        for variable in fn.type_params:
            bindings.setdefault(variable, "?")
        result_type = substitute(fn.result_type, bindings) or "?"
        snapshot = deepcopy(self.state)
        value = deepcopy(value)
        self.budget.share()
        return Task(result_type, lambda event: self._invoke(target, value, token, snapshot, event), self.budget)

    def parallel_map(self, values, token):
        functions = self.state["functions"]
        if len(values) != 2 or type(values[0]) is not str or type(values[1]) is not list:
            raise ValueError("parallel_map exige nome de função e lista")
        target, items = values
        if target not in functions or len(functions[target].params) != 1:
            raise ValueError("parallel_map exige função Mini com um parâmetro")
        if self.depth >= 2 or len(items) > 256:
            raise ValueError("Limite de paralelismo atingido")
        if not items:
            return []

        cancellation = _CombinedCancellation(self.cancel_event)

        def worker(item):
            if cancellation.is_set():
                raise ValueError("Tarefa cancelada")
            # Copy the argument as well as the globals so workers cannot mutate the caller's data.
            snapshot, argument = deepcopy((self.state, item))
            return self._invoke(target, argument, token, snapshot, cancellation)

        self.budget.share()
        pool = ThreadPoolExecutor(max_workers=min(self.budget.limits.max_workers, len(items)))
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
