"""Indentation formatter for Mini source."""
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize

CLOSING = (")", "]", "}")


def indentation(line):
    """Return the spaces and tabs at the start of a line."""
    return line[:len(line) - len(line.lstrip(" \t"))]


def width(text):
    return len(text.expandtabs(4))


def multiline_strings(tokens):
    """Return the lines after the first of each multi-line string, as {line: (first line, last line)}."""
    result, openings = {}, []
    for token in tokens:
        if token.kind == "OPEN":
            openings.append(token.line)
        elif token.kind in ("STRING", "CLOSE"):
            first = openings.pop() if token.kind == "CLOSE" else token.line
            last = token.line + token.value.count("\n")
            result.update(dict.fromkeys(range(first + 1, last + 1), (first, last)))
    return result


def format_source(source):
    """Indent a program by its brackets and keep the line ending of its first line."""
    parse_source(source)
    ending = "\r\n" if source.partition("\n")[0].endswith("\r") else "\n"
    originals = source.split("\n")
    tokens = tokenize(source)
    strings = multiline_strings(tokens)
    by_line = {}
    for token in tokens:
        by_line.setdefault(token.line, []).append(token)
    openings = []  # The indentation of the line of each open bracket.
    depths, moved = {}, {}  # The indentation of each line and how many columns it moved.
    lines = []
    for number, line in enumerate(originals, 1):
        text = line.strip()
        if number in strings:
            # The text moves together with the line where it starts, so that its value does not change.
            first, last = strings[number]
            base = indentation(originals[last - 1])
            depths[number] = depths[first]
            target = max(0, width(base) + moved[first])
            moved[number] = target - width(base)
            rest = line[len(base):].rstrip("\r") if number < last else text
            lines.append(" " * target + rest if text else "")
        elif not text:
            if lines and lines[-1]:
                lines.append("")
            continue
        else:
            # A line that starts by closing brackets lines up with the one that opened the last of them.
            closing = next((i for i, token in enumerate(by_line.get(number, ())) if token.value not in CLOSING), 0)
            depths[number] = openings[-closing] if closing else openings[-1] + 1 if openings else 0
            lines.append("    " * depths[number] + text)
            moved[number] = 4 * depths[number] - width(indentation(line))
        for token in by_line.get(number, ()):
            if token.kind == "OP" and token.value in ("(", "[", "{"):
                openings.append(depths[number])
            elif token.kind == "OP" and token.value in CLOSING:
                openings.pop()
    return ending.join(lines).rstrip() + ending
