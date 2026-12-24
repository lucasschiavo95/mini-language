"""The shared Mini numeric model: signed 64-bit integers and finite binary64."""
import math

INT_MIN = -(1 << 63)
INT_MAX = (1 << 63) - 1


def check_number(value):
    kind = type(value)
    if kind is int:
        if not INT_MIN <= value <= INT_MAX:
            raise ValueError("inteiro fora do intervalo de 64 bits")
    elif kind is float and not math.isfinite(value):
        raise ValueError("float deve ser finito")
    return value


def shift(op, value, count):
    if not 0 <= count <= 63:
        raise ValueError("o deslocamento deve ficar entre 0 e 63")
    return check_number(value << count) if op == "SHL" else value >> count


def arithmetic(op, left, right):
    if type(left) is not type(right) or type(left) not in (int, float):
        raise ValueError("operação numérica exige dois valores do mesmo tipo")
    check_number(left)
    check_number(right)
    if op == "ADD":
        result = left + right
    elif op == "SUB":
        result = left - right
    elif op == "MUL":
        result = left * right
    elif op == "DIV":
        if right == 0:
            raise ValueError("divisão por zero")
        result = float(left) / float(right)
    elif op == "MOD":
        if right == 0:
            raise ValueError("divisão por zero")
        result = left % right  # The sign follows the divisor.
    elif op == "IDIV":
        if type(left) is not int:
            raise ValueError("// exige int; use floor(a / b) para float")
        if right == 0:
            raise ValueError("divisão por zero")
        result = left // right
    else:
        raise ValueError(f"Operação numérica desconhecida: {op}")
    return check_number(result)
