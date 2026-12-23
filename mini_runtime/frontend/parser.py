"""Recursive-descent parser for Mini statements."""
from mini_runtime.frontend.ast_nodes import (
    Assign, Block, Break, Case, Continue, Enum, ExpressionStatement, For, Function, If, Index, Literal, Match, Member, Print,
    Return, SetField, SetIndex, Struct, Try, Update, Variable, While,
)
from mini_runtime.frontend.cursor import KEYWORDS, TokenCursor
from mini_runtime.frontend.declarations import DeclarationParser
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.expressions import ExpressionParser
from mini_runtime.frontend.matching import VARIANTS, literal, validate_cases

DECLARATIONS = {
    "import": "importações só podem aparecer",
    **dict.fromkeys(("fn", "extern", "struct", "enum"), "funções, estruturas e enums devem ser declarados"),
}


class Parser(TokenCursor, ExpressionParser, DeclarationParser):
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
        name = self.identifier()
        annotation = self.type_name() if declared and self.accept(":") else None
        self.expect("=")
        node = Assign(name.value, self.expression(), declared, annotation, constant)
        node.name_token = name
        return node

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

    def try_statement(self):
        self.separators()
        body = self.block()
        saved = self.index
        self.separators()
        name, handler = None, []
        if self.accept("catch"):
            name = self.identifier()
            self.separators()
            handler = self.block()
        elif self.current.value == "finally":
            self.index = saved
        else:
            self.error("try exige catch ou finally")
        node = Try(body, name and name.value, handler, self.optional_block("finally"))
        node.name_token = name
        return node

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
                names.append(self.identifier())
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
                names = self.items(")", self.identifier)
            while not names and self.accept(","):
                values.append(self.variant_name())
        else:
            self.error("esperado caso: Some(nome), Nothing, Ok(nome), Err(nome), variante de enum, constantes ou else")
        self.separators()
        node = Case(tag, values, [name.value for name in names], self.block())
        node.name_tokens = names
        return node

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
        names = [self.identifier()]
        if self.accept(","):
            names.append(self.identifier())
            if names[0].value == names[1].value:
                raise SourceError(f"nome repetido no for: {names[1].value}", names[1])
        self.expect("in")
        iterable = self.expression()
        self.separators()
        node = For(names[0].value, iterable, self.block(), names[1].value if len(names) == 2 else None)
        node.name_tokens = names
        return node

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
