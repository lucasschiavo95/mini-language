"""Interactive line debugger for Mini programs."""
import sys

HELP = "s entrar, n próxima linha, out sair da função, c continuar, vars listar, p nome consultar, b linha adicionar, d linha remover, breaks listar, h ajuda, q sair"

class Debugger:
    def __init__(self, source, breakpoints=()):
        self.lines = source.splitlines()
        self.breakpoints = set(breakpoints)
        self.stepping = not self.breakpoints
        self.step_depth = None
        self.previous = {}

    def __call__(self, token, op, env, depth, code_id, pc):
        if token is None:
            return
        line = token.line
        previous = self.previous.get(depth)
        boundary = previous is None or previous[:2] != (code_id, line) or pc <= previous[2]
        self.previous[depth] = (code_id, line, pc)
        step = self.stepping and (self.step_depth is None or depth <= self.step_depth)
        if not boundary or not (step or line in self.breakpoints):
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
                self.step_depth = None
                return
            if command in ("n", "next", "out"):
                self.stepping = command != "out" or depth > 0
                self.step_depth = depth - 1 if command == "out" else depth
                return
            if command in ("c", "continue"):
                self.stepping = False
                self.step_depth = None
                return
            if command in ("q", "quit"):
                raise SystemExit(0)
            if command in ("h", "help", "?"):
                print(HELP, file=sys.stderr)
                continue
            if command == "breaks":
                print("Pontos de parada:", ", ".join(map(str, sorted(self.breakpoints))) or "nenhum", file=sys.stderr)
                continue
            if command.startswith(("b ", "d ")):
                action, number = command.split(maxsplit=1)
                try:
                    number = int(number)
                    if not 1 <= number <= len(self.lines):
                        raise ValueError
                except ValueError:
                    print("Informe uma linha válida do arquivo", file=sys.stderr)
                    continue
                if action == "b":
                    self.breakpoints.add(number)
                else:
                    self.breakpoints.discard(number)
                continue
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
                print(HELP, file=sys.stderr)

