"""Control-flow verification for decoded Mini bytecode."""
from collections import deque

# Values that each instruction needs on the stack and how it changes the height.
STACK = {
    **dict.fromkeys(("PUSH", "LOAD", "FUNCTION", "ITER_NEXT", "ITER_VALUE"), (0, 1)),
    **dict.fromkeys(("DECLARE", "CONST", "STORE", "POP", "PRINT", "ITER_INIT", "ITER_PAIRS", "JUMP_IF_FALSE"), (1, -1)),
    **dict.fromkeys(("NEG", "NOT", "CHECK_BOOL", "FIELD", "METHOD", "PROPAGATE", "IS_VARIANT", "VARIANT_FIELD"), (1, 0)),
    **dict.fromkeys(("ADD", "SUB", "MUL", "DIV", "MOD", "IDIV", "BAND", "BOR", "BXOR", "SHL", "SHR", "EQ", "NE", "LT", "LE", "GT", "GE", "IN",
                     "INDEX", "APPEND"), (2, -1)),
    **dict.fromkeys(("ENTER", "LEAVE", "UNWIND", "ITER_END", "JUMP", "LOOP_DISPATCH", "ESCAPE", "RETURN",
                     "RETURN_NOTHING", "DEF", "EXTERN", "STRUCT", "ENUM", "TRY"), (0, 0)),
    **dict.fromkeys(("SLICE", "PUT"), (3, -2)),
    "SET_INDEX": (3, -3),
    "SET_FIELD": (2, -2),
}


def jump_targets(op, args):
    if op in ("JUMP", "JUMP_IF_FALSE", "ITER_NEXT"):
        return args[:1]
    return args[:2] if op == "LOOP_DISPATCH" else ()


def stack_effect(op, args):
    if op in ("LIST", "DICT"):
        need = args[0] * (2 if op == "DICT" else 1)
        return need, 1 - need
    if op == "UNPACK":
        return 1, args[0] - 1
    if op in ("CALL", "CALL_NAMED"):
        return args[1], 1 - args[1]
    if op == "CALL_VARIABLE":
        return args[2], 1 - args[2]
    if op in ("CALL_VALUE", "CALL_METHOD"):
        return args[0] + 1, -args[0]
    if op == "LAMBDA":
        return args[1], 1 - args[1]
    return STACK.get(op)


def misplaced(op, state, function, protected):
    """Return why an instruction cannot appear in this context, or None."""
    height, _, iterators = state
    if op == "PROPAGATE" and not function:
        return "? fora de função"
    if op in ("RETURN", "RETURN_NOTHING") and (not function or height != (op == "RETURN")):
        return "retorno inválido"
    if op == "ESCAPE" and not protected:
        return "saída de laço fora de try"
    if op in ("ITER_NEXT", "ITER_VALUE", "ITER_END") and not iterators:
        return "iterador ausente"
    return None


def next_states(pc, op, args, state, change, leaving):
    """Return every position that can follow an instruction and its state."""
    height, scopes, iterators = state
    after = (height + change, scopes - leaving + (op == "ENTER"),
             iterators + (op in ("ITER_INIT", "ITER_PAIRS")) - (op == "ITER_END"))
    # A finished iteration jumps without pushing an item; a loop that goes on keeps its scopes.
    jump = state if op == "ITER_NEXT" else after
    following = [(target, jump) for target in jump_targets(op, args)]
    if op != "JUMP":
        following.append((pc + 1, state if op == "LOOP_DISPATCH" else after))
    return following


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
        elif op == "LAMBDA":
            verify(args[0].code, function=True)
        elif op == "TRY":
            for child in (args[0], args[2], args[3]):
                verify(child, function=function, protected=True)
        problem = misplaced(op, state, function, protected)
        if problem:
            fail(pc, problem)
        if op in ("RETURN", "RETURN_NOTHING", "ESCAPE"):
            continue
        need, change = effect
        if state[0] < need:
            fail(pc, "pilha insuficiente")
        leaving = {"LEAVE": 1, "UNWIND": args[0] if args else 0, "LOOP_DISPATCH": args[-1] if args else 0}.get(op, 0)
        if leaving > state[1]:
            fail(pc, "escopo insuficiente")
        pending.extend(next_states(pc, op, args, state, change, leaving))
    return code
