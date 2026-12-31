"""Read tokens for the parser, with the names, lists and brackets that every part of the grammar uses."""
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.hints import syntax_advice
from mini_runtime.frontend.lexer import Token
from mini_runtime.frontend.source import MAX_NESTING

# "try", "catch" and "finally" are only reserved where a statement starts,
# "match" only where a value to match follows it, and "enum" and "type" only before a name.
KEYWORDS = frozenset((
    "let", "const", "if", "else", "while", "print", "true", "false", "fn", "return", "and", "or", "not",
    "import", "struct", "extern", "from", "as", "for", "in", "break", "continue",
))


class TokenCursor:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.index = 0
        self.depth = 0
        self.previous = None
        self.opening = None  # The innermost open bracket.
        self.nesting = 0  # How many are open.
        self.type_names = []  # The tokens of each type written in the source: its name, or a module and its name.
        self.joined = False  # Whether line breaks are ignored, as inside parentheses, lists and dictionaries.
        self.header = False  # Whether a block follows the expression, as in if and while.
        self.tuples = {}  # The first token that needs a tuple of each size.
        self.loops = []  # The token with the name of each open loop of the function, or None.
        self.tests = set()  # The names of the test blocks.

    @property
    def current(self):
        return self.tokens[self.index]

    def advance(self):
        token = self.previous = self.tokens[self.index]
        self.index += 1
        if self.joined:
            self.skip_breaks()
        return token

    def skip_breaks(self):
        while self.current.kind == "NEWLINE":
            self.index += 1

    def following(self):
        """Return the token after the current one."""
        index = self.index + 1
        while self.joined and self.tokens[index].kind == "NEWLINE":
            index += 1
        return self.tokens[index]

    def open(self, joined=True):
        """Enter the bracket that was just read and return the state that close restores."""
        outer = self.opening, self.joined, self.header
        self.nesting += 1
        if self.nesting > MAX_NESTING:
            raise SourceError(f"profundidade máxima atingida: há mais de {MAX_NESTING} parênteses, colchetes e chaves abertos aqui", self.previous)
        self.opening, self.joined, self.header = self.previous, joined, False
        if joined:
            self.skip_breaks()
        return outer

    def close(self, closing, outer):
        if self.current.value != closing:
            self.expected(repr(closing))
        # A line break after the bracket counts again if it does outside it.
        self.opening, self.joined, self.header = outer
        self.nesting -= 1
        self.advance()

    def expected(self, what):
        """Report what is missing and the bracket still open in another line, which may be the cause."""
        opening, hint = self.opening, ""
        if opening and opening.line != self.current.line and (self.joined or self.current.kind == "EOF"):
            hint = f"; {opening.value!r} foi aberto na linha {opening.line}"
        else:
            hint = syntax_advice(self.tokens, self.index, what)
        self.error(f"esperado {what}{hint}")

    def error(self, message):
        token = self.current
        raise SourceError(message, token)

    def mark(self, node, token):
        node.token = token
        return node

    def accept(self, value):
        token = self.tokens[self.index]
        if token.value == value and token.kind != "EOF":
            self.advance()
            return True
        return False

    def expect(self, value):
        if not self.accept(value):
            self.expected(repr(value))

    def identifier(self):
        """Read a name and return its token."""
        if self.current.kind != "NAME" or self.current.value in KEYWORDS:
            self.expected("identificador")
        return self.advance()

    def name(self):
        return self.identifier().value

    def items(self, closing, parse_item, required=False):
        """Parse items separated by commas, with an optional last one, up to the closing symbol."""
        outer = self.open()
        return self.other_items([], closing, parse_item, outer, required)

    def other_items(self, result, closing, parse_item, outer, required=False):
        """Parse the items after those in the result, up to the closing symbol."""
        more = not result or self.accept(",")
        while more and (self.current.value != closing or required and not result):
            result.append(parse_item())
            more = self.accept(",")
        if self.current.value != closing:
            self.expected(f"',' ou {closing!r}")
        self.close(closing, outer)
        return result

    def separators(self):
        while self.current.kind == "NEWLINE" or self.current.value == ";":
            self.advance()
