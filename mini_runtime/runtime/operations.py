"""Shared bytecode operators."""
import math
import operator
from mini_runtime.runtime.numeric import arithmetic, check_number, shift
from mini_runtime.runtime.environment import boolean
from mini_runtime.runtime.frozen import Frozen
from mini_runtime.runtime.keys import holds
from mini_runtime.runtime.order import order_keys
from mini_runtime.runtime.sets import Set
from mini_runtime.semantics.type_algebra import Record

BINARY = {
    "ADD": operator.add, "SUB": operator.sub, "MUL": operator.mul, "DIV": operator.truediv, "MOD": operator.mod,
    "IDIV": operator.floordiv,
    "BAND": operator.and_, "BOR": operator.or_, "BXOR": operator.xor,
    "SHL": lambda value, count: shift("SHL", value, count), "SHR": lambda value, count: shift("SHR", value, count),
    "EQ": operator.eq, "NE": operator.ne, "LT": operator.lt, "LE": operator.le,
    "GT": operator.gt, "GE": operator.ge, "IN": lambda item, container: contains(container, item),
}
OPERATIONS = {
    "+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV", "%": "MOD", "//": "IDIV",
    "&": "BAND", "|": "BOR", "^": "BXOR", "<<": "SHL", ">>": "SHR",
    "==": "EQ", "!=": "NE", "<": "LT", "<=": "LE", ">": "GT", ">=": "GE",
    "in": "IN",
}
ARITHMETIC = {"ADD", "SUB", "MUL", "DIV", "MOD", "IDIV"}
BITS = {"BAND", "BOR", "BXOR", "SHL", "SHR"}
ORDER = {"LT", "LE", "GT", "GE"}
TEXT = {"ADD", *ORDER}
NUMERIC = (int, float)
DIRECT = {"ADD": operator.add, "SUB": operator.sub, "MUL": operator.mul, "MOD": operator.mod}
COMPARISONS = {op: BINARY[op] for op in ("EQ", "NE", "LT", "LE", "GT", "GE")}
OPERATOR_OPS = {*BINARY, "NEG", "NOT", "CHECK_BOOL"}


def direct(op, stack, safe_int, max_text):
    """Return the result of a common operation, or None to take the general path, which reports the errors.

    The values on the stack were already checked, so only the size of a new number or text matters.
    """
    if len(stack) < 2:
        return None
    left, right = stack[-2], stack[-1]
    kind = type(left)
    if kind is not type(right):
        return None
    if kind is int or kind is float:
        if op in COMPARISONS:
            return COMPARISONS[op](left, right)
        if op in DIRECT and (right or op != "MOD"):
            result = DIRECT[op](left, right)
            if -safe_int <= result <= safe_int if kind is int else math.isfinite(result):
                return result
        elif kind is int and op in BITS and op != "SHL" and 0 <= right <= 63:
            return BINARY[op](left, right)
    elif kind is str and op == "ADD" and len(left) + len(right) <= max_text:
        return left + right
    return None


def contains(container, item):
    """Tell whether a collection has an element or key, or a string has a piece of text."""
    kind = type(container)
    if kind is str:
        if type(item) is not str:
            raise ValueError("in exige string para procurar em string")
        return item in container
    if kind is dict:
        return holds(container, item)
    if kind is Set:
        return item in container
    if kind not in (list, Frozen):
        raise ValueError("in exige string, lista, dicionário ou conjunto")
    return any(type(value) is type(item) and value == item for value in container)


def execute_binary(op, left, right):
    if op == "IN":
        return contains(right, left)
    kind = type(left)
    same = kind is type(right)
    if op in BITS and not (same and kind is int):
        raise ValueError("operadores de bits exigem dois valores int")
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
    elif op in ORDER and same and kind is Record and (keys := order_keys([left, right])):
        left, right = keys
    elif not same or not (kind is str and op in TEXT or kind is list and op == "ADD"):
        raise ValueError("Operação exige números, duas strings para somar e comparar, duas listas para juntar ou duas tuplas para comparar")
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
