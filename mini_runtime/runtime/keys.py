"""Keys of dictionaries and values of sets, where 1 and true are different."""

KEY_TYPES = (str, int, bool)
ALLOWED_KEYS = "string, int, bool ou uma tupla deles"


def key_kind(value):
    """Return what a value must share with the other keys: its type or, for a tuple, those of its values. None is not a key."""
    kind = type(value)
    return kind if kind in KEY_TYPES else getattr(value, "key_kind", None)


def key_type(values):
    """Return the type of the keys. The last one is quick to find even after many removals from the start."""
    return key_kind(next(reversed(values)))


def holds(values, key):
    """Tell whether a dictionary has a key. Only 0 and 1 can be equal to a key of another type."""
    kind = type(key)
    if kind in KEY_TYPES:
        return key in values and (kind is str or key not in (0, 1) or key_type(values) is kind)
    kind = key_kind(key)
    return kind is not None and key in values and key_type(values) == kind


def shared_kind(keys):
    """Return the type of all the keys, or None if they are not keys or have different types."""
    kinds = set(map(type, keys))
    if not kinds.issubset(KEY_TYPES):
        kinds = set(map(key_kind, keys))
    return kinds.pop() if len(kinds) == 1 else None
