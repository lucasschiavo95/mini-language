"""Compare scalar updates with the previous full-graph validation."""
import argparse
import json
import statistics
from time import perf_counter
from unittest.mock import patch

from mini_runtime.runtime import collections_ops, vm_calls
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.runtime_values import validate_collection_update, validate_mutation, validate_scalar_update
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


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
        module, attribute, optimized = vm_calls, "validate_collection_update", validate_collection_update
    else:
        source = (f"let xs = range({args.size}); for n in range({args.size}) "
                  "{ xs[n] = n + 1 }")
        module, attribute, optimized = collections_ops, "validate_scalar_update", validate_scalar_update
    code = prepare(source, ".", typed=True)
    limits = Limits(max_steps=None, max_range=max(100_000, args.size))
    times = {"full_graph": [], "incremental": []}

    def full_graph(environments, target, item, *key):
        validate_mutation(environments)

    for _ in range(args.repeat):
        for name, validator in (("full_graph", full_graph), ("incremental", optimized)):
            with patch.object(module, attribute, validator):
                start = perf_counter()
                execute(code, limits=limits)
                times[name].append((perf_counter() - start) * 1000)
    print(json.dumps({"case": args.case, "size": args.size, "repeat": args.repeat,
                      "median_ms": {k: round(statistics.median(v), 3) for k, v in times.items()}}, indent=2))


if __name__ == "__main__":
    main()
