"""The text of a value, for print, messages and the debugger."""

SAME_IN_PYTHON = {int, float, str}


def shown(value):
    """Return the text of a value inside a collection, where a string has quotes."""
    kind = type(value)
    if kind is bool:
        return "true" if value else "false"
    if kind is list and not SAME_IN_PYTHON.issuperset(map(type, value)):
        return f"[{', '.join(map(shown, value))}]"
    if kind is dict and not SAME_IN_PYTHON.issuperset(map(type, [*value, *value.values()])):
        return f"{{{', '.join(f'{shown(key)}: {shown(item)}' for key, item in value.items())}}}"
    return repr(value)


def text_of(value):
    """Return the text of a value by itself."""
    return value if type(value) is str else shown(value)
