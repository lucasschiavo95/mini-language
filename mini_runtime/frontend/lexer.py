"""Split Mini source into tokens."""
import re
from dataclasses import dataclass
from mini_runtime.frontend.diagnostics import SourceError


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    line: int
    col: int
    source: str | None = None


PATTERN = re.compile(
    r'(?P<STRING>"(?:\\.|[^"\\\n])*")|(?P<OPEN>\$")'
    r"|(?P<NUMBER>\d+(?:_\d+)*(?:\.\d+(?:_\d+)*)?(?:[eE][+-]?\d+)?)|(?P<NAME>[A-Za-z_][A-Za-z_0-9]*)"
    r"|(?P<OP>=>|==|!=|<=|>=|//=?|[+\-*/%]=|[+\-*/%<>=():{};,\.\[\]?])"
    r"|(?P<NEWLINE>\n)|(?P<SPACE>[ \t\r]+)|(?P<COMMENT>\#[^\n]*)"
)
# Inside $"...": text up to a brace, the start of an expression and the end of the string.
TEXT_PATTERN = re.compile(r'(?P<TEXT>(?:\\.|\{\{|\}\}|[^"\\\n{}])+)|(?P<OP>\{)|(?P<CLOSE>")')
HINTS = {
    "&": "; use and", "|": "; use or", "!": "; use not", "'": "; strings usam aspas duplas",
}


def invalid(source, pos, inside):
    """Describe the character that no token can start with."""
    if source[pos] == '"' or inside:
        return "use }} para escrever uma chave" if source[pos] == "}" else "string não terminada"
    return f"caractere inválido {source[pos]!r}" + HINTS.get(source[pos], "")


def tokenize(source: str, source_name=None) -> list[Token]:
    tokens = []
    # For each open $"...", the open braces of its current expression, or 0 in its text.
    strings = []
    pos, line, col = 0, 1, 1
    while pos < len(source):
        inside = bool(strings) and not strings[-1]
        match = (TEXT_PATTERN if inside else PATTERN).match(source, pos)
        kind, value = (match.lastgroup, match.group()) if match else ("INVALID", source[pos])
        if not match or kind == "NEWLINE" and strings:
            raise SourceError(invalid(source, pos, bool(strings)), Token("INVALID", source[pos], line, col, source_name))
        if kind == "OPEN":
            strings.append(0)
        elif kind == "CLOSE":
            strings.pop()
        elif strings and value in ("{", "}"):
            strings[-1] += 1 if value == "{" else -1
        if kind not in ("SPACE", "COMMENT"):
            tokens.append(Token(kind, value, line, col, source_name))
            if len(tokens) > 200_000:
                raise SourceError("Código fonte excede o limite de tokens", tokens[-1])
        if kind == "NEWLINE":
            line, col = line + 1, 1
        else:
            col += len(value)
        pos = match.end()
    if strings:
        raise SourceError("string não terminada", tokens[-1])
    tokens.append(Token("EOF", "", line, col, source_name))
    return tokens
