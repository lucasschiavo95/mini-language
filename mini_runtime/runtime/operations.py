"""Shared bytecode operators."""
import operator
from mini_runtime.runtime.numeric import arithmetic, check_number
from mini_runtime.runtime.environment import boolean

BINARY = {
    "ADD": operator.add, "SUB": operator.sub, "MUL": operator.mul, "DIV": operator.truediv, "MOD": operator.mod,
    "EQ": operator.eq, "NE": operator.ne, "LT": operator.lt, "LE": operator.le,
    "GT": operator.gt, "GE": operator.ge,
}
OPERATIONS = {
    "+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV", "%": "MOD",
    "==": "EQ", "!=": "NE", "<": "LT", "<=": "LE", ">": "GT", ">=": "GE",
}
ARITHMETIC = {"ADD", "SUB", "MUL", "DIV", "MOD"}
NUMERIC = (int, float)
OPERATOR_OPS = {*BINARY, "NEG", "NOT", "CHECK_BOOL"}


def execute_binary(op, left, right):
    kind = type(left)
    same = kind is type(right)
    if same and (kind is int or kind is float):
        if op in ARITHMETIC:
            return arithmetic(op, left, right)
        check_number(left)
        check_number(right)
    elif kind in NUMERIC and type(right) in NUMERIC:
        raise ValueError("números de tipos diferentes exigem conversão explícita")
    elif op in ("EQ", "NE"):
        if not same:
            raise ValueError("Tipos incompatíveis na comparação")
    elif not (op == "ADD" and same and kind is str):
        raise ValueError("Operação exige números ou duas strings para +")
    return BINARY[op](left, right)


def execute_operator(op, stack):
    if op in BINARY:
        right = stack.pop()
        stack[-1] = execute_binary(op, stack[-1], right)
    elif op == "NEG":
        value = stack.pop()
        if type(value) not in NUMERIC:
            raise ValueError("Negação aritmética exige número")
        stack.append(check_number(-value))
    elif op == "NOT":
        stack.append(not boolean(stack.pop()))
    elif op == "CHECK_BOOL":
        boolean(stack[-1])
