"""Contents of multi-line strings and formats of the values inside $"..." strings."""
import json
import re

from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.lexer import Token
from mini_runtime.runtime.conversions import MAX_PLACES, MAX_WIDTH

FORMAT = re.compile(r"([<>^]?)(0?)([1-9][0-9]*)?([.,](?![0-9]))?(?:([.,])([0-9]+))?([xXob])?")
BASES = {"0x": 16, "0o": 8, "0b": 2}
ESCAPE = re.compile(r'(\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))|\\(?:u|.)?', re.DOTALL)
QUOTE = re.compile(r'(\\.)|"', re.DOTALL)


def unescape(token, text, multiline):
    """Return a text with its escapes replaced. A multi-line string may also have quotes, tabs and line breaks."""
    text = QUOTE.sub(lambda match: match[1] or '\\"', text)
    try:
        return json.loads(f'"{text}"', strict=not multiline)
    except ValueError:
        raise SourceError("escape inválido; para uma barra invertida, escreva \\\\", invalid_escape(token)) from None


def invalid_escape(token):
    """Return the place of the first invalid escape of a string, or the string itself."""
    found = next((match for match in ESCAPE.finditer(token.value) if not match[1]), None)
    if not found:
        return token
    before = token.value[:found.start()]
    line, start = before.count("\n"), before.rfind("\n") + 1
    return Token("TEXT", found[0].rstrip(), token.line + line, len(before) - start + (1 if line else token.col), token.source)


def unindent(token, pieces):
    """Return the pieces of a multi-line string without the lines of its quotes and the indentation of the last one.

    A piece that is None stands for a value between braces.
    """
    lines = [piece and piece.replace("\r\n", "\n").split("\n") for piece in pieces]
    if not lines or not lines[0] or len(lines[0]) == 1 or lines[0][0].strip():
        raise SourceError('o texto entre """ começa na linha seguinte', token)
    if not lines[-1] or len(lines[-1]) == 1 or lines[-1][-1].strip():
        raise SourceError('o """ que fecha o texto fica em uma linha própria', token)
    indentation = lines[-1].pop()
    number = token.line
    for position, piece in enumerate(lines):
        for index, line in enumerate(piece or ()):
            if index == 0:
                continue  # It continues the line of the previous piece.
            number += 1
            whole = index < len(piece) - 1 or position == len(lines) - 1
            if whole and not line.strip():
                piece[index] = ""
            elif line.startswith(indentation):
                piece[index] = line[len(indentation):]
            else:
                raise SourceError('a linha precisa da mesma indentação do """ que fecha o texto',
                                  Token("TEXT", line.strip() or " ", number, len(line) - len(line.lstrip()) + 1, token.source))
    del lines[0][0]
    return [None if piece is None else "\n".join(piece) for piece in lines]


def number(token):
    """Return the value of a number written in the source."""
    text = token.value
    try:
        if text[1:2].isalpha() and text[1] not in "eE":
            return int(text[2:], BASES[text[:2]]) if text[2] != "_" else int("")
        return int(text) if text.replace("_", "").isdigit() else float(text)
    except (ValueError, KeyError, IndexError):
        raise SourceError("número inválido; use, por exemplo, 0xFF, 0b1010 ou 0o17", token) from None


def value_format(token):
    """Read a format like :>8.2 or :.,2 and return the alignment, the width, the decimal places, or None, and the marks.

    The letter of a base, as in :02x, takes the place of the marks.
    """
    match = FORMAT.fullmatch(token.value[1:].strip())
    if not match or not any(match.groups()) or not match[3] and (match[1] or match[2]) or match[1] and match[2]:
        raise SourceError("formato inválido; use, por exemplo, {valor:.2}, {valor:.,2}, {valor:10}, {valor:>10}, {valor:05} ou {valor:02x}", token)
    group, point = match[4] or "", match[5]
    if match[7] and (group or point):
        raise SourceError("um formato em outra base, como {valor:02x}, não tem separadores nem casas decimais", token)
    if group and group == point:
        raise SourceError("o separador de milhar e o decimal são diferentes; use {valor:.,2} ou {valor:,.2}", token)
    if group and match[2]:
        raise SourceError("um formato tem zeros à esquerda ou separador de milhar, não os dois", token)
    width, places = int((match[3] or "0")[:9]), match[6] and int(match[6][:9])
    if width > MAX_WIDTH or (places or 0) > MAX_PLACES:
        raise SourceError(f"o formato aceita largura até {MAX_WIDTH} e até {MAX_PLACES} casas decimais", token)
    # A point alone is what numbers already have.
    marks = group + (point or {",": ".", ".": ","}.get(group, "."))
    return match[1] or match[2], width, places, match[7] or ("" if marks == "." else marks)
