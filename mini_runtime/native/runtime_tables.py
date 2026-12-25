"""C tables of the characters that Python considers letters, digits and so on.

They come from the Python that compiles, so a program in C agrees with the VM of the same installation.
"""
from functools import lru_cache


def ranges(test, first=128):
    """Return the first and the last code of each group of characters that pass a test, which by default leaves ASCII out."""
    found, start = [], None
    for code in range(first, 0x110001):
        passes = code < 0x110000 and test(chr(code))
        if passes and start is None:
            start = code
        elif not passes and start is not None:
            found.append((start, code - 1))
            start = None
    return found


def table(name, rows, kind="uint32_t", columns="[2]"):
    """Return a constant C table with rows of numbers."""
    items = ["{" + ",".join(map(str, row)) + "}" for row in rows]
    lines = [",".join(items[at:at + 8]) for at in range(0, len(items), 8)]
    return f"static const {kind} {name}[]{columns} = {{\n" + ",\n".join(lines) + "\n};\n"


@lru_cache
def letter_runtime():
    """Return the function that tells letters and digits, which only some parts of the runtime need."""
    return table("code_letters", ranges(str.isalnum)) + """static bool code_letter(uint32_t code) {
    if (code < 128) return (code >= '0' && code <= '9') || (code >= 'a' && code <= 'z') || (code >= 'A' && code <= 'Z');
    return code_in_table(code, code_letters, sizeof(code_letters) / sizeof(*code_letters));
}
"""
