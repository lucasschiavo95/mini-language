"""Interactive terminal that keeps the state of accepted entries."""
from copy import deepcopy
from dataclasses import fields, is_dataclass
from pathlib import Path

from mini_runtime.frontend.ast_nodes import (
    DECLARATIONS, Call, CallValue, ExpressionStatement, Function, Import, Lambda, Print, Return, is_test,
)
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.defaults import place_constants
from mini_runtime.frontend.diagnostics import describe
from mini_runtime.frontend.lexer import UnfinishedString, tokenize
from mini_runtime.frontend.methods import chosen_at_run_time, short_name
from mini_runtime.frontend.modules import link
from mini_runtime.frontend.optimizer import fold
from mini_runtime.runtime.limits import Budget
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check

# These only confirm that they ran.
ACTIONS = {"append", "assert", "eprint", "fail", "log_info", "log_warn", "log_error", "write_text"}


def returns_value(node):
    if isinstance(node, (list, tuple)):
        return any(map(returns_value, node))
    if isinstance(node, Return):
        return node.value is not None
    return is_dataclass(node) and not isinstance(node, Lambda) and any(returns_value(getattr(node, field.name)) for field in fields(node))


def show_result(nodes):
    """Print the value of an entry that ends in an expression."""
    last = nodes[-1] if nodes else None
    if not isinstance(last, ExpressionStatement):
        return
    if isinstance(last.value, (Call, CallValue)) and not getattr(last, "gives_value", True):
        return
    called = [node for node in nodes if isinstance(node, Function) and node.method and chosen_at_run_time(last.value, [short_name(node)])]
    if called and not any(map(returns_value, called)):
        return
    if isinstance(last.value, Call) and not getattr(last.value, "calls_value", False):
        function = next((node for node in nodes if isinstance(node, Function) and node.name == last.value.name), None)
        if not returns_value(function) if function else last.value.name in ACTIONS:
            return
    nodes[-1] = Print(last.value)
    nodes[-1].token = last.token


class Session:
    def __init__(self, typed, optimize, budget):
        self.typed = typed
        self.optimize = optimize
        self.budget = budget
        self.reset()

    def reset(self):
        self.entries = []
        self.state = {}

    def run(self, source):
        """Run an entry and keep its effects only if it succeeds."""
        current = parse_source(source)
        if any(map(is_test, current)):
            raise ValueError("os blocos de teste ficam em um arquivo e rodam com mini test")
        count = sum(not isinstance(node, (*DECLARATIONS, Import)) for node in current)
        # Each entry keeps its own line numbers; the name tells apart errors in earlier entries.
        earlier = [node for number, entry in enumerate(self.entries, 1)
                   for node in parse_source(entry, source_name=f"<entrada {number}>")]
        nodes = link(earlier + current, Path.cwd())
        place_constants(nodes)  # Those of earlier entries do not run again below.
        if self.typed:
            check(nodes)
        if count:
            show_result(nodes)
        program = [node for node in nodes if isinstance(node, DECLARATIONS)]
        commands = [node for node in nodes if not isinstance(node, DECLARATIONS)]
        # The constants of a module get their values when it is first imported.
        known = self.state["globals"].values if self.state else {}
        program += [node for node in commands if hasattr(node, "module") and node.name not in known]
        if count:
            program += commands[-count:]
        if self.optimize:
            program = fold(program)
        trial = deepcopy(self.state)
        self.budget.restart()
        try:
            code = Compiler().program(program)
            code.typed = self.typed
            execute(code, state=trial, budget=self.budget)
        except KeyboardInterrupt:
            raise ValueError("Interrompido") from None
        self.state = trial
        self.entries.append(source)


def read_entry():
    """Read a line and its continuation while a bracket or a multi-line string is open."""
    source = input("Mini> ")
    while not source.strip().startswith(":"):
        try:
            values = [token.value for token in tokenize(source) if token.kind == "OP"]
        except UnfinishedString:
            values = ["("]
        if sum(value in ("{", "(", "[") for value in values) <= sum(value in ("}", ")", "]") for value in values):
            break
        source += "\n" + input("... ")
    return source


def interact(typed=False, optimize=False, limits=None):
    budget = Budget(limits)
    session = Session(typed, optimize, budget)
    print("Mini interativo. Use :help para ajuda e :quit para sair.")
    try:
        while True:
            source = None
            try:
                source = read_entry()
                command = source.strip()
                if command == ":quit":
                    return
                if command == ":help":
                    print(":quit sair, :reset limpar estado, :help mostrar ajuda")
                elif command == ":reset":
                    session.reset()
                    print("Estado limpo.")
                elif command:
                    session.run(source)
            except (EOFError, KeyboardInterrupt):
                print()
                return
            except RecursionError:
                print("Erro: limite de recursão atingido")
            except (ValueError, ArithmeticError, OSError) as error:
                print(f"Erro: {describe(error, source)}")
    finally:
        budget.close()
