"""Repeatable Mini compiler and automation benchmarks."""
import argparse
import contextlib
import io
import json
import platform
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter

from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy import Policy
from mini_runtime.tooling.runner import prepare
from mini_runtime.runtime.vm import execute

WORKLOADS = {
    "arithmetic_loop": (
        "let total: int = 0; for n in range(1000) { total = total + n }; print(total)",
        "499500\n"),
    "collection": (
        "let xs: list[int] = []; for n in range(200) { append(xs, n) }; print(len(xs))",
        "200\n"),
    "indexed_updates": (
        "let xs = range(1500); for n in range(1500) { xs[n] = n + 1 }; print(xs[1499])",
        "1500\n"),
    "scalar_appends": (
        "let xs: list[int] = []; for n in range(1500) { append(xs, n) }; print(len(xs))",
        "1500\n"),
    "functions": (
        "fn square(n: int) -> int { return n * n }; let total: int = 0; "
        "for n in range(500) { total = total + square(n) }; print(total)",
        "41541750\n"),
    "parallel_map": (
        'fn double(n: int) -> int { return n * 2 }; print(len(parallel_map("double", range(64))))',
        "64\n"),
    "file_io": (
        'write_text(args()[0], "Mini"); print(read_text(args()[0]))',
        "Mini\n"),
    "process": (
        "print(trim(unwrap(run_process(args()))))",
        "42\n"),
}


def run_benchmarks(repeat=3):
    if not 1 <= repeat <= 100:
        raise ValueError("repeat deve estar entre 1 e 100")
    report = {"python": platform.python_version(), "platform": platform.platform(),
              "repeat": repeat, "workloads": {}}
    with tempfile.TemporaryDirectory(prefix="mini-bench-") as tmp:
        policy = Policy(read=(tmp,), write=(tmp,), commands=(sys.executable,))
        for name, (source, expected) in WORKLOADS.items():
            compile_times, run_times = [], []
            argv = [str(Path(tmp) / "sample.txt")] if name == "file_io" else []
            if name == "process":
                argv = [sys.executable, "-c", "print(42)"]
            for _ in range(repeat):
                start = perf_counter()
                code = prepare(source, Path(tmp), typed=True)
                compiled = perf_counter()
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    execute(code, state={"argv": argv}, limits=Limits(max_steps=2_000_000, policy=policy))
                finished = perf_counter()
                if output.getvalue().replace("\r\n", "\n") != expected:
                    raise ValueError(f"Resultado inesperado em {name}: {output.getvalue()!r}")
                compile_times.append((compiled - start) * 1000)
                run_times.append((finished - compiled) * 1000)
            report["workloads"][name] = {"compile_ms_median": round(statistics.median(compile_times), 3),
                                         "run_ms_median": round(statistics.median(run_times), 3)}
    return report


def write_report(report, output=None):
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if output:
        output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


def main(argv=None):
    cli = argparse.ArgumentParser(description="Benchmarks do Mini")
    cli.add_argument("--repeat", type=int, default=3)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args(argv)
    write_report(run_benchmarks(args.repeat), args.output)


if __name__ == "__main__":
    main()

