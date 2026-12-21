"""Compare synchronized and local VM instruction accounting."""
import argparse
import json
import statistics
from time import perf_counter
from unittest.mock import patch

from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


def previous_tick(self):
    with self.lock:
        if self.limits.max_steps is not None and self.steps >= self.limits.max_steps:
            raise ValueError("Limite de instruções atingido")
        self.steps += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.repeat <= 30:
        parser.error("repeat deve estar entre 1 e 30")
    code = prepare("let n = 0; for i in range(10000) { n = n + i }", ".", typed=True)
    current = Budget.tick
    times = {"anterior": [], "atual": []}
    for i in range(args.repeat + 1):
        variants = [("anterior", previous_tick), ("atual", current)]
        for name, tick in variants if i % 2 == 0 else reversed(variants):
            with patch.object(Budget, "tick", tick):
                start = perf_counter()
                execute(code, limits=Limits(max_steps=5_000_000))
                elapsed = (perf_counter() - start) * 1000
            if i:
                times[name].append(elapsed)
    print(json.dumps({k: round(statistics.median(v), 3) for k, v in times.items()}, indent=2))


if __name__ == "__main__":
    main()
