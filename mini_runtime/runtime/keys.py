"""Keys of dictionaries and values of sets, where 1 and true are different."""

KEY_TYPES = (str, int, bool)


def key_type(values):
    """Return the type of the keys. The last one is quick to find even after many removals from the start."""
    return type(next(reversed(values)))


def holds(values, key):
    """Tell whether a dictionary has a key. Only 0 and 1 can be equal to a key of another type."""
    kind = type(key)
    return kind in KEY_TYPES and key in values and (kind is str or key not in (0, 1) or key_type(values) is kind)
