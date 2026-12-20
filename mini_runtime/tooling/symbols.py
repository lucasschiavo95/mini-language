"""Lexical symbol resolution for editor features."""
from dataclasses import dataclass, fields, is_dataclass

from mini_runtime.frontend.ast_nodes import (
    Assign, Call, Extern, For, Function, If, Literal, Struct, Variable, While, Try, Member,
)
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize


def key(token):
    return token.line, token.col


def cursor_key(source, position):
    lines = source.split("\n")
    line = max(0, min(position["line"], len(lines) - 1))
    prefix = lines[line].encode("utf-16-le")[:max(0, position["character"]) * 2]
    return line + 1, len(prefix.decode("utf-16-le", errors="ignore")) + 1


@dataclass(eq=False)
class Symbol:
    name: str
    kind: str
    token: object
    scope: object
    uses: list
    dynamic: bool = False
    type_name: str | None = None


class Scope:
    def __init__(self, parent=None, start=None, end=None):
        self.parent, self.start, self.end = parent, start, end
        self.names = {}
        self.children = []
        if parent:
            parent.children.append(self)

    def lookup(self, name):
        return self.names.get(name) or (self.parent.lookup(name) if self.parent else None)

    def contains(self, position):
        return self.start is None or key(self.start) <= position <= key(self.end)


