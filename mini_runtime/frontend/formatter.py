"""Indentation formatter for Mini source."""
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize


def format_source(source):
    parse_source(source)
    depth = 0
    lines = []
    for line in source.splitlines():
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
    return "\n".join(lines).rstrip() + "\n"
