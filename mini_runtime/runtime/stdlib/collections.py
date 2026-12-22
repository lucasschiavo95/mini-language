"""Collection built-ins."""
from mini_runtime.semantics.type_algebra import compatible, element_type, is_list, split_type

NAMES = {"range", "append", "sort", "slice", "remove"}
SORTABLE = (int, float, str)


def typecheck(name, types):
    return RULES[name](types)


def range_type(types):
    if len(types) not in (1, 2, 3) or any(t != "int" for t in types):
        raise ValueError("range exige de um a três inteiros")
    return "list[int]"


def append_type(types):
    if len(types) != 2 or not is_list(types[0]) or not compatible(types[1], element_type(types[0])):
        raise ValueError("append exige lista e elemento compatível")
    return "bool"


def sort_type(types):
    if len(types) != 1 or types[0] not in ("list[int]", "list[float]", "list[string]", "list[?]"):
        raise ValueError("sort exige lista de int, float ou string")
    return types[0]


def slice_type(types):
    if len(types) not in (2, 3) or types[1:] != ["int"] * (len(types) - 1) or not (
            types[0] == "string" or is_list(types[0])):
        raise ValueError("slice exige lista ou string, início e, se quiser, fim")
    return types[0]


def remove_type(types):
    base, args = split_type(types[0]) if len(types) == 2 else ("", ())
    if base not in ("list", "dict") or not compatible(types[1], "int" if base == "list" else args[0]):
        raise ValueError("remove exige lista e índice, ou dicionário e chave")
    return args[-1]


RULES = {"range": range_type, "append": append_type, "sort": sort_type, "slice": slice_type, "remove": remove_type}


def call(name, values, budget=None):
    if name not in ACTIONS:
        raise ValueError(f"{name} exige execução na VM")
    return ACTIONS[name](values, budget)


def make_range(values, budget):
    if len(values) not in (1, 2, 3) or any(type(v) is not int for v in values):
        raise ValueError("range exige de um a três inteiros")
    if len(values) == 3 and not values[2]:
        raise ValueError("range exige passo diferente de zero")
    result = range(*values)
    limit = min(budget.limits.max_range, budget.limits.max_collection_items) if budget else 100_000
    try:
        size = len(result)
    except OverflowError:
        raise ValueError("range excede o limite configurado") from None
    if size > limit:
        raise ValueError(f"range excede {limit} elementos")
    return list(result)


def sort(values, budget):
    if len(values) != 1 or type(values[0]) is not list:
        raise ValueError("sort exige lista")
    kinds = set(map(type, values[0]))
    if len(kinds) > 1 or not kinds.issubset(SORTABLE):
        raise ValueError("sort exige lista de int, float ou string")
    return sorted(values[0])


def take_slice(values, budget):
    if len(values) not in (2, 3) or type(values[0]) not in (list, str) or any(type(v) is not int for v in values[1:]):
        raise ValueError("slice exige lista ou string, início e, se quiser, fim")
    return values[0][slice(*values[1:]) if len(values) == 3 else slice(values[1], None)]


def remove(values, budget):
    if len(values) != 2 or type(values[0]) not in (list, dict):
        raise ValueError("remove exige lista e índice, ou dicionário e chave")
    container, key = values
    if type(container) is list:
        if type(key) is not int:
            raise ValueError("Índice de lista exige int")
        return container.pop(key)
    if type(key) not in (str, int, bool) or key not in container or type(next(iter(container))) is not type(key):
        raise ValueError(f"Chave não encontrada: {key}")
    return container.pop(key)


ACTIONS = {"range": make_range, "sort": sort, "slice": take_slice, "remove": remove}
