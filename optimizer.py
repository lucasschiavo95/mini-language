from dataclasses import fields, is_dataclass

from parser import Binary, Literal, Unary
from vm import BINARY


OPS = {
    "+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV",
    "==": "EQ", "!=": "NE", "<": "LT", "<=": "LE", ">": "GT", ">=": "GE",
}


def fold(node):
    """Fold safe scalar constants after type checking, preserving source positions."""
    if isinstance(node, list):
        return [fold(item) for item in node]
    if isinstance(node, tuple):
        return tuple(fold(item) for item in node)
    if not is_dataclass(node):
        return node
    for field in fields(node):
        setattr(node, field.name, fold(getattr(node, field.name)))
    result = None
    if isinstance(node, Unary) and isinstance(node.operand, Literal):
        value = node.operand.value
        if node.op == "-" and type(value) in (int, float):
            result = -value
        elif node.op == "not" and type(value) is bool:
            result = not value
    elif isinstance(node, Binary) and isinstance(node.left, Literal) and type(node.left.value) is bool and (
        (node.op == "and" and not node.left.value) or (node.op == "or" and node.left.value)
    ):
        result = node.left.value
    elif isinstance(node, Binary) and isinstance(node.left, Literal) and isinstance(node.right, Literal):
        a, b = node.left.value, node.right.value
        numeric = type(a) in (int, float) and type(b) in (int, float)
        same = type(a) is type(b)
        allowed = (node.op in OPS and
                   (numeric or (same and node.op in ("==", "!=")) or
                    (type(a) is str and type(b) is str and node.op == "+")))
        if allowed:
            try:
                result = BINARY[OPS[node.op]](a, b)
                if isinstance(result, str) and len(result) > 4096:
                    result = None
                if type(result) is float:
                    import math
                    if not math.isfinite(result):
                        result = None
            except (ArithmeticError, ValueError):
                result = None
    if result is not None:
        replacement = Literal(result)
        replacement.token = node.token
        return replacement
    return node



