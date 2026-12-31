"""Default values of parameters and fields, which calls receive as if they had been written there."""
from copy import copy, deepcopy
from dataclasses import fields, is_dataclass

from mini_runtime.frontend.ast_nodes import (
    Assign, Call, CallValue, CollectionLoop, DictLiteral, Enum, Function, Lambda, ListLiteral, Literal, Member, Struct, Unary, Variable,
)
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.enums import constant_variant
from mini_runtime.frontend.matching import VARIANTS
from mini_runtime.frontend.source import MAX_TREE_DEPTH, MAX_TREE_NODES, validate_tree
from mini_runtime.semantics.decimals import fit
from mini_runtime.semantics.type_algebra import is_tuple


SET = "set"  # The built-in that creates a set.


def children(node):
    if isinstance(node, (list, tuple)):
        return node
    return [getattr(node, field.name) for field in fields(node)] if is_dataclass(node) else ()


def creates_sets(nodes):
    """Tell whether set is the built-in, which a function of the program can replace."""
    return not any(isinstance(node, Function) and node.name == SET for node in nodes)


def new_set(node, creates_sets):
    return creates_sets and isinstance(node, Call) and node.name == SET and not hasattr(node, "variable")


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
    """Copy a default, since each call may use a generic function or type with other types."""
    return deepcopy(value)


def keep_types(value):
    """Mark the numbers of a constant, whose type does not depend on where the constant is used."""
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, Literal):
            node.constant = True
        pending.extend(children(node))


class Constants:
    """Put the values of constants in the defaults that name them.

    A value, unlike a name, cannot be hidden by a variable of the function that makes the call.
    """

    def __init__(self, nodes):
        self.structs = {node.name for node in nodes if isinstance(node, Struct)}
        self.enums = {node.name for node in nodes if isinstance(node, Enum)}
        self.creates_sets = creates_sets(nodes)
        self.variables = {}
        for node in nodes:
            if isinstance(node, Assign) and node.declared:
                self.variables.setdefault(node.name, node)
        self.values = {}
        self.open = set()
        self.added = 0

    def place(self, target):
        """Complete the defaults of a function or structure."""
        for index, (name, value) in enumerate(target.defaults):
            before = self.added
            value = self.replace(value)
            if self.added > before:
                validate_tree(value)
            target.defaults[index] = name, value

    def replace(self, node, constant=None, token=None, depth=0):
        """Return a node with values in the place of constants. The last arguments tell the constant that has it."""
        if depth > MAX_TREE_DEPTH:
            raise ValueError("Os valores padrão excedem a profundidade máxima")
        if constant and (problem := self.problem(node)):
            raise SourceError(f"valor padrão não pode usar a constante {constant}, que {problem}", token)
        if isinstance(node, list):
            node[:] = [self.replace(item, constant, token, depth + 1) for item in node]
        elif isinstance(node, tuple):
            return tuple(self.replace(item, constant, token, depth + 1) for item in node)
        elif isinstance(node, Variable) and getattr(node, "top_level", False):
            return self.value(node, token or node.token, depth)
        elif is_dataclass(node) and not constant_variant(node, self.enums):
            for item in fields(node):
                setattr(node, item.name, self.replace(getattr(node, item.name), constant, token, depth + 1))
        return node

    def value(self, node, token, depth):
        """Return the value of the constant that a node names, at the position of the node."""
        name = node.name
        declaration = self.variables.get(name)
        if declaration is None or not declaration.constant:
            hint = f"; declare {name} com const" if declaration else ""
            raise SourceError(f"valor padrão não pode usar variáveis: {name}{hint}", token)
        if name not in self.values:
            if name in self.open:
                raise SourceError(f"valor padrão não pode usar a constante {name}, que depende dela mesma", token)
            self.open.add(name)
            value = self.replace(deepcopy(declaration.value), name, token, depth + 1)
            if declaration.type_name:
                fit(value, declaration.type_name)
            keep_types(value)
            self.values[name] = value, validate_tree(value)
            self.open.remove(name)
        value, size = self.values[name]
        self.added += size
        if self.added > MAX_TREE_NODES:
            raise ValueError("Os valores padrão excedem o limite de nós")
        value = copy(value)
        value.token = node.token
        if declaration.type_name and isinstance(value, (Call, Member)):
            value.full_type = declaration.type_name  # Nothing() alone would fit any other Option.
        return value

    def problem(self, node):
        """Tell why a constant with this node may change or cannot be known before the program runs, or None."""
        if isinstance(node, (ListLiteral, DictLiteral, CollectionLoop)) or isinstance(node, Call) and node.name in self.structs and not is_tuple(node.name):
            return "tem uma lista, um dicionário ou uma estrutura, e estes podem mudar"
        if new_set(node, self.creates_sets):
            return "tem um conjunto, que pode mudar"
        if isinstance(node, Variable) and not (
                getattr(node, "top_level", False) and getattr(self.variables.get(node.name), "constant", True)):
            return f"usa a variável {node.name}"
        if isinstance(node, (CallValue, Lambda)) or isinstance(node, Unary) and node.op == "?" or isinstance(node, Call) and not (
                node.name in VARIANTS or is_tuple(node.name) or node.name.rpartition(".")[0] in self.enums):
            return "chama ou cria uma função"
        return None


def place_constants(nodes):
    """Put the values of constants in all defaults. A second run changes nothing."""
    constants = Constants(nodes)
    for node in nodes:
        if isinstance(node, (Function, Struct)) and node.defaults:
            constants.place(node)


class Defaults:
    def __init__(self, nodes):
        self.targets = {node.name: node for node in nodes if isinstance(node, (Function, Struct)) and node.defaults}
        self.structs = {node.name for node in nodes if isinstance(node, Struct)}
        self.enums = {node.name for node in nodes if isinstance(node, Enum)}
        self.creates_sets = creates_sets(nodes)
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
                node.name in VARIANTS or node.name in self.structs or node.name.rpartition(".")[0] in self.enums
                or new_set(node, self.creates_sets)):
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
    place_constants(nodes)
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
