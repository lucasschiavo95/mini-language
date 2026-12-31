"""Expression grammar for the Mini parser."""
from mini_runtime.frontend.ast_nodes import (
    Binary, Block, Call, CallValue, CollectionLoop, DictLiteral, Formatted, Index, Interpolation, Lambda, ListLiteral, Literal, Member,
    Return, Slice, Unary, Variable,
)
from mini_runtime.frontend.block_values import give_value
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.strings import number, unescape, unindent, value_format
from mini_runtime.runtime.numeric import INT_MAX, INT_MIN
from mini_runtime.semantics.builtin_catalog import ZIP

# The operators of numbers and bits, from the last to the first to happen.
PRECEDENCE = {"|": 1, "^": 2, "&": 3, "<<": 4, ">>": 4, "+": 5, "-": 5, "*": 6, "/": 6, "//": 6, "%": 6}


class ExpressionParser:
    def expression(self):
        return self.joined_by("or", self.conjunction)

    def conjunction(self):
        return self.joined_by("and", self.logical_not)

    def joined_by(self, word, operand):
        token = self.current
        node = operand()
        while self.accept(word):
            node = self.mark(Binary(node, word, operand()), token)
        return node

    def logical_not(self):
        token = self.current
        if self.accept("not"):
            return self.mark(Unary("not", self.logical_not()), token)
        return self.comparison()

    def comparison(self):
        token = self.current
        node = self.bits()
        if self.current.value in ("==", "!=", "<", "<=", ">", ">="):
            op = self.advance().value
            return self.mark(Binary(node, op, self.bits()), token)
        if self.accept("in"):
            return self.mark(Binary(node, "in", self.bits()), token)
        if self.current.value == "not" and self.following().value == "in":
            self.advance()
            self.advance()
            return self.mark(Unary("not", self.mark(Binary(node, "in", self.bits()), token)), token)
        return node

    def bits(self, lowest=1):
        """Parse the operators of numbers and bits from a level of PRECEDENCE on."""
        token = self.current
        node = self.factor()
        while (level := PRECEDENCE.get(self.current.value, 0)) >= lowest:
            op = self.advance().value
            node = self.mark(Binary(node, op, self.bits(level + 1)), token)
        return node

    def factor(self):
        token = self.current
        if self.accept("~"):
            return self.mark(Unary("~", self.factor()), token)
        if self.accept("-"):
            if self.current.kind == "NUMBER" and number(self.current) == -INT_MIN:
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
                node = self.call_value(node, token)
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
        if token.value.startswith('"""'):
            return unescape(token, unindent(token, [token.value[3:-3]])[0], multiline=True)
        return unescape(token, token.value[1:-1], multiline=False)

    def interpolation(self, start):
        """Parse the pieces of a $"..." string, whose start was already read."""
        tokens, parts = [], []
        while self.current.kind != "CLOSE":
            token = self.advance()
            tokens.append(token)
            if token.kind == "TEXT":
                parts.append(token.value)
            else:
                outer = self.open()
                parts.append(self.formatted(self.expression()))
                self.close("}", outer)
        self.advance()
        multiline = len(start.value) > 2
        if multiline:
            texts = unindent(start, [part if isinstance(part, str) else None for part in parts])
            parts = [part if text is None else text for part, text in zip(parts, texts)]
        for index, (token, part) in enumerate(zip(tokens, parts)):
            if isinstance(part, str):
                text = part.replace("{{", "{").replace("}}", "}")
                parts[index] = self.mark(Literal(unescape(token, text, multiline)), token)
        return Interpolation(parts)

    def formatted(self, value):
        """Read the format that may follow a value between braces, as in {value:.2}."""
        token = self.current
        if token.kind != "FORMAT":
            return value
        self.advance()
        node = self.mark(Formatted(value, *value_format(token)), value.token)
        node.format_token = token
        return node

    def primary(self):
        token = self.current
        if token.kind == "NUMBER":
            self.advance()
            return self.mark(Literal(number(token)), token)
        if token.kind == "STRING":
            return self.mark(Literal(self.string_value()), token)
        if token.kind == "OPEN":
            self.advance()
            return self.mark(self.interpolation(token), token)
        if self.accept("true") or self.accept("false"):
            return self.mark(Literal(token.value == "true"), token)
        if self.accept("("):
            outer = self.open()
            items = [self.expression()]
            comma = self.current.value == ","
            while self.accept(",") and self.current.value != ")":
                items.append(self.expression())
            self.close(")", outer)
            return self.tuple_value(items, token) if comma else items[0]
        if self.accept("{"):
            return self.mark(self.collection(token, DictLiteral, "}", self.dictionary_entry), token)
        if self.accept("["):
            return self.mark(self.collection(token, ListLiteral, "]", self.expression), token)
        if token.value == "fn":
            return self.mark(self.anonymous_function(), token)
        if token.value == "if" or token.value == "match" and self.starts_match_value():
            self.advance()
            node = self.if_statement() if token.value == "if" else self.match_statement()
            return give_value(self.mark(node, token))
        if token.kind == "NAME":
            return self.name_or_call(token)
        self.expected("valor, variável, lista ou '('")

    def collection(self, start, literal, closing, parse_item):
        """Parse a list or dictionary, given by its items or by a for after the first one."""
        outer = self.open()
        items = [] if self.current.value == closing else [parse_item()]
        if not items or self.current.value != "for":
            return literal(self.other_items(items, closing, parse_item, outer))
        if literal is DictLiteral:
            node = CollectionLoop(self.clause(*items[0], start), "dict")
        else:
            node = CollectionLoop(self.clause(None, items[0], start), "list")
        self.close(closing, outer)
        return node

    def tuple_value(self, items, token):
        node = self.mark(Call(self.tuple_of(len(items), token), items), token)
        node.name_token, node.part_tokens, node.label_tokens = token, [token], []
        return node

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
        outer, self.loops = self.loops, []
        if arrow:
            token = self.current
            # print is a statement, so the function returns no value.
            result = self.statement() if token.value == "print" else self.mark(Return(self.expression()), token)
            body = Block([result], start, self.previous)
        elif start.value == "{":
            body = self.block()
        else:
            self.expected("=> ou '{' depois dos parâmetros")
        self.loops = outer
        node = Lambda(params, result_type, body, arrow=arrow)
        node.param_tokens = tokens
        return node

    def dictionary_entry(self):
        key = self.expression()
        if self.current.value == "for":
            self.error("esperado ':' depois da chave; para um conjunto, use set([x for x in xs])")
        if self.current.value in (",", "}"):
            self.error("esperado ':' depois da chave; para um conjunto, use set([a, b])")
        self.expect(":")
        return key, self.expression()

    def name_or_call(self, token):
        parts = [self.identifier()]
        while self.accept("."):
            parts.append(self.identifier())
        if token.value == ZIP:
            self.tuples.setdefault(2, token)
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
        name_token = self.identifier()
        node = self.mark(Member(value, name_token.value), token)
        node.name_token = name_token
        return node

    def arguments(self):
        """Parse the arguments of a call and return them, their labels and the tokens of the labels."""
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
        return args, [label and label.value for label in labels], labels

    def call(self, name, token):
        args, labels, tokens = self.arguments()
        node = self.mark(Call(name, args, labels), token)
        node.label_tokens = tokens
        return node

    def call_value(self, callee, token):
        args, labels, tokens = self.arguments()
        node = self.mark(CallValue(callee, args, labels), token)
        node.label_tokens = tokens
        return node
