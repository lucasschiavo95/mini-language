"""Indentation formatter for Mini source."""
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize

CLOSING = (")", "]", "}")


def format_source(source):
    """Indent a program by its brackets and keep the line ending of its first line."""
    parse_source(source)
    ending = "\r\n" if source.partition("\n")[0].endswith("\r") else "\n"
    openings = []  # The indentation of the line of each open bracket.
    lines = []
    for line in source.split("\n"):
        text = line.strip()
        if not text:
            if lines and lines[-1]:
                lines.append("")
            continue
        tokens = tokenize(text)
        # A line that starts by closing brackets lines up with the one that opened the last of them.
        closing = next(i for i, token in enumerate(tokens) if token.value not in CLOSING)
        depth = openings[-closing] if closing else openings[-1] + 1 if openings else 0
        lines.append("    " * depth + text)
        for token in tokens:
            if token.kind == "OP" and token.value in ("(", "[", "{"):
                openings.append(depth)
            elif token.kind == "OP" and token.value in CLOSING:
                openings.pop()
    return ending.join(lines).rstrip() + ending
