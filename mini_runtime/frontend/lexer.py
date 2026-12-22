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
    r'(?P<STRING>"(?:\\.|[^"\\\n])*")'
    r"|(?P<NUMBER>\d+(?:\.\d+)?)|(?P<NAME>[A-Za-z_][A-Za-z_0-9]*)"
    r"|(?P<OP>==|!=|<=|>=|[+\-*/%<>=():{};,\.\[\]?])"
    r"|(?P<NEWLINE>\n)|(?P<SPACE>[ \t\r]+)|(?P<COMMENT>\#[^\n]*)"
)


def tokenize(source: str, source_name=None) -> list[Token]:
    tokens = []
    pos, line, col = 0, 1, 1
    while pos < len(source):
        match = PATTERN.match(source, pos)
        if not match:
            message = "string não terminada" if source[pos] == '"' else f"caractere inválido {source[pos]!r}"
            raise SourceError(message, Token("INVALID", source[pos], line, col, source_name))
        kind, value = match.lastgroup, match.group()
        if kind not in ("SPACE", "COMMENT"):
            tokens.append(Token(kind, value, line, col, source_name))
            if len(tokens) > 200_000:
                raise SourceError("Código fonte excede o limite de tokens", tokens[-1])
        if kind == "NEWLINE":
            line, col = line + 1, 1
        else:
            col += len(value)
        pos = match.end()
    tokens.append(Token("EOF", "", line, col, source_name))
    return tokens
