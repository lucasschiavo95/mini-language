"""Which values become JSON, and the literals that hold values of different types where the program expects json."""
from mini_runtime.frontend.ast_nodes import Call, CollectionLoop, DictLiteral, ListLiteral
from mini_runtime.frontend.lowering import at
from mini_runtime.semantics.builtin_catalog import JSON_VALUE
from mini_runtime.semantics.typesystem import PRIMITIVES, is_tuple, split_type

JSON_HINTS = {"set": "; use values(conjunto)", "Frozen": "; use thaw(valor)", "Result": "; use match ou unwrap para obter o valor",
              "dict": "; os nomes precisam ser string"}


def literal_type(node):
    """Return the type of a literal whose values are json, or None for other expressions."""
    base = {ListLiteral: "list", DictLiteral: "dict"}.get(type(node)) or isinstance(node, CollectionLoop) and node.base
    return {"list": "list[json]", "dict": "dict[string, json]"}.get(base)


class JsonChecks:
    def json_problem(self, kind):
        """Return the first type inside another one that has no JSON, or None if the whole value has."""
        pending, seen = [kind], set()
        while pending:
            current = pending.pop()
            base, args = split_type(current)
            if current in seen or current in (*PRIMITIVES, "json", "?"):
                continue
            seen.add(current)
            if is_tuple(current) or base not in ("list", "dict", "Option") and base not in self.structs or base == "dict" and args[0] not in ("string", "?"):
                return current
            pending.extend(reversed(self.held_types(current)))
        return None

    def require_json(self, node, kind):
        problem = self.json_problem(kind)
        if problem:
            base = split_type(problem)[0]
            hint = "; use uma lista ou uma estrutura" if is_tuple(problem) else (
                "; use match para escolher um texto" if base in self.enums else JSON_HINTS.get(base, ""))
            self.error(node, f"Tipo não pode ser convertido para JSON: {problem}" + (f", dentro de {kind}" if problem != kind else "") + hint)

    def json_argument(self, node, scope):
        """Check what json_stringify or to_json receives. A literal there may hold values of different types."""
        if literal_type(node):
            self.json_literal(node, scope)
        else:
            self.require_json(node, self.contextual(node, scope, None))

    def json_literal(self, node, scope, kind="json"):
        """Convert each value of a literal, which is a json value, or a list or dictionary of them."""
        if getattr(node, "full_type", None) == kind:
            return kind
        if isinstance(node, CollectionLoop):
            self.type_of_CollectionLoop(node, scope, split_type(literal_type(node))[1])
        elif isinstance(node, ListLiteral):
            node.items = [self.json_item(item, scope) for item in node.items]
        else:
            for key, _ in node.items:
                self.require(key, self.expression(key, scope), "string")
            node.items = [(key, self.json_item(value, scope)) for key, value in node.items]
        node.full_type = kind
        return kind

    def json_item(self, node, scope):
        """Return the expression that gives as json a value written inside a literal."""
        if literal_type(node):
            self.json_literal(node, scope)
            return node
        kind = self.contextual(node, scope, None)
        if kind == "json":
            return node
        self.require_json(node, kind)
        return at(node.token, Call(JSON_VALUE, [node]))
