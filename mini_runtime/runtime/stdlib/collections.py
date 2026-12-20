"""Collection built-ins."""

NAMES = {"range", "append"}


def typecheck(name, types):
    if name == "range":
        if len(types) not in (1, 2) or any(t != "int" for t in types):
            raise ValueError("range exige um ou dois inteiros")
        return "list[int]"
    from mini_runtime.semantics.typesystem import compatible, element_type, is_list
    if len(types) != 2 or not is_list(types[0]) or not compatible(types[1], element_type(types[0])):
        raise ValueError("append exige lista e elemento compatível")
    return "bool"


def call(name, values, budget=None):
    if name != "range":
        raise ValueError("append exige execução na VM")
    if len(values) not in (1, 2) or any(type(v) is not int for v in values):
        raise ValueError("range exige um ou dois inteiros")
    result = range(*values)
    limit = min(budget.limits.max_range, budget.limits.max_collection_items) if budget else 100_000
    try:
        size = len(result)
    except OverflowError:
        raise ValueError("range excede o limite configurado") from None
    if size > limit:
        raise ValueError(f"range excede {limit} elementos")
    return list(result)
