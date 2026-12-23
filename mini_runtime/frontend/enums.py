"""Rules for enum declarations and for the cases that select their variants."""
from dataclasses import fields, is_dataclass
from difflib import get_close_matches

from mini_runtime.frontend.ast_nodes import Assign, Case, Enum, For, Function, Lambda, Member, Try, Variable
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.matching import VARIANTS


def suggestion(name, candidates):
    matches = get_close_matches(name, candidates, n=1, cutoff=0.65)
    return f"; você quis dizer '{matches[0]}'?" if matches else ""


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


def check_cases(node, enum, variants):
    """Refuse cases that do not fit an enum."""
    seen = set()
    for case in node.cases:
        for option in case.values:
            if option.value not in variants:
                raise SourceError(f"{enum} não tem o caso {option.value}{suggestion(option.value, variants)}", option.token)
            seen.add(option.value)
        if case.names and len(case.names) != len(variants[case.values[0].value]):
            name = case.values[0].value
            names = ", ".join(variants[name]) or "nenhum"
            raise SourceError(f"quantidade incorreta de nomes em {name}; os campos são: {names}", case.token)
    missing = [name for name in variants if name not in seen]
    if missing and node.cases[-1].tag != "else":
        raise SourceError(f"match incompleto: falta {' e '.join(missing)}", node.token)


def check_untyped_cases(node, enums):
    """Check the cases against the enums that have them, since the type of the value is unknown."""
    names = {option.value for case in node.cases for option in case.values}
    candidates = [(enum, variants) for enum, variants in enums.items() if names <= set(variants)]
    if not candidates:
        raise SourceError(f"nenhum enum tem os casos: {', '.join(sorted(names))}", node.token)
    failure = None
    for enum, variants in candidates:
        try:
            check_cases(node, enum, variants)
            return
        except SourceError as error:
            failure = error
    raise failure
