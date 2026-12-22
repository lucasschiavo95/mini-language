"""Control-flow verification for decoded Mini bytecode."""
from collections import deque

# Values that each instruction needs on the stack and how it changes the height.
STACK = {
    **dict.fromkeys(("PUSH", "LOAD", "ITER_NEXT"), (0, 1)),
    **dict.fromkeys(("DECLARE", "CONST", "STORE", "POP", "PRINT", "ITER_INIT", "JUMP_IF_FALSE"), (1, -1)),
    **dict.fromkeys(("NEG", "NOT", "CHECK_BOOL", "FIELD", "PROPAGATE"), (1, 0)),
    **dict.fromkeys(("ADD", "SUB", "MUL", "DIV", "EQ", "NE", "LT", "LE", "GT", "GE", "INDEX"), (2, -1)),
    **dict.fromkeys(("ENTER", "LEAVE", "UNWIND", "ITER_END", "JUMP", "LOOP_DISPATCH", "ESCAPE", "RETURN",
                     "DEF", "EXTERN", "STRUCT", "TRY"), (0, 0)),
    "SET_INDEX": (3, -3),
}


def jump_targets(op, args):
    if op in ("JUMP", "JUMP_IF_FALSE", "ITER_NEXT"):
        return args[:1]
    return args[:2] if op == "LOOP_DISPATCH" else ()


def stack_effect(op, args):
    if op in ("LIST", "DICT"):
        need = args[0] * (2 if op == "DICT" else 1)
        return need, 1 - need
    if op in ("CALL", "CALL_NAMED"):
        return args[1], 1 - args[1]
    return STACK.get(op)


def verify(code, *, function=False, protected=False):
    """Check stack, scope and iterator state on every reachable control-flow edge."""
    pending = deque([(0, (0, 0, 0))])
    states = {}
    size = len(code)

    def fail(pc, message):
        raise ValueError(f"Bytecode inválido na instrução {pc}: {message}")

    while pending:
        pc, state = pending.popleft()
        if not 0 <= pc <= size:
            fail(pc, "salto fora do código")
        if pc in states:
            if states[pc] != state:
                fail(pc, "estados incompatíveis na junção de fluxos")
            continue
        states[pc] = state
        height, scopes, iterators = state
        if pc == size:
            if any(state):
                fail(pc, "pilha, escopos ou iteradores pendentes")
            continue
        op, *args = code[pc]
        effect = stack_effect(op, args)
        if effect is None:
            fail(pc, f"operação desconhecida {op}")
        if op == "DEF":
            verify(args[1].code, function=True)
        elif op == "TRY":
            for child in (args[0], args[2], args[3]):
                verify(child, function=function, protected=True)
        elif op == "PROPAGATE" and not function:
            fail(pc, "? fora de função")
        elif op == "RETURN" and (not function or height != 1):
            fail(pc, "retorno inválido")
        elif op == "ESCAPE" and not protected:
            fail(pc, "saída de laço fora de try")
        elif op in ("ITER_NEXT", "ITER_END") and not iterators:
            fail(pc, "iterador ausente")
        if op in ("RETURN", "ESCAPE"):
            continue
        need, change = effect
        if height < need:
            fail(pc, "pilha insuficiente")
        leaving = {"LEAVE": 1, "UNWIND": args[0] if args else 0, "LOOP_DISPATCH": args[-1] if args else 0}.get(op, 0)
        if leaving > scopes:
            fail(pc, "escopo insuficiente")
        after = (height + change, scopes - leaving + (op == "ENTER"),
                 iterators + (op == "ITER_INIT") - (op == "ITER_END"))
        # A finished iteration jumps without pushing an item; a loop that goes on keeps its scopes.
        jump = (height, scopes, iterators) if op == "ITER_NEXT" else after
        pending.extend((target, jump) for target in jump_targets(op, args))
        if op == "LOOP_DISPATCH":
            after = state
        if op != "JUMP":
            pending.append((pc + 1, after))
    return code
