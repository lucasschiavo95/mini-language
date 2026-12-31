"""Random programs with loops and functions, run by the interpreter and by the translation of hot code."""
import argparse
import contextlib
import io
import random
from unittest import mock

from mini_runtime.runtime import hot_code
from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare

START = """struct P { x: int, y: int }
fn same[T](x: T) -> T { let y = x; for i in range(3) { y = x }; return y }
fn exchanged[T](a: T, b: T) -> (T, T) { return (b, a) }
let twice = fn(x: int) => x * 2 - 1"""
LITERALS = {
    "int": ["0", "1", "2", "3", "7", "255", "-1", "-3", "10", "20", "1000"],
    "float": ["0.0", "1.5", "-2.25", "1e10", "1e200", "0.1"],
    "bool": ["true", "false"],
    "string": ['"a"', '"é"', '"bc"', '"k"', '""'],
    "list[int]": ["[1, 2, 3]", "[4]", "range(4)"],
    "dict[string, int]": ['{"a": 1, "k": 2}'],
    "Option[int]": ["Some(3)"],
    "P": ["P(1, 2)"],
}
# Each {type} becomes a random expression of that type.
FORMS = {
    "int": ["({int} + {int})", "({int} - {int})", "({int} * {int})", "({int} % 7)", "({int} // 3)", "({int} & {int})", "({int} ^ {int})",
            "({int} >> 3)", "({int} & 7) + 9223372036854775800", "len({list[int]})", "len({string})", "[{int}, {int}, 5][{int} % 3]", "(-{int})", "{P}.x", "twice({int})",
            "value_or(get({dict[string, int]}, {string}), {int})", "if {bool} OPEN {int} CLOSE else OPEN {int} CLOSE", "sum({list[int]})",
            "match {Option[int]} OPEN Some(q) OPEN q CLOSE Nothing OPEN {int} CLOSE CLOSE", "floor({float})", "same({int})", "abs({int})"],
    "float": ["({float} + {float})", "({float} - {float})", "({float} * {float})", "({int} / 4)", "as_float({int})", "(-{float})", "({float} % {float})"],
    "bool": ["({int} < {int})", "({int} == {int})", "({float} >= {float})", "({string} != {string})", "({bool} and {bool})", "({bool} or {bool})",
             "(not {bool})", "({int} in {list[int]})", "({string} in {dict[string, int]})"],
    "string": ["({string} + {string})", '$"OPEN{int}CLOSE"', "{string}[0:2]", "upper({string})", "repeat({string}, 2)"],
    "list[int]": ["[{int}, {int}, {int}]", "copy({list[int]})", "[{int} for _ in {list[int]} if {bool}]", "map({list[int]}, fn(q) => q + 1)"],
    "dict[string, int]": [],
    "Option[int]": ["Some({int})", "get({dict[string, int]}, {string})"],
    "P": ["P({int}, {int})"],
}
# These may stop the program.
RISKS = ["({int} % {int})", "({int} // {int})", "({int} << {int})", "{list[int]}[{int}]", "9223372036854775807", "-9223372036854775808"]
# Changes of a variable of each type.
CHANGES = {
    "int": ["V = {int}", "V += {int}", "V -= {int}", "V = {int} % 1000"], "float": ["V = {float}", "V += {float}"], "bool": ["V = {bool}"],
    "string": ["V = {string}"], "list[int]": ["append(V, {int})", "if len(V) > 0 OPEN V[-1] += {int} CLOSE"], "dict[string, int]": ["V[{string}] = {int}"],
    "P": ["V.x = {int}", "V.y += {int}"], "Option[int]": ["V = {Option[int]}"],
}


