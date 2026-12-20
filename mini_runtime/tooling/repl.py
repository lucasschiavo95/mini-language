from copy import deepcopy
from pathlib import Path

from mini_runtime.semantics.checker import check
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.lexer import tokenize
from mini_runtime.frontend.modules import link
from mini_runtime.frontend.optimizer import fold
from mini_runtime.frontend.parser import Function, Extern, Import, Struct
from mini_runtime.runtime.vm import execute


def interact(typed=False, optimize=False, limits=None):
    from mini_runtime.runtime.limits import Budget
    budget = Budget(limits)
    try:
        _interact(typed, optimize, budget)
    finally:
        budget.close()


def _interact(typed, optimize, budget):
    print("Mini interativo. Use :help para ajuda e :quit para sair.")
    history = ""
    state = {}
    while True:
        try:
            line = input("Mini> ")
            if line.strip() == ":quit":
                return
            if line.strip() == ":help":
                print(":quit sair, :reset limpar estado, :help mostrar ajuda")
                continue
            if line.strip() == ":reset":
                history, state = "", {}
                print("Estado limpo.")
                continue
            if not line.strip():
                continue
            source = line
            while True:
                tokens = tokenize(source)
                balance = sum(1 if t.value in ("{", "(", "[") else
                              -1 if t.value in ("}", ")", "]") else 0 for t in tokens)
                if balance <= 0:
                    break
                source += "\n" + input("... ")
            current = parse_source(source)
            combined = history + "\n" + source
            nodes = link(parse_source(combined), Path.cwd())
            if typed:
                check(nodes)
            count = sum(not isinstance(n, (Function, Extern, Import, Struct)) for n in current)
            functions = [n for n in nodes if isinstance(n, (Function, Extern, Struct))]
            statements = [n for n in nodes if not isinstance(n, (Function, Extern, Struct))]
            fresh = statements[-count:] if count else []
            if optimize:
                functions, fresh = fold(functions), fold(fresh)
            code = Compiler().program(functions + fresh)
            trial = deepcopy(state)
            execute(code, state=trial, budget=budget)
            state, history = trial, combined
        except (EOFError, KeyboardInterrupt):
            print()
            return
        except (ValueError, ZeroDivisionError, OverflowError, OSError) as error:
            print(f"Erro: {error}")







