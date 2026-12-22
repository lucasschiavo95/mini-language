"""Text helpers for automation, bounded by the VM value limits."""
from mini_runtime.semantics.type_algebra import Variant

SIGNATURES = {
    "starts_with": (["string", "string"], "bool"),
    "ends_with": (["string", "string"], "bool"),
    "split_text": (["string", "string"], "Result[list[string], string]"),
    "join_text": (["list[string]", "string"], "string"),
    "replace": (["string", "string", "string"], "string"),
}
NAMES = set(SIGNATURES)


def call(name, values, budget=None):
    count = len(SIGNATURES[name][0])
    if len(values) != count:
        raise ValueError(f"{name} exige {'três' if count == 3 else 'dois'} argumentos")
    return ACTIONS[name](budget, *values)


def require_text(name, *values):
    if any(type(value) is not str for value in values):
        raise ValueError(f"{name} exige strings")


def limit_length(budget, size):
    if budget and size > budget.limits.max_string_length:
        raise ValueError("Limite de tamanho de string atingido")


def starts_with(budget, value, prefix):
    require_text("starts_with", value, prefix)
    return value.startswith(prefix)


def ends_with(budget, value, suffix):
    require_text("ends_with", value, suffix)
    return value.endswith(suffix)


def split_text(budget, value, separator):
    require_text("split_text", value, separator)
    if not separator:
        return Variant("Err", "Separador vazio")
    limit = budget.limits.max_collection_items if budget else 1_000_000
    if value.count(separator) + 1 > limit:
        return Variant("Err", "Limite de tamanho de coleção atingido")
    return Variant("Ok", value.split(separator))


def join_text(budget, items, separator):
    if type(items) is not list or any(type(item) is not str for item in items):
        raise ValueError("join_text exige lista de strings")
    require_text("join_text", separator)
    limit_length(budget, sum(map(len, items)) + max(0, len(items) - 1) * len(separator))
    return separator.join(items)


def replace(budget, value, old, new):
    require_text("replace", value, old, new)
    if not old:
        raise ValueError("replace exige um texto para procurar")
    limit_length(budget, len(value) + value.count(old) * (len(new) - len(old)))
    return value.replace(old, new)


ACTIONS = {"starts_with": starts_with, "ends_with": ends_with, "split_text": split_text, "join_text": join_text,
           "replace": replace}
