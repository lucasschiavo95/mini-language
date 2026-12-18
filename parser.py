import json
from dataclasses import dataclass, field
from lexer import Token


@dataclass
class Literal:
    value: object


@dataclass
class Variable:
    name: str


@dataclass
class Unary:
    op: str
    operand: object


@dataclass
class Binary:
    left: object
    op: str
    right: object


@dataclass
class Call:
    name: str
    args: list
    labels: list = field(default_factory=list)


@dataclass
class ListLiteral:
    items: list


@dataclass
class DictLiteral:
    items: list


@dataclass
class Index:
    value: object
    index: object


@dataclass
class SetIndex:
    target: Index
    value: object


@dataclass
class Assign:
    name: str
    value: object
    declared: bool = False
    type_name: str | None = None


@dataclass
class ExpressionStatement:
    value: object


@dataclass
class Print:
    value: object


@dataclass
class If:
    condition: object
    body: list
    otherwise: list


@dataclass
class While:
    condition: object
    body: list


@dataclass
class For:
    name: str
    iterable: object
    body: list


@dataclass
class Break:
    pass


@dataclass
class Continue:
    pass


@dataclass
class Function:
    name: str
    params: list
    result_type: str | None
    body: list
    type_params: list = field(default_factory=list)


@dataclass
class Extern:
    name: str
    params: list
    result_type: str
    library: str
    symbol: str
    type_params: list = field(default_factory=list)


@dataclass
class Member:
    value: object
    name: str


@dataclass
class Struct:
    name: str
    fields: list


@dataclass
class Import:
    name: str


