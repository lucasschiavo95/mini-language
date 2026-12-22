"""Indentation formatter for Mini source."""
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize


def format_source(source):
    """Indent a program by its blocks and keep the line ending of its first line."""
    parse_source(source)
    ending = "\r\n" if source.partition("\n")[0].endswith("\r") else "\n"
    depth = 0
    lines = []
    for line in source.split("\n"):
        text = line.strip()
        if not text:
            if lines and lines[-1]:
                lines.append("")
            continue
        tokens = [t.value for t in tokenize(text) if t.kind != "EOF"]
        closing = 0
        for token in tokens:
            if token != "}":
                break
            closing += 1
        lines.append("    " * max(0, depth - closing) + text)
        depth += tokens.count("{") - tokens.count("}")
    return ending.join(lines).rstrip() + ending
