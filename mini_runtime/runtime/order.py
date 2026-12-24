"""The order of values: numbers, texts and tuples of them, whose first different values decide."""
from mini_runtime.semantics.type_algebra import Record, is_tuple

ORDERED = (int, float, str)


def order_kind(value):
    """Return what a value must share with another to be compared with it, or None if it has no order."""
    if type(value) in ORDERED:
        return type(value)
    if type(value) is not Record or not is_tuple(value.type_name):
        return None
    kinds = tuple(map(order_kind, value.values.values()))
    return None if None in kinds else kinds


def order_key(value):
    return tuple(map(order_key, value.values.values())) if type(value) is Record else value


def order_keys(items):
    """Return values that Python orders as the items, or None if the items have no order among them."""
    kinds = set(map(type, items))
    if len(kinds) <= 1 and kinds.issubset(ORDERED):
        return items
    if kinds != {Record}:
        return None
    kinds = set(map(order_kind, items))
    return None if len(kinds) > 1 or None in kinds else list(map(order_key, items))


def arranged(items, keys):
    """Return the items in the order of their keys. Equal keys keep the order of the items."""
    return sorted(items) if keys is items else [items[i] for i in sorted(range(len(items)), key=keys.__getitem__)]
