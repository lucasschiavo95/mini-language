"""Default values of parameters and fields, which calls receive as if they had been written there."""
from copy import deepcopy
from dataclasses import fields, is_dataclass

from mini_runtime.frontend.ast_nodes import Call, CallValue, Enum, Function, Lambda, Literal, Struct, Unary, Variable
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.enums import constant_variant
from mini_runtime.frontend.matching import VARIANTS
from mini_runtime.frontend.source import MAX_TREE_DEPTH, MAX_TREE_NODES


def children(node):
    if isinstance(node, (list, tuple)):
        return node
    return [getattr(node, field.name) for field in fields(node)] if is_dataclass(node) else ()


def parameters(node):
    """Return the name and type pairs that a function or structure receives."""
    return node.fields if isinstance(node, Struct) else node.params


def missing_arguments(count, labels, params):
    """Return the names of the parameters that a call with this number of arguments leaves out."""
    given = count - sum(label is not None for label in labels)
    known = {name for name, _ in params[:given]}.union(labels)
    return [name for name, _ in params if name not in known]


def fill(call, target, copy=lambda value: value):
    """Add the missing arguments if all of them have a default and return their names."""
    params, defaults = parameters(target), dict(target.defaults)
    if isinstance(call, CallValue):
        params = params[1:]  # The value before the dot is not one of the arguments of a method.
    missing = missing_arguments(len(call.args), call.labels, params)
    # A repeated or unknown name also leaves the wrong number of arguments.
    if len(call.args) + len(missing) != len(params) or not defaults.keys() >= set(missing):
        return []
    if call.labels:
        call.labels.extend(missing)
    call.args.extend(copy(defaults[name]) for name in missing)
    return missing


def copied(value):
    """Copy a default that is not a literal, since each call may use a generic function or type with other types."""
    return value if isinstance(value, Literal) else deepcopy(value)


class Defaults:
    def __init__(self, nodes):
        self.targets = {node.name: node for node in nodes if isinstance(node, (Function, Struct)) and node.defaults}
        self.structs = {node.name for node in nodes if isinstance(node, Struct)}
        self.enums = {node.name for node in nodes if isinstance(node, Enum)}
        self.sizes = {}
        self.open = set()
        self.added = 0

    def size(self, target, name):
        """Check a default, complete the structures inside it and return how many nodes it has."""
        place = target.name, name
        if place not in self.sizes:
            value = dict(target.defaults)[name]
            if place in self.open:
                raise SourceError(f"o valor padrão de {name} em {target.name} depende dele mesmo", value.token)
            if len(self.open) > MAX_TREE_DEPTH:
                raise ValueError("Os valores padrão excedem a profundidade máxima")
            self.open.add(place)
            self.sizes[place] = self.complete(value)
            self.open.remove(place)
        return self.sizes[place]

    def complete(self, value):
        pending, size = [value], 0
        while pending:
            node = pending.pop()
            size += is_dataclass(node)
            if constant_variant(node, self.enums):
                continue
            self.check(node)
            # Arguments added now were already measured on their own.
            pending.extend(list(item) if isinstance(item, list) else item for item in children(node))
            if isinstance(node, Call) and node.name in self.targets:
                target = self.targets[node.name]
                missing = fill(node, target, copied) if target.type_params else fill(node, target)
                size += sum(self.size(target, name) for name in missing)
            if size > MAX_TREE_NODES:
                raise ValueError("Os valores padrão excedem o limite de nós")
        return size

    def check(self, node):
        """Refuse a default that depends on more than itself."""
        if isinstance(node, Variable):
            raise SourceError(f"valor padrão não pode usar variáveis: {node.name}", node.token)
        if isinstance(node, Call) and not (
                node.name in VARIANTS or node.name in self.structs or node.name.rpartition(".")[0] in self.enums):
            raise SourceError(f"valor padrão não pode chamar funções: {node.name}", node.token)
        if isinstance(node, (CallValue, Lambda)):
            raise SourceError("valor padrão não pode ter função anônima nem chamar um valor; use o nome de uma função", node.token)
        if isinstance(node, Unary) and node.op == "?":
            raise SourceError("valor padrão não pode usar ?", node.token)


    def fill(self, call, name):
        """Complete a call of a function, structure or method. A complete call does not change."""
        if name in self.targets:
            target = self.targets[name]
            self.added += sum(self.size(target, item) for item in fill(call, target, copied))
            if self.added > MAX_TREE_NODES:
                raise ValueError("Os valores padrão excedem o limite de nós")


def fill_defaults(nodes):
    """Complete the calls that leave out arguments with defaults and return what completes those of methods."""
    defaults = Defaults(nodes)
    for target in defaults.targets.values():
        for name, _ in target.defaults:
            defaults.size(target, name)
    pending = list(nodes) if defaults.targets else []
    while pending:
        node = pending.pop()
        pending.extend(children(node))
        if isinstance(node, Call) and not getattr(node, "calls_value", False):
            defaults.fill(node, node.name)
    return defaults
