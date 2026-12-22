"""Explicit, fallible conversions of primitive values."""
import math
import re

from mini_runtime.semantics.type_algebra import Variant
from mini_runtime.runtime.numeric import check_number

INTEGER = re.compile(r"[+-]?[0-9]+")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def to_string(value):
    return str(value).lower() if type(value) is bool else str(value)


def to_int(value):
    if type(value) is bool:
        raise ValueError("bool não é inteiro")
    if type(value) is str:
        value = value.strip()
        if not INTEGER.fullmatch(value):
            raise ValueError("inteiro inválido")
        if len(value.lstrip("+-0")) > 19:
            # Python limits the digits it converts and reports it in English.
            raise ValueError("inteiro fora do intervalo de 64 bits")
    if type(value) is float and (not math.isfinite(value) or not value.is_integer()):
        raise ValueError("float não é inteiro exato")
    return int(value)


def to_float(value):
    if type(value) is bool:
        raise ValueError("bool não é número")
    if type(value) is str:
        value = value.strip()
        if not NUMBER.fullmatch(value):
            raise ValueError("número inválido")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("número não finito")
    return result


CONVERSIONS = {"to_string": to_string, "to_int": to_int, "to_float": to_float}


def convert(name, value, budget=None):
    try:
        if type(value) not in (int, float, bool, str):
            raise ValueError("valor não primitivo")
        result = check_number(CONVERSIONS[name](value))
        if budget:
            budget.check_value(result)
        return Variant("Ok", result)
    except (ValueError, OverflowError) as error:
        return Variant("Err", str(error))
