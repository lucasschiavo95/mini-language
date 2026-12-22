"""Compare scalar updates with the previous full-graph validation."""
import argparse
import json
import statistics
from time import perf_counter
from unittest.mock import patch

from mini_runtime.runtime import collections_ops, vm_calls
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.runtime_values import Record, Variant, check_type, validate_update
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare



def validate_everything(environments):
    """Previous rule: check the whole live object graph after each update."""
    visited = set()

    def visit(value):
        if type(value) not in (list, dict, Record, Variant) or id(value) in visited:
            return
        visited.add(id(value))
        if type(value) is Variant:
            children = (value.value,)
        elif type(value) is Record:
            children = value.values.values()
        else:
            children = value.values() if type(value) is dict else value
        for child in children:
            visit(child)

    for env in environments:
        while env is not None:
            for value in env.values.values():
                visit(value)
            for name, annotation in env.types.items():
                check_type(name, env.values[name], annotation)
            env = env.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=1500)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--case", choices=("indexed", "nested"), default="indexed")
    args = parser.parse_args()
    if not 1 <= args.size <= 100_000 or not 1 <= args.repeat <= 20:
        parser.error("size deve estar entre 1 e 100000 e repeat entre 1 e 20")
    if args.case == "nested":
        source = f"let xs: list[list[int]] = []; for n in range({args.size}) {{ append(xs, [n]) }}"
        module = vm_calls
    else:
        source = (f"let xs = range({args.size}); for n in range({args.size}) "
                  "{ xs[n] = n + 1 }")
        module = collections_ops
    code = prepare(source, ".", typed=True)
    limits = Limits(max_steps=None, max_range=max(100_000, args.size))
    times = {"full_graph": [], "incremental": []}

    def full_graph(environments, target, item, *key):
        validate_everything(environments)

    for _ in range(args.repeat):
        for name, validator in (("full_graph", full_graph), ("incremental", validate_update)):
            with patch.object(module, "validate_update", validator):
                start = perf_counter()
                execute(code, limits=limits)
                times[name].append((perf_counter() - start) * 1000)
    print(json.dumps({"case": args.case, "size": args.size, "repeat": args.repeat,
                      "median_ms": {k: round(statistics.median(v), 3) for k, v in times.items()}}, indent=2))


if __name__ == "__main__":
    main()
