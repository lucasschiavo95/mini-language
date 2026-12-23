"""Built-ins that draw random values. They are not meant for passwords or keys."""
from mini_runtime.runtime.randomness import RandomNumbers
from mini_runtime.semantics.type_algebra import element_type, is_list

SIGNATURES = {"random_int": (["int", "int"], "int"), "random_float": ([], "float"), "random_seed": (["int"], "bool")}
NAMES = {*SIGNATURES, "random_item", "shuffle"}
SHARED = RandomNumbers()


def typecheck(name, types):
    if len(types) != 1 or not is_list(types[0]):
        raise ValueError(f"{name} exige lista")
    return element_type(types[0]) if name == "random_item" else types[0]


def call(name, values, budget=None):
    expected = [int if kind == "int" else float for kind in SIGNATURES[name][0]] if name in SIGNATURES else [list]
    if [type(value) for value in values] != expected:
        raise ValueError(f"{name} exige " + {"random_int": "dois valores int", "random_float": "nenhum argumento",
                                             "random_seed": "int"}.get(name, "lista"))
    return ACTIONS[name](budget.random if budget else SHARED, *values)


def random_int(numbers, low, high):
    if low > high:
        raise ValueError("random_int exige o mínimo antes do máximo")
    return low + numbers.below(high - low + 1)


def random_item(numbers, items):
    if not items:
        raise ValueError("random_item exige uma lista com elementos")
    return items[numbers.below(len(items))]


def shuffle(numbers, items):
    items = items[:]
    for last in range(len(items) - 1, 0, -1):
        other = numbers.below(last + 1)
        items[last], items[other] = items[other], items[last]
    return items


def random_seed(numbers, value):
    numbers.seed(value)
    return True


ACTIONS = {"random_int": random_int, "random_item": random_item, "shuffle": shuffle, "random_seed": random_seed,
           "random_float": lambda numbers: numbers.fraction()}
