"""Lexical symbol resolution for editor features."""
from dataclasses import dataclass, fields, is_dataclass

from mini_runtime.frontend.ast_nodes import (
    Assign, BlockValue, Call, CallValue, Constant, Enum, Extern, Function, If, Import, ListLiteral, Literal, Match,
    Member, Struct, Variable,
)
from mini_runtime.frontend.closures import member_call
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.matching import VARIANTS
from mini_runtime.frontend.methods import owner, short_name
from mini_runtime.semantics.builtin_catalog import COPY
from mini_runtime.semantics.type_algebra import RESERVED_TYPES, collection, list_type, split_type, substitute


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
    exported: bool = False  # A constant that other files can use.
    member: bool = False  # Only the type of a value tells which one is meant, as with fields and methods.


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
        self.root = Scope()
        self.all = []
        self.references = {}
        self.ambiguous = set()
        self.parameters = {}
        self.named_calls = []
        self.qualified = []  # Names of other modules: (module, name), the token of the name and the call, if any.
        self.quoted = []  # Names of functions of other modules inside texts: (module, name).
        self.modules = {}  # The module of each name that an import gives.
        self.aliases = {}  # The symbols of the names given with as.
        self.captures = []  # Tokens inside cases that may be variants instead of new names, as the type is unknown here.
        self.doubts = []  # Tokens of fields and variants whose type is unknown here.
        self.members = {}
        self.variant_names = set()  # Those of every enum of the file.
        self.type_params = {}  # Those of each generic structure and enum.
        type_names = []
        nodes = parse_source(source, type_names=type_names)
        self.declare(nodes)
        for node in nodes:
            if isinstance(node, Struct):
                self.struct_fields(node)
            elif isinstance(node, Enum):
                self.variants(node)
        for node in nodes:
            if isinstance(node, Function) and node.method:
                self.method(node)
        # Functions see global names even when they are declared later.
        for node in nodes:
            if not isinstance(node, Function):
                self.visit(node, self.root)
        for node in nodes:
            if isinstance(node, Function):
                self.function(node, self.root)
        self.labels()
        self.type_references(type_names)

    def declare(self, nodes):
        for node in nodes:
            if isinstance(node, Import):
                self.modules[node.local] = node.name
                if node.alias and node.alias not in self.aliases:
                    # Variables may have the same name, so it does not belong to a scope.
                    self.aliases[node.alias] = self.define(node.alias_token, "module", Scope())
                elif node.alias:
                    self.refer(self.aliases[node.alias], node.alias_token)
            elif isinstance(node, Struct):
                self.type_params[self.define(node.name_token, "struct", self.root)] = node.type_params
            elif isinstance(node, Enum):
                symbol = self.define(node.name_token, "enum", self.root)
                symbol.type_name, self.type_params[symbol] = node.name, node.type_params
            elif isinstance(node, Extern) or isinstance(node, Function) and not node.method:
                symbol = self.define(node.name_token, "function", self.root)
                symbol.type_name = node.result_type
                symbol.dynamic = symbol.dynamic or isinstance(node, Extern)

    def struct_fields(self, node):
        owner = self.root.lookup(node.name)
        scope = Scope()
        members = self.members[owner] = self.parameters[owner] = {}
        for token, (name, kind) in zip(node.field_tokens, node.fields):
            members[name] = self.define(token, "field", scope, member=True)
            members[name].type_name = kind

    def variants(self, node):
        """Define the variants of an enum and their fields."""
        members = self.members[self.root.lookup(node.name)] = {}
        scope = Scope()
        self.variant_names.update(name for name, _ in node.variants)
        for (token, *field_tokens), (name, parts) in zip(node.variant_tokens, node.variants):
            members[name] = self.define(token, "variant", scope, member=True)
            members[name].type_name = node.name
            inner = Scope()
            fields = self.parameters.setdefault(members[name], {})
            for field, (_, kind) in zip(field_tokens, parts):
                fields[field.value] = self.define(field, "field", inner, member=True)
                fields[field.value].type_name = kind

    def method(self, node):
        """Define a method among the fields or variants of its type."""
        members = self.members[self.root.lookup(owner(node))]
        symbol = members[short_name(node)] = self.define(node.name_token, "method", Scope(), member=True)
        symbol.type_name = node.result_type

    def labels(self):
        for callee, call in self.named_calls:
            params = self.parameters.get(callee, {})
            for token in getattr(call, "label_tokens", ()):
                if token and token.value in params:
                    self.refer(params[token.value], token)

    def type_references(self, names):
        for token, *member in names:
            if member:
                self.qualify(token, member[0])
                continue
            symbol = self.root.lookup(token.value)
            if symbol and symbol.kind in ("struct", "enum"):
                self.refer(symbol, token)

    def qualify(self, module, name, call=None):
        """Record a use of something of another module, given the tokens of module.name."""
        if module.value in self.aliases:
            self.refer(self.aliases[module.value], module)
        if module.value in self.modules:
            self.qualified.append(((self.modules[module.value], name.value), name, call))

    def type_of(self, node, scope):
        if isinstance(node, Variable):
            symbol = scope.lookup(node.name)
            return symbol.type_name if symbol and symbol.kind != "function" else None
        if isinstance(node, (If, Match)):
            bodies = [node.body, node.otherwise] if isinstance(node, If) else [case.body for case in node.cases]
            return next(filter(None, (self.type_of(body[-1], scope) for body in bodies)), None)
        if isinstance(node, BlockValue):
            return self.type_of(node.value, scope)
        if isinstance(node, ListLiteral) and node.items:
            kind = self.type_of(node.items[0], scope)
            return kind and list_type(kind)
        if isinstance(node, CallValue):
            if not isinstance(node.callee, Member):
                return self.result_of(self.type_of(node.callee, scope))
            symbol, kind = self.member(node.callee, scope)
            return kind if symbol is None or symbol.kind == "method" else self.result_of(kind)
        if isinstance(node, Call):
            head, *names = node.name.split(".")
            symbol = scope.lookup(head)
            if names and self.starts_at_value(symbol, names):
                return self.type_of(member_call(node), scope)
            if symbol and symbol.kind in ("variable", "parameter"):
                return self.result_of(symbol.type_name)
            symbol = self.root.lookup(head)
            if symbol is None and node.name == COPY and node.args:
                return self.type_of(node.args[0], scope)
            return node.name if symbol and symbol.kind == "struct" else symbol.type_name if symbol else None
        if isinstance(node, Member):
            symbol, kind = self.member(node, scope)
            return kind if symbol and symbol.kind != "method" else None
        return None

    def declared(self, kind):
        """Return the symbol of the structure or enum of a type."""
        return self.root.lookup(split_type(kind or "")[0])

    def member(self, node, scope):
        """Return the symbol and the type of the name after a dot, if this file alone tells the type of what comes before."""
        kind = self.type_of(node.value, scope)
        owner = self.declared(kind)
        symbol = self.members.get(owner, {}).get(node.name)
        if symbol is None:
            return None, None
        arguments = dict(zip(self.type_params.get(owner, ()), split_type(kind)[1]))
        return symbol, substitute(symbol.type_name, arguments)

    def starts_at_value(self, symbol, names):
        """Tell whether a dotted call starts at a variable or at a variant, as in Color.Red.name()."""
        return symbol and (symbol.kind in ("variable", "parameter") or symbol.kind == "enum" and len(names) > 1)

    def result_of(self, kind):
        """Return the type of the result of a function type."""
        base, args = split_type(kind or "")
        return args[-1] if base == "fn" else None

    def define(self, token, kind, scope, member=False):
        if token.value in scope.names:
            self.ambiguous.add(scope.names[token.value])
            return scope.names[token.value]
        symbol = Symbol(token.value, kind, token, scope, [token], member=member)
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

    def block(self, body, parent, *names, guard=None):
        """Visit a block in its own scope, which may declare names first and a condition that uses them."""
        scope = Scope(parent, body.start if guard is None else guard.token, body.end)
        for name in names:
            self.define(name, "variable", scope)
        self.visit(guard, scope)
        for node in body:
            self.visit(node, scope)

    def function(self, node, parent):
        body = node.body
        scope = Scope(parent, body.start, body.end)
        method = self.members[self.root.lookup(owner(node))][short_name(node)] if node.method else None
        params = self.parameters.setdefault(method or parent.lookup(node.name), {})
        params.update(self.parameter_symbols(node, scope))
        for symbol in list(params.values())[1:] if method else ():
            symbol.member = True  # Calls may write its name before the argument.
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
            symbol = self.define(node.name_token, "variable", scope)
            symbol.type_name = node.type_name or self.type_of(node.value, scope)
            symbol.exported = node.constant and scope is self.root
        else:
            self.use(node.token, scope)

    def visit_Unpack(self, node, scope):
        self.children(node, scope)
        kind = self.type_of(node.value, scope) or node.structure or ""
        base, args = collection(kind)
        if node.structure:
            owner = self.declared(node.structure)
            types = self.inner_types(self.members.get(owner, {}), owner, split_type(kind)[1])
        else:
            types = [args[0]] * len(node.targets) if base == "list" else []
        for target, item in zip(node.targets, types):
            if isinstance(target, Assign) and target.declared:
                scope.names[target.name].type_name = target.type_name or item

    def visit_Variable(self, node, scope):
        self.use(node.token, scope)

    def visit_Call(self, node, scope):
        name, _, variant = node.name.partition(".")
        enum = scope.lookup(name)
        if variant and enum and enum.kind == "enum" and "." not in variant:
            self.use(node.token, scope)
            symbol = self.members[enum].get(variant)
            if symbol:
                self.refer(symbol, node.part_tokens[1])
                self.named_calls.append((symbol, node))
        elif variant and self.starts_at_value(enum, variant.split(".")):
            self.visit(member_call(node), scope)
            return
        elif variant:
            self.qualify(node.token, node.part_tokens[1], None if "." in variant else node)
        else:
            self.use(node.token, scope)
            symbol = scope.lookup(node.name)
            if node.labels and symbol is None and node.name == COPY:
                symbol = self.declared(self.type_of(node.args[0], scope))
                self.doubts.extend(token for token in node.label_tokens if token and symbol is None)
            if node.labels:
                self.named_calls.append((symbol, node))
        if node.name in ("spawn", "parallel_map") and node.args and isinstance(node.args[0], Literal):
            module, _, name = str(node.args[0].value).rpartition(".")
            symbol = scope.lookup(name)
            if module in self.modules:
                self.quoted.append((self.modules[module], name))
            elif symbol:
                symbol.dynamic = True
        for arg in node.args:
            self.visit(arg, scope)

    def visit_CallValue(self, node, scope):
        self.children(node, scope)
        symbol = self.member(node.callee, scope)[0] if isinstance(node.callee, Member) else None
        if symbol:
            self.named_calls.append((symbol, node))
        else:
            self.doubts.extend(filter(None, node.label_tokens))

    def visit_Member(self, node, scope):
        self.visit(node.value, scope)
        symbol = self.member(node, scope)[0]
        if symbol:
            self.refer(symbol, node.name_token)
            return
        self.doubts.append(node.name_token)
        if isinstance(node.value, Variable) and scope.lookup(node.value.name) is None:
            self.qualify(node.value.token, node.name_token)

    def visit_Try(self, node, scope):
        self.block(node.body, scope)
        if node.name:
            self.block(node.handler, scope, node.name_token)
        if node.final:
            self.block(node.final, scope)

    def visit_If(self, node, scope):
        self.visit(node.condition, scope)
        self.block(node.body, scope)
        if node.otherwise:
            self.block(node.otherwise, scope)

    def visit_Match(self, node, scope):
        self.visit(node.value, scope)
        kind = self.type_of(node.value, scope)
        for case in node.cases:
            names = [token for pattern in case.patterns for token in self.pattern_names(pattern, kind)]
            self.block(case.body, scope, *names, guard=case.guard)

    def pattern_names(self, pattern, kind):
        """Refer to what a pattern uses and return the tokens of the names that it gives to values."""
        if isinstance(pattern, Constant):
            return []
        base, args = split_type(kind or "")
        owner = self.root.lookup(base)
        symbol = self.members.get(owner, {}).get(pattern.name) if owner and owner.kind == "enum" else None
        if pattern.capture and not (symbol and symbol.kind == "variant"):
            if pattern.name == "_":
                return []
            if owner is None and base not in RESERVED_TYPES:
                self.captures.append(pattern.token)
            return [pattern.token]
        kinds = []
        if pattern.name in VARIANTS:
            kinds = args[-1:] if pattern.name == "Err" else args[:1]
        elif symbol:
            self.refer(symbol, pattern.token)
            kinds = self.inner_types(self.parameters[symbol], owner, args)
        elif pattern.member_token:
            self.qualify(pattern.token, pattern.member_token)
        else:
            structure = self.root.lookup(pattern.name)
            if structure and structure.kind == "struct" and pattern.name not in self.variant_names:
                self.refer(structure, pattern.token)
                kinds = self.inner_types(self.members[structure], structure, args if owner is structure else ())
            else:
                self.doubts.append(pattern.token)
        parts = pattern.parts or ()
        kinds = [*kinds, *[None] * len(parts)]
        return [token for part, inner in zip(parts, kinds) for token in self.pattern_names(part, inner)]

    def inner_types(self, members, owner, args):
        """Return the types of the fields of a structure or variant, given the arguments of its type."""
        arguments = dict(zip(self.type_params.get(owner, ()), args))
        return [substitute(field.type_name, arguments) for field in members.values() if field.kind == "field"]

    def named(self, kind, names):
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
        self.block(node.body, scope, *node.name_tokens)

    def visit_Function(self, node, scope):
        self.define(node.name_token, "function", scope)
        self.function(node, scope)

    def visit_Extern(self, node, scope):
        """Declarations are collected before the visit."""

    visit_Enum = visit_Extern

    def visit_Struct(self, node, scope):
        self.visit(node.defaults, scope)

    def at(self, position):
        """Return the symbol named at a line and column, or None."""
        line, column = position
        return next((symbol for (start, col), symbol in self.references.items()
                     if start == line and col <= column < col + len(symbol.name)), None)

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
        return {**dict.fromkeys(self.modules), **result}
