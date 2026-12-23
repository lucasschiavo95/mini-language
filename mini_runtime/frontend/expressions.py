"""Expression grammar for the Mini parser."""
import json

from mini_runtime.frontend.ast_nodes import (
    Binary, Block, Call, CallValue, DictLiteral, Index, Interpolation, Lambda, ListLiteral, Literal, Member, Return, Slice,
    Unary, Variable,
)
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.runtime.numeric import INT_MAX, INT_MIN


class ExpressionParser:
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
            return self.mark(Binary(node, op, self.sum()), token)
        if self.accept("in"):
            return self.mark(Binary(node, "in", self.sum()), token)
        if self.current.value == "not" and self.following().value == "in":
            self.advance()
            self.advance()
            return self.mark(Unary("not", self.mark(Binary(node, "in", self.sum()), token)), token)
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
        return self.binary(self.factor, ("*", "/", "//", "%"))

    def factor(self):
        token = self.current
        if self.accept("-"):
            if self.current.kind == "NUMBER" and self.current.value.replace("_", "") == "9223372036854775808":
                self.advance()
                return self.mark(Literal(INT_MIN), token)
            return self.mark(Unary("-", self.factor()), token)
        node = self.primary()
        while True:
            if self.accept("["):
                outer = self.open()
                node = self.mark(self.index_or_slice(node), token)
                self.close("]", outer)
            elif self.accept("."):
                node = self.member(node, token)
            elif self.accept("("):
                node = self.mark(CallValue(node, self.items(")", self.expression)), token)
            elif self.accept("?"):
                node = self.mark(Unary("?", node), token)
            else:
                break
        return node

    def index_or_slice(self, value):
        token = self.current
        start = self.mark(Literal(0), token) if token.value == ":" else self.expression()
        if not self.accept(":"):
            return Index(value, start)
        # Positions after the end of the value stand for its end.
        end = self.mark(Literal(INT_MAX), self.current) if self.current.value == "]" else self.expression()
        return Slice(value, start, end)

    def string_value(self):
        token = self.current
        if token.kind != "STRING":
            self.error("esperada string")
        self.advance()
        return self.unescape(token, token.value)

    def unescape(self, token, quoted):
        try:
            return json.loads(quoted)
        except ValueError:
            raise SourceError("escape inválido", token) from None

    def interpolation(self):
        """Parse the pieces of a $"..." string, whose start was already read."""
        parts = []
        while self.current.kind != "CLOSE":
            token = self.advance()
            if token.kind == "TEXT":
                text = token.value.replace("{{", "{").replace("}}", "}")
                parts.append(self.mark(Literal(self.unescape(token, f'"{text}"')), token))
            else:
                outer = self.open()
                parts.append(self.expression())
                self.close("}", outer)
        self.advance()
        return Interpolation(parts)

    def primary(self):
        token = self.current
        if token.kind == "NUMBER":
            self.advance()
            try:
                value = int(token.value) if token.value.replace("_", "").isdigit() else float(token.value)
            except ValueError:
                raise SourceError("literal numérico inválido", token) from None
            return self.mark(Literal(value), token)
        if token.kind == "STRING":
            return self.mark(Literal(self.string_value()), token)
        if token.kind == "OPEN":
            self.advance()
            return self.mark(self.interpolation(), token)
        if self.accept("true") or self.accept("false"):
            return self.mark(Literal(token.value == "true"), token)
        if self.accept("("):
            outer = self.open()
            node = self.expression()
            self.close(")", outer)
            return node
        if self.accept("{"):
            return self.mark(DictLiteral(self.items("}", self.dictionary_entry)), token)
        if self.accept("["):
            return self.mark(ListLiteral(self.items("]", self.expression)), token)
        if token.value == "fn":
            return self.mark(self.anonymous_function(), token)
        if token.kind == "NAME":
            return self.name_or_call(token)
        self.expected("valor, variável, lista ou '('")

    def anonymous_function(self):
        """Parse fn(...) followed by a block or by => and the expression to return."""
        self.advance()
        self.expect("(")
        params, defaults, tokens = self.parameters()
        if defaults:
            raise SourceError("função anônima não aceita valor padrão", tokens[-1])
        result_type = self.result_type()
        start = self.current
        arrow = self.accept("=>")
        if arrow:
            token = self.current
            # print is a statement, so the function returns no value.
            result = self.statement() if token.value == "print" else self.mark(Return(self.expression()), token)
            body = Block([result], start, self.previous)
        elif start.value == "{":
            body = self.block()
        else:
            self.expected("=> ou '{' depois dos parâmetros")
        node = Lambda(params, result_type, body, arrow=arrow)
        node.param_tokens = tokens
        return node

    def dictionary_entry(self):
        key = self.expression()
        self.expect(":")
        return key, self.expression()

    def name_or_call(self, token):
        parts = [self.current]
        self.name()
        while self.accept("."):
            parts.append(self.current)
            self.name()
        if self.accept("("):
            node = self.call(".".join(part.value for part in parts), token)
            node.name_token, node.part_tokens = parts[-1], parts
            return node
        node = self.mark(Variable(token.value), token)
        for part in parts[1:]:
            node = self.mark(Member(node, part.value), token)
            node.name_token = part
        return node

    def member(self, value, token):
        name_token = self.current
        node = self.mark(Member(value, self.name()), token)
        node.name_token = name_token
        return node

    def call(self, name, token):
        labels = []

        def argument():
            label = None
            if self.current.kind == "NAME" and self.following().value == ":":
                label = self.advance()
                self.expect(":")
            elif any(labels):
                self.error("argumento posicional após argumento nomeado")
            labels.append(label)
            return self.expression()

        args = self.items(")", argument)
        if not any(labels):
            labels = []
        node = self.mark(Call(name, args, [label and label.value for label in labels]), token)
        node.label_tokens = labels
        return node
