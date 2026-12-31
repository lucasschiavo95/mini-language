"""Explicit C ABI bindings for primitive Mini types."""
import ctypes
from functools import lru_cache

from mini_runtime.frontend.diagnostics import counted
from mini_runtime.semantics.typesystem import matches


C_TYPES = {"int": ctypes.c_int64, "float": ctypes.c_double,
           "bool": ctypes.c_bool, "string": ctypes.c_char_p}


@lru_cache(maxsize=32)
def library(name):
    if not name:
        raise ValueError("Nome de biblioteca vazio")
    try:
        return ctypes.CDLL(name)
    except OSError as error:
        missing = isinstance(error, FileNotFoundError) or "no such file" in str(error).lower()
        raise ValueError(f"Biblioteca não encontrada: {name}" if missing else f"Não foi possível carregar {name}: {error}") from None


def invoke(declaration, values):
    params, result_type, library_name, symbol = declaration
    if len(values) != len(params):
        raise ValueError(f"{symbol} espera {counted(len(params), 'argumento')}")
    converted = []
    for (_, annotation), value in zip(params, values):
        if annotation not in C_TYPES or not matches(value, annotation):
            raise ValueError(f"Argumento C exige {annotation}")
        if annotation == "int" and not -(2**63) <= value < 2**63:
            raise ValueError("Inteiro fora do intervalo de 64 bits")
        if annotation == "string" and "\0" in value:
            raise ValueError("String com byte nulo não pode ser enviada à ABI C")
        converted.append(value.encode("utf-8") if annotation == "string" else value)
    if result_type not in C_TYPES:
        raise ValueError("Tipo de retorno C inválido")
    try:
        function = getattr(library(library_name), symbol)
        function.argtypes = [C_TYPES[t] for _, t in params]
        function.restype = C_TYPES[result_type]
        result = function(*converted)
        if result_type == "string":
            if result is None:
                raise ValueError("Função C retornou ponteiro nulo")
            return result.decode("utf-8")
        return result
    except (AttributeError, OSError, UnicodeError, ctypes.ArgumentError) as error:
        raise ValueError(f"Falha na chamada C: {error}") from None
