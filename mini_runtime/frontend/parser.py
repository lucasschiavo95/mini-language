from mini_runtime.frontend.lexer import Token
from mini_runtime.frontend.ast_nodes import (
    Assign, Binary, Block, Break, Call, Continue, DictLiteral, Extern, ExpressionStatement,
    For, Function, If, Import, Index, ListLiteral, Literal, Member, Print, Return,
    SetIndex, Struct, Try, Unary, Variable, While,
)
from mini_runtime.frontend.expressions import ExpressionParser
from mini_runtime.frontend.diagnostics import SourceError


class Parser(ExpressionParser):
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
            self.error(f"esperado {value!r}")

    def name(self):
        if self.current.kind != "NAME" or self.current.value in {
            "let", "const", "if", "else", "while", "print", "true", "false", "fn", "return", "and", "or", "not", "import", "struct", "extern", "from", "as", "for", "in", "break", "continue"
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
                    and not isinstance(node, (If, While, For, Function, Struct, Try))):
                self.error("esperada quebra de linha ou ';'")
            self.separators()
        return result

    def block(self):
        start = self.current
        self.expect("{")
        body = self.statements()
        end = self.current
        self.expect("}")
        return Block(body, start, end)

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
        elif self.accept("try"):
            self.separators()
            body = self.block()
            saved = self.index
            self.separators()
            name, handler, final = None, [], []
            caught = self.accept("catch")
            if caught:
                name = self.name()
                self.separators()
                handler = self.block()
                saved = self.index
                self.separators()
            if self.accept("finally"):
                self.separators()
                final = self.block()
            else:
                if not caught:
                    self.error("try exige catch ou finally")
                self.index = saved
            node = Try(body, name, handler, final)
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
        elif self.current.value in ("let", "const") or (
            self.current.kind == "NAME" and self.tokens[self.index + 1].value == "="
        ):
            constant = self.accept("const")
            declared = constant or self.accept("let")
            name = self.name()
            annotation = self.type_name() if declared and self.accept(":") else None
            self.expect("=")
            node = Assign(name, self.expression(), declared, annotation, constant)
        else:
            value = self.expression()
            if self.accept("="):
                if not isinstance(value, Index):
                    self.error("atribuição exige variável ou índice")
                node = SetIndex(value, self.expression())
            else:
                node = ExpressionStatement(value)
        return self.mark(node, token)
