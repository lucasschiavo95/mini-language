"""Constant folding and removal of unreachable statements."""
from dataclasses import fields, is_dataclass

from mini_runtime.frontend.ast_nodes import Binary, Break, Case, Continue, For, Function, If, Lambda, Literal, Return, Try, Unary, While
from mini_runtime.runtime.numeric import check_number
from mini_runtime.runtime.operations import OPERATIONS, execute_binary

MAX_FOLDED_TEXT = 4096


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
    if isinstance(node, (Function, Lambda, If, Case, While, For, Try)):
        for name in ("body", "otherwise", "handler", "final"):
            block = getattr(node, name, None)
            if isinstance(block, list):
                setattr(node, name, trim_unreachable(block))
        return node
    try:
        result = constant(node)
    except (ArithmeticError, ValueError):
        return node  # The same error must happen at run time.
    if result is None:
        return node
    replacement = Literal(result)
    replacement.token = node.token
    return replacement


def constant(node):
    """Return the value of an operation on literals, or None if it has to stay."""
    if isinstance(node, Unary) and isinstance(node.operand, Literal):
        value = node.operand.value
        if node.op == "-" and type(value) in (int, float):
            return check_number(-value)
        if node.op == "~" and type(value) is int:
            return ~value
        return not value if node.op == "not" and type(value) is bool else None
    if not isinstance(node, Binary) or not isinstance(node.left, Literal):
        return None
    left = node.left.value
    if node.op in ("and", "or"):
        return left if type(left) is bool and left == (node.op == "or") else None
    if not isinstance(node.right, Literal) or node.op not in OPERATIONS:
        return None
    result = execute_binary(OPERATIONS[node.op], left, node.right.value)
    return None if type(result) is str and len(result) > MAX_FOLDED_TEXT else result
