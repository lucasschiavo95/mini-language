"""Sets of keys, which keep the order in which the values came."""
from mini_runtime.runtime.display import shown
from mini_runtime.runtime.keys import ALLOWED_KEYS, key_kind, shared_kind


class Set:
    __slots__ = ("items", "kind")

    def __init__(self, items=()):
        self.items = dict.fromkeys(items)
        self.kind = key_kind(next(iter(self.items))) if self.items else None  # The type of the values.

    def __len__(self):
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def __contains__(self, item):
        """Tell whether a value is in the set, where 1 and true are different."""
        return (type(item) is self.kind or self.kind is not None and key_kind(item) == self.kind) and item in self.items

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
        kind = key_kind(item)
        return kind == self.kind if self.items else kind is not None

    def add(self, item):
        self.kind = key_kind(item)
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
    if items and shared_kind(items) is None:
        raise ValueError(f"os valores de um conjunto devem ser todos {ALLOWED_KEYS}")
    return Set(items)


def two_sets(name, values):
    if len(values) != 2 or not all(type(value) is Set for value in values):
        raise ValueError(f"{name} exige dois conjuntos")
    first, second = values
    if first and second and first.kind != second.kind:
        raise ValueError(f"{name} exige dois conjuntos do mesmo tipo")
    return first, second


def union(first, second):
    return Set({**first.items, **second.items})


def intersection(first, second):
    return Set(item for item in first if item in second.items)


def difference(first, second):
    return Set(item for item in first if item not in second.items)