class Generator:
    def __init__(self, rng):
        self.rng, self.count, self.scopes, self.loops, self.functions, self.inside = rng, 0, [{}], [], [], False

    def new(self):
        self.count += 1
        return f"v{self.count}"

    def names(self, kind):
        return [name for scope in self.scopes for name, other in scope.items() if other == kind]

    def value(self, kind, depth=0):
        names = self.names(kind)
        if names and self.rng.random() < 0.45:
            return self.rng.choice(names)
        if depth > 3 or not FORMS[kind] or self.rng.random() < 0.2:
            return self.rng.choice(LITERALS[kind])
        if kind == "int" and self.functions and self.rng.random() < 0.1:
            return self.fill(self.rng.choice(self.functions) + "({int}, {int})", depth)
        risky = kind == "int" and self.rng.random() < 0.04
        return self.fill(self.rng.choice(RISKS if risky else FORMS[kind]), depth)

    def fill(self, form, depth=0):
        text = ""
        while "{" in form:
            before, _, rest = form.partition("{")
            kind, _, form = rest.partition("}")
            text += before + self.value(kind, depth + 1)
        return (text + form).replace("OPEN", "{").replace("CLOSE", "}")

    def block(self, names=(), start=""):
        self.scopes.append(dict(names))
        body = "\n".join(self.statement() for _ in range(self.rng.randrange(1, 5)))
        self.scopes.pop()
        return f"{{\n{start}{body}\n}}"

    def loop(self):
        label, name, other = self.new(), self.new(), self.new()
        self.loops.append(label)
        choice = self.rng.randrange(4)
        if choice == 0:
            text = f"let {name} = 0\n{label}: while {name} < {self.rng.randrange(1, 12)} {self.block({}, f'{name} += 1; ')}"
        elif choice == 1:
            text = f"{label}: for {name}, {other} in {self.value('dict[string, int]')} {self.block({name: 'string', other: 'int'})}"
        else:
            source = f"range({self.rng.randrange(12)})" if choice == 2 else self.value("list[int]")
            text = f"{label}: for {name} in {source} {self.block({name: 'int'})}"
        self.loops.pop()
        return text

    def statement(self):
        choice, kind = self.rng.randrange(23), self.rng.choice(list(LITERALS))
        if choice < 5:
            names = self.names(kind)
            if names:
                return self.fill(self.rng.choice(CHANGES[kind])).replace("V", self.rng.choice(names))
        if choice < 8:
            name, value = self.new(), self.value(kind)
            self.scopes[-1][name] = kind
            return f"let {name}: {kind} = {value}"
        if choice < 13 and len(self.scopes) < 5:
            return self.loop()
        if choice < 15 and len(self.scopes) < 6:
            return f"if {self.value('bool')} {self.block()}" + (f" else {self.block()}" if self.rng.random() < 0.5 else "")
        if choice < 17 and self.loops:
            label = f" {self.rng.choice(self.loops)}" if self.rng.random() < 0.4 else ""
            return f"if {self.value('bool')} {{ {self.rng.choice(['break', 'continue'])}{label} }}"
        if choice == 17 and self.inside:
            return f"if {self.value('bool')} {{ return {self.value('int')} }}"
        if choice == 18 and len(self.names("int")) > 1:
            a, b = self.rng.sample(self.names("int"), 2)
            return f"({a}, {b}) = " + self.rng.choice([f"({b}, {a})", f"exchanged({a}, {b})"])
        if choice in (19, 20) and len(self.scopes) < 6:
            error = self.new()
            catch = f" catch {error} {self.block({error: 'string'}, f'print({error}); ')}" if self.rng.random() < 0.8 else ""
            return f"try {self.block()}{catch}" + (f" finally {self.block()}" if not catch or self.rng.random() < 0.4 else "")
        if choice == 21:
            return f"if {self.value('bool')} {{ fail({self.value('string')}) }}"
        return f"print({self.value(kind)})"

    def program(self):
        parts = [START]
        for _ in range(self.rng.randrange(3)):
            name, a, b = self.new(), self.new(), self.new()
            self.inside = True
            body = self.block({a: "int", b: "int"})
            self.inside = False
            self.functions.append(name)
            parts.append(f"fn {name}({a}: int, {b}: int) -> int {{\n{body[2:-2]}\nreturn {a} ^ {b}\n}}")
        parts += [self.statement() for _ in range(self.rng.randrange(4, 10))]
        return "\n".join(parts)


def run(code, hot, limits):
    """Return what a program printed, its error and how many instructions ran."""
    budget, output, error = Budget(limits, local=True), io.StringIO(), None
    with mock.patch.object(hot_code, "HOT", hot), contextlib.redirect_stdout(output):
        try:
            execute(code, budget=budget)
        except ValueError as problem:
            error = str(problem)
    return output.getvalue(), error, budget.steps


def fuzz(cases, seed):
    if cases < 1:
        raise ValueError("cases deve ser positivo")
    rng, limits = random.Random(seed), Limits(max_steps=20_000)
    result = {"seed": seed, "cases": cases, "refused": 0, "failed": 0, "stopped": 0}
    for index in range(cases):
        source = Generator(rng).program()
        try:
            code = prepare(source, ".", typed=True, optimize=True)
        except ValueError:
            result["refused"] += 1
            continue
        expected, found = run(code, 1 << 60, limits), run(code, 1, limits)
        if expected[1] and "Limite de instruções" in expected[1]:
            result["stopped"] += 1  # The translation charges a group of instructions, so it stops a little before or after.
            same = expected[0].startswith(found[0]) or found[0].startswith(expected[0])
        else:
            result["failed"] += expected[1] is not None
            same = expected[:2] == found[:2]
            # An error in a finally that interrupts a continue leaves its last instructions charged.
            same = same and (found[2] >= expected[2] if "finally" in source else found[2] == expected[2])
        if not same:
            raise AssertionError(f"Divergência no programa {index}, seed {seed}:\n{source}\n{expected}\n{found}")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", type=int, default=300)
    cli.add_argument("--seed", type=int, default=20261231)
    args = cli.parse_args()
    print(fuzz(args.cases, args.seed))
