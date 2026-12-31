"""Sets of int, bool or string, which keep the order in which the values came."""
from mini_runtime.runtime.display import shown
from mini_runtime.runtime.keys import KEY_TYPES


class Set:
    __slots__ = ("items", "kind")

    def __init__(self, items=()):
        self.items = dict.fromkeys(items)
        self.kind = type(next(iter(self.items))) if self.items else None  # The type of the values.

    def __len__(self):
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def __contains__(self, item):
        """Tell whether a value is in the set, where 1 and true are different."""
        return type(item) is self.kind and item in self.items

    def __eq__(self, other):
        return isinstance(other, Set) and self.items == other.items

    __hash__ = None

    def __str__(self):
        return f"{{{', '.join(map(shown, self.items))}}}" if self.items else "set()"

    __repr__ = __str__

    def copy(self):
        return Set(self.items)

    def accepts(self, item):
        """Tell whether a value has the type of the others."""
        return type(item) is self.kind if self.items else type(item) in KEY_TYPES

    def add(self, item):
        self.kind = type(item)
        self.items[item] = None

    def remove(self, item):
        """Take out a value and tell whether it was there."""
        found = item in self
        if found:
            del self.items[item]
        return found


def make_set(values):
    """Create a set from the elements of a list."""
    if len(values) > 1 or values and type(values[0]) is not list:
        raise ValueError("set exige uma lista, ou nada para um conjunto vazio")
    items = values[0] if values else ()
    kinds = set(map(type, items))
    if len(kinds) > 1 or not kinds.issubset(KEY_TYPES):
        raise ValueError("os valores de um conjunto devem ser todos string, int ou bool")
    return Set(items)


def two_sets(name, values):
    if len(values) != 2 or not all(type(value) is Set for value in values):
        raise ValueError(f"{name} exige dois conjuntos")
    first, second = values
    if first and second and first.kind is not second.kind:
        raise ValueError(f"{name} exige dois conjuntos do mesmo tipo")
    return first, second


def union(first, second):
    return Set({**first.items, **second.items})


def intersection(first, second):
    return Set(item for item in first if item in second.items)


def difference(first, second):
    return Set(item for item in first if item not in second.items)
