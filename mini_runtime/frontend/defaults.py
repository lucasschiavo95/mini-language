"""Default values of parameters, which calls receive as if they had been written there."""
from dataclasses import fields, is_dataclass

from mini_runtime.frontend.ast_nodes import Call, Enum, Function, Struct, Unary, Variable
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.enums import constant_variant
from mini_runtime.frontend.matching import VARIANTS
from mini_runtime.frontend.source import MAX_TREE_NODES


def children(node):
    if isinstance(node, (list, tuple)):
        return node
    return [getattr(node, field.name) for field in fields(node)] if is_dataclass(node) else ()


def check_default(value, structs, enums):
    """Refuse a default that depends on more than itself and return how many nodes it has."""
    pending, size = [value], 0
    while pending:
        node = pending.pop()
        size += is_dataclass(node)
        if constant_variant(node, enums):
            continue
        if isinstance(node, Variable):
            raise SourceError(f"valor padrão não pode usar variáveis: {node.name}", node.token)
        if isinstance(node, Call) and not (
                node.name in VARIANTS or node.name in structs or node.name.rpartition(".")[0] in enums):
            raise SourceError(f"valor padrão não pode chamar funções: {node.name}", node.token)
        if isinstance(node, Unary) and node.op == "?":
            raise SourceError("valor padrão não pode usar ?", node.token)
        pending.extend(children(node))
    return size


def missing_arguments(call, params):
    """Return the names of the parameters that a call leaves out."""
    given = len(call.args) - sum(label is not None for label in call.labels)
    known = {name for name, _ in params[:given]}.union(call.labels)
    return [name for name, _ in params if name not in known]


def fill(call, function):
    """Add the missing arguments if all of them have a default and return their names."""
    defaults, missing = dict(function.defaults), missing_arguments(call, function.params)
    # A repeated or unknown name also leaves the wrong number of arguments.
    if len(call.args) + len(missing) != len(function.params) or not defaults.keys() >= set(missing):
        return []
    if call.labels:
        call.labels.extend(missing)
    call.args.extend(defaults[name] for name in missing)
    return missing


def fill_defaults(nodes):
    """Complete the calls of functions with defaults. Calls that are already complete do not change."""
    functions = {node.name: node for node in nodes if isinstance(node, Function) and node.defaults}
    if not functions:
        return
    structs = {node.name for node in nodes if isinstance(node, Struct)}
    enums = {node.name for node in nodes if isinstance(node, Enum)}
    sizes = {(name, param): check_default(value, structs, enums)
             for name, function in functions.items() for param, value in function.defaults}
    pending, added = list(nodes), 0
    while pending:
        node = pending.pop()
        pending.extend(children(node))
        if isinstance(node, Call) and node.name in functions:
            added += sum(sizes[node.name, param] for param in fill(node, functions[node.name]))
            if added > MAX_TREE_NODES:
                raise ValueError("Os valores padrão excedem o limite de nós")
