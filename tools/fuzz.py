"""Deterministic fuzz test: changed programs and bytecode may be refused, but never cause an internal error."""
import argparse
import copy
import json
import random
import re
import tempfile
from pathlib import Path

from mini_runtime.bytecode.format import VERSION, encode, load
from mini_runtime.bytecode.verifier import verify
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.semantics.checker import check, diagnose

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TOKENS = re.compile(r"\w+|\s+|[^\w\s]")
ALPHABET = 'let fn return if while []{}():,+-*/=!<>."0123xyz_\n'
STATEMENTS = ("import m", "return 1", "break", "continue", "a: for z in xs { while true { break a } }", "a: while n < 3 { for z in xs { try { continue a } finally { n += 1 } } }", "break a", "let c = [x * n for x in xs if x > 0]", "let e = {x: n for x in xs}", "print({k: [v for v in xs if v > k] for k in xs})", "print([(x, y) for x in xs for i, y in \"ab\"])", "xs = [[y for y in xs] for x in xs][0]", "struct Q { a: list }", "let q: dict[int] = 1",
              "fn g(a: int) -> int { return a }", 'extern fn h(x: int) -> int from "x"', "try { } catch e { }",
              "match 1 { 1, 2 { } else { } }", "match Some(1) { Some(v) { print(v) } Nothing { } }",
              "match q { Ok(v) { return v } Err(e) { } }", "if true { } else if false { }",
              "if let Some(v) = q { print(v) }", "while let Ok(v), Err(v) = q { break }", "let w = if let 1..3 = n { 1 } else { 2 }",
              "type A = list[int]", "type B = A", "let q: A = xs", "print(unique(xs))", "print(repeat(xs, 2))", "print(count(xs, fn(x) => x > 1))", "print(max(xs))", "let q = set(xs)", "let (a, b) = (n, xs)", "for (i, x) in zip(xs, xs) { print(i + x) }", "let u: (int, string) = (1, \"a\")", "print((n, xs)[0])",
              "match (n, true) { (1, _) { } (k, true) { print(k) } _ { } else { } }", "(n, xs[0]) = (xs[0], n)", "print(sort_by(xs, fn(x) => (-x, 1)))", "print((n, 1) < (1, n))", "add(q, 1)", 'test "a" { assert(n == 1) }', "print(union(q, set([1])))", "let q: set[int] = set()", "print(remove(q, 1))",
              "enum E { A(n: int); B }", "match e { A(n) { print(n) } B { } }", "print(E.A(1))", "let e = E.B",
              "fn g(a: int = 1, b: list[int] = [2]) -> int { return a }", "g()", "print(g(b: [1]))",
              "struct S { a: int = 1; b: list[int] = [] }", "print(S())", "let s = S(b: [1])",
              "for k, v in d { }", "for i, x in xs { print(x) }", "print(xs[1:])", "xs += [1]", "print(xs + xs)", "let [q, w] = xs", "[n, xs[0], _] = [1, 2, 3]", "xs[:2]", "x //= 2", "insert(xs, 0, 1)", "find(xs, 1)",
              "xs[f(1)] += 1", "p.x = 1", "return", 'print($"a {1} {{ {n}")', 'print($"{n:>5} {1.5:.2}")', 'print($"{n:9.} {1.5:.,2} {n:,}")', "n |= 1 << 3 & 0xFF", 'print(parse_int("f", 16))', 'print($"{~n ^ 0b11 >> 1:04x}")', 'let t = """\n  a\n  """', "fn p(a: int) { return }", "q %= 2",
              "let h = fn(x: int) => x", "let h: fn(int) -> int = f", "print(map(xs, fn(x) => x))", "print(sort_by(xs, f))",
              "fn g(f: fn(int) -> int) -> int { return f(1) }", "h(1)", "xs[0](1)", "p.x(1)", "let h = fn() { x += 1 }",
              "print(reduce(xs, 0, fn(a, b) => a + b))", "spawn(f, 1)", "print(filter(xs, fn(x) => x > 1))",
              "remove(xs, 0)", "print(1 in [1])", 'fail("x")')


def changed_program(rng, programs, words):
    """Replace, remove or repeat words of a program and add statements to its blocks."""
    tokens = list(rng.choice(programs))
    for _ in range(rng.randrange(1, 4)):
        at, kind = rng.randrange(len(tokens)), rng.randrange(4)
        if kind == 0:
            tokens[at] = rng.choice(words)
        elif kind == 1:
            tokens[at] = ""
        elif kind == 2:
            tokens.insert(at, rng.choice(words))
        else:
            blocks = [i for i, token in enumerate(tokens) if token == "{"] or [at]
            tokens.insert(rng.choice(blocks) + 1, f" {rng.choice(STATEMENTS)}; ")
    return "".join(tokens)


def accepts(source):
    """Take a source through every stage before execution and tell whether it is a typed program."""
    try:
        nodes = link(parse_source(source), EXAMPLES, tests=True)
    except ValueError:
        return False
    diagnose(nodes)
    typed = True
    try:
        check(nodes)
    except ValueError:
        typed = False
    try:
        verify(Compiler().program(nodes))
    except ValueError:
        return False
    return typed


def changed_bytecode(rng, original):
    data = copy.deepcopy(original)
    instruction = rng.choice(data["code"]["instructions"])
    if rng.random() < 0.5:
        instruction[0] = rng.choice([None, 42, [], {}, "UNKNOWN", "PUSH"])
    else:
        instruction.append(rng.choice([None, True, [], {}, "x", -1]))
    return data


def run_fuzz(cases=1000, seed=20261217):
    if cases < 1:
        raise ValueError("cases deve ser positivo")
    rng = random.Random(seed)
    programs = [TOKENS.findall(path.read_text(encoding="utf-8")) for path in sorted(EXAMPLES.rglob("*.mini"))]
    words = sorted({token for tokens in programs for token in tokens if not token.isspace()})
    original = {"format": "Mini", "version": VERSION,
                "code": encode(Compiler().program(parse_source("print(1 + 2)")))}
    accepted_source = accepted_bytecode = 0
    with tempfile.TemporaryDirectory(prefix="mini-fuzz-") as tmp:
        path = Path(tmp) / "case.mbc"
        for _ in range(cases):
            for source in ("".join(rng.choices(ALPHABET, k=rng.randrange(100))),
                           changed_program(rng, programs, words)):
                try:
                    accepted_source += accepts(source)
                except Exception as error:
                    raise AssertionError(f"Erro interno com seed {seed}:\n{source}") from error
            path.write_text(json.dumps(changed_bytecode(rng, original)), encoding="utf-8")
            try:
                load(path)
                accepted_bytecode += 1
            except ValueError:
                pass
    return {"seed": seed, "cases": cases, "accepted_source": accepted_source,
            "accepted_bytecode": accepted_bytecode}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", type=int, default=1000)
    cli.add_argument("--seed", type=int, default=20261217)
    args = cli.parse_args()
    print(json.dumps(run_fuzz(args.cases, args.seed), indent=2))
