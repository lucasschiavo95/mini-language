"""Powers, rounding and conversion between int and float."""
import math

from mini_runtime.runtime.numeric import check_number

SIGNATURES = {"floor": (["float"], "int"), "ceil": (["float"], "int"), "as_float": (["int"], "float")}
NAMES = {*SIGNATURES, "round", "pow"}
MAX_PLACES = 15


def typecheck(name, types):
    if name == "pow":
        if types not in (["int", "int"], ["float", "float"]):
            raise ValueError("pow exige dois valores int ou dois float")
        return types[0]
    if types not in (["float"], ["float", "int"]):
        raise ValueError("round exige float e, se quiser, a quantidade de casas")
    return "int" if len(types) == 1 else "float"


def power(values):
    kinds = [type(value) for value in values]
    if kinds not in ([int, int], [float, float]):
        raise ValueError("pow exige dois valores int ou dois float")
    base, exponent = values
    if kinds[0] is float:
        if base == 0 and exponent < 0 or base < 0 and not exponent.is_integer():
            raise ValueError("pow não tem resultado para esses valores")
        try:
            return math.pow(base, exponent)
        except OverflowError:
            return check_number(math.inf)
    if exponent < 0:
        raise ValueError("pow com int exige expoente a partir de 0; para outros, use float")
    # Any other base passes 64 bits after 63 steps, so a huge exponent is not worth computing.
    return check_number(base ** (exponent if abs(base) < 2 else min(exponent, 64)))


def call(name, values, budget=None):
    if name == "pow":
        return power(values)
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
