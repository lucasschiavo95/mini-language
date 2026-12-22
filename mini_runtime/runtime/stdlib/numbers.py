"""Rounding and conversion between int and float."""
import math

from mini_runtime.runtime.numeric import check_number

SIGNATURES = {"floor": (["float"], "int"), "ceil": (["float"], "int"), "as_float": (["int"], "float")}
NAMES = {*SIGNATURES, "round"}
MAX_PLACES = 15


def typecheck(name, types):
    if types not in (["float"], ["float", "int"]):
        raise ValueError("round exige float e, se quiser, a quantidade de casas")
    return "int" if len(types) == 1 else "float"


def call(name, values, budget=None):
    expected = [float, int][:len(values)] if name == "round" else [int if name == "as_float" else float]
    if not values or [type(value) for value in values] != expected:
        raise ValueError("round exige float e, se quiser, a quantidade de casas" if name == "round" else
                         f"{name} exige {'int' if name == 'as_float' else 'float'}")
    if name == "as_float":
        return float(values[0])
    if len(values) == 2:
        if not 0 <= values[1] <= MAX_PLACES:
            raise ValueError(f"round aceita de 0 a {MAX_PLACES} casas")
        return check_number(round(*values))
    return check_number({"round": round, "floor": math.floor, "ceil": math.ceil}[name](values[0]))
