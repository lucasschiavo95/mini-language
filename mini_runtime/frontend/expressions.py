"""Expression grammar for the Mini parser."""
import json
from mini_runtime.frontend.ast_nodes import (
    Binary, Call, DictLiteral, Index, ListLiteral, Literal, Member, Unary, Variable,
)
from mini_runtime.frontend.diagnostics import SourceError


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
            if self.current.kind == "NUMBER" and self.current.value == "9223372036854775808":
                self.advance()
                from mini_runtime.runtime.numeric import INT_MIN
                return self.mark(Literal(INT_MIN), token)
            return self.mark(Unary("-", self.factor()), token)
        node = self.primary()
        while True:
            if self.accept("["):
                index = self.expression()
                self.expect("]")
                node = self.mark(Index(node, index), token)
            elif self.accept("."):
                node = self.mark(Member(node, self.name()), token)
            elif self.accept("?"):
                node = self.mark(Unary("?", node), token)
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
            raise SourceError("escape inválido", token) from None

    def primary(self):
        token = self.current
        if token.kind == "NUMBER":
            self.advance()
            try:
                value = float(token.value) if "." in token.value else int(token.value)
            except ValueError:
                raise SourceError("literal numérico inválido", token) from None
            return self.mark(Literal(value), token)
        if token.kind == "STRING":
            self.advance()
            try:
                value = json.loads(token.value)
            except ValueError:
                raise SourceError("escape inválido", token) from None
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
                args, labels, label_tokens = self.call_arguments()
                call = self.mark(Call(".".join(parts), args, labels), token)
                call.label_tokens = label_tokens
                return call
            node = self.mark(Variable(parts[0]), token)
            for part in parts[1:]:
                node = self.mark(Member(node, part), token)
            return node
        self.error("esperado valor, variável, lista ou '('")

    def call_arguments(self):
        args, labels, label_tokens, named = [], [], [], False
        if not self.accept(")"):
            while True:
                label = label_token = None
                if self.current.kind == "NAME" and self.tokens[self.index + 1].value == ":":
                    label_token = self.advance()
                    label = label_token.value
                    self.expect(":")
                    named = True
                elif named:
                    self.error("argumento posicional após argumento nomeado")
                args.append(self.expression())
                labels.append(label)
                label_tokens.append(label_token)
                if self.accept(")"):
                    break
                self.expect(",")
        return args, labels if named else [], label_tokens if named else []

    def arguments(self, closing):
        items = []
        if not self.accept(closing):
            while True:
                items.append(self.expression())
                if self.accept(closing):
                    break
                self.expect(",")
        return items
