"""Shared bytecode operators."""
import operator
from mini_runtime.runtime.numeric import arithmetic, check_number
from mini_runtime.runtime.environment import boolean
from mini_runtime.runtime.frozen import Frozen

BINARY = {
    "ADD": operator.add, "SUB": operator.sub, "MUL": operator.mul, "DIV": operator.truediv, "MOD": operator.mod,
    "IDIV": operator.floordiv,
    "EQ": operator.eq, "NE": operator.ne, "LT": operator.lt, "LE": operator.le,
    "GT": operator.gt, "GE": operator.ge, "IN": lambda item, container: contains(container, item),
}
OPERATIONS = {
    "+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV", "%": "MOD", "//": "IDIV",
    "==": "EQ", "!=": "NE", "<": "LT", "<=": "LE", ">": "GT", ">=": "GE",
    "in": "IN",
}
ARITHMETIC = {"ADD", "SUB", "MUL", "DIV", "MOD", "IDIV"}
TEXT = {"ADD", "LT", "LE", "GT", "GE"}
NUMERIC = (int, float)
OPERATOR_OPS = {*BINARY, "NEG", "NOT", "CHECK_BOOL"}


def contains(container, item):
    """Tell whether a list or dictionary has an element or key, or a string has a piece of text."""
    kind = type(container)
    if kind is str:
        if type(item) is not str:
            raise ValueError("in exige string para procurar em string")
        return item in container
    if kind is dict:
        return type(item) in (str, int, bool) and item in container and type(next(iter(container))) is type(item)
    if kind not in (list, Frozen):
        raise ValueError("in exige string, lista ou dicionário")
    return any(type(value) is type(item) and value == item for value in container)


def execute_binary(op, left, right):
    if op == "IN":
        return contains(right, left)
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
    elif not same or not (kind is str and op in TEXT or kind is list and op == "ADD"):
        raise ValueError("Operação exige números, duas strings para somar e comparar ou duas listas para juntar")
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
