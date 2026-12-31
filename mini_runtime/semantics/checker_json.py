"""Which values become JSON, and the literals that hold values of different types where the program expects json."""
from copy import deepcopy

from mini_runtime.frontend.ast_nodes import Call, CollectionLoop, DictLiteral, Function, ListLiteral, Literal, Return, Unary
from mini_runtime.frontend.lowering import at
from mini_runtime.frontend.methods import default_function
from mini_runtime.semantics.builtin_catalog import FROM_JSON, JSON_READ, JSON_VALUE
from mini_runtime.semantics.typesystem import PRIMITIVES, generic, is_tuple, split_type

JSON_HINTS = {"set": "; use values(conjunto)", "Frozen": "; use thaw(valor)", "Result": "; use match ou unwrap para obter o valor",
              "dict": "; os nomes precisam ser string"}
READ_HINTS = {"set": "; use uma lista", "dict": JSON_HINTS["dict"]}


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

    def reading_context(self, node, scope, expected):
        """Tell from_json which type to read when its result, or what comes out of it, has an expected type."""
        if not expected:
            return
        result = generic("Result", expected, "string")
        if isinstance(node, Unary) and node.op == "?":
            node = node.operand
        elif isinstance(node, Call) and node.name in ("unwrap", "value_or") and node.args:
            node = node.args[0]
        else:
            result = expected
        if isinstance(node, Call) and node.name == FROM_JSON and node.name not in self.functions:
            self.call_type(node, scope, result)

    def from_json_type(self, node, scope, expected):
        """Check a call of from_json and write in it the type to read, which only the context tells."""
        if len(node.args) != 1:
            self.error(node, "from_json espera 1 argumento")
        source = self.expression(node.args[0], scope)
        if source not in ("string", "json"):
            self.error(node.args[0], f"from_json exige string ou json, recebido {source}")
        base, args = split_type(expected) if expected else ("", ())
        if base != "Result" or "?" in args[0]:
            wanted = expected if expected and base != "Result" and "?" not in expected else "Tipo"
            self.error(node, f"from_json precisa do tipo que vai ler, como em let lido: Result[{wanted}, string] = from_json(texto)")
        kind = args[0]
        problem = self.json_problem(kind)
        if problem:
            inside = split_type(problem)[0]
            hint = "; use uma lista ou uma estrutura" if is_tuple(problem) else (
                "; use string e match" if inside in self.enums else READ_HINTS.get(inside, ""))
            self.error(node, f"Tipo não pode ser lido de JSON: {problem}" + (f", dentro de {kind}" if problem != kind else "") + hint)
        self.learn_structures(kind)
        node.name = JSON_READ
        node.args.append(at(node.token, Literal(kind)))
        return generic("Result", kind, "string")

    def learn_structures(self, kind):
        """Keep the structures that a type needs, whose fields may be missing in the text."""
        pending, seen = [kind], set()
        while pending:
            current = pending.pop()
            if current not in seen:
                seen.add(current)
                if split_type(current)[0] in self.structs:
                    self.read_types[split_type(current)[0]] = None
                pending.extend(self.held_types(current))

    def declare_field_defaults(self):
        """Declare the functions that give the default of each field that from_json may not find."""
        for name in self.read_types:
            node = self.struct_nodes[name]
            for field, value in node.defaults:
                body = [at(value.token, Return(deepcopy(value)))]
                function = at(value.token, Function(default_function(name, field), [], dict(node.fields)[field], body, node.type_params))
                self.functions[function.name] = function
                self.field_defaults.append(function)
                self.check_body(function)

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
