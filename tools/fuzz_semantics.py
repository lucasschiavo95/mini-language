"""Seeded differential testing of optimized and unoptimized Mini programs."""
import argparse
import contextlib
import io
import random
from pathlib import Path
import tempfile

from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


def run(source, optimize, directory="."):
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            execute(prepare(source, directory, typed=True, optimize=optimize))
    except ValueError:
        return output.getvalue(), False
    return output.getvalue(), True


def generated_program(rng, index):
    a, b, c = (rng.randrange(-20, 21) for _ in range(3))
    choice = index % 6
    if choice == 0:
        return (f"let xs: list[int] = [{a}, {b}]; append(xs, {c}); "
                f"xs[0] = xs[1] + xs[2]; print(xs); print(len(xs))")
    if choice == 1:
        return (f'let d: dict[string, int] = {{"a": {a}}}; '
                f'd["b"] = {b}; d["a"] = d["a"] + {c}; print(d["a"]); print(d["b"])')
    if choice == 2:
        return (f"fn calc(x: int, y: int) -> int {{ return x * y + {c} }}; "
                f"print(calc({a}, {b})); print(calc({b}, {a}))")
    if choice == 5:
        return (f"fn add(n: int) -> fn(int) -> int {{ return fn(x) => x + n * {a} }}; let f = add({b}); "
                f"print(map([{a}, {b}, {c}], f)); print(sort_by([{a}, {b}, {c}], fn(x) => x * {c})); "
                f"print(reduce(filter([{a}, {b}, {c}], fn(x) => x > {b}), {c}, fn(s, x) => s - x * (2 + 3)))")
    if choice == 4:
        return (f"fn identity[T](x: T) -> T {{ return x }}; "
                f'print(identity({a})); print(identity("texto")); print(identity([{b}, {c}]))')
    return (f"fn divide(x: int, y: int) -> float {{ return x / y }}; "
            f"try {{ print(divide({a}, {b if rng.randrange(2) else 0})) }} "
            f'catch e {{ print("erro") }} finally {{ print({c}) }}')


def fuzz(cases, seed):
    rng = random.Random(seed)
    values = [0, 1, -1, 2, -2, 9223372036854775807, -9223372036854775808]
    with tempfile.TemporaryDirectory(prefix="mini-fuzz-") as directory:
        root = Path(directory)
        (root / "helpers.mini").write_text(
            "fn identity[T](x: T) -> T { return x }; "
            "fn divide(x: int, y: int) -> float { return x / y }", encoding="utf-8")
        for index in range(cases):
            a, b = rng.choice(values), rng.choice(values)
            op = rng.choice(("+", "-", "*", "/", "//", "%", "&", "|", "^", "<<", ">>"))
            source = f"try {{ print(({a}) {op} ({b})) }} catch e {{ print(\"error\") }}"
            plain, optimized = run(source, False), run(source, True)
            if plain != optimized or not plain[1]:
                raise AssertionError(f"Divergência no caso {index}, seed {seed}: {source}")
            source = generated_program(rng, index)
            plain, optimized = run(source, False), run(source, True)
            if plain != optimized or not plain[1]:
                raise AssertionError(f"Divergência no programa {index}, seed {seed}: {source}")
            source = (f"import helpers; print(helpers.identity({index % 31})); "
                      f"try {{ print(helpers.divide({index % 17}, {index % 3})) }} "
                      'catch e { print("erro") }')
            plain, optimized = run(source, False, root), run(source, True, root)
            if plain != optimized or not plain[1]:
                raise AssertionError(f"Divergência no módulo {index}, seed {seed}: {source}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", type=int, default=1000)
    cli.add_argument("--seed", type=int, default=20261217)
    args = cli.parse_args()
    if args.cases < 1:
        cli.error("--cases deve ser positivo")
    fuzz(args.cases, args.seed)
    print(f"{args.cases * 3} casos semânticos passaram, seed {args.seed}.")
