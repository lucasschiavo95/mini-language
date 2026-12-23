"""Lexical symbol resolution for editor features."""
from dataclasses import dataclass, fields, is_dataclass

from mini_runtime.frontend.ast_nodes import Call, CallValue, Enum, Extern, Function, Literal, Member, Struct, Variable
from mini_runtime.frontend.closures import member_of
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize
from mini_runtime.semantics.type_algebra import split_type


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
        # Without line breaks, which may come between the names and symbols of an expression.
        self.tokens = [token for token in tokenize(source) if token.kind != "NEWLINE"]
        self.indices = {key(t): i for i, t in enumerate(self.tokens)}
        self.root = Scope()
        self.all = []
        self.references = {}
        self.ambiguous = set()
        self.parameters = {}
        self.named_calls = []
        self.qualified = []  # Names of other modules: (module, name), the token of the name and the call, if any.
        self.doubts = []  # Tokens of fields and variants whose type is unknown here.
        self.members = {}
        nodes = parse_source(source)
        self.declare(nodes)
        for node in nodes:
            if isinstance(node, Struct):
                self.struct_fields(node)
            elif isinstance(node, Enum):
                self.variants(node)
        # Functions see global names even when they are declared later.
        for node in nodes:
            if not isinstance(node, Function):
                self.visit(node, self.root)
        for node in nodes:
            if isinstance(node, Function):
                self.function(node, self.root)
        self.labels()
        self.type_references()

    def declare(self, nodes):
        for node in nodes:
            if isinstance(node, Struct):
                self.define(self.after(node.token), "struct", self.root)
            elif isinstance(node, Enum):
                self.define(self.after(node.token), "enum", self.root).type_name = node.name
            elif isinstance(node, (Function, Extern)):
                symbol = self.define(self.after(node.token), "function", self.root)
                symbol.type_name = node.result_type
                symbol.dynamic = symbol.dynamic or isinstance(node, Extern)

    def find(self, start, text):
        """Return the index of the next token with this text."""
        while self.tokens[start].value != text and self.tokens[start].kind != "EOF":
            start += 1
        return start

    def struct_fields(self, node):
        owner = self.root.lookup(node.name)
        scope = Scope()
        members = self.members[owner] = self.parameters[owner] = {}
        for token, (name, kind) in zip(node.field_tokens, node.fields):
            members[name] = self.define(token, "field", scope)
            members[name].type_name = kind

    def variants(self, node):
        """Define the variants of an enum and their fields."""
        members = self.members[self.root.lookup(node.name)] = {}
        scope = Scope()
        i = self.find(self.indices[key(node.token)] + 2, "{") + 1
        for name, parts in node.variants:
            i = self.find(i, name)
            members[name] = self.define(self.tokens[i], "variant", scope)
            members[name].type_name = node.name
            i += 1
            params, inner = self.parameters.setdefault(members[name], {}), Scope()
            for field, _ in parts:
                # A name in a type is never followed by a colon.
                i = self.find(i, field)
                while self.tokens[i + 1].value != ":":
                    i = self.find(i + 1, field)
                params[field] = self.define(self.tokens[i], "field", inner)
                i += 1
            if parts:
                i = self.find(i, ")")

    def labels(self):
        for callee, call in self.named_calls:
            params = self.parameters.get(callee, {})
            for token in getattr(call, "label_tokens", ()):
                if token and token.value in params:
                    self.refer(params[token.value], token)

    def type_references(self):
        def visit_type(i):
            if i >= len(self.tokens) or self.tokens[i].kind != "NAME":
                return i
            token = self.tokens[i]
            if token.value == "fn" and self.tokens[i + 1].value == "(":
                return visit_function(i + 2)
            symbol = self.root.lookup(token.value)
            if symbol and symbol.kind in ("struct", "enum"):
                self.refer(symbol, token)
            i += 1
            if i + 1 < len(self.tokens) and self.tokens[i].value == "." and self.tokens[i + 1].kind == "NAME":
                self.qualified.append(((token.value, self.tokens[i + 1].value), self.tokens[i + 1], None))
                i += 2
            if i < len(self.tokens) and self.tokens[i].value == "[":
                i = visit_type(i + 1)
                while i < len(self.tokens) and self.tokens[i].value == ",":
                    i = visit_type(i + 1)
            return i + 1 if i < len(self.tokens) and self.tokens[i].value == "]" else i

        def visit_function(i):
            """Visit the types of the parameters and of the result of a function type."""
            i = visit_type(i)
            while self.tokens[i].value == ",":
                i = visit_type(i + 1)
            i += self.tokens[i].value == ")"
            following = [token.value for token in self.tokens[i:i + 2]]
            return visit_type(i + 2) if following == ["-", ">"] else i

        for i, token in enumerate(self.tokens[:-1]):
            if token.value == ":" or (token.value == ">" and i and self.tokens[i - 1].value == "-"):
                visit_type(i + 1)

    def type_of(self, node, scope):
        if isinstance(node, Variable):
            symbol = scope.lookup(node.name)
            return symbol.type_name if symbol and symbol.kind != "function" else None
        if isinstance(node, CallValue):
            return self.result_of(self.type_of(node.callee, scope))
        if isinstance(node, Call):
            head, *names = node.name.split(".")
            symbol = scope.lookup(head)
            if symbol and symbol.kind in ("variable", "parameter"):
                return self.result_of(self.type_of(member_of(node), scope) if names else symbol.type_name)
            symbol = self.root.lookup(head)
            return node.name if symbol and symbol.kind == "struct" else symbol.type_name if symbol else None
        if isinstance(node, Member):
            owner = self.root.lookup(self.type_of(node.value, scope))
            field = self.members.get(owner, {}).get(node.name)
            return field.type_name if field else None
        return None

    def result_of(self, kind):
        """Return the type of the result of a function type."""
        base, args = split_type(kind or "")
        return args[-1] if base == "fn" else None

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
            self.refer(symbol, token)

    def refer(self, symbol, token):
        if self.references.get(key(token)) is symbol:
            return
        symbol.uses.append(token)
        self.references[key(token)] = symbol

    def block(self, body, parent, *names):
        """Visit a block in its own scope, which may declare names first."""
        scope = Scope(parent, body.start, body.end)
        for name in names:
            self.define(name, "variable", scope)
        for node in body:
            self.visit(node, scope)

    def function(self, node, parent):
        body = node.body
        scope = Scope(parent, body.start, body.end)
        callee = parent.lookup(node.name)
        params = self.parameters.setdefault(callee, {})
        params.update(self.parameter_symbols(node, scope))
        self.visit(node.defaults, self.root)
        for child in body:
            self.visit(child, scope)

    def parameter_symbols(self, node, scope):
        """Define the parameters of a function in the scope of its body."""
        found = {}
        for token, (name, kind) in zip(node.param_tokens, node.params):
            found[name] = self.define(token, "parameter", scope)
            found[name].type_name = kind
        return found

    def visit_Lambda(self, node, scope):
        inner = Scope(scope, node.token, node.body.end)
        self.parameter_symbols(node, inner)
        for child in node.body:
            self.visit(child, inner)

    def visit(self, node, scope):
        getattr(self, f"visit_{type(node).__name__}", self.children)(node, scope)

    def children(self, node, scope):
        if isinstance(node, (list, tuple)):
            for item in node:
                self.visit(item, scope)
        elif is_dataclass(node):
            for field in fields(node):
                self.visit(getattr(node, field.name), scope)

    def visit_Assign(self, node, scope):
        self.visit(node.value, scope)
        if node.declared:
            symbol = self.define(self.after(node.token), "variable", scope)
            symbol.type_name = node.type_name or self.type_of(node.value, scope)
        else:
            self.use(node.token, scope)

    def visit_Variable(self, node, scope):
        self.use(node.token, scope)

    def visit_Call(self, node, scope):
        owner, _, variant = node.name.partition(".")
        enum = scope.lookup(owner)
        if variant and enum and enum.kind == "enum":
            self.use(node.token, scope)
            symbol = self.members[enum].get(variant)
            if symbol:
                self.refer(symbol, self.tokens[self.indices[key(node.token)] + 2])
                self.named_calls.append((symbol, node))
        elif variant and enum and enum.kind in ("variable", "parameter"):
            self.visit(member_of(node), scope)
        elif variant:
            module, name, *rest = node.name.split(".")
            self.qualified.append(((module, name), self.tokens[self.indices[key(node.token)] + 2], None if rest else node))
        else:
            self.use(node.token, scope)
            if node.labels:
                self.named_calls.append((scope.lookup(node.name), node))
        if node.name in ("spawn", "parallel_map") and node.args and isinstance(node.args[0], Literal):
            symbol = scope.lookup(node.args[0].value)
            if symbol:
                symbol.dynamic = True
        for arg in node.args:
            self.visit(arg, scope)

    def visit_Member(self, node, scope):
        self.visit(node.value, scope)
        owner = self.root.lookup(self.type_of(node.value, scope))
        field = self.members.get(owner, {}).get(node.name)
        if field:
            self.refer(field, node.name_token)
            return
        self.doubts.append(node.name_token)
        if isinstance(node.value, Variable):
            self.qualified.append(((node.value.name, node.name), node.name_token, None))

    def visit_Try(self, node, scope):
        self.block(node.body, scope)
        if node.name:
            self.block(node.handler, scope, self.tokens[self.indices[key(node.handler.start)] - 1])
        if node.final:
            self.block(node.final, scope)

    def visit_If(self, node, scope):
        self.visit(node.condition, scope)
        self.block(node.body, scope)
        if node.otherwise:
            self.block(node.otherwise, scope)

    def visit_Match(self, node, scope):
        self.visit(node.value, scope)
        members = self.case_variants(node, scope)
        for case in node.cases:
            for option in case.values if case.tag == "enum" else ():
                if option.value in members:
                    self.refer(members[option.value], option.token)
                else:
                    self.doubts.append(option.token)
            # The names follow the tag and a bracket, with commas between them.
            start = self.indices[key(case.token)] + 2
            names = [self.tokens[start + 2 * i] for i, name in enumerate(case.names) if case.tag != "enum" or name != "_"]
            self.block(case.body, scope, *names)

    def case_variants(self, node, scope):
        """Return the variants of the enum that a match selects from, if this file alone tells it."""
        if node.family != "enum":
            return {}
        return self.members.get(self.root.lookup(self.type_of(node.value, scope)), {})

    def member(self, kind, names):
        """Return the symbol of a field or variant, or of a field of a variant."""
        symbol = self.root.lookup(kind)
        for name in names:
            symbol = {**self.parameters.get(symbol, {}), **self.members.get(symbol, {})}.get(name)
        return symbol

    def visit_While(self, node, scope):
        self.visit(node.condition, scope)
        self.block(node.body, scope)

    def visit_For(self, node, scope):
        self.visit(node.iterable, scope)
        first = self.after(node.token)
        names = [first, self.tokens[self.indices[key(first)] + 2]] if node.value_name else [first]
        self.block(node.body, scope, *names)

    def visit_Function(self, node, scope):
        self.define(self.after(node.token), "function", scope)
        self.function(node, scope)

    def visit_Extern(self, node, scope):
        """Declarations are collected before the visit."""

    visit_Enum = visit_Extern

    def visit_Struct(self, node, scope):
        self.visit(node.defaults, scope)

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
                if symbol.kind in ("function", "struct", "enum", "parameter") or key(symbol.token) <= position:
                    result.setdefault(name, symbol)
            scope = scope.parent
        return result
