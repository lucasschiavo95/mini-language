"""Control-flow verification for decoded Mini bytecode."""
from collections import deque

UNARY = {"NEG", "NOT", "CHECK_BOOL", "FIELD"}
BINARY = {"ADD", "SUB", "MUL", "DIV", "EQ", "NE", "LT", "LE", "GT", "GE", "INDEX"}


def verify(code, *, function=False, protected=False):
    """Check stack, scope and iterator state on every reachable control-flow edge."""
    pending = deque([(0, (0, 0, 0))])
    states = {}
    size = len(code)

    def fail(pc, message):
        raise ValueError(f"Bytecode inválido na instrução {pc}: {message}")

    def edge(pc, state):
        if not 0 <= pc <= size:
            fail(pc, "salto fora do código")
        pending.append((pc, state))

    while pending:
        pc, state = pending.popleft()
        if pc in states:
            if states[pc] != state:
                fail(pc, "estados incompatíveis na junção de fluxos")
            continue
        states[pc] = state
        height, scopes, iterators = state
        if pc == size:
            if height or scopes or iterators:
                fail(pc, "pilha, escopos ou iteradores pendentes")
            continue
        op, *args = code[pc]
        if op == "DEF":
            verify(args[1].code, function=True)
        if op == "TRY":
            for child in (args[0], args[2], args[3]):
                verify(child, function=function, protected=True)
        need = change = 0
        if op in ("PUSH", "LOAD"):
            change = 1
        elif op in ("DECLARE", "CONST", "STORE", "POP", "PRINT"):
            need, change = 1, -1
        elif op == "PROPAGATE":
            if not function:
                fail(pc, "? fora de função")
            need = 1
        elif op in UNARY:
            need = 1
        elif op in BINARY:
            need, change = 2, -1
        elif op == "SET_INDEX":
            need, change = 3, -3
        elif op in ("LIST", "DICT"):
            need = args[0] * (2 if op == "DICT" else 1)
            change = 1 - need
        elif op in ("CALL", "CALL_NAMED"):
            need = args[1]
            change = 1 - need
        elif op == "ENTER":
            scopes += 1
        elif op in ("LEAVE", "UNWIND"):
            count = 1 if op == "LEAVE" else args[0]
            if count > scopes:
                fail(pc, "escopo insuficiente")
            scopes -= count
        elif op == "ITER_INIT":
            need, change = 1, -1
            iterators += 1
        elif op == "ITER_END":
            if not iterators:
                fail(pc, "iterador ausente")
            iterators -= 1
        elif op == "ITER_NEXT":
            if not iterators:
                fail(pc, "iterador ausente")
            edge(args[0], (height, scopes, iterators))
            change = 1
        elif op == "RETURN":
            if not function or height != 1:
                fail(pc, "retorno inválido")
            continue
        elif op == "ESCAPE":
            if not protected:
                fail(pc, "saída de laço fora de try")
            continue
        elif op == "LOOP_DISPATCH":
            if args[2] > scopes:
                fail(pc, "escopo insuficiente")
            for target in args[:2]:
                edge(target, (height, scopes - args[2], iterators))
        elif op == "JUMP":
            edge(args[0], (height, scopes, iterators))
            continue
        elif op == "JUMP_IF_FALSE":
            need, change = 1, -1
        elif op not in ("DEF", "EXTERN", "STRUCT", "TRY"):
            fail(pc, f"operação desconhecida {op}")
        if height < need:
            fail(pc, "pilha insuficiente")
        height += change
        if op == "JUMP_IF_FALSE":
            edge(args[0], (height, scopes, iterators))
        edge(pc + 1, (height, scopes, iterators))
    return code
