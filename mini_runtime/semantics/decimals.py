"""Integers written in the program where a float is expected, as in let price: float = 1."""
from itertools import combinations

from mini_runtime.frontend.ast_nodes import Call, DictLiteral, ListLiteral, Literal, Unary
from mini_runtime.runtime.numeric import INT_MAX, INT_MIN
from mini_runtime.semantics.type_algebra import is_tuple, split_type

VARIANT_TYPES = {"Some": 0, "Ok": 0, "Err": -1}  # Which argument of Option or Result each variant holds.


def integer(node):
    """Return the literal of an integer that may have a sign and fits in a float, or None."""
    if isinstance(node, Unary) and node.op == "-":
        node = node.operand
    # The value of a constant keeps the type of the constant.
    if not isinstance(node, Literal) or type(node.value) is not int or getattr(node, "constant", False):
        return None
    return node if INT_MIN <= node.value <= INT_MAX and int(float(node.value)) == node.value else None


def make_float(node):
    """Turn an integer written in the program into a float and tell whether it was one."""
    literal = integer(node)
    if literal:
        literal.value = float(literal.value)
    return literal is not None


def fit(node, kind):
    """Turn into floats the integers that a value written in the program has where its type asks for them."""
    base, args = split_type(kind)
    if kind == "float":
        make_float(node)
    elif isinstance(node, ListLiteral) and base == "list" and len(args) == 1:
        for item in node.items:
            fit(item, args[0])
    elif isinstance(node, DictLiteral) and base == "dict" and len(args) == 2:
        for _, value in node.items:
            fit(value, args[1])
    elif isinstance(node, Call) and node.name in VARIANT_TYPES and base in ("Option", "Result") and args and len(node.args) == 1:
        fit(node.args[0], args[VARIANT_TYPES[node.name]])
    elif isinstance(node, Call) and is_tuple(node.name) and node.name == base and len(node.args) == len(args):
        for item, wanted in zip(node.args, args):
            fit(item, wanted)


def fit_call(nodes, types, check):
    """Return what check says of the types of the arguments of a built-in that refused them, now with floats.

    The fewest integers become floats: in insert(prices, 0, 1), only the last one. None means that this does not help.
    """
    places = [place for place, node in enumerate(nodes) if integer(node)]
    for count in range(1, len(places) + 1):
        for chosen in combinations(places, count):
            try:
                result = check(["float" if place in chosen else kind for place, kind in enumerate(types)])
            except ValueError:
                continue
            for place in chosen:
                make_float(nodes[place])
            return result
    return None
