"""Benchmark larger VM programs with repeatable inputs."""
import argparse
import contextlib
import io
import json
import platform
import statistics
from time import perf_counter

from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare

WORKLOADS = {
    "arithmetic": ("let n = 0; for i in range(10000) { n = n + i }; print(n)", "49995000"),
    "functions": ("fn square(n: int) -> int { return n * n }; let n = 0; "
                  "for i in range(3000) { n = n + square(i) }; print(n)", "8995500500"),
    "collections": ("let xs: list[int] = []; for i in range(3000) { append(xs, i) }; "
                    "print(len(xs))", "3000"),
}


def benchmark(repeat=5):
    if not 1 <= repeat <= 100:
        raise ValueError("repeat deve estar entre 1 e 100")
    report = {"python": platform.python_version(), "platform": platform.platform(),
              "repeat": repeat, "workloads": {}}
    for name, (source, expected) in WORKLOADS.items():
        compile_times, run_times = [], []
        for _ in range(repeat):
            start = perf_counter()
            code = prepare(source, ".", typed=True)
            compiled = perf_counter()
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                execute(code, limits=Limits(max_steps=5_000_000))
            finished = perf_counter()
            if output.getvalue().strip() != expected:
                raise ValueError(f"Resultado inesperado em {name}")
            compile_times.append((compiled - start) * 1000)
            run_times.append((finished - compiled) * 1000)
        report["workloads"][name] = {"compile_ms_median": round(statistics.median(compile_times), 3),
                                     "run_ms_median": round(statistics.median(run_times), 3)}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.repeat), indent=2, ensure_ascii=False))
