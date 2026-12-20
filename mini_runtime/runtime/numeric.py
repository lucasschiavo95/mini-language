"""The shared Mini numeric model: signed 64-bit integers and finite binary64."""
import math

INT_MIN = -(1 << 63)
INT_MAX = (1 << 63) - 1


def check_number(value):
    if type(value) is int and not INT_MIN <= value <= INT_MAX:
        raise ValueError("inteiro fora do intervalo de 64 bits")
    if type(value) is float and not math.isfinite(value):
        raise ValueError("float deve ser finito")
    return value


def arithmetic(op, left, right):
    check_number(left)
    check_number(right)
    if type(left) is not type(right) or type(left) not in (int, float):
        raise ValueError("operação numérica exige dois valores do mesmo tipo")
    if op == "DIV":
        if right == 0:
            raise ValueError("divisão por zero")
        return check_number(float(left) / float(right))
    if op == "ADD":
        result = left + right
    elif op == "SUB":
        result = left - right
    elif op == "MUL":
        result = left * right
    else:
        raise ValueError(f"Operação numérica desconhecida: {op}")
    return check_number(result)
