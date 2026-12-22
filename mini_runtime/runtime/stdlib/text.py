"""Text helpers for automation, bounded by the VM value limits."""
from mini_runtime.semantics.type_algebra import Variant

SIGNATURES = {
    "starts_with": (["string", "string"], "bool"),
    "ends_with": (["string", "string"], "bool"),
    "split_text": (["string", "string"], "Result[list[string], string]"),
    "join_text": (["list[string]", "string"], "string"),
}
NAMES = set(SIGNATURES)


def call(name, values, budget=None):
    if len(values) != 2:
        raise ValueError(f"{name} exige dois argumentos")
    value, separator = values
    if type(separator) is not str:
        raise ValueError(f"{name} exige separador string")
    if name == "join_text":
        if type(value) is not list or any(type(item) is not str for item in value):
            raise ValueError("join_text exige lista de strings")
        size = sum(map(len, value)) + max(0, len(value) - 1) * len(separator)
        if budget and size > budget.limits.max_string_length:
            raise ValueError("Limite de tamanho de string atingido")
        return separator.join(value)
    if type(value) is not str:
        raise ValueError(f"{name} exige string")
    if name == "starts_with":
        return value.startswith(separator)
    if name == "ends_with":
        return value.endswith(separator)
    if not separator:
        return Variant("Err", "Separador vazio")
    limit = budget.limits.max_collection_items if budget else 1_000_000
    if value.count(separator) + 1 > limit:
        return Variant("Err", "Limite de tamanho de coleção atingido")
    return Variant("Ok", value.split(separator))
