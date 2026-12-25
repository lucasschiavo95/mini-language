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


class UnfinishedString(SourceError):
    """A multi-line string without its end, which the next lines may bring."""


BLOCK = r"""\"{3}(?:[^"\\]|\\[\s\S]|"(?!""))*"{3}"""
PATTERN = re.compile(
    rf"(?P<STRING>{BLOCK}|"
    r'"(?!"")(?:\\.|[^"\\\n])*")|(?P<OPEN>\$"(?:"")?)'
    r"|(?P<NUMBER>0[xXoObB][A-Za-z_0-9]*|\d+(?:_\d+)*(?:\.\d+(?:_\d+)*)?(?:[eE][+-]?\d+)?)|(?P<NAME>[A-Za-z_][A-Za-z_0-9]*)"
    r"|(?P<OP>=>|==|!=|<<=?|>>=?|<=|>=|//=?|\.\.|&(?!&)=?|\|(?!\|)=?|[+\-*/%^]=|[+\-*/%<>=():{};,\.\[\]?^~])"
    r"|(?P<NEWLINE>\n)|(?P<SPACE>[ \t\r]+)|(?P<COMMENT>\#[^\n]*)"
)
# Inside $"...": text up to a brace, the start of an expression and the end of the string.
TEXT_PATTERN = re.compile(r'(?P<TEXT>(?:\\.|\{\{|\}\}|[^"\\\n{}])+)|(?P<OP>\{)|(?P<CLOSE>")')
BLOCK_TEXT_PATTERN = re.compile(
    r'(?P<TEXT>(?:\\[\s\S]|\{\{|\}\}|[^"\\{}]|"(?!""))+)|(?P<OP>\{)|(?P<CLOSE>"{3})')
# After the value between braces, as in {value:.2}.
FORMAT_PATTERN = re.compile(r':(?P<FORMAT>)[^"{}\n]*')
HINTS = {
    "&": "; use and", "|": "; use or", "!": "; use not", "'": "; strings usam aspas duplas",
}


class OpenString:
    """A $"..." string being read."""

    def __init__(self, token):
        self.token = token
        self.multiline = len(token.value) > 2
        # The open braces of the current expression, or 0 in the text, and its other open brackets.
        self.braces = self.brackets = 0

    def pattern(self, char):
        if not self.braces:
            return BLOCK_TEXT_PATTERN if self.multiline else TEXT_PATTERN
        return FORMAT_PATTERN if char == ":" and self.braces == 1 and self.brackets == 0 else PATTERN

    def read(self, value):
        if value in ("{", "}"):
            self.braces += 1 if value == "{" else -1
        elif self.braces and value in ("(", ")", "[", "]"):
            self.brackets += 1 if value in ("(", "[") else -1


def invalid(source, pos, string):
    """Describe the character that no token can start with."""
    if string and string.multiline and string.braces and (source[pos] == "\n" or source.startswith('"""', pos)):
        return 'uma expressão entre chaves ocupa uma só linha e não contém outro texto entre """'
    if source[pos] == '"' or string:
        return "use }} para escrever uma chave" if source[pos] == "}" else "string não terminada"
    return f"caractere inválido {source[pos]!r}" + HINTS.get(source[pos], "")


def tokenize(source: str, source_name=None) -> list[Token]:
    tokens = []
    strings = []
    pos, line, col = 0, 1, 1
    while pos < len(source):
        string = strings[-1] if strings else None
        match = (string.pattern(source[pos]) if string else PATTERN).match(source, pos)
        kind, value = (match.lastgroup, match.group()) if match else ("INVALID", source[pos])
        if not match or string and "\n" in value and kind in ("NEWLINE", "STRING"):
            token = Token("INVALID", source[pos], line, col, source_name)
            if not string and source.startswith('"""', pos):
                raise UnfinishedString('texto sem o """ que o fecha', token)
            raise SourceError(invalid(source, pos, string), token)
        if kind == "OPEN":
            strings.append(OpenString(Token(kind, value, line, col, source_name)))
        elif kind == "CLOSE":
            strings.pop()
        elif string and kind == "OP":
            string.read(value)
        if kind not in ("SPACE", "COMMENT"):
            tokens.append(Token(kind, value, line, col, source_name))
            if len(tokens) > 200_000:
                raise SourceError("Código fonte excede o limite de tokens", tokens[-1])
        if "\n" in value:
            line, col = line + value.count("\n"), len(value) - value.rindex("\n")
        else:
            col += len(value)
        pos = match.end()
    if strings and strings[-1].multiline:
        raise UnfinishedString('texto sem o """ que o fecha', strings[-1].token)
    if strings:
        raise SourceError("string não terminada", tokens[-1])
    tokens.append(Token("EOF", "", line, col, source_name))
    return tokens