@dataclass
class Return:
    value: object


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.index = 0

    @property
    def current(self):
        return self.tokens[self.index]

    def advance(self):
        token = self.current
        self.index += 1
        return token

    def error(self, message):
        token = self.current
        prefix = f"{token.source}: " if token.source else ""
        raise ValueError(f"{prefix}Linha {token.line}, coluna {token.col}: {message}")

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
            self.error(f"esperado {value!r}")

    def name(self):
        if self.current.kind != "NAME" or self.current.value in {
            "let", "if", "else", "while", "print", "true", "false", "fn", "return", "and", "or", "not", "import", "struct", "extern", "from", "as", "for", "in", "break", "continue"
        }:
            self.error("esperado identificador")
        return self.advance().value

    def type_name(self):
        if self.current.kind != "NAME":
            self.error("esperado nome de tipo")
        name = self.advance().value
        if self.accept("["):
            args = [self.type_name()]
            while self.accept(","):
                args.append(self.type_name())
            self.expect("]")
            return name + "[" + ", ".join(args) + "]"
        return name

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
                    and not isinstance(node, (If, While, For, Function, Struct))):
                self.error("esperada quebra de linha ou ';'")
            self.separators()
        return result

    def block(self):
        self.expect("{")
        body = self.statements()
        self.expect("}")
        return body

    def statement(self):
        token = self.current
        if self.accept("extern"):
            self.expect("fn")
            name = self.name()
            self.expect("(")
            params = []
            if not self.accept(")"):
                while True:
                    param = self.name()
                    self.expect(":")
                    params.append((param, self.type_name()))
                    if self.accept(")"):
                        break
                    self.expect(",")
            self.expect("-")
            self.expect(">")
            result_type = self.type_name()
            self.expect("from")
            library = self.string_value()
            symbol = self.string_value() if self.accept("as") else name
            node = Extern(name, params, result_type, library, symbol)
        elif self.accept("import"):
            node = Import(self.name())
        elif self.accept("struct"):
            name = self.name()
            self.separators()
            self.expect("{")
            fields = []
            self.separators()
            while not self.accept("}"):
                field = self.name()
                self.expect(":")
                fields.append((field, self.type_name()))
                if self.accept(","):
                    self.separators()
                elif self.current.value != "}" and self.current.kind != "NEWLINE" and self.current.value != ";":
                    self.error("esperada separação de campos")
                else:
                    self.separators()
            node = Struct(name, fields)
        elif self.accept("fn"):
            name = self.name()
            type_params = []
            if self.accept("["):
                type_params.append(self.name())
                while self.accept(","):
                    type_params.append(self.name())
                self.expect("]")
            self.expect("(")
            params = []
            if not self.accept(")"):
                while True:
                    param = self.name()
                    annotation = self.type_name() if self.accept(":") else None
                    params.append((param, annotation))
                    if self.accept(")"):
                        break
                    self.expect(",")
            result_type = None
            if self.accept("-"):
                self.expect(">")
                result_type = self.type_name()
            self.separators()
            node = Function(name, params, result_type, self.block(), type_params)
        elif self.accept("return"):
            node = Return(self.expression())
        elif self.accept("if"):
            condition = self.expression()
            self.separators()
            body = self.block()
            saved = self.index
            self.separators()
            otherwise = []
            if self.accept("else"):
                self.separators()
                otherwise = self.block()
            else:
                self.index = saved
            node = If(condition, body, otherwise)
        elif self.accept("for"):
            name = self.name()
            self.expect("in")
            iterable = self.expression()
            self.separators()
            node = For(name, iterable, self.block())
        elif self.accept("break"):
            node = Break()
        elif self.accept("continue"):
            node = Continue()
        elif self.accept("while"):
            condition = self.expression()
            self.separators()
            node = While(condition, self.block())
        elif self.accept("print"):
            self.expect("(")
            value = self.expression()
            self.expect(")")
            node = Print(value)
        elif self.current.value == "let" or (
            self.current.kind == "NAME" and self.tokens[self.index + 1].value == "="
        ):
            declared = self.accept("let")
            name = self.name()
            annotation = self.type_name() if declared and self.accept(":") else None
            self.expect("=")
            node = Assign(name, self.expression(), declared, annotation)
        else:
            value = self.expression()
            if self.accept("="):
                if not isinstance(value, Index):
                    self.error("atribuição exige variável ou índice")
                node = SetIndex(value, self.expression())
            else:
                node = ExpressionStatement(value)
        return self.mark(node, token)

    def expression(self):
        return self.binary(self.conjunction, ("or",))

    def conjunction(self):
        return self.binary(self.logical_not, ("and",))

    def logical_not(self):
        token = self.current
        if self.accept("not"):
            return self.mark(Unary("not", self.logical_not()), token)
        return self.comparison()

    def comparison(self):
        token = self.current
        node = self.sum()
        if self.current.value in ("==", "!=", "<", "<=", ">", ">="):
            op = self.advance().value
            node = self.mark(Binary(node, op, self.sum()), token)
        return node

    def binary(self, operand, operators):
        token = self.current
        node = operand()
        while self.current.value in operators:
            op = self.advance().value
            node = self.mark(Binary(node, op, operand()), token)
        return node

    def sum(self):
        return self.binary(self.product, ("+", "-"))

    def product(self):
        return self.binary(self.factor, ("*", "/"))

    def factor(self):
        token = self.current
        if self.accept("-"):
            return self.mark(Unary("-", self.factor()), token)
        node = self.primary()
        while True:
            if self.accept("["):
                index = self.expression()
                self.expect("]")
                node = self.mark(Index(node, index), token)
            elif self.accept("."):
                node = self.mark(Member(node, self.name()), token)
            else:
                break
        return node

    def string_value(self):
        token = self.current
        if token.kind != "STRING":
            self.error("esperada string")
        self.advance()
        try:
            return json.loads(token.value)
        except ValueError:
            raise ValueError(f"Linha {token.line}, coluna {token.col}: escape inválido") from None

    def primary(self):
        token = self.current
        if token.kind == "NUMBER":
            self.advance()
            return self.mark(Literal(float(token.value) if "." in token.value else int(token.value)), token)
        if token.kind == "STRING":
            self.advance()
            try:
                value = json.loads(token.value)
            except ValueError:
                raise ValueError(f"Linha {token.line}, coluna {token.col}: escape inválido") from None
            return self.mark(Literal(value), token)
        if self.accept("true"):
            return self.mark(Literal(True), token)
        if self.accept("false"):
            return self.mark(Literal(False), token)
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if self.accept("{"):
            items = []
            if not self.accept("}"):
                while True:
                    key = self.expression()
                    self.expect(":")
                    items.append((key, self.expression()))
                    if self.accept("}"):
                        break
                    self.expect(",")
            return self.mark(DictLiteral(items), token)
        if self.accept("["):
            items = self.arguments("]")
            return self.mark(ListLiteral(items), token)
        if token.kind == "NAME":
            name = self.name()
            parts = [name]
            while self.accept("."):
                parts.append(self.name())
            if self.accept("("):
                args, labels = self.call_arguments()
                return self.mark(Call(".".join(parts), args, labels), token)
            node = self.mark(Variable(parts[0]), token)
            for part in parts[1:]:
                node = self.mark(Member(node, part), token)
            return node
        self.error("esperado valor, variável, lista ou '('")

    def call_arguments(self):
        args, labels, named = [], [], False
        if not self.accept(")"):
            while True:
                label = None
                if self.current.kind == "NAME" and self.tokens[self.index + 1].value == ":":
                    label = self.advance().value
                    self.expect(":")
                    named = True
                elif named:
                    self.error("argumento posicional após argumento nomeado")
                args.append(self.expression())
                labels.append(label)
                if self.accept(")"):
                    break
                self.expect(",")
        return args, labels if named else []

    def arguments(self, closing):
        items = []
        if not self.accept(closing):
            while True:
                items.append(self.expression())
                if self.accept(closing):
                    break
                self.expect(",")
        return items















