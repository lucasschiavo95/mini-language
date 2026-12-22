"""Benchmark larger VM programs with repeatable inputs."""
import argparse
import json
import math

from mini_runtime.runtime.limits import Limits
from mini_runtime.tooling.bench import measure, medians, new_report

WORKLOADS = {
    "arithmetic": ("let n = 0; for i in range(10000) { n = n + i }; print(n)", "49995000\n"),
    "functions": ("fn square(n: int) -> int { return n * n }; let n = 0; "
                  "for i in range(3000) { n = n + square(i) }; print(n)", "8995500500\n"),
    "collections": ("let xs: list[int] = []; for i in range(3000) { append(xs, i) }; "
                    "print(len(xs))", "3000\n"),
}


def percentile95(samples):
    return sorted(samples)[math.ceil(len(samples) * 0.95) - 1]


def benchmark(repeat=5, warmup=1):
    if not 1 <= repeat <= 100 or not 0 <= warmup <= 20:
        raise ValueError("repeat deve estar entre 1 e 100 e warmup entre 0 e 20")
    report = new_report(repeat=repeat, warmup=warmup)
    for name, (source, expected) in WORKLOADS.items():
        compile_times, run_times = measure(source, expected, repeat=repeat, warmup=warmup,
                                           limits=Limits(max_steps=5_000_000))
        report["workloads"][name] = {**medians(compile_times, run_times),
                                     "run_ms_p95": round(percentile95(run_times), 3)}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=1)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.repeat, args.warmup), indent=2, ensure_ascii=False))
