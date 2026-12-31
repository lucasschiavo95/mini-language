"""Collection built-ins."""
from mini_runtime.runtime.display import text_of
from mini_runtime.runtime.keys import holds
from mini_runtime.runtime.numeric import check_number
from mini_runtime.runtime.order import arranged, order_keys
from mini_runtime.runtime.sets import Set, difference, intersection, make_set, two_sets, union
from mini_runtime.semantics.type_algebra import (
    Variant, compatible, element_type, generic, is_list, is_ordered, list_type, merge_types, split_type, tuple_name,
)

NAMES = {"range", "append", "sort", "slice", "remove", "insert", "reverse", "find", "values", "sum",
         "min", "max", "repeat", "unique", "set", "add", "union", "intersection", "difference", "zip"}
SORTABLE = "int, float ou string, ou tupla com eles"


def typecheck(name, types):
    return RULES[name](types)


def range_type(types):
    if len(types) not in (1, 2, 3) or any(t != "int" for t in types):
        raise ValueError("range exige de um a três inteiros")
    return "list[int]"


def append_type(types):
    if len(types) != 2 or not is_list(types[0]) or not compatible(types[1], element_type(types[0])):
        hint = "; para um conjunto, use add(conjunto, valor)" if types and split_type(types[0])[0] == "set" else ""
        raise ValueError("append exige lista e elemento compatível" + hint)
    return "bool"


def sort_type(types):
    return sortable_list("sort", types)


def unique_type(types):
    return sortable_list("unique", types)


def sortable_list(name, types):
    if len(types) != 1 or not is_list(types[0]) or not is_ordered(element_type(types[0])):
        hint = "; use values(conjunto)" if types and split_type(types[0])[0] == "set" else ""
        raise ValueError(f"{name} exige lista de {SORTABLE}{hint}")
    return types[0]


def extreme_type(name):
    def rule(types):
        items = [element_type(types[0])] if len(types) == 1 and is_list(types[0]) else types if len(types) == 2 else [""]
        if not is_ordered(items[0]) or "?" in items[0] or items[-1] != items[0]:
            raise ValueError(f"{name} exige uma lista ou dois valores do mesmo tipo, que pode ser {SORTABLE}")
        return items[0]
    return rule


def repeat_type(types):
    if len(types) != 2 or not (types[0] == "string" or is_list(types[0])) or types[1] != "int":
        raise ValueError("repeat exige lista ou string e a quantidade de vezes")
    return types[0]


def slice_type(types):
    if len(types) not in (2, 3) or types[1:] != ["int"] * (len(types) - 1) or not (
            types[0] == "string" or is_list(types[0])):
        raise ValueError("slice exige lista ou string, início e, se quiser, fim")
    return types[0]


def remove_type(types):
    base, args = split_type(types[0]) if len(types) == 2 else ("", ())
    if base not in ("list", "dict", "set") or not compatible(types[1], "int" if base == "list" else args[0]):
        raise ValueError("remove exige lista e índice, dicionário e chave, ou conjunto e valor")
    return "bool" if base == "set" else args[-1]


def insert_type(types):
    if len(types) != 3 or not is_list(types[0]) or types[1] != "int" or not compatible(types[2], element_type(types[0])):
        raise ValueError("insert exige lista, posição e elemento compatível")
    return "bool"


def reverse_type(types):
    if len(types) != 1 or not (types[0] == "string" or is_list(types[0])):
        raise ValueError("reverse exige lista ou string")
    return types[0]


def find_type(types):
    if len(types) != 2 or not (types == ["string", "string"] or is_list(types[0]) and (
            compatible(types[1], element_type(types[0])) or compatible(element_type(types[0]), types[1]))):
        raise ValueError("find exige lista e elemento compatível, ou duas strings")
    return "Option[int]"


def values_type(types):
    base, args = split_type(types[0]) if len(types) == 1 else ("", ())
    if base not in ("dict", "set"):
        raise ValueError("values exige dicionário ou conjunto")
    return list_type(args[-1])


def set_type(types):
    if len(types) > 1 or types and not is_list(types[0]):
        raise ValueError("set exige uma lista, ou nada para um conjunto vazio")
    return generic("set", element_type(types[0]) if types else "?")


def add_type(types):
    base, args = split_type(types[0]) if len(types) == 2 else ("", ())
    if base != "set" or not compatible(types[1], args[0]):
        hint = "; para uma lista, use append(lista, valor)" if base == "list" else ""
        raise ValueError("add exige conjunto e valor compatível" + hint)
    return "bool"


def sets_type(name):
    def rule(types):
        kind = merge_types(*types) if len(types) == 2 else None
        if kind is None or split_type(kind)[0] != "set":
            raise ValueError(f"{name} exige dois conjuntos do mesmo tipo")
        return kind
    return rule


def zip_type(types):
    if len(types) != 2 or not all(map(is_list, types)):
        hint = "; use values(conjunto)" if "set" in [split_type(kind)[0] for kind in types] else ""
        raise ValueError("zip exige duas listas" + hint)
    return list_type(generic(tuple_name(2), *map(element_type, types)))


def sum_type(types):
    base, args = split_type(types[0]) if len(types) in (1, 2) else ("", ())
    if base != "list" or args[0] not in ("int", "float", "?"):
        raise ValueError("sum exige lista de int ou float e, se quiser, o valor inicial")
    kind = args[0] if args[0] != "?" else types[-1] if len(types) == 2 else "int"
    if kind not in ("int", "float") or types[1:] not in ([], [kind]):
        raise ValueError("sum exige valor inicial do mesmo tipo dos elementos")
    return kind


