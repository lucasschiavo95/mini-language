"""Explicit, fallible conversions of primitive values."""
import math
import re
from functools import lru_cache

from mini_runtime.runtime.numeric import check_number
from mini_runtime.semantics.type_algebra import PRIMITIVE_NAMES, Variant

PREFIXES = {2: "0b", 8: "0o", 16: "0x"}
BASES = "xXob"  # The letters of the formats in another base, as in {value:x}.
MAX_WIDTH, MAX_PLACES = 1000, 15  # The largest format of a value in a $"..." string.
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def to_string(value):
    return str(value).lower() if type(value) is bool else str(value)


@lru_cache
def integer(base):
    """Return the pattern of a text with an integer, whose groups are the sign and the digits after the leading zeros."""
    prefix = f"(?:{PREFIXES[base]})?" if base in PREFIXES else ""
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"[:base]
    return re.compile(f"([+-]?){prefix}(?=.)0*([{digits}]*)", re.IGNORECASE | re.ASCII)


def to_int(value, base=10):
    if type(value) is bool:
        raise ValueError("bool não é inteiro")
    if type(value) is str:
        match = integer(base).fullmatch(value.strip())
        if not match:
            raise ValueError("inteiro inválido" + (f" na base {base}" if base != 10 else ""))
        sign, digits = match.groups()
        if len(digits) > 64:
            # Python limits the digits it converts and reports it in English.
            raise ValueError("inteiro fora do intervalo de 64 bits")
        return int(sign + (digits or "0"), base)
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


def format_problem(kind, align, places, marks):
    """Explain why a type does not take a format, or return None."""
    if places is not None and kind != "float":
        return f"casas decimais exigem float, recebido {kind}" + ("; use as_float(valor)" if kind == "int" else "")
    if align == "0" and kind not in ("int", "float"):
        return f"zeros à esquerda exigem int ou float, recebido {kind}"
    if marks and marks in BASES and kind != "int":
        return f"o formato em outra base exige int, recebido {kind}"
    if marks and kind not in ("int", "float"):
        return f"separador de milhar exige int ou float, recebido {kind}"
    return None


def marked(text, marks):
    """Return the text of a number with the given separator of thousands, if any, and decimal mark."""
    digits = re.match("-?[0-9]*", text)[0]
    rest = text[len(digits):].replace(".", marks[-1])
    return re.sub("(?<=[0-9])(?=([0-9]{3})+$)", marks[:-1], digits) + rest


def format_value(value, align, width, places, marks=""):
    """Return the text of a value of a $"..." string with a format. Without places, places is -1.

    The marks may be the letter of a base. Files made by versions without separators of thousands do not give them.
    """
    if type(value) not in (int, float, bool, str) or align not in ("", "<", ">", "^", "0") or not (
            type(width) is type(places) is int and 0 <= width <= MAX_WIDTH and -1 <= places <= MAX_PLACES) or (
            marks not in ("", ",", ",.", ".,", *BASES) or align == "0" and len(marks) == 2):
        raise ValueError("formato inválido")
    problem = format_problem(PRIMITIVE_NAMES[type(value)], align, None if places == -1 else places, marks)
    if problem:
        raise ValueError(problem)
    text = to_string(value) if places == -1 else f"{value:.{places}f}"
    if places != -1 and not text.strip("-0."):
        text = text.removeprefix("-")  # A value that rounds to zero has no sign.
    if marks and marks in BASES:
        text = format(value, marks)
    elif marks:
        text = marked(text, marks)
    if align == "0":
        sign = "-" if text.startswith("-") else ""
        return sign + text.removeprefix("-").rjust(width - len(sign), "0")
    missing = max(0, width - len(text))
    before = {"<": 0, ">": missing, "^": missing // 2}.get(align, missing if type(value) in (int, float) else 0)
    return " " * before + text + " " * (missing - before)


CONVERSIONS = {"to_string": to_string, "to_int": to_int, "to_float": to_float}


def convert(name, value, budget=None, *options):
    try:
        if type(value) not in (int, float, bool, str):
            raise ValueError("valor não primitivo")
        result = check_number(CONVERSIONS[name](value, *options))
        if budget:
            budget.check_value(result)
        return Variant("Ok", result)
    except (ValueError, OverflowError) as error:
        return Variant("Err", str(error))
