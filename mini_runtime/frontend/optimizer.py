from dataclasses import fields, is_dataclass

from mini_runtime.frontend.parser import Binary, Literal, Unary, Function, If, While, For, Try, Return, Break, Continue
from mini_runtime.runtime.operations import execute_operator
from mini_runtime.runtime.numeric import check_number


OPS = {
    "+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV",
    "==": "EQ", "!=": "NE", "<": "LT", "<=": "LE", ">": "GT", ">=": "GE",
}


def trim_unreachable(statements):
    """Remove statements after an unconditional exit from the same block."""
    for index, statement in enumerate(statements):
        if isinstance(statement, (Return, Break, Continue)):
            return statements[:index + 1]
    return statements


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
    if isinstance(node, (Function, If, While, For, Try)):
        for name in ("body", "otherwise", "handler", "final"):
            block = getattr(node, name, None)
            if isinstance(block, list):
                setattr(node, name, trim_unreachable(block))
    result = None
    if isinstance(node, Unary) and isinstance(node.operand, Literal):
        value = node.operand.value
        if node.op == "-" and type(value) in (int, float):
            try:
                result = check_number(-value)
            except ValueError:
                pass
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
                stack = [a, b]
                execute_operator(OPS[node.op], stack)
                result = stack[0]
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



