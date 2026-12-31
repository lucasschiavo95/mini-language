"""Interactive line debugger for Mini programs."""
import sys

from mini_runtime.runtime.display import shown

HELP = ("s entrar, n próxima linha, out sair da função, c continuar, vars listar, p nome consultar, "
        "b linha adicionar, d linha remover, breaks listar, h ajuda, q sair")


def show(text):
    print(text, file=sys.stderr)


class Debugger:
    def __init__(self, source, breakpoints=()):
        self.lines = source.splitlines()
        self.breakpoints = set(breakpoints)
        self.stepping = not self.breakpoints
        self.step_depth = None
        self.previous = {}

    def __call__(self, token, op, env, depth, code_id, pc):
        if token is None or not self.stops(token.line, depth, code_id, pc):
            return
        show(f"\nMini linha {token.line}, coluna {token.col}, {op}")
        if token.line <= len(self.lines):
            show(f"  {self.lines[token.line - 1]}")
        while True:
            print("debug> ", end="", file=sys.stderr, flush=True)
            try:
                command = input().strip()
            except EOFError:
                raise SystemExit(0) from None
            if self.resumes(command, depth):
                return
            self.inspect(command, env)

    def stops(self, line, depth, code_id, pc):
        previous = self.previous.get(depth)
        self.previous[depth] = (code_id, line, pc)
        if previous is not None and previous[:2] == (code_id, line) and pc > previous[2]:
            return False
        stepping = self.stepping and (self.step_depth is None or depth <= self.step_depth)
        return stepping or line in self.breakpoints

    def resumes(self, command, depth):
        """Apply a command that continues the program."""
        if command in ("q", "quit"):
            raise SystemExit(0)
        if command in ("s", "step", ""):
            self.stepping, self.step_depth = True, None
        elif command in ("n", "next"):
            self.stepping, self.step_depth = True, depth
        elif command == "out":
            self.stepping, self.step_depth = depth > 0, depth - 1
        elif command in ("c", "continue"):
            self.stepping, self.step_depth = False, None
        else:
            return False
        return True

    def inspect(self, command, env):
        action, _, argument = command.partition(" ")
        argument = argument.strip()
        if command == "breaks":
            show("Pontos de parada: " + (", ".join(map(str, sorted(self.breakpoints))) or "nenhum"))
        elif command == "vars":
            for name, value in env.visible().items():
                show(f"{name} = {shown(value)}"[:500])
        elif action == "p" and argument:
            try:
                show(shown(env.load(argument))[:500])
            except ValueError as error:
                show(error)
        elif action in ("b", "d") and argument:
            self.change_breakpoint(action, argument)
        else:
            show(HELP)

    def change_breakpoint(self, action, argument):
        if not argument.isdecimal() or not 1 <= int(argument) <= len(self.lines):
            show("Informe uma linha válida do arquivo")
        elif action == "b":
            self.breakpoints.add(int(argument))
        else:
            self.breakpoints.discard(int(argument))
