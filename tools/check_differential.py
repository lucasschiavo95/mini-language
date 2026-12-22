"""Compare seeded programs across VM, optimized VM, bytecode and optionally C."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory

from mini_runtime.bytecode.format import load, save
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


def generated_source(seed, count):
    rng = random.Random(seed)
    quote = lambda value: json.dumps(value, ensure_ascii=False)
    lines = ['fn number(s: string) -> Result[int, string] {',
             'let n = result_context(to_int(s), "numero")?; return Ok(n + 1) }']
    paths = ["", ".", "..", "a.", ".hidden", "a.tar.gz", "/a/b.txt", "a/b/",
             "C:\\dir\\file.txt", "//server/share/file.csv", "ação/😀.txt"]
    limits = [0, 1, -1, 9223372036854775807, -9223372036854775808]
    for _ in range(count):
        rows = [["".join(rng.choices(["a", "é", "😀", ",", '"', "\n", "\r", " "], k=rng.randrange(6)))
                 for _ in range(rng.randrange(4))] for _ in range(rng.randrange(4))]
        # Print equality so embedded line endings do not affect output comparison.
        literal = json.dumps(rows, ensure_ascii=False)
        lines.extend([f'print(unwrap(parse_csv(format_csv({literal}))) == {literal})',
                      f'print(number({quote(rng.choice(["0", "-42", "bad", "123"]))}))'])
        a, b = rng.choice(limits + [rng.randrange(-50, 51)]), rng.choice(limits + [rng.randrange(-9, 10)])
        x, y = rng.randrange(-80, 81) / 8, rng.randrange(-24, 25) / 8
        lines.extend(f'try {{ print(({left}) % ({right})) }} catch e {{ print("zero") }}'
                     for left, right in ((a, b), (x, y)))
        path = quote(rng.choice(paths))
        lines.extend(f'print({name}({path}))' for name in ("path_stem", "path_suffix", "path_is_absolute"))
    return "\n".join(lines)


def run_vm(code):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        execute(code)
    return output.getvalue().replace("\r\n", "\n")


def check(seed, count, native=False):
    if count < 1 or count > 5000:
        raise ValueError("cases deve estar entre 1 e 5000")
    with TemporaryDirectory(prefix="mini-diff-") as tmp:
        root = Path(tmp)
        # Bound generated source size and native compiler memory per batch.
        for offset in range(0, count, 50):
            source = generated_source(seed + offset, min(50, count - offset))
            plain = prepare(source, root, typed=True)
            optimized = prepare(source, root, typed=True, optimize=True)
            expected = run_vm(plain)
            file = root / "program.mbc"
            save(file, plain, typed=True)
            results = {"otimizado": run_vm(optimized), "bytecode": run_vm(load(file))}
            if native:
                from mini_runtime.frontend.compiler import parse_source
                from mini_runtime.native.generator import build, emit_c
                exe = root / (f"program-{offset}.exe" if os.name == "nt" else f"program-{offset}")
                build(emit_c(parse_source(source)), exe)
                results["C"] = subprocess.check_output([str(exe)], encoding="utf-8", timeout=60).replace("\r\n", "\n")
            for backend, actual in results.items():
                if actual != expected:
                    raise AssertionError(f"Divergência em {backend}, seed {seed + offset}: {source}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--seed", type=int, default=20261221)
    cli.add_argument("--cases", type=int, default=100)
    cli.add_argument("--native", action="store_true")
    args = cli.parse_args()
    check(args.seed, args.cases, args.native)
    print(f"{args.cases} casos passaram, seed {args.seed}.")


if __name__ == "__main__":
    main()