RULES = {"range": range_type, "append": append_type, "sort": sort_type, "slice": slice_type, "remove": remove_type,
         "insert": insert_type, "reverse": reverse_type, "find": find_type, "values": values_type,
         "sum": sum_type, "min": extreme_type("min"), "max": extreme_type("max"), "repeat": repeat_type,
         "unique": unique_type, "set": set_type, "add": add_type, "zip": zip_type,
         **{name: sets_type(name) for name in ("union", "intersection", "difference")}}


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
    limit = min(budget.limits.max_range, budget.limits.max_collection_items) if budget else 1_000_000
    try:
        size = len(result)
    except OverflowError:
        raise ValueError("range excede o limite configurado") from None
    if size > limit:
        raise ValueError(f"range excede {limit} elementos")
    return list(result)


def sort(values, budget):
    return arranged(*sortable_items("sort", values))


def unique(values, budget):
    """Keep the first of the equal elements."""
    found = {}
    for item, key in zip(*sortable_items("unique", values)):
        found.setdefault(key, item)
    return list(found.values())


def sortable_items(name, values):
    """Return the elements of the list that a built-in received and the keys that give their order."""
    keys = order_keys(values[0]) if len(values) == 1 and type(values[0]) is list else None
    if keys is None:
        raise ValueError(f"{name} exige lista de {SORTABLE}")
    return values[0], keys


def extreme(name, choose):
    def action(values, budget):
        items = values[0] if len(values) == 1 and type(values[0]) is list else values
        keys = order_keys(items)
        if keys is None or items is values and len(values) != 2:
            raise ValueError(f"{name} exige uma lista ou dois valores do mesmo tipo, que pode ser {SORTABLE}")
        if not items:
            raise ValueError(f"{name} exige uma lista com elementos")
        return choose(items) if keys is items else items[choose(range(len(items)), key=keys.__getitem__)]
    return action


def repeat(values, budget):
    if len(values) != 2 or type(values[0]) not in (list, str) or type(values[1]) is not int:
        raise ValueError("repeat exige lista ou string e a quantidade de vezes")
    value, times = values
    size = len(value) * max(times, 0)
    if budget and type(value) is str and size > budget.limits.max_string_length:
        raise ValueError("Limite de tamanho de string atingido")
    if budget and type(value) is list and size > budget.limits.max_collection_items:
        raise ValueError("Limite de tamanho de coleção atingido")
    return value * times


def take_slice(values, budget):
    if len(values) not in (2, 3) or type(values[0]) not in (list, str) or any(type(v) is not int for v in values[1:]):
        raise ValueError("slice exige lista ou string, início e, se quiser, fim")
    return values[0][slice(*values[1:]) if len(values) == 3 else slice(values[1], None)]


def remove(values, budget):
    if len(values) != 2 or type(values[0]) not in (list, dict, Set):
        raise ValueError("remove exige lista e índice, dicionário e chave, ou conjunto e valor")
    container, key = values
    if type(container) is Set:
        return container.remove(key)
    if type(container) is list:
        if type(key) is not int:
            raise ValueError("Índice de lista exige int")
        return container.pop(key)
    if not holds(container, key):
        raise ValueError(f"Chave não encontrada: {text_of(key)}")
    return container.pop(key)


def reverse(values, budget):
    if len(values) != 1 or type(values[0]) not in (list, str):
        raise ValueError("reverse exige lista ou string")
    return values[0][::-1]


def find(values, budget):
    """Return the first position of an element or piece of text, comparing like the operator in."""
    if len(values) != 2 or type(values[0]) not in (list, str) or type(values[0]) is str and type(values[1]) is not str:
        raise ValueError("find exige lista e elemento, ou duas strings")
    container, item = values
    if type(container) is str:
        position = container.find(item)
    else:
        position = next((i for i, value in enumerate(container) if type(value) is type(item) and value == item), -1)
    return Variant("Nothing", None) if position < 0 else Variant("Some", position)


def all_values(values, budget):
    if len(values) != 1 or type(values[0]) not in (dict, Set):
        raise ValueError("values exige dicionário ou conjunto")
    return list(values[0].values() if type(values[0]) is dict else values[0])


def combine(name, action):
    return lambda values, budget: action(*two_sets(name, values))


def add_all(values, budget):
    """Add from the left, checking each result as the operator + does."""
    if len(values) not in (1, 2) or type(values[0]) is not list:
        raise ValueError("sum exige lista de int ou float e, se quiser, o valor inicial")
    items = values[0]
    kind = type(values[1] if len(values) == 2 else items[0] if items else 0)
    if kind not in (int, float) or any(type(item) is not kind for item in items):
        raise ValueError("sum exige lista de int ou float e, se quiser, o valor inicial")
    total = values[1] if len(values) == 2 else kind(0)
    for item in items:
        total = check_number(total + item)
    return total


ACTIONS = {"range": make_range, "sort": sort, "slice": take_slice, "remove": remove,
           "reverse": reverse, "find": find, "values": all_values, "sum": add_all,
           "min": extreme("min", min), "max": extreme("max", max), "repeat": repeat, "unique": unique,
           "set": lambda values, budget: make_set(values), "union": combine("union", union),
           "intersection": combine("intersection", intersection), "difference": combine("difference", difference)}