class Symbols:
    def __init__(self, source):
        self.tokens = tokenize(source)
        self.indices = {key(t): i for i, t in enumerate(self.tokens)}
        self.root = Scope()
        self.all = []
        self.references = {}
        self.ambiguous = set()
        self.parameters = {}
        self.named_calls = []
        self.qualified = []
        self.qualified_calls = []
        self.members = {}
        nodes = parse_source(source)
        for node in nodes:
            if isinstance(node, (Function, Extern, Struct)):
                symbol = self.define(self.after(node.token), "struct" if isinstance(node, Struct) else "function", self.root)
                if isinstance(node, (Function, Extern)):
                    symbol.type_name = node.result_type
                if isinstance(node, Extern):
                    symbol.dynamic = True
        for node in nodes:
            if isinstance(node, Struct):
                owner = self.root.lookup(node.name)
                field_scope = Scope()
                members = self.members[owner] = {}
                i = self.indices[key(node.token)] + 2
                while self.tokens[i].value != "{" and self.tokens[i].kind != "EOF":
                    i += 1
                i += 1
                for name, kind in node.fields:
                    while self.tokens[i].kind != "EOF" and not (
                        self.tokens[i].value == name and self.tokens[i + 1].value == ":"
                    ):
                        i += 1
                    field = self.define(self.tokens[i], "field", field_scope)
                    field.type_name = kind
                    members[name] = field
                    i += 1
                self.parameters[owner] = members
        for node in nodes:
            if not isinstance(node, Function):
                self.visit(node, self.root)
        for node in nodes:
            if isinstance(node, Function):
                self.function(node, self.root)
        for callee, call in self.named_calls:
            params = self.parameters.get(callee, {})
            for token in getattr(call, "label_tokens", []):
                if token and token.value in params:
                    symbol = params[token.value]
                    symbol.uses.append(token)
                    self.references[key(token)] = symbol
        self.type_references()

    def type_references(self):
        def visit_type(i):
            if i >= len(self.tokens) or self.tokens[i].kind != "NAME":
                return i
            token = self.tokens[i]
            symbol = self.root.lookup(token.value)
            if symbol and symbol.kind == "struct":
                symbol.uses.append(token)
                self.references[key(token)] = symbol
            i += 1
            if i < len(self.tokens) and self.tokens[i].value == "[":
                i = visit_type(i + 1)
                while i < len(self.tokens) and self.tokens[i].value == ",":
                    i = visit_type(i + 1)
            return i + 1 if i < len(self.tokens) and self.tokens[i].value == "]" else i
        for i, token in enumerate(self.tokens[:-1]):
            if token.value == ":" or (token.value == ">" and i and self.tokens[i - 1].value == "-"):
                visit_type(i + 1)

    def type_of(self, node, scope):
        if isinstance(node, Variable):
            symbol = scope.lookup(node.name)
            return symbol.type_name if symbol else None
        if isinstance(node, Call):
            symbol = self.root.lookup(node.name)
            return node.name if symbol and symbol.kind == "struct" else symbol.type_name if symbol else None
        if isinstance(node, Member):
            owner = self.root.lookup(self.type_of(node.value, scope))
            field = self.members.get(owner, {}).get(node.name)
            return field.type_name if field else None
        return None

    def after(self, token):
        return self.tokens[self.indices[key(token)] + 1]

    def define(self, token, kind, scope):
        if token.value in scope.names:
            self.ambiguous.add(scope.names[token.value])
            return scope.names[token.value]
        symbol = Symbol(token.value, kind, token, scope, [token])
        scope.names[token.value] = symbol
        self.all.append(symbol)
        self.references[key(token)] = symbol
        return symbol

    def use(self, token, scope):
        symbol = scope.lookup(token.value)
        if symbol:
            symbol.uses.append(token)
            self.references[key(token)] = symbol

    def block(self, body, parent):
        scope = Scope(parent, body.start, body.end)
        for node in body:
            self.visit(node, scope)
        return scope

    def function(self, node, parent):
        body = node.body
        scope = Scope(parent, body.start, body.end)
        callee = parent.lookup(node.name)
        params = self.parameters.setdefault(callee, {})
        i = self.indices[key(node.token)] + 2
        while self.tokens[i].value != "(" and self.tokens[i].kind != "EOF":
            i += 1
        i += 1
        depth, expect_name = 0, True
        while self.tokens[i].kind != "EOF":
            token = self.tokens[i]
            if depth == 0 and token.value == ")":
                break
            if depth == 0 and expect_name:
                params[token.value] = self.define(token, "parameter", scope)
                params[token.value].type_name = dict(node.params).get(token.value)
                expect_name = False
            elif token.value == "[":
                depth += 1
            elif token.value == "]":
                depth -= 1
            elif token.value == "," and depth == 0:
                expect_name = True
            i += 1
        for child in body:
            self.visit(child, scope)

    def visit(self, node, scope):
        if isinstance(node, Assign):
            self.visit(node.value, scope)
            if node.declared:
                symbol = self.define(self.after(node.token), "variable", scope)
                symbol.type_name = node.type_name or self.type_of(node.value, scope)
            else:
                self.use(node.token, scope)
        elif isinstance(node, Variable):
            self.use(node.token, scope)
        elif isinstance(node, Call):
            if "." not in node.name:
                self.use(node.token, scope)
                if node.labels:
                    self.named_calls.append((scope.lookup(node.name), node))
            else:
                i = self.indices[key(node.token)]
                for _ in node.name.split(".")[1:]:
                    i += 2
                self.qualified.append((node.name, self.tokens[i]))
                self.qualified_calls.append((node, self.tokens[i]))
            if node.name in ("spawn", "parallel_map") and node.args and isinstance(node.args[0], Literal):
                symbol = scope.lookup(node.args[0].value) if isinstance(node.args[0].value, str) else None
                if symbol:
                    symbol.dynamic = True
            for arg in node.args:
                self.visit(arg, scope)
        elif isinstance(node, Member):
            self.visit(node.value, scope)
            owner = self.root.lookup(self.type_of(node.value, scope))
            field = self.members.get(owner, {}).get(node.name)
            if field and hasattr(node, "token"):
                depth, value = 1, node.value
                while isinstance(value, Member):
                    depth += 1
                    value = value.value
                i = self.indices.get(key(node.token), -1) + 2 * depth
                if 0 <= i < len(self.tokens) and self.tokens[i].value == node.name:
                    token = self.tokens[i]
                    field.uses.append(token)
                    self.references[key(token)] = field
        elif isinstance(node, Try):
            self.block(node.body, scope)
            if node.name:
                child = Scope(scope, node.handler.start, node.handler.end)
                i = self.indices[key(node.handler.start)] - 1
                while self.tokens[i].kind == "NEWLINE":
                    i -= 1
                self.define(self.tokens[i], "variable", child)
                for item in node.handler:
                    self.visit(item, child)
            if node.final:
                self.block(node.final, scope)
        elif isinstance(node, If):
            self.visit(node.condition, scope)
            self.block(node.body, scope)
            if node.otherwise:
                self.block(node.otherwise, scope)
        elif isinstance(node, While):
            self.visit(node.condition, scope)
            self.block(node.body, scope)
        elif isinstance(node, For):
            self.visit(node.iterable, scope)
            child = Scope(scope, node.body.start, node.body.end)
            self.define(self.after(node.token), "variable", child)
            for item in node.body:
                self.visit(item, child)
        elif isinstance(node, Function):
            self.define(self.after(node.token), "function", scope)
            self.function(node, scope)
        elif isinstance(node, (Struct, Extern)):
            return
        elif isinstance(node, (list, tuple)):
            for item in node:
                self.visit(item, scope)
        elif is_dataclass(node):
            for field in fields(node):
                self.visit(getattr(node, field.name), scope)

    def at(self, position):
        for token in self.tokens:
            if token.kind == "NAME" and token.line == position[0] and token.col <= position[1] < token.col + len(token.value):
                return self.references.get(key(token))
        return None

    def visible(self, position):
        scope = self.root
        while True:
            child = next((c for c in scope.children if c.contains(position)), None)
            if child is None:
                break
            scope = child
        result = {}
        while scope:
            for name, symbol in scope.names.items():
                if symbol.kind in ("function", "struct", "parameter") or key(symbol.token) <= position:
                    result.setdefault(name, symbol)
            scope = scope.parent
        return result
