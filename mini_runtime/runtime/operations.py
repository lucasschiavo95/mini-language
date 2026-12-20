"""Shared bytecode operators."""
import operator

BINARY = {
    "ADD": operator.add, "SUB": operator.sub, "MUL": operator.mul, "DIV": operator.truediv,
    "EQ": operator.eq, "NE": operator.ne, "LT": operator.lt, "LE": operator.le,
    "GT": operator.gt, "GE": operator.ge,
}


OPERATOR_OPS = {*BINARY, "NEG", "NOT", "CHECK_BOOL"}


def execute_operator(op, stack):
    from mini_runtime.runtime.runtime_values import boolean
    if op == "NEG":
        value = stack.pop()
        if type(value) not in (int, float):
            raise ValueError("Negação aritmética exige número")
        from mini_runtime.runtime.numeric import check_number
        stack.append(check_number(-value))
    elif op == "NOT":
        stack.append(not boolean(stack.pop()))
    elif op == "CHECK_BOOL":
        boolean(stack[-1])
    elif op in BINARY:
        right, left = stack.pop(), stack.pop()
        if op in ("EQ", "NE"):
            if type(left) is not type(right) and not (
                type(left) in (int, float) and type(right) in (int, float)
            ):
                raise ValueError("Tipos incompatíveis na comparação")
        elif op == "ADD" and type(left) is str and type(right) is str:
            pass
        elif type(left) not in (int, float) or type(right) not in (int, float):
            raise ValueError("Operação exige números ou duas strings para +")
        if type(left) in (int, float) and type(right) in (int, float):
            from mini_runtime.runtime.numeric import arithmetic, check_number
            if type(left) is not type(right):
                raise ValueError("números de tipos diferentes exigem conversão explícita")
            if op in ("ADD", "SUB", "MUL", "DIV"):
                stack.append(arithmetic(op, left, right))
                return
            check_number(left)
            check_number(right)
        stack.append(BINARY[op](left, right))
