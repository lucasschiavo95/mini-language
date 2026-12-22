"""Compare supported Mini programs on the VM and the native C backend."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.native.generator import build, emit_c
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


CASES = {
    "arithmetic": "print(2 + 3 * 4); print(5 / 2); print(-3)",
    "remainder": "print(-7 % 3); print(7 % -3); print(-7.5 % 2.0); print(-6.0 % 3.0); print(6.0 % -3.0); "
                 "print(-9223372036854775808 % -1); print(-9223372036854775808 % 9223372036854775807)",
    "match": 'fn f(r: Result[int, string]) -> string { match r { Ok(n) { match n % 3 { 0 { return "zero" } '
             '1, 2 { return "resto" } else { return "?" } } } Err(e) { return e } } }; '
             'print(f(to_int("9"))); print(f(to_int("7"))); print(f(to_int("x"))); '
             'for i in range(5) { match i { 1 { continue } 3 { break } else { print(i) } } }; '
             'match get({"x": "a"}, "x") { Some(s) { match s { "a" { print("achou") } else { } } } Nothing { } }',
    "else_if": 'fn f(n: int) -> int { if n < 0 { return -1 } else if n == 0 { return 0 } else { return 1 } }; '
               "print(f(-2)); print(f(0)); print(f(2))",
    "generic_literals": "fn f[T](xs: list[T], x: T) -> T { if len(xs) > 1 { return xs[0] } else { return x } }; "
                        'print(f([4, 5], 0)); print(f(["a"], "b"))',
    "short_circuit": "print(false and (1 / 0 > 0.0)); print(true or (1 / 0 > 0.0))",
    "unicode": 'let s = "Olá😀"; print(len(s)); print(s[-1])',
    "collections": 'let d = {"a": [1, 2], "b": [3]}; print(d == {"b": [3], "a": [1, 2]})',
    "structures": "struct P { x: int }; print(P(1) == P(1)); print(P(1) != P(2))",
    "generics": 'fn id[T](x: T) -> T { return x }; print(id(1)); print(id("ok"))',
    "variants": 'print(Some(1) == Some(1)); print(value_or(Nothing(), 7))',
    "finally": "fn f() -> int { try { return 2 } finally { print(1) } }; print(f())",
    "loops": "for i in range(5) { if i == 2 { continue }; if i == 4 { break }; print(i) }",
    "numeric_limits": 'const n = 9223372036854775807; print(n); try { print(n + 1) } catch e { print("overflow") }',
}


def compare(source):
    expected = io.StringIO()
    with contextlib.redirect_stdout(expected):
        execute(prepare(source, ".", typed=True))
    with tempfile.TemporaryDirectory() as directory:
        executable = Path(directory) / ("program.exe" if os.name == "nt" else "program")
        build(emit_c(parse_source(source)), executable)
        result = subprocess.run([str(executable)], capture_output=True, encoding="utf-8", timeout=10)
    if result.returncode or result.stdout != expected.getvalue():
        raise ValueError(f"VM: {expected.getvalue()!r}; C: {result.stdout!r}; "
                         f"exit: {result.returncode}; stderr: {result.stderr!r}")


def main():
    failures = 0
    for name, source in CASES.items():
        try:
            compare(source)
            print(f"OK {name}")
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            failures += 1
            print(f"FAIL {name}: {error}")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
