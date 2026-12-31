"""Comparison of values that may hold many others, one inside another."""

FLAT = frozenset((int, float, bool, str))


def same(left, right):
    """Tell whether two values are equal, without a recursion, which a long chain of structures would exhaust."""
    pending = [(left, right)]
    while pending:
        left, right = pending.pop()
        if left is right:
            continue
        kind = type(left)
        if kind is not type(right):
            if left != right:
                return False
        elif kind is list:
            if len(left) != len(right):
                return False
            if FLAT.issuperset(map(type, left)):
                if left != right:
                    return False
            else:
                pending += zip(left, right)
        elif kind is dict:
            if left.keys() != right.keys():
                return False
            pending += [(value, right[key]) for key, value in left.items()]
        elif hasattr(kind, "held"):
            if left.shape() != right.shape():
                return False
            pending += zip(left.held(), right.held())
        elif left != right:
            return False
    return True
