"""Explicit, fallible conversions of primitive values."""
import math
import re

from mini_runtime.semantics.type_algebra import Variant
from mini_runtime.runtime.numeric import check_number

INTEGER = re.compile(r"[+-]?[0-9]+")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def convert(name, value, budget=None):
    try:
        if type(value) not in (int, float, bool, str):
            raise ValueError("valor não primitivo")
        if name == "to_string":
            result = str(value).lower() if type(value) is bool else str(value)
        elif name == "to_int":
            if type(value) is bool:
                raise ValueError("bool não é inteiro")
            if type(value) is str:
                value = value.strip()
                if not INTEGER.fullmatch(value):
                    raise ValueError("inteiro inválido")
            if type(value) is float and (not math.isfinite(value) or not value.is_integer()):
                raise ValueError("float não é inteiro exato")
            result = int(value)
        else:
            if type(value) is bool:
                raise ValueError("bool não é número")
            if type(value) is str:
                value = value.strip()
                if not NUMBER.fullmatch(value):
                    raise ValueError("número inválido")
            result = float(value)
            if not math.isfinite(result):
                raise ValueError("número não finito")
        check_number(result)
        if budget:
            budget.check_value(result)
        return Variant("Ok", result)
    except (ValueError, OverflowError) as error:
        return Variant("Err", str(error))
