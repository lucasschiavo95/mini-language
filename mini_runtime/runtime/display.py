"""The text of a value, for print, messages and the debugger."""

SAME_IN_PYTHON = {int, float, str}


def shown(value, quoted=True):
    """Return the text of a value inside a collection, where a string has quotes.

    A list of what is left to write takes the place of a recursion, which a long chain of structures would exhaust.
    """
    written, pending = [], [(value, quoted)]
    while pending:
        part = pending.pop()
        if type(part) is str:
            written.append(part)  # A piece of text between the values.
            continue
        value, quoted = part
        kind = type(value)
        if kind is str:
            written.append(repr(value) if quoted else value)
        elif kind is bool:
            written.append("true" if value else "false")
        elif kind is list and not SAME_IN_PYTHON.issuperset(map(type, value)):
            pending += reversed(["[", *separated((item, True) for item in value), "]"])
        elif kind is dict and not SAME_IN_PYTHON.issuperset(map(type, [*value, *value.values()])):
            parts = []
            for key, item in value.items():
                parts += [", " if parts else "{", (key, True), ": ", (item, True)]
            pending += reversed([*parts, "}"])
        elif hasattr(kind, "pieces"):
            pending += reversed(value.pieces())
        else:
            written.append(repr(value))
    return "".join(written)


def separated(parts):
    """Return the parts with a comma between them."""
    result = []
    for part in parts:
        result += [", ", part] if result else [part]
    return result


def text_of(value):
    """Return the text of a value by itself."""
    return value if type(value) is str else str(value) if type(value) is int else shown(value, False)
