"""Measure Python allocations during Mini compilation and execution."""
import argparse
import gc
import json
import platform
import statistics
import tracemalloc
from pathlib import Path

from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare

WORKLOADS = {
    "arithmetic": "let n = 0; for i in range(10000) { n = n + i }",
    "collections": "let xs: list[list[int]] = []; for i in range(2000) { append(xs, [i, i + 1]) }",
    "csv": 'let text = format_csv([["a", "b,c"], ["ação", "d"]]); let rows = unwrap(parse_csv(text))',
}


def measure(repeat=3):
    if not 1 <= repeat <= 20:
        raise ValueError("repeat deve estar entre 1 e 20")
    result = {"python": platform.python_version(), "platform": platform.platform(),
              "repeat": repeat, "workloads": {}}
    for name, source in WORKLOADS.items():
        compile_peaks, run_peaks = [], []
        for _ in range(repeat):
            gc.collect()
            tracemalloc.start()
            try:
                code = prepare(source, ".", typed=True)
                compile_peaks.append(tracemalloc.get_traced_memory()[1])
                tracemalloc.reset_peak()
                initial = tracemalloc.get_traced_memory()[0]
                execute(code, limits=Limits(max_steps=5_000_000))
                run_peaks.append(max(0, tracemalloc.get_traced_memory()[1] - initial))
            finally:
                tracemalloc.stop()
            del code
        result["workloads"][name] = {"compile_peak_bytes": int(statistics.median(compile_peaks)),
                                     "run_peak_bytes": int(statistics.median(run_peaks))}
    return result


def regressions(before, after, max_increase):
    if max_increase < 0 or any(before.get(k) != after.get(k) for k in ("python", "platform", "repeat")):
        raise ValueError("Use a mesma plataforma, Python e repetições, com limite não negativo")
    if before["workloads"].keys() != after["workloads"].keys():
        raise ValueError("As cargas devem coincidir")
    failures = []
    for name, metrics in before["workloads"].items():
        for key, old in metrics.items():
            new = after["workloads"][name][key]
            if old <= 0 or new < 0:
                raise ValueError("Medição inválida")
            if new > old * (1 + max_increase / 100):
                failures.append(f"{name}.{key}: {old} -> {new}")
    return failures


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--repeat", type=int, default=3)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--max-increase", type=float, default=20)
    args = cli.parse_args()
    try:
        report = measure(args.repeat)
        rendered = json.dumps(report, indent=2) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        else:
            print(rendered, end="")
        if args.baseline:
            before = json.loads(args.baseline.read_text(encoding="utf-8"))
            failures = regressions(before, report, args.max_increase)
            if failures:
                cli.exit(1, "Regressões de memória: " + "; ".join(failures) + "\n")
    except (OSError, ValueError, KeyError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
