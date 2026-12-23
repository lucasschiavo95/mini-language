"""Recursive-descent parser for Mini statements."""
from mini_runtime.frontend.lexer import Token
from mini_runtime.frontend.ast_nodes import (
    Assign, Block, Break, Case, Continue, Enum, Extern, ExpressionStatement, For, Function, If, Import, Index, Literal, Match,
    Member, Print, Return, SetField, SetIndex, Struct, Try, Update, Variable, While,
)
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.expressions import ExpressionParser
from mini_runtime.frontend.matching import VARIANTS, literal, validate_cases
from mini_runtime.semantics.type_algebra import generic


# "try", "catch" and "finally" are only reserved where a statement starts,
# "match" only where a value to match follows it and "enum" only before a name.
KEYWORDS = frozenset((
    "let", "const", "if", "else", "while", "print", "true", "false", "fn", "return", "and", "or", "not",
    "import", "struct", "extern", "from", "as", "for", "in", "break", "continue",
))


DECLARATIONS = {
    "import": "importações só podem aparecer",
    **dict.fromkeys(("fn", "extern", "struct", "enum"), "funções, estruturas e enums devem ser declarados"),
}


class Parser(ExpressionParser):
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.index = 0
        self.depth = 0
        self.previous = None
        self.opening = None  # The innermost open bracket.
        self.joined = False  # Whether line breaks are ignored, as inside parentheses, lists and dictionaries.

    @property
    def current(self):
        return self.tokens[self.index]

    def advance(self):
        token = self.current
        self.index += 1
        self.previous = token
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
        outer = self.opening, self.joined
        self.opening, self.joined = self.previous, joined
        if joined:
            self.skip_breaks()
        return outer

    def close(self, closing, outer):
        if self.current.value != closing:
            self.expected(repr(closing))
        # A line break after the bracket counts again if it does outside it.
        self.opening, self.joined = outer
        self.advance()

    def expected(self, what):
        """Report what is missing and the bracket still open in another line, which may be the cause."""
        opening, hint = self.opening, ""
        if opening and opening.line != self.current.line and (self.joined or self.current.kind == "EOF"):
            hint = f"; {opening.value!r} foi aberto na linha {opening.line}"
        self.error(f"esperado {what}{hint}")

    def error(self, message):
        token = self.current
        raise SourceError(message, token)

    def mark(self, node, token):
        node.token = token
        return node

    def accept(self, value):
        if self.current.value == value and self.current.kind != "EOF":
            self.advance()
            return True
        return False

    def expect(self, value):
        if not self.accept(value):
            self.expected(repr(value))

    def name(self):
        if self.current.kind != "NAME" or self.current.value in KEYWORDS:
            self.expected("identificador")
        return self.advance().value

    def type_name(self):
        if self.current.kind != "NAME":
            self.expected("nome de tipo")
        name = self.advance().value
        if name == "fn":
            self.expect("(")
            return generic("fn", *self.items(")", self.type_name), self.result_type() or "")
        if self.accept("."):
            name += "." + self.name()
        if self.accept("["):
            return name + "[" + ", ".join(self.items("]", self.type_name, required=True)) + "]"
        return name

    def result_type(self):
        """Parse the optional result type of a function."""
        if not self.accept("-"):
            return None
        self.expect(">")
        return self.type_name()

    def separators(self):
        while self.current.kind == "NEWLINE" or self.current.value == ";":
            self.advance()

    def parse(self):
        result = self.statements()
        if self.current.kind != "EOF":
            self.error("esperado fim do programa")
        return result

    def statements(self):
        result = []
        self.separators()
        while self.current.kind != "EOF" and self.current.value != "}":
            node = self.statement()
            result.append(node)
            if (self.current.kind not in ("NEWLINE", "EOF")
                    and self.current.value not in (";", "}")
                    and not isinstance(node, (If, Match, While, For, Function, Struct, Enum, Try))):
                self.error("esperada quebra de linha ou ';'")
            self.separators()
        return result

    def block(self):
        start = self.current
        self.expect("{")
        outer = self.open(joined=False)
        self.depth += 1
        body = self.statements()
        self.depth -= 1
        end = self.current
        self.close("}", outer)
        return Block(body, start, end)

    def statement(self):
        token = self.current
        if self.current.value in STATEMENTS and self.starts_statement():
            if self.depth and token.value in DECLARATIONS:
                self.error(DECLARATIONS[token.value] + " no nível principal")
            self.advance()
            node = STATEMENTS[token.value](self)
        elif self.current.value in ("let", "const") or (
            self.current.kind == "NAME" and self.tokens[self.index + 1].value == "="
        ):
            node = self.assignment()
        else:
            node = self.expression_statement()
        return self.mark(node, token)

    def items(self, closing, parse_item, required=False):
        """Parse items separated by commas, with an optional last one, up to the closing symbol."""
        outer = self.open()
        result = []
        while self.current.value != closing or required and not result:
            result.append(parse_item())
            if not self.accept(",") and self.current.value != closing:
                self.expected(f"',' ou {closing!r}")
        self.close(closing, outer)
        return result

    def typed_name(self):
        name = self.name()
        self.expect(":")
        return name, self.type_name()

    def parameters(self):
        """Parse the parameters of a function and return them, their defaults and the tokens of their names."""
        defaults, tokens = [], []

        def parameter():
            token, name = self.current, self.name()
            tokens.append(token)
            annotation = self.type_name() if self.accept(":") else None
            self.default(token, defaults, "parâmetro")
            return name, annotation

        return self.items(")", parameter), defaults, tokens

    def default(self, token, defaults, label):
        """Parse the optional default of a parameter or field, which those after it must also have."""
        if self.accept("="):
            defaults.append((token.value, self.expression()))
        elif defaults:
            raise SourceError(f"{token.value} precisa de um valor padrão, como o {label} anterior", token)

    def optional_block(self, keyword):
        """Parse a block introduced by a keyword that may follow line breaks."""
        saved = self.index
        self.separators()
        if self.accept(keyword):
            self.separators()
            return self.block()
        self.index = saved
        return []

    def assignment(self):
        constant = self.accept("const")
        declared = constant or self.accept("let")
        name = self.name()
        annotation = self.type_name() if declared and self.accept(":") else None
        self.expect("=")
        return Assign(name, self.expression(), declared, annotation, constant)

    def expression_statement(self):
        value = self.expression()
        operator = self.current.value
        if operator not in ("=", "+=", "-=", "*=", "/=", "//=", "%="):
            return ExpressionStatement(value)
        # A plain assignment to a name was already parsed; here the name is between parentheses.
        if not isinstance(value, (Index, Member) if operator == "=" else (Variable, Index, Member)):
            self.error("atribuição exige variável, índice ou campo")
        self.advance()
        if operator != "=":
            return Update(value, operator[:-1], self.expression())
        return (SetIndex if isinstance(value, Index) else SetField)(value, self.expression())

    def extern_statement(self):
        self.expect("fn")
        name = self.name()
        self.expect("(")
        params = self.items(")", self.typed_name)
        self.expect("-")
        self.expect(">")
        result_type = self.type_name()
        self.expect("from")
        library = self.string_value()
        symbol = self.string_value() if self.accept("as") else name
        return Extern(name, params, result_type, library, symbol)

    def import_statement(self):
        return Import(self.name())

    def struct_statement(self):
        name, tokens, defaults = self.name(), [], []

        def field():
            tokens.append(self.current)
            pair = self.typed_name()
            self.default(tokens[-1], defaults, "campo")
            return pair

        node = Struct(name, self.members(field, "campos"), defaults)
        node.field_tokens = tokens
        return node

    def enum_statement(self):
        name = self.name()
        variants = self.members(self.variant, "variantes")
        if not variants:
            self.error("enum exige ao menos uma variante")
        return Enum(name, variants)

    def variant(self):
        return self.name(), self.items(")", self.typed_name) if self.accept("(") else []

    def members(self, parse_item, label):
        """Parse the body of a declaration, separated by line breaks, commas or semicolons."""
        self.separators()
        self.expect("{")
        result = []
        self.separators()
        while not self.accept("}"):
            result.append(parse_item())
            if not self.accept(",") and self.current.value not in ("}", ";") and self.current.kind != "NEWLINE":
                self.error(f"esperada separação de {label}")
            self.separators()
        return result

    def function_statement(self):
        name = self.name()
        type_params = self.items("]", self.name, required=True) if self.accept("[") else []
        self.expect("(")
        params, defaults, tokens = self.parameters()
        result_type = self.result_type()
        self.separators()
        node = Function(name, params, result_type, self.block(), type_params, defaults)
        node.param_tokens = tokens
        return node

    def try_statement(self):
        self.separators()
        body = self.block()
        saved = self.index
        self.separators()
        name, handler = None, []
        if self.accept("catch"):
            name = self.name()
            self.separators()
            handler = self.block()
        elif self.current.value == "finally":
            self.index = saved
        else:
            self.error("try exige catch ou finally")
        return Try(body, name, handler, self.optional_block("finally"))

    def return_statement(self):
        ends = self.current.kind in ("NEWLINE", "EOF") or self.current.value in (";", "}")
        return Return(None if ends else self.expression())

    def if_statement(self):
        condition = self.expression()
        self.separators()
        return If(condition, self.block(), self.alternative())

    def alternative(self):
        """Parse else, which may be followed by a block or directly by another if."""
        saved = self.index
        self.separators()
        if self.current.value != "else" or self.tokens[self.index + 1].value != "if":
            self.index = saved
            return self.optional_block("else")
        self.advance()
        start = self.current
        return Block([self.statement()], start, self.previous)

    def starts_statement(self):
        """Tell the statement from a variable or function with the name match or enum."""
        following = self.tokens[self.index + 1]
        if self.current.value == "enum":
            return following.kind == "NAME" and following.value not in KEYWORDS
        return self.current.value != "match" or self.starts_match(following)

    def starts_match(self, following):
        if following.value != "(":
            return (following.kind in ("NAME", "NUMBER", "STRING") and following.value not in ("and", "or", "in")
                    or following.value == "-")
        index, depth = self.index + 1, 0
        while self.tokens[index].kind != "EOF":
            if self.tokens[index].kind == "OP":
                depth += {"(": 1, ")": -1}.get(self.tokens[index].value, 0)
            index += 1
            if not depth:
                break
        after = self.tokens[index]
        while self.tokens[index].kind == "NEWLINE":
            index += 1
        if self.tokens[index].value == "{":
            return True
        return after.kind not in ("NEWLINE", "EOF") and after.value not in (";", "}", "=", "[", ".", "?")

    def match_statement(self):
        token = self.previous
        value = self.expression()
        self.separators()
        self.expect("{")
        self.separators()
        cases = []
        while not self.accept("}"):
            start = self.current
            cases.append(self.mark(self.match_case(), start))
            self.separators()
        node = Match(value, cases)
        validate_cases(node, token)
        return node

    def match_case(self):
        tag, values, names = None, [], []
        if self.accept("else"):
            tag = "else"
        elif self.current.value in VARIANTS:
            tag = self.advance().value
            if tag != "Nothing":
                self.expect("(")
                outer = self.open()
                names.append(self.name())
                self.close(")", outer)
            elif self.accept("("):
                self.close(")", self.open())
        elif self.current.kind in ("NUMBER", "STRING") or self.current.value in ("-", "true", "false"):
            values.append(self.match_value())
            while self.accept(","):
                values.append(self.match_value())
        elif self.current.kind == "NAME" and self.current.value not in KEYWORDS:
            tag = "enum"
            values.append(self.variant_name())
            if self.accept("("):
                names = self.items(")", self.name)
            while not names and self.accept(","):
                values.append(self.variant_name())
        else:
            self.error("esperado caso: Some(nome), Nothing, Ok(nome), Err(nome), variante de enum, constantes ou else")
        self.separators()
        return Case(tag, values, names, self.block())

    def variant_name(self):
        token = self.current
        name = self.name()
        if self.current.value == ".":
            self.advance()
            self.error(f"escreva só o nome da variante, sem {name}.")
        return self.mark(Literal(name), token)

    def match_value(self):
        token = self.current
        return literal(self.factor(), token)

    def for_statement(self):
        name, value_name = self.name(), None
        if self.accept(","):
            token, value_name = self.current, self.name()
            if value_name == name:
                raise SourceError(f"nome repetido no for: {name}", token)
        self.expect("in")
        iterable = self.expression()
        self.separators()
        return For(name, iterable, self.block(), value_name)

    def while_statement(self):
        condition = self.expression()
        self.separators()
        return While(condition, self.block())

    def break_statement(self):
        return Break()

    def continue_statement(self):
        return Continue()

    def print_statement(self):
        self.expect("(")
        outer = self.open()
        value = self.expression()
        self.accept(",")
        self.close(")", outer)
        return Print(value)


STATEMENTS = {
    "extern": Parser.extern_statement,
    "import": Parser.import_statement,
    "struct": Parser.struct_statement,
    "enum": Parser.enum_statement,
    "fn": Parser.function_statement,
    "try": Parser.try_statement,
    "return": Parser.return_statement,
    "if": Parser.if_statement,
    "match": Parser.match_statement,
    "for": Parser.for_statement,
    "while": Parser.while_statement,
    "break": Parser.break_statement,
    "continue": Parser.continue_statement,
    "print": Parser.print_statement,
}
