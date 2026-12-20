"""Seeded differential testing of optimized and unoptimized Mini programs."""
import argparse
import contextlib
import io
import random

from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


def run(source, optimize):
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            execute(prepare(source, ".", typed=True, optimize=optimize))
    except ValueError:
        return output.getvalue(), False
    return output.getvalue(), True


def fuzz(cases, seed):
    rng = random.Random(seed)
    values = [0, 1, -1, 2, -2, 9223372036854775807, -9223372036854775808]
    for index in range(cases):
        a, b = rng.choice(values), rng.choice(values)
        op = rng.choice(("+", "-", "*", "/"))
        source = f"try {{ print(({a}) {op} ({b})) }} catch e {{ print(\"error\") }}"
        if run(source, False) != run(source, True):
            raise AssertionError(f"Divergência no caso {index}, seed {seed}: {source}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", type=int, default=1000)
    cli.add_argument("--seed", type=int, default=20261217)
    args = cli.parse_args()
    if args.cases < 1:
        cli.error("--cases deve ser positivo")
    fuzz(args.cases, args.seed)
    print(f"{args.cases} casos semânticos passaram, seed {args.seed}.")
