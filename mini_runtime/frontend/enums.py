"""Rules for enum declarations."""
from dataclasses import fields, is_dataclass

from mini_runtime.frontend.ast_nodes import Assign, Case, Enum, For, Function, Lambda, Member, Try, Variable
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.matching import VARIANTS


def collect(nodes):
    """Return the variants of each enum as {enum: {variant: {field: type}}}."""
    enums = {}
    for node in nodes:
        if not isinstance(node, Enum):
            continue
        if node.name in enums:
            raise SourceError(f"enum duplicado: {node.name}", node.token)
        variants = enums[node.name] = {}
        for name, parts in node.variants:
            if name in VARIANTS:
                raise SourceError(f"{name} já é um caso de {VARIANTS[name]}; escolha outro nome", node.token)
            if name in variants or len(dict(parts)) != len(parts):
                raise SourceError(f"variante ou campo duplicado: {node.name}.{name}", node.token)
            variants[name] = dict(parts)
    if enums:
        refuse_hidden(nodes, enums)
    return enums


def bound_names(node):
    """Return the variables that a node declares."""
    if isinstance(node, Assign):
        return [node.name] if node.declared else []
    if isinstance(node, (Function, Lambda)):
        return [name for name, _ in node.params]
    if isinstance(node, Case):
        return node.names
    if isinstance(node, For):
        return [node.name, node.value_name]
    return [node.name] if isinstance(node, Try) else []


def refuse_hidden(nodes, names, label="enum"):
    """Refuse variables with the name of an enum or module, which would make Name.Variant ambiguous."""
    pending = list(nodes)
    while pending:
        node = pending.pop()
        if isinstance(node, (list, tuple)):
            pending.extend(node)
        elif is_dataclass(node):
            hidden = next((name for name in bound_names(node) if name in names), None)
            if hidden:
                raise SourceError(f"{hidden} já é o nome de um {label}", node.token)
            pending.extend(getattr(node, field.name) for field in fields(node))


def constant_variant(node, enums):
    """Return the constructor of an expression like Color.Red, or None for any other field."""
    if isinstance(node, Member) and isinstance(node.value, Variable) and node.value.name in enums:
        return f"{node.value.name}.{node.name}"
    return None
