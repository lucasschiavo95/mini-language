"""Interactive line debugger for Mini programs."""
import sys


class Debugger:
    def __init__(self, source, breakpoints=()):
        self.lines = source.splitlines()
        self.breakpoints = set(breakpoints)
        self.stepping = not self.breakpoints
        self.previous = {}

    def __call__(self, token, op, env, depth, code_id, pc):
        if token is None:
            return
        line = token.line
        previous = self.previous.get(depth)
        boundary = previous is None or previous[:2] != (code_id, line) or pc <= previous[2]
        self.previous[depth] = (code_id, line, pc)
        if not boundary or not (self.stepping or line in self.breakpoints):
            return
        print(f"\nMini linha {line}, coluna {token.col}, {op}", file=sys.stderr)
        if 1 <= line <= len(self.lines):
            print(f"  {self.lines[line - 1]}", file=sys.stderr)
        while True:
            print("debug> ", end="", file=sys.stderr, flush=True)
            try:
                command = input().strip()
            except EOFError:
                raise SystemExit(0) from None
            if command in ("s", "step", ""):
                self.stepping = True
                return
            if command in ("c", "continue"):
                self.stepping = False
                return
            if command in ("q", "quit"):
                raise SystemExit(0)
            if command == "vars":
                current = env
                seen = set()
                while current:
                    for name, value in current.values.items():
                        if name not in seen:
                            print(f"{name} = {value!r}"[:500], file=sys.stderr)
                            seen.add(name)
                    current = current.parent
            elif command.startswith("p "):
                try:
                    print(repr(env.load(command[2:].strip()))[:500], file=sys.stderr)
                except ValueError as error:
                    print(error, file=sys.stderr)
            else:
                print("s avançar, c continuar, vars listar, p nome consultar, q sair", file=sys.stderr)

