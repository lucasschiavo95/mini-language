"""Types of expressions that one file alone tells, without the checker, for the index of the editor."""
from mini_runtime.frontend.ast_nodes import Literal, Member
from mini_runtime.frontend.closures import member_call
from mini_runtime.semantics.builtin_catalog import COPY
from mini_runtime.semantics.type_algebra import collection, generic, is_tuple, list_type, split_type, substitute


class LocalTypes:
    def type_of(self, node, scope):
        """Return the type of an expression, or None if this file does not tell it."""
        method = getattr(self, f"type_of_{type(node).__name__}", None)
        return self.expanded(method(node, scope)) if method else None

    def expanded(self, kind):
        """Return the type that a name given with type stands for, or the type itself."""
        seen = set()
        while kind and kind not in seen and (symbol := self.root.lookup(kind)) and symbol.kind == "type":
            seen.add(kind)
            kind = symbol.type_name
        return kind

    def type_of_Variable(self, node, scope):
        symbol = scope.lookup(node.name)
        return symbol.type_name if symbol and symbol.kind != "function" else None

    def type_of_If(self, node, scope):
        return self.first_type([node.body, node.otherwise], scope)

    def type_of_Match(self, node, scope):
        return self.first_type([case.body for case in node.cases], scope)

    def first_type(self, bodies, scope):
        """Return the type of the first block that tells it."""
        return next(filter(None, (self.type_of(body[-1], scope) for body in bodies)), None)

    def type_of_BlockValue(self, node, scope):
        return self.type_of(node.value, scope)

    def type_of_ListLiteral(self, node, scope):
        kind = self.type_of(node.items[0], scope) if node.items else None
        return kind and list_type(kind)

    def type_of_CollectionLoop(self, node, scope):
        kinds = getattr(node, "collected_types", [None])
        return generic(node.base, *kinds) if all(kinds) else None

    def type_of_Index(self, node, scope):
        kind = self.type_of(node.value, scope) or ""
        base, args = collection(kind)
        if is_tuple(kind):
            position = node.index.value if isinstance(node.index, Literal) else None
            return args[position] if type(position) is int and 0 <= position < len(args) else None
        return kind if kind == "string" else args[-1] if base in ("list", "dict") and args else None

    def type_of_CallValue(self, node, scope):
        if not isinstance(node.callee, Member):
            return self.result_of(self.type_of(node.callee, scope))
        symbol, kind = self.member(node.callee, scope)
        return kind if symbol is None or symbol.kind == "method" else self.result_of(kind)

    def type_of_Call(self, node, scope):
        if is_tuple(node.name):
            kinds = [self.type_of(arg, scope) for arg in node.args]
            return generic(node.name, *kinds) if all(kinds) else None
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

    def type_of_Member(self, node, scope):
        symbol, kind = self.member(node, scope)
        return kind if symbol and symbol.kind != "method" else None

    def declared(self, kind):
        """Return the symbol of the structure or enum of a type."""
        return self.root.lookup(split_type(self.expanded(kind) or "")[0])

    def target(self, symbol):
        """Return the structure or enum that a name given with type stands for, if this file has it, or the symbol itself."""
        return self.declared(symbol.type_name) if symbol and symbol.kind == "type" else symbol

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
        return symbol and (symbol.kind in ("variable", "parameter") or symbol.kind in ("enum", "type") and len(names) > 1)

    def result_of(self, kind):
        """Return the type of the result of a function type."""
        base, args = split_type(kind or "")
        return args[-1] if base == "fn" else None

    def inner_types(self, members, owner, args):
        """Return the types of the fields of a structure or variant, given the arguments of its type."""
        arguments = dict(zip(self.type_params.get(owner, ()), args))
        return [substitute(field.type_name, arguments) for field in members.values() if field.kind == "field"]
