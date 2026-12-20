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


def generated_program(rng, index):
    a, b, c = (rng.randrange(-20, 21) for _ in range(3))
    choice = index % 4
    if choice == 0:
        return (f"let xs: list[int] = [{a}, {b}]; append(xs, {c}); "
                f"xs[0] = xs[1] + xs[2]; print(xs); print(len(xs))")
    if choice == 1:
        return (f'let d: dict[string, int] = {{"a": {a}}}; '
                f'd["b"] = {b}; d["a"] = d["a"] + {c}; print(d["a"]); print(d["b"])')
    if choice == 2:
        return (f"fn calc(x: int, y: int) -> int {{ return x * y + {c} }}; "
                f"print(calc({a}, {b})); print(calc({b}, {a}))")
    return (f"fn divide(x: int, y: int) -> float {{ return x / y }}; "
            f"try {{ print(divide({a}, {b if rng.randrange(2) else 0})) }} "
            f'catch e {{ print("erro") }} finally {{ print({c}) }}')


def fuzz(cases, seed):
    rng = random.Random(seed)
    values = [0, 1, -1, 2, -2, 9223372036854775807, -9223372036854775808]
    for index in range(cases):
        a, b = rng.choice(values), rng.choice(values)
        op = rng.choice(("+", "-", "*", "/"))
        source = f"try {{ print(({a}) {op} ({b})) }} catch e {{ print(\"error\") }}"
        plain, optimized = run(source, False), run(source, True)
        if plain != optimized or not plain[1]:
            raise AssertionError(f"Divergência no caso {index}, seed {seed}: {source}")
        source = generated_program(rng, index)
        plain, optimized = run(source, False), run(source, True)
        if plain != optimized or not plain[1]:
            raise AssertionError(f"Divergência no programa {index}, seed {seed}: {source}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", type=int, default=1000)
    cli.add_argument("--seed", type=int, default=20261217)
    args = cli.parse_args()
    if args.cases < 1:
        cli.error("--cases deve ser positivo")
    fuzz(args.cases, args.seed)
    print(f"{args.cases * 2} casos semânticos passaram, seed {args.seed}.")
